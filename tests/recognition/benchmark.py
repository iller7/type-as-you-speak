# SPDX-License-Identifier: AGPL-3.0-only
"""Opt-in Linux performance samples with a verified local model and public audio."""

import argparse
from importlib.metadata import version
import importlib.util
import json
import os
from pathlib import Path
import platform
from statistics import median
import subprocess
import sys
import tempfile
import time

# scripts/recognition.py is the shared home of the model registry — stdlib-only
# and cheap to load, and both the main run and every worker need the same
# --model-name vocabulary (#383).
_SPEC = importlib.util.spec_from_file_location(
    "recognition", Path(__file__).resolve().parents[2] / "scripts" / "recognition.py"
)
_tools = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_tools)


class Replay:
    """Pace by absolute audio deadlines so slow rounds do not add extra sleeps."""

    def __init__(self):
        self.start = None
        self.waited = 0.0
        self.first = None
        self.flush_only = False

    def pace(self, audio_s):
        now = time.perf_counter()
        if self.start is None:
            self.start = now
        delay = self.start + audio_s - now
        if delay > 0:
            time.sleep(delay)
            self.waited += time.perf_counter() - now

    def end_of_audio(self):
        self.flush_only = self.first is None

    def commit(self):
        if self.first is None:
            self.first = time.perf_counter() - self.start

    def metrics(self, audio_s):
        if self.first is None:
            raise ValueError("Missing first commit")
        active = time.perf_counter() - self.start - self.waited
        return {"first_s": self.first, "speed": audio_s / active}


def timings(profile, runtime, fixed):
    if profile == "fixed":
        return fixed.copy()
    if profile != "shipped" or runtime.ENGINE != "whisper":
        raise ValueError("Expected the shipped Whisper configuration")
    return {key: getattr(runtime, key) for key in fixed}


def soft_onset(audio):
    """Fade from 10% to full gain over the first 600 ms of the 16 kHz fixture."""
    import numpy as np

    result = audio.copy()
    head = result[:9600]
    head *= np.linspace(0.1, 1, len(head), dtype=result.dtype)
    return result


def resident_mib():
    """Read current process RSS, not the peak reached during inference."""
    for line in Path("/proc/self/smaps_rollup").read_text().splitlines():
        if line.startswith("Rss:"):
            return int(line.split()[1]) / 1024
    raise ValueError("Missing process RSS")


def cuda_mib():
    """Sum this worker's allocations across GPUs without reporting process IDs."""
    result = subprocess.run(
        [
            "nvidia-smi",
            "--query-compute-apps=pid,used_memory",
            "--format=csv,noheader,nounits",
        ],
        capture_output=True,
        text=True,
        check=True,
        timeout=5,
    )
    total = 0
    for row in result.stdout.splitlines():
        pid, _, used = row.partition(",")
        if pid.strip() == str(os.getpid()):
            total += int(used)
    if total <= 0:
        raise ValueError("Missing CUDA process memory")
    return total


def reuse_pair(run, started, state, device, before):
    """Keep the loaded backend across an idle gap, never session state."""
    import gc

    with tempfile.TemporaryDirectory(dir=state) as cold_dir:
        cold = run(Path(cold_dir), started)
    gc.collect()
    time.sleep(1)
    idle = resident_mib()
    memory = {"idle_vram_mib": cuda_mib()} if device == "cuda" else {}
    warm_start = time.perf_counter()
    with tempfile.TemporaryDirectory(dir=state) as warm_dir:
        warm = run(Path(warm_dir), warm_start)
    cold_first = cold["startup_s"] + cold["first_s"]
    warm_first = warm["startup_s"] + warm["first_s"]
    return {
        "cold_start_s": cold["startup_s"],
        "warm_start_s": warm["startup_s"],
        "cold_first_s": cold_first,
        "warm_first_s": warm_first,
        "saved_s": cold_first - warm_first,
        "idle_mib": idle,
        "growth_mib": idle - before,
        **memory,
    }


def compare_reuse(options, device):
    labels = {
        "cold_start_s": "Cold startup (s)",
        "warm_start_s": "Warm startup (s)",
        "cold_first_s": "Cold first text including startup (s)",
        "warm_first_s": "Warm first text including startup (s)",
        "saved_s": "First text saving per pair (s)",
        "idle_mib": "Idle worker RSS (MiB)",
        "growth_mib": "RSS change since before engine import (MiB)",
    }
    if device == "cuda":
        labels["idle_vram_mib"] = "Idle worker VRAM (MiB)"
    return table(
        [sample("reuse", [*options, "--profile", "shipped"]) for _ in range(3)], labels
    )


def recognition(
    model_dir, device, state, profile, fixture, model_name="tiny.en", *, reuse=False
):
    import resource

    import pytest
    from test_recognition import (
        STREAMING_SETTINGS,
        _build_recognizer,
        _load_fixture,
        support,
    )

    tools = support()
    assets = tools.manifest()
    tools.verify_files(model_dir, assets[tools.WHISPER_MODELS[model_name]]["files"])
    limits = assets["streaming"]
    case = fixture or limits["recording"]
    if case == "soft-onset":
        case = assets["recording"]["id"]
    recording = next(r for r in assets["recordings"] if r["id"] == case)
    audio = _load_fixture(tools, recording)
    if fixture == "soft-onset":
        audio = soft_onset(audio)
    before = resident_mib() if reuse else None
    started = time.perf_counter()
    from type_as_you_speak import engine

    if device == "cuda":
        engine._preload_nvidia()
    model = engine._load_model(
        str(model_dir),
        device=device,
        compute_type="int8" if device == "cpu" else "float16",
        cpu_threads=2,
    )
    tools.verified_backend(model, device)
    knobs = timings(profile, engine.runtime, STREAMING_SETTINGS)

    def run(directory, start):
        replay = Replay()
        with pytest.MonkeyPatch.context() as patch:
            recognize = _build_recognizer(
                model,
                patch,
                directory,
                device=device,
                knobs=knobs,
                streaming=True,
                replay=replay,
            )
            status, text, _ = recognize(audio)
            stats = replay.metrics(len(audio) / 16000)
        wer, cer = tools.error_rates(recording["reference"], text)
        # Gate the historical replay and both reuse sessions. The multi-fixture timing comparison reports errors separately.
        if status or (
            fixture is None and (wer > limits["max_wer"] or cer > limits["max_cer"])
        ):
            raise ValueError("Invalid replay")
        if fixture is not None:
            dropped, inserted, repeated = tools.word_edits(recording["reference"], text)
            stats.update(
                flush_only=replay.flush_only,
                wer=wer,
                cer=cer,
                dropped=dropped,
                inserted=inserted,
                repeated=repeated,
                timings=knobs,
            )
        stats["startup_s"] = replay.start - start
        stats["peak_mib"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
        return stats

    if reuse:
        return {"timings": knobs, **reuse_pair(run, started, state, device, before)}
    return run(state, started)


def stopped(status):
    return (
        isinstance(status, dict)
        and status.get("state") == "stopped"
        and status.get("running") is False
    )


def tray_idle():
    from PySide6.QtCore import QEventLoop, QThreadPool, QTimer
    from PySide6.QtWidgets import QApplication
    from type_as_you_speak.tray import TrayIcon

    app = QApplication([])
    tray = TrayIcon()
    loop = QEventLoop()
    wakes = 0

    def awake():
        nonlocal wakes
        wakes += 1

    QTimer.singleShot(1500, loop.quit)
    loop.exec()
    updates = []
    tray._reader.updated.connect(lambda status: updates.append(stopped(status)))
    dispatcher = app.eventDispatcher()
    dispatcher.awake.connect(awake)
    QTimer.singleShot(5000, loop.quit)
    start = time.perf_counter()
    cpu = time.process_time()
    loop.exec()
    used = time.process_time() - cpu
    elapsed = time.perf_counter() - start
    dispatcher.awake.disconnect(awake)
    tray._t_status.stop()
    if not QThreadPool.globalInstance().waitForDone(2000) or not any(updates):
        raise ValueError("No completed idle tray measurement")
    return {"wake_hz": wakes / elapsed, "cpu_ms": used * 1000 / elapsed}


def worker(args):
    from type_as_you_speak import offline

    offline.enforce()
    with tempfile.TemporaryDirectory() as root:
        for name in list(os.environ):
            if name.startswith("DICTATE_"):
                del os.environ[name]
        os.environ.update(
            XDG_CONFIG_HOME=root,
            XDG_STATE_HOME=root,
            XDG_DATA_HOME=root,
            HF_HUB_OFFLINE="1",
            QT_QPA_PLATFORM="offscreen",
            OMP_NUM_THREADS="2",
        )
        if args.worker == "capture":
            from benchmark_capture import measure

            return measure()
        if args.worker == "tray":
            return tray_idle()
        start = time.perf_counter()
        cli = subprocess.run(
            [sys.executable, "-m", "type_as_you_speak", "status", "--json"],
            check=True,
            capture_output=True,
            timeout=15,
        )
        cli_ms = (time.perf_counter() - start) * 1000
        status = json.loads(cli.stdout)
        if not stopped(status):
            raise ValueError("Expected an idle CLI")
        stats = recognition(
            args.model,
            args.device,
            Path(root),
            args.profile,
            args.fixture,
            args.model_name,
            reuse=args.worker == "reuse",
        )
        if (
            (args.fixture or args.worker == "reuse")
            and args.profile == "shipped"
            and status["commit_lag_s"] != stats["timings"]["COMMIT_LAG_S"]
        ):
            raise ValueError("CLI and session disagree on the effective lag")
        return {"cli_ms": cli_ms, **stats}


def sample(kind, options):
    try:
        result = subprocess.run(
            [sys.executable, __file__, "--worker", kind, *options],
            capture_output=True,
            timeout=120,
        )
        if result.returncode == 0:
            return json.loads(result.stdout)
    except (subprocess.TimeoutExpired, ValueError):
        pass
    raise RuntimeError(
        f"Invalid {kind} sample. Check the verified model, Linux dependencies and backend."
    )


def table(samples, labels):
    rows = ["| Metric | Median | Min | Max |", "| --- | ---: | ---: | ---: |"]
    for key, label in labels.items():
        values = [s[key] for s in samples]
        rows.append(
            f"| {label} | {median(values):.3f} | {min(values):.3f} | {max(values):.3f} |"
        )
    return "\n".join(rows)


def baseline(options):
    samples = []
    for _ in range(3):
        samples.append(
            {
                **sample("recognition", options),
                **sample("tray", options),
                **sample("capture", options),
            }
        )
    return table(
        samples,
        {
            "cli_ms": "CLI status (ms)",
            "startup_s": "Engine startup (s)",
            "first_s": "First commit from replay start (s)",
            "speed": "Audio seconds per active second",
            "peak_mib": "Recognition peak RSS (MiB)",
            "wake_hz": "Idle tray Qt wakeups/s",
            "cpu_ms": "Idle tray CPU ms/s",
            "poll_ms": "Reader wake, 10 ms polling (ms)",
            "signal_ms": "Reader wake, condition (ms)",
            "scalar_us": "Meter, scalar reference (µs)",
            "meter_us": "Meter, current (µs)",
            "join_us": "Join 26 chunks, current (µs)",
            "reuse_us": "Join 26 chunks, reused destination (µs)",
        },
    )


def compare(assets, options):
    """Alternate order on the same host and run each profile in a fresh process."""
    cases = [r["id"] for r in assets["recordings"]] + ["soft-onset"]
    profiles = ("fixed", "shipped")
    settings = {}
    rows = []
    for index, case in enumerate(cases):
        results = {key: [] for key in profiles}
        for repeat in range(3):
            order = profiles if (index + repeat) % 2 == 0 else reversed(profiles)
            for profile in order:
                stats = sample(
                    "recognition", [*options, "--fixture", case, "--profile", profile]
                )
                if settings.setdefault(profile, stats["timings"]) != stats["timings"]:
                    raise ValueError("Timing settings changed between samples")
                results[profile].append(stats)
        for profile, group in results.items():
            first = median(s["first_s"] for s in group)
            flushes = sum(s["flush_only"] for s in group)
            speed = median(s["speed"] for s in group)
            wer = max(s["wer"] for s in group)
            cer = max(s["cer"] for s in group)
            counts = [
                max(s[key] for s in group)
                for key in ("dropped", "inserted", "repeated")
            ]
            rows.append(
                f"| {case} | {profile} | {first:.3f} | {flushes}/3 | {speed:.2f} | {wer:.1%} | {cer:.1%} | {counts[0]} | {counts[1]} | {counts[2]} |"
            )

    heading = [
        "### Whisper streaming timings (seconds)",
        "",
        "| Profile | Round | Commit lag | Pause | Min pending | Max pending |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for name, t in settings.items():
        heading.append(
            f"| {name} | {t['TRANSCRIBE_EVERY_S']:g} | {t['COMMIT_LAG_S']:g} | {t['SILENCE_COMMIT_S']:g} | {t['MIN_PENDING_S']:g} | {t['MAX_PENDING_S']:g} |"
        )
    return "\n".join(
        [
            *heading,
            "",
            "Median first commit and audio seconds per active second. Each error column shows the worst of three runs. Repeats count adjacent duplicates among inserted words.",
            "",
            "| Recording | Profile | First (s) | First at EOF | Speed | WER | CER | Deleted | Inserted | Repeated |",
            "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
            *rows,
        ]
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--device", choices=["cpu", "cuda"], default="cpu")
    parser.add_argument(
        "--model-name",
        choices=tuple(_tools.WHISPER_MODELS),
        default="tiny.en",
        help="which pinned Whisper model the --model directory holds",
    )
    parser.add_argument(
        "--worker",
        choices=["recognition", "tray", "capture", "reuse"],
        help=argparse.SUPPRESS,
    )
    comparisons = parser.add_mutually_exclusive_group()
    comparisons.add_argument(
        "--compare-reuse",
        action="store_true",
        help="Measure cold and warm sessions with the same loaded Whisper model",
    )
    comparisons.add_argument(
        "--compare-whisper",
        action="store_true",
        help="Pair the fixed and shipped timings across public fixtures",
    )
    parser.add_argument("--fixture", help=argparse.SUPPRESS)
    parser.add_argument(
        "--profile",
        choices=["fixed", "shipped"],
        default="fixed",
        help=argparse.SUPPRESS,
    )
    args = parser.parse_args()
    if sys.platform != "linux":
        parser.error("Linux and libseccomp are required")
    if args.worker:
        print(json.dumps(worker(args)))
        return

    assets = json.loads(
        (Path(__file__).parents[1] / "fixtures/audio/manifest.json").read_text()
    )
    options = [
        "--model",
        str(args.model),
        "--device",
        args.device,
        "--model-name",
        args.model_name,
    ]
    if args.compare_reuse:
        metrics = compare_reuse(options, args.device)
        subject = "paired cold and warm sessions with shipped timings"
    elif args.compare_whisper:
        metrics = compare(assets, options)
        subject = "Whisper timings across reviewed fixtures"
    else:
        metrics = baseline(options)
        subject = assets["streaming"]["recording"]
    entry = assets[_tools.WHISPER_MODELS[args.model_name]]
    report = (
        f"## Linux benchmark · {args.device} · three fresh processes per scenario\n\n"
        f"{platform.release()} · {platform.machine()} · {os.cpu_count()} logical CPUs · Python {platform.python_version()} · "
        f"faster-whisper {version('faster-whisper')} · CTranslate2 {version('ctranslate2')} · PySide6 {version('PySide6-Essentials')}\n\n"
        f"{args.model_name} {entry['revision']} · {subject} · two CPU threads\n\n{metrics}\n"
    )
    print(report)
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(summary, "a", encoding="utf-8") as output:
            print(report, file=output)


if __name__ == "__main__":
    main()
