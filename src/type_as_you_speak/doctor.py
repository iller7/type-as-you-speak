# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""`tays doctor`: one read-only readiness report (#436).

Unlike `tays setup`, doctor writes nothing — no sample config, no hotwords
file, no autostart entry. It reports what a broken dictation setup would
otherwise hide: the desktop session, the input tools, the strict-offline
guard, the audio sources, the model cache and the optional torch tools, the
GPU fallback ladder, the recorded keybind and the config warnings
(`config.config_warnings()`) — as text or `--json`.

Privacy is the contract, not an afterthought: the report never carries
speech, hotwords, credentials or private paths beyond the user's own
config file — the paths it names are the product's own launcher, when a
dictation-key binding is dead and the user has to recognise it, and the
install location (#18-B), which every surface discloses. Probes
report names, kinds and booleans; config warnings name keys and
positions, never values. Every probe degrades to "not available"
instead of raising, so doctor runs on a machine that is anything but
ready — that is the point of it.
"""

import configparser
import ctypes.util
import json
import os
import shutil

from . import (
    __version__,
    autostart,
    config,
    console,
    devices,
    gpu_setup,
    gpus,
    input_setup,
    input_tools,
    keybind,
    model_cache,
    models,
    setup,
    status,
    wiring,
)


def _seccomp_available() -> bool:
    """libseccomp present (the strict-offline guard's kernel interface)."""
    try:
        return bool(ctypes.util.find_library("seccomp"))
    except Exception:
        return False


def _keybind_record() -> tuple[str, str, str]:
    """(recorded combo, applied target, instructed command) from the
    settings window's INI file, or ('', '', '') when there is none or it
    cannot be read. Read with the stdlib INI parser — the window writes
    QSettings IniFormat, and doctor must not need the GUI extra to run."""
    p = config.monitor_conf_path()
    try:
        cp = configparser.ConfigParser(interpolation=None)
        cp.read(p, encoding="utf-8")
        if cp.has_section("dictation"):
            return (
                cp.get("dictation", "key", fallback=""),
                cp.get("dictation", "applied", fallback=""),
                cp.get("dictation", "instructed", fallback=""),
            )
    except Exception:
        pass
    return "", "", ""


def _dead_binding_launcher(instructed: str, applied: str) -> str:
    """The launcher a recorded binding names that no longer exists, or ''.
    ``instructed`` is the bare command the product printed for the user to
    bind (issue #566); ``applied`` is ``{de}:{command}:{combo}`` from a
    successful apply. The product checks only what it recorded itself —
    never what a third-party shortcut store happens to hold."""
    candidates = []
    if instructed:
        candidates.append(instructed.split(" ", 1)[0])
    if applied:
        parts = applied.split(":", 2)
        if len(parts) == 3:
            candidates.append(parts[1].split(" ", 1)[0])
    for exe in candidates:
        if not exe:
            continue
        if not os.path.isabs(exe):
            # A bare name: the desktop's shortcut tool resolves it through
            # PATH, so resolve it the same way before calling it dead.
            if shutil.which(exe):
                continue
        if not keybind._is_launcher(exe):
            return exe
    return ""


def _model_report(cfg: dict) -> dict:
    """Engine, model name, cache state and missing optional tools. The cache
    probes make no network call (local snapshots only) and never import the
    heavy inference dependencies."""
    engine = str(cfg.get("engine"))
    key = config.model_key_for(engine)
    model = str(cfg.get(key, config.default_model_for(engine)))
    if engine == "granite":
        from . import granite_asr

        cached = granite_asr.cached_granite(model) is not None
        missing = granite_asr.missing_deps()
    elif engine == "parakeet":
        from . import parakeet_asr

        cached = parakeet_asr.cached_parakeet(model) is not None
        missing = parakeet_asr.missing_deps()
    elif engine == "cohere":
        from . import cohere_asr

        cached = cohere_asr.cached_cohere(model) is not None
        missing = cohere_asr.missing_deps()
    else:
        cached = model_cache.cached_model_path(model) is not None
        missing = []
    return {
        "engine": engine,
        "model": model,
        "cached": cached,
        "tools_missing": missing,
    }


def _ladder(cfg: dict) -> list[str]:
    """The whisper GPU fallback order the session would walk (models.py);
    the torch-chain engines carry a single model, so they have no ladder."""
    engine = str(cfg.get("engine"))
    if engine != "whisper":
        return []
    name = str(cfg.get("model_name"))
    if cfg.get("device") == "cpu":
        return [name]
    return models.fallback_ladder(name)


def _cuda_runtime_state(cfg: dict, gpu: str | None) -> bool | None:
    """Whether the CUDA runtime library CTranslate2 dlopens at the first
    inference resolves (#553) — a detected card alone does not prove it.
    None when the check does not apply: no NVIDIA GPU detected, a
    non-whisper engine, or a forced CPU device."""
    if not gpu:
        return None
    if str(cfg.get("engine")) != "whisper":
        return None
    if cfg.get("device") == "cpu":
        return None
    return models.cuda_runtime_present()


def _effective_device(
    configured: str,
    gpu: str | None,
    runtime_state: bool | None,
    detection_failed: str | None = None,
    *,
    whisper_ladder: bool,
) -> str:
    """What a session actually loads and why (#648): the decision a user
    watching a slow first load needs — CPU-only machine, GPU present but
    runtime missing (the setup fixer's offer), or the GPU path healthy.
    A mid-session GPU failure ("busy") is not visible here: doctor is a
    point-in-time report, and that fallback logs its reason when it
    engages. Fixed strings only — the report never carries backend
    messages. ``detection_failed`` (#784) names the probes that failed:
    a failed probe is never reported as "no GPU detected".
    ``whisper_ladder`` selects whose ladder semantics the line describes
    (#857): whisper walks the CT2 size ladder (biggest model that fits,
    int8 CPU fallback); the torch-chain engines decide in-session (GPU
    first, float32 CPU fallback). The decision line speaks for every
    engine — the report is never silent about a known gap."""
    if configured == "cpu":
        return 'cpu — forced by configuration (device = "cpu")'
    if not gpu:
        if detection_failed:
            if configured == "auto":
                return (
                    "cpu — GPU detection failed "
                    f"({detection_failed}); presence could not be confirmed"
                )
            return (
                f'gpu requested (device = "{configured}") but GPU detection '
                f"failed ({detection_failed}) — presence could not be confirmed"
            )
        if configured == "auto":
            return "cpu — no GPU detected"
        return (
            f'gpu requested (device = "{configured}") but no GPU was '
            "detected — the session fails instead of silently falling back"
        )
    if runtime_state is False:
        if configured == "auto":
            return (
                "cpu — GPU detected but the CUDA runtime is missing; "
                "`tays setup` offers the fix"
            )
        return (
            "gpu requested but the CUDA runtime is missing — the session "
            "fails until the runtime is installed; `tays setup` offers the fix"
        )
    if configured == "auto":
        if whisper_ladder:
            return (
                "gpu — the ladder picks the biggest model that fits; "
                "CPU (int8) is the fallback when none fits"
            )
        return (
            "gpu — the engine tries the GPU first; CPU (float32) is the "
            "fallback when the model cannot load"
        )
    return f'gpu — device = "{configured}" is forced'


def _report() -> dict:
    """The whole readiness report as one JSON-safe dict. Read-only: every
    probe degrades to None/False/[] instead of raising."""
    cfg = config.load_config()
    de = keybind._detect_de()
    recorded, applied, instructed = _keybind_record()
    gpu = status._gpu_name()
    # The AMD surface (#559): the same detection the setup fixer uses, so
    # doctor and setup never disagree about the card or the guidance.
    gpu_state = gpu_setup.detect()
    runtime_state = _cuda_runtime_state(cfg, gpu)
    # #784: a probe that failed is named, never read as "no GPU" — the
    # decision line says detection failed and why.
    detection_failed = (
        "; ".join(
            probe.reason
            for probe in (gpu_state.nvidia, gpu_state.amd)
            if probe.state is gpus.ProbeState.UNKNOWN
        )
        or None
    )
    # The device decision in one line (#648) — for every engine (#857):
    # whisper walks the CT2 size ladder; the torch-chain engines decide
    # in-session (GPU first, CPU fallback). The CTranslate2 runtime probe
    # itself stays whisper-scoped (#657) — the decision line says what
    # each engine's session actually does, so the report is never silent
    # about a known gap.
    effective = _effective_device(
        str(cfg.get("device")),
        gpu,
        runtime_state,
        detection_failed=detection_failed,
        whisper_ladder=str(cfg.get("engine")) == "whisper",
    )
    return {
        "version": __version__,
        "desktop": {"session": setup._session(), "de": de},
        "input": {
            "ydotool_client": input_tools.client_supported(),
            "ydotool_daemon": input_tools.daemon_reachable(),
            "uinput": input_setup.uinput_state(),
            "notify_send": shutil.which("notify-send") is not None,
        },
        "offline": {
            "strict_offline": bool(cfg.get("strict_offline")),
            "seccomp": _seccomp_available(),
        },
        "audio": {
            "sources": devices.list_sources(),
            "current": devices.default_source(),
        },
        "model": _model_report(cfg),
        "device": {
            "configured": cfg.get("device"),
            "gpu": gpu,
            "ladder": _ladder(cfg),
            "cuda_runtime": runtime_state,
            "effective": effective,
            "amd_gpu": gpu_state.amd.name if gpu_state.amd.found else None,
            # Only the machine's dictation GPU gets an AMD verdict: an
            # AMD card beside the NVIDIA one is not the dictation GPU and
            # stays silent here (gpu_setup.amd_guidance_needed's rule).
            # A failed probe never earns the verdict (#784): the decision
            # line above says detection failed instead.
            "amd_usable": bool(
                gpu_state.amd.found
                and gpu_state.amd_usable
                and not gpu_state.nvidia.found
            ),
            "rocm_guidance": gpu_setup.rocm_guidance()
            if gpu_setup.amd_guidance_needed(gpu_state)
            else [],
        },
        "keybind": {
            "de": de,
            "recorded": recorded,
            "instructed": instructed,
            "applied": bool(recorded)
            and applied == f"{de}:{keybind._toggle_command()}:{recorded}",
            "writable": de in keybind.APPLY_DES,
            "dead_launcher": _dead_binding_launcher(instructed, applied),
        },
        "launcher": autostart.launcher_state(),
        "install": wiring.report(),
        "warnings": config.config_warnings() + config.corrections_warnings(),
    }


def _mark(ok: bool, text: str) -> str:
    return f"  {console.ok_mark() if ok else console.miss_mark()} {text}"


def _render(rep: dict) -> str:
    """The human report: sections in the order a first-run user walks them.
    Names and kinds only — never a config value or an audio sample; the one
    path it names is the product's own launcher, when a dictation-key
    binding is dead and the user has to recognise it (issue #566). Styling
    comes from the shared console module (#551): a terminal gets section
    headers, colour and hints on their own line; every other stream keeps
    the historical plain markers."""
    lines = [
        console.section(
            f"tays Dictation ({rep['version']}) - doctor (read-only readiness report)"
        ),
        "",
        console.section("Desktop"),
        console.kv("session", rep["desktop"]["session"]),
        console.kv("desktop environment", rep["desktop"]["de"]),
        "",
        console.section("Launcher"),
    ]
    launcher = rep.get("launcher") or {}
    if launcher.get("stable"):
        lines.append(_mark(True, f"stable launcher: {launcher['stable']}"))
    else:
        lines += console.check_lines(
            False,
            "no stable ~/.local/bin/tays launcher",
            "re-run ./install.sh (source install) or reinstall the package; "
            "a dev checkout uses `uv run --locked tays`",
        )
    if not launcher.get("on_path"):
        lines += console.check_lines(
            False,
            "tays is not on PATH",
            "add ~/.local/bin to your shell profile, then open a new terminal",
        )
    # #18-B: where this install lives — the disclosure every surface carries
    # (#469), so install drift is visible without shell forensics.
    install = rep["install"]
    lines.append(console.kv("install", install["install_path"]))
    if install["wiring_mismatch"]:
        lines += console.check_lines(
            False,
            "warning: source-first wiring points at "
            f"{install['wired_checkout']} but this runs from {install['install_path']}",
            "`tays use-snapshot` reverts the wiring to the managed install",
        )
    lines += [
        "",
        console.section("Input tools"),
    ]
    lines += console.check_lines(
        rep["input"]["ydotool_client"],
        "ydotool client",
        "install a compatible ydotool client and daemon for your distro",
    )
    lines += console.check_lines(
        rep["input"]["ydotool_daemon"],
        "ydotool daemon",
        "`tays setup` offers the guided fix (packages, scoped /dev/uinput "
        "rule, user daemon); a custom YDOTOOL_SOCKET is your own daemon "
        "(see SECURITY.md)",
    )
    if rep["input"]["uinput"] != "ok":
        lines += console.check_lines(
            False,
            f"/dev/uinput {rep['input']['uinput']}",
            "`tays setup` can apply the scoped fix (uaccess rule)",
        )
    lines += console.check_lines(
        rep["input"]["notify_send"],
        "notify-send (desktop notifications)",
        "part of most desktops (libnotify)",
    )
    lines += ["", console.section("Strict offline")]
    off = rep["offline"]
    if off["strict_offline"]:
        if off["seccomp"]:
            lines.append(_mark(True, "strict offline: on, libseccomp guard available"))
        else:
            lines += console.check_lines(
                False,
                "strict offline: on, but libseccomp is missing",
                "libseccomp2 on Debian/Ubuntu; libseccomp on Fedora/Arch",
            )
    else:
        lines.append("  strict offline: off (chosen) - dictation may use the network")
    lines += ["", console.section("Audio sources")]
    sources = rep["audio"]["sources"]
    if sources is None:
        lines += console.check_lines(
            False, "could not list capture sources", "is the audio server running?"
        )
    elif not sources:
        lines += console.check_lines(False, "no capture sources found")
    else:
        lines.append(
            _mark(True, f"current source: {rep['audio']['current'] or '(unknown)'}")
        )
        lines.append(f"  available: {', '.join(sources)}")
    lines += ["", console.section("Model")]
    model = rep["model"]
    lines.append(console.kv("engine", model["engine"]))
    lines.append(console.kv("model", model["model"]))
    if model["cached"]:
        lines.append(_mark(True, f"{model['model']} is cached locally"))
    else:
        lines += console.check_lines(
            False, f"{model['model']} is not cached locally", "run: tays download"
        )
    if model["tools_missing"]:
        lines += console.check_lines(
            False,
            f"optional tools missing: {', '.join(model['tools_missing'])}",
            "run: tays setup",
        )
    lines += ["", console.section("GPU ladder")]
    device = rep["device"]
    lines.append(console.kv("configured device", device["configured"]))
    lines.append(console.kv("detected GPU", device["gpu"] or "none (CPU fallback)"))
    if device["effective"]:
        # #648: the decision and its reason in one line — a CPU session on
        # a GPU machine is a question the report answers, not a stall.
        lines.append(console.kv("sessions will run on", device["effective"]))
    runtime_state = device["cuda_runtime"]
    if runtime_state is True:
        lines += console.check_lines(
            True, "CUDA runtime library available for GPU decode"
        )
    elif runtime_state is False:
        lines += console.check_lines(
            False,
            "CUDA runtime library missing",
            "GPU decode will fail until the runtime is installed — `tays "
            "setup` offers it; see the GPU runtime troubleshooting entry",
        )
    amd_gpu = device.get("amd_gpu")
    if amd_gpu and (device["rocm_guidance"] or device.get("amd_usable")):
        if device["rocm_guidance"]:
            # #559: the dictation GPU is AMD and the installed build cannot
            # use it — the exact manual steps, printed read-only (the app
            # never runs them). An AMD card beside the NVIDIA one is not
            # the dictation GPU and stays silent.
            lines.append(
                f"  {console.info_mark()} AMD card detected ({amd_gpu}) - "
                "no usable ROCm build; the manual steps (never run here):"
            )
            for guidance_line in device["rocm_guidance"]:
                lines.append(f"    {guidance_line}")
        else:
            lines.append(
                f"  {console.ok_mark()} AMD card detected ({amd_gpu}) - "
                "the installed build reports GPU access"
            )
    if device["ladder"]:
        lines.append(f"  fallback order: {' -> '.join(device['ladder'])}")
    else:
        lines.append("  single-model engine - no fallback ladder")
    lines += ["", console.section("Keybind")]
    kb = rep["keybind"]
    # Advising a bare `tays keybind` when no `tays` resolves is the loop
    # users report (#619): point at the Launcher section first instead.
    _launcher = rep.get("launcher") or {}
    keybind_hint = (
        "fix the Launcher section above first, then run: tays keybind"
        if not _launcher.get("stable") and not _launcher.get("on_path")
        else "run: tays keybind"
    )
    lines.append(console.kv("recorded key", kb["recorded"] or "none"))
    if kb["dead_launcher"]:
        # Issue #566: the launcher a recorded binding names is gone — every
        # press fails inside the desktop's shortcut tool, silently. The path
        # is the product's own launcher, named so the user can recognise the
        # binding to remove or re-bind.
        lines += console.check_lines(
            False,
            f"a dictation-key binding names {kb['dead_launcher']}, "
            "which no longer exists",
            "run: tays keybind for the current command, then bind it "
            "in your desktop's shortcut settings",
        )
    elif kb["recorded"]:
        if kb["applied"]:
            lines.append(_mark(True, "the binding is applied to the desktop"))
        else:
            lines += console.check_lines(
                False,
                "the recorded binding is stale or unapplied",
                keybind_hint,
            )
    if kb["writable"]:
        lines.append(
            _mark(True, f"the desktop ({kb['de']}) supports app-applied keybinds")
        )
    else:
        lines += console.check_lines(
            False,
            f"the desktop ({kb['de']}) has no app-writable keybind store",
            keybind_hint,
        )
    lines += ["", console.section("Configuration")]
    if rep["warnings"]:
        lines += [f"  {console.warn_mark()} {warning}" for warning in rep["warnings"]]
    else:
        lines.append(_mark(True, "no warnings"))
    return "\n".join(lines)


def cmd_doctor(_args) -> int:
    """`tays doctor`: the report above. Always exits 0 — the report is the
    answer, not the exit code (the same contract `tays status --json` uses
    for its machine consumers)."""
    rep = _report()
    if getattr(_args, "json", False):
        print(json.dumps(rep))
    else:
        print(_render(rep))
    return 0
