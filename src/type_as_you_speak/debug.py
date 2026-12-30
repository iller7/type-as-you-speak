# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""`tays debug`: the full diagnostic dataset in one read-only command (#867).

`doctor` is the quick readiness report; `status` is the session state; this
is the deep dataset an error hunt needs — every observable surface, printed
in full, never truncated (a truncated listing once hid two existing config
files and spawned a false defect theory):

  A. state dir: every file with its metadata, pid liveness, lock files. A
     stale pid file after a normal exit is a reported fact, never a failure
     (flock semantics).
  B. desktop integration: the tray process, the stable launcher, the
     autostart entry.
  C. `tays doctor` and `tays status` in full, unfiltered — the product's
     own reports, embedded through their own renderers, never re-implemented.
  D. config resolution: every path-like setting vs disk vs the loader noise
     its absence leaves in the session log (#861's config-vs-disk-vs-log
     lesson, cross-referenced by the loaders' exact warning labels).
  E. log signature inventory: every state log normalised to signatures with
     counts and first/last seen, daily success/failure counts, per-engine
     last event. No baseline state of its own — the counts and first/last
     seen are the regression signal (baseline diffing stays in the
     assistant-side sweep tool; the product adds no diagnostic state).
  F. caches vs the configured model/engine.
  G. (--decode only) real-path decode: the session's preload + model load +
     the #553 throwaway decode on the configured engine/device — the only
     check that catches a runtime failure a file-presence probe misses
     (#854/#855). Never runs unrequested; non-whisper engines skip with a
     note (a torch-chain load is minutes/GBs).

Privacy contract: every section prints product-generated facts only —
counts, normalised signatures, file metadata — never dictated text, audio,
hotwords or credentials (the session log's own contract; normalisation
strips timestamps, numbers and pids on top of it). No network section:
strict-offline safe by construction. Read-only: writes nothing, creates no
state — the state dir is never even mkdir'd (`state_files.state_dir` is
pure). Exit code is 0 regardless of findings: a report, never a verdict
(the doctor contract, doctor.py).
"""

import os
import re
import subprocess
from datetime import datetime
from pathlib import Path

from . import (
    __version__,
    autostart,
    config,
    console,
    doctor,
    model_cache,
    models,
    state_files,
    status,
)

# A timestamped log line's leading ISO stamp (#861's routing fact: [live]
# lines carry none and inherit the last seen one for daily grouping).
_TS = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}")

# Every state log the inventory covers: the session log plus the surface
# logs the CLI/GUI spawns write into the state dir.
_LOG_NAMES = (
    "live.log",
    "monitor.log",
    "pill.log",
    "tray.log",
    "model-download.log",
)

# The exact labels runtime.py's loaders warn with, per path-like config key
# — the config-vs-log cross-reference (#861). A key without a loader label
# reports its disk state only.
_LOADER_LABELS = {
    "hotwords_file": "hotwords",
    "hallucination_tails_file": "hallucination-tails",
    "cleanup_fillers_file": "cleanup-fillers",
    "cleanup_rules_file": "cleanup rules",
    "replacements_file": "replacements",
    "voice_commands_file": "voice-commands",
}

# The daily success/failure markers the session log carries. Ported from the
# assistant-side sweep's verified inventory; the product prints the counts,
# it does not classify beyond them.
_OK_MARKERS = ("typed (", "done in", "round[")
_BAD_MARKERS = ("failure", "miss", "unreadable", "unavailable", "error")


def _normalise(line: str) -> str:
    """A log line's signature: timestamp off, numbers/pids to placeholders.
    Engine names, classes and file names stay — they are the signal."""
    s = _TS.sub("", line.strip())
    s = re.sub(r"\b\d+(\.\d+)?\b", "N", s)
    s = re.sub(r"\bpid=\w+", "pid=P", s)
    return s.strip()


def _read_lines(path: Path) -> list[str]:
    try:
        return path.read_text(encoding="utf-8", errors="replace").splitlines()
    except (OSError, ValueError):
        return []


def _mtime(st: os.stat_result) -> str:
    return datetime.fromtimestamp(st.st_mtime).strftime("%m-%d %H:%M")


# ---------------------------------------------------------------- A: state dir


def _state_dir_lines(state_dir: Path) -> list[str]:
    """The full listing — no truncation: the lesson of the hidden config
    files. A stale pid file is normal residue, reported as a fact."""
    if not state_dir.is_dir():
        return [f"{state_dir} missing — nothing published yet"]
    lines: list[str] = []
    for f in sorted(state_dir.iterdir()):
        try:
            st = f.stat()
        except OSError:
            lines.append(f"{f.name}: stat failed")
            continue
        if f.name.endswith(".pid"):
            pid = f.read_text(errors="replace").strip() if st.st_size else ""
            if not pid:
                detail = "empty pid file"
            else:
                alive = pid.isdigit() and Path(f"/proc/{pid}").exists()
                detail = (
                    f"pid={pid} ALIVE"
                    if alive
                    else f"pid={pid} dead (flock released — normal residue)"
                )
            lines.append(f"{f.name}: {detail}")
        elif f.name.endswith(".lock"):
            lines.append(f"{f.name}: lock file, {st.st_size} bytes")
        elif f.suffix == ".log":
            lines.append(f"{f.name}: {st.st_size} bytes, mtime {_mtime(st)}")
        else:
            lines.append(f"{f.name}: {st.st_size} bytes, mtime {_mtime(st)}")
    return lines or ["(empty)"]


# ---------------------------------------------------------------- B: desktop


def _tray_processes() -> list[str]:
    """The running tray processes as pgrep sees them. Degrades to an empty
    list: a missing pgrep is a note, never a crash."""
    try:
        p = subprocess.run(
            ["pgrep", "-af", "type_as_you_speak"],
            capture_output=True,
            text=True,
            timeout=10,
        )
    except (OSError, subprocess.TimeoutExpired):
        return []
    if p.returncode not in (0, 1):
        return []
    return [line for line in p.stdout.splitlines() if line.strip()]


def _desktop_lines() -> list[str]:
    lines: list[str] = []
    tray = [line for line in _tray_processes() if " tray" in line]
    lines.append(f"tray process: {tray[0]}" if tray else "tray process: NOT RUNNING")
    ls = autostart.launcher_state()
    lines.append(
        f"stable launcher: {ls['stable']}"
        if ls["stable"]
        else "stable launcher: MISSING (~/.local/bin/tays)"
    )
    lines.append(f"launcher on PATH: {'yes' if ls['on_path'] else 'no'}")
    entry = autostart.entry_path()
    lines.append(
        f"autostart entry: present ({entry})"
        if entry.is_file()
        else f"autostart entry: MISSING ({entry})"
    )
    return lines


# ---------------------------------------------------------------- D: config


def _config_lines(cfg: dict, state_dir: Path) -> list[str]:
    """Every path-like setting vs disk vs the loader noise its absence
    leaves in the session log (#861). The full listing, no truncation."""
    log = _read_lines(state_dir / "live.log")
    noise: dict[str, int] = {}
    malformed: dict[str, int] = {}
    for line in log:
        m = re.search(r"([a-z -]+) file (?:unreadable|missing)", line)
        if m:
            label = m.group(1).strip()
            noise[label] = noise.get(label, 0) + 1
        m = re.search(r"([a-z -]+): (\d+) malformed", line.replace("[live] ", ""))
        if m:
            label = m.group(1).strip()
            malformed[label] = malformed.get(label, 0) + 1
    lines: list[str] = []
    path_keys = sorted(
        k
        for k, v in cfg.items()
        if isinstance(v, str)
        and (k.endswith("_file") or k.endswith("_path") or k.endswith("_dir"))
        and v.strip()
    )
    for key in path_keys:
        p = Path(cfg[key]).expanduser()
        if p.exists():
            st = p.stat()
            lines.append(
                f"{key} = {cfg[key]} — exists, {st.st_size} bytes, mtime {_mtime(st)}"
            )
        else:
            label = _LOADER_LABELS.get(key, key.replace("_file", "").replace("_", "-"))
            lines.append(
                f"{key} = {cfg[key]} — MISSING "
                f"(loader noise in live.log for '{label}': "
                f"{noise.get(label, 0)} line(s))"
            )
    if not path_keys:
        lines.append("(no path-like settings configured)")
    if noise:
        lines.append(f"noise classes in live.log: {noise}")
    if malformed:
        lines.append(f"malformed-line counts in live.log: {malformed}")
    try:
        cfg_dir = config.user_config_path().parent
        listing = sorted(f.name for f in cfg_dir.iterdir()) if cfg_dir.is_dir() else []
        lines.append(f"config dir full listing: {', '.join(listing) or '(empty)'}")
    except OSError:
        pass
    return lines


# ---------------------------------------------------------------- E: signatures


def _signature_lines(state_dir: Path) -> list[str]:
    """The inventory across every state log: live.log carries the daily
    counts and the per-engine last event; the surface logs carry their
    signature counts. No truncation, no baseline state."""
    lines: list[str] = []
    for name in _LOG_NAMES:
        raw = _read_lines(state_dir / name)
        if not raw:
            lines.append(f"{name}: empty or missing")
            continue
        lines.append(f"--- {name} ({len(raw)} line(s)) ---")
        sigs: dict[str, dict] = {}
        daily: dict[str, dict[str, int]] = {}
        engine_last: dict[str, str] = {}
        current_ts: str | None = None
        for line in raw:
            if _TS.match(line):
                current_ts = line[:19]
            sig = _normalise(line)
            if sig:
                entry = sigs.setdefault(
                    sig, {"count": 0, "first": current_ts, "last": None}
                )
                entry["count"] += 1
                entry["last"] = current_ts
            if name != "live.log":
                continue
            day = (current_ts or "")[:10]
            low = line.lower()
            if day:
                d = daily.setdefault(day, {"ok": 0, "bad": 0})
                if any(marker in low for marker in _OK_MARKERS):
                    d["ok"] += 1
                if any(marker in low for marker in _BAD_MARKERS):
                    d["bad"] += 1
            m = re.search(r"round\[(\w+)\]", line)
            if m and current_ts:
                engine_last[f"{m.group(1)}:success"] = current_ts  # latest wins
            m = re.search(r"(\w+) model failure", line)
            if m and current_ts:
                engine_last[f"{m.group(1)}:failure"] = current_ts
        if name == "live.log":
            for day in sorted(daily):
                lines.append(f"  {day}: ok={daily[day]['ok']} bad={daily[day]['bad']}")
            for key in sorted(engine_last):
                lines.append(f"  engine {key}: {engine_last[key]}")
        for sig, info in sorted(sigs.items(), key=lambda kv: -kv[1]["count"]):
            if name == "live.log":
                lines.append(
                    f"  x{info['count']} first={info['first']} "
                    f"last={info['last']} {sig}"
                )
            else:
                lines.append(f"  x{info['count']} {sig}")
    return lines


# ---------------------------------------------------------------- F: caches


def _cache_lines(cfg: dict) -> list[str]:
    """The configured model's cache state (doctor's own report, embedded)
    plus the cache root's residency. Numbers only — the cache holds model
    files, never user data."""
    rep = doctor._model_report(cfg)
    lines = [
        f"engine: {rep['engine']}  model: {rep['model']}  "
        f"cached: {'yes' if rep['cached'] else 'no'}"
    ]
    if rep["tools_missing"]:
        lines.append(f"missing optional tools: {', '.join(rep['tools_missing'])}")
    try:
        root = model_cache.cache_root()
    except Exception:  # the hub package absent — a note, never a crash
        lines.append("cache root: huggingface_hub unavailable")
        return lines
    if not root.is_dir():
        lines.append(f"cache root: {root} (absent)")
        return lines
    lines.append(f"cache root: {root}")
    for p in sorted(root.iterdir()):
        if p.is_dir():
            files = [f for f in p.rglob("*") if f.is_file()]
            total = sum(f.stat().st_size for f in files)
            lines.append(f"  {p.name}: {len(files)} files, {total / 1e6:.1f} MB")
        else:
            lines.append(f"  {p.name}: {p.stat().st_size / 1e6:.1f} MB")
    return lines


# ---------------------------------------------------------------- G: decode


def _decode_lines(cfg: dict) -> list[str]:
    """The real-path decode: the session's own preload + load options +
    the #553 throwaway decode. Whisper only — a torch-chain engine's load
    is minutes/GBs and skips with a note. Never runs unrequested."""
    # No literal fallbacks: cmd_debug hands this a full load_config() dict
    # (DEFAULTS merged), so every key is present (#791's rule).
    engine = str(cfg["engine"]).lower()
    if engine != "whisper":
        return [
            f"engine={engine}: the torch-chain load is minutes/GBs — skipped "
            "(run the engine's own checks if you need them)"
        ]
    device = str(cfg["device"])
    model = str(cfg["model_name"]).strip()
    if not model:
        return ["model_name not configured — skipped"]
    lines = [f"real path: {model} on {device} (the session's load options)"]
    try:
        # The session preloads the locked wheel family (absolute paths,
        # RTLD_GLOBAL) before CTranslate2's bare-soname dlopen at first
        # inference (session.py): skipping the preload reproduces the
        # bare-mechanism failure, not the product path.
        models._preload_nvidia()
        if device == "cpu":
            m = models._load_model(model, device="cpu", compute_type="int8")
        else:
            # auto/cuda/rocm all load as "cuda": a CTranslate2 ROCm build
            # presents its AMD GPU through HIP (models.py's session path).
            m = models._load_model(model, device="cuda", compute_type="float16")
        models._validate_gpu_decode(m)
    except Exception as error:
        # The crash handler's privacy pattern: fingerprint + detail, never
        # the inputs.
        from .engines import crash_fingerprint, error_detail

        lines.append(
            f"DECODE FAILED: {crash_fingerprint(error)} — {error_detail(error)}"
        )
        return lines
    lines.append(f"{model} on {device}: load + decode OK")
    return lines


# ---------------------------------------------------------------- command


def cmd_debug(args) -> int:
    """`tays debug` — the full diagnostic dataset (#867). A report, never a
    verdict: exit 0 regardless of findings (the doctor contract)."""
    cfg = config.load_config()
    state_dir = state_files.state_dir()

    def _emit(title: str, lines: list[str]) -> None:
        print()
        print(console.section(title))
        for line in lines:
            print(f"  {line}")

    print(f"tays debug — full diagnostic dataset (read-only, v{__version__})")
    _emit("A. State dir", _state_dir_lines(state_dir))
    _emit("B. Desktop integration", _desktop_lines())
    print()
    print(console.section("C. Product reports (doctor + status, unfiltered)"))
    print(doctor._render(doctor._report()))
    status_lines, _rc = status._status_human()
    for line in status_lines:
        print(line)
    _emit("D. Config vs disk vs log", _config_lines(cfg, state_dir))
    _emit("E. Log signature inventory", _signature_lines(state_dir))
    _emit("F. Caches vs configured model", _cache_lines(cfg))
    print()
    print(console.section("G. Real-path decode"))
    if getattr(args, "decode", False):
        for line in _decode_lines(cfg):
            print(f"  {line}")
    else:
        print("  skipped — not requested (opt in with --decode; it loads the model)")
    return 0
