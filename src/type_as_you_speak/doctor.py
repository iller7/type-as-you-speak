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
config file. Probes report names, kinds and booleans; config warnings name
keys and positions, never values. Every probe degrades to "not available"
instead of raising, so doctor runs on a machine that is anything but
ready — that is the point of it.
"""

import configparser
import ctypes.util
import json
import shutil

from . import (
    __version__,
    config,
    devices,
    input_setup,
    input_tools,
    keybind,
    model_cache,
    setup,
    status,
)

# Per-engine model config key and default: the engines keep their model
# names in separate keys (granite_model/parakeet_model), so one table keeps
# the report, the cache check and the ladder in step.
_MODEL_KEYS = {
    "whisper": "model_name",
    "granite": "granite_model",
    "parakeet": "parakeet_model",
}
_DEFAULT_MODELS = {"whisper": "small.en", "granite": "470m", "parakeet": "0.6b-v3"}


def _seccomp_available() -> bool:
    """libseccomp present (the strict-offline guard's kernel interface)."""
    try:
        return bool(ctypes.util.find_library("seccomp"))
    except Exception:
        return False


def _keybind_record() -> tuple[str, str]:
    """(recorded combo, applied target) from the settings window's INI file,
    or ('', '') when there is none or it cannot be read. Read with the stdlib
    INI parser — the window writes QSettings IniFormat, and doctor must not
    need the GUI extra to run."""
    p = config.user_config_path().parent / "monitor.conf"
    try:
        cp = configparser.ConfigParser(interpolation=None)
        cp.read(p, encoding="utf-8")
        if cp.has_section("dictation"):
            return (
                cp.get("dictation", "key", fallback=""),
                cp.get("dictation", "applied", fallback=""),
            )
    except Exception:
        pass
    return "", ""


def _model_report(cfg: dict) -> dict:
    """Engine, model name, cache state and missing optional tools. The cache
    probes make no network call (local snapshots only) and never import the
    heavy inference dependencies."""
    engine = str(cfg.get("engine", "whisper"))
    key = _MODEL_KEYS.get(engine, "model_name")
    model = str(cfg.get(key, _DEFAULT_MODELS.get(engine, "small.en")))
    if engine == "granite":
        from . import granite_asr

        cached = granite_asr.cached_granite(model) is not None
        missing = granite_asr.missing_deps()
    elif engine == "parakeet":
        from . import parakeet_asr

        cached = parakeet_asr.cached_parakeet(model) is not None
        missing = parakeet_asr.missing_deps()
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
    engine = str(cfg.get("engine", "whisper"))
    if engine != "whisper":
        return []
    name = str(cfg.get("model_name", "small.en"))
    if cfg.get("device", "auto") == "cpu":
        return [name]
    return [name] + [n for n in ("medium.en", "small.en", "base.en") if n != name]


def _report() -> dict:
    """The whole readiness report as one JSON-safe dict. Read-only: every
    probe degrades to None/False/[] instead of raising."""
    cfg = config.load_config()
    de = keybind._detect_de()
    recorded, applied = _keybind_record()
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
            "strict_offline": bool(cfg.get("strict_offline", True)),
            "seccomp": _seccomp_available(),
        },
        "audio": {
            "sources": devices.list_sources(),
            "current": devices.default_source(),
        },
        "model": _model_report(cfg),
        "device": {
            "configured": cfg.get("device", "auto"),
            "gpu": status._gpu_name(),
            "ladder": _ladder(cfg),
        },
        "keybind": {
            "de": de,
            "recorded": recorded,
            "applied": bool(recorded)
            and applied == f"{de}:{keybind._toggle_command()}:{recorded}",
            "writable": de in keybind.APPLY_DES,
        },
        "warnings": config.config_warnings(),
    }


def _mark(ok: bool, text: str) -> str:
    return f"  [{'ok  ' if ok else 'MISS'}] {text}"


def _check(ok: bool, label: str, hint: str = "") -> str:
    """One check line, in `tays setup`'s format: the hint rides a MISS only
    (an ok line states the fact, not the fix)."""
    line = _mark(ok, label)
    if hint and not ok:
        line += f"  -  {hint}"
    return line


def _render(rep: dict) -> str:
    """The human report: sections in the order a first-run user walks them.
    Names and kinds only — never a config value, an audio sample or a path
    beyond the user's own config file."""
    lines = [
        f"type-as-you-speak {rep['version']} - doctor (read-only readiness report)",
        "",
        "Desktop",
        f"  session: {rep['desktop']['session']}",
        f"  desktop environment: {rep['desktop']['de']}",
        "",
        "Input tools",
        _check(
            rep["input"]["ydotool_client"],
            "ydotool client",
            "install a compatible ydotool client and daemon for your distro",
        ),
        _check(
            rep["input"]["ydotool_daemon"],
            "ydotool daemon",
            "`tays setup` offers the guided fix (packages, scoped /dev/uinput "
            "rule, user daemon); a custom YDOTOOL_SOCKET is your own daemon "
            "(see SECURITY.md)",
        ),
        *(
            [
                f"  [MISS] /dev/uinput {rep['input']['uinput']} - "
                "`tays setup` can apply the scoped fix (uaccess rule)"
            ]
            if rep["input"]["uinput"] != "ok"
            else []
        ),
        _check(
            rep["input"]["notify_send"],
            "notify-send (desktop notifications)",
            "part of most desktops (libnotify)",
        ),
        "",
        "Strict offline",
    ]
    off = rep["offline"]
    if off["strict_offline"]:
        if off["seccomp"]:
            lines.append(_mark(True, "strict offline: on, libseccomp guard available"))
        else:
            lines.append(
                _mark(
                    False,
                    "strict offline: on, but libseccomp is missing"
                    "  -  libseccomp2 on Debian/Ubuntu; libseccomp on Fedora/Arch",
                )
            )
    else:
        lines.append("  strict offline: off (chosen) - dictation may use the network")
    lines += ["", "Audio sources"]
    sources = rep["audio"]["sources"]
    if sources is None:
        lines.append(
            _mark(
                False,
                "could not list capture sources  -  is the audio server running?",
            )
        )
    elif not sources:
        lines.append(_mark(False, "no capture sources found"))
    else:
        lines.append(
            _mark(True, f"current source: {rep['audio']['current'] or '(unknown)'}")
        )
        lines.append(f"  available: {', '.join(sources)}")
    lines += ["", "Model"]
    model = rep["model"]
    lines.append(f"  engine: {model['engine']}")
    lines.append(f"  model: {model['model']}")
    if model["cached"]:
        lines.append(_mark(True, f"{model['model']} is cached locally"))
    else:
        lines.append(
            _mark(
                False,
                f"{model['model']} is not cached locally  -  run: tays download",
            )
        )
    if model["tools_missing"]:
        lines.append(
            _mark(
                False,
                f"optional tools missing: {', '.join(model['tools_missing'])}"
                "  -  run: tays setup",
            )
        )
    lines += ["", "GPU ladder"]
    device = rep["device"]
    lines.append(f"  configured device: {device['configured']}")
    lines.append(f"  detected GPU: {device['gpu'] or 'none (CPU fallback)'}")
    if device["ladder"]:
        lines.append(f"  fallback order: {' -> '.join(device['ladder'])}")
    else:
        lines.append("  single-model engine - no fallback ladder")
    lines += ["", "Keybind"]
    kb = rep["keybind"]
    lines.append(f"  recorded key: {kb['recorded'] or 'none'}")
    if kb["recorded"]:
        if kb["applied"]:
            lines.append(_mark(True, "the binding is applied to the desktop"))
        else:
            lines.append(
                _mark(
                    False,
                    "the recorded binding is stale or unapplied  -  run: tays keybind",
                )
            )
    if kb["writable"]:
        lines.append(
            _mark(True, f"the desktop ({kb['de']}) supports app-applied keybinds")
        )
    else:
        lines.append(
            _mark(
                False,
                f"the desktop ({kb['de']}) has no app-writable keybind store"
                "  -  run: tays keybind",
            )
        )
    lines += ["", "Configuration"]
    if rep["warnings"]:
        lines += [f"  [warn] {warning}" for warning in rep["warnings"]]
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
