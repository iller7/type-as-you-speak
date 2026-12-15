# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""Session status: the machine-readable status contract (consumed by the GUI
and desktop applets via `tays status --json`), the human-readable status
command, and the log/model/GPU/CPU lookups behind them.

Liveness and the shared config alias are read through the base layer
(system), so a patch on ``cli.system.<name>`` reaches this module too.
"""
import json
import re
import subprocess
import time

from . import __version__
from . import system

# A level sample older than this is treated as absent (null) — the engine
# publishes one per audio chunk, so a missing/stale sample means no recent input.
LEVEL_STALE_S = 0.7


def _gpu_name() -> str | None:
    """Human-readable GPU name, if a driver exposes one (NVIDIA first, then
    AMD via lspci) — for the descriptive status line."""
    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"],
            capture_output=True, text=True, timeout=5).stdout.strip().splitlines()
        if out and out[0].strip():
            return out[0].strip()
    except Exception:
        pass
    try:
        out = subprocess.run(["lspci"], capture_output=True, text=True, timeout=5).stdout
        for line in out.splitlines():
            if re.search(r"VGA|3D controller|Display controller", line) \
                    and re.search(r"AMD|ATI", line):
                return line.split(":", 2)[-1].strip()
    except Exception:
        pass
    return None


def _cpu_name() -> str | None:
    """Human-readable CPU name (e.g. 'AMD Ryzen 9 9950X') — for the
    descriptive status line when the session runs on the CPU, mirroring
    _gpu_name() on the GPU side."""
    try:
        with open("/proc/cpuinfo", encoding="utf-8", errors="replace") as f:
            for line in f:
                if line.lower().startswith("model name"):
                    name = line.split(":", 1)[1].strip()
                    if name:
                        return name
    except OSError:
        pass
    try:
        out = subprocess.run(["lscpu"], capture_output=True, text=True,
                             timeout=5).stdout
        for line in out.splitlines():
            if line.lower().startswith("model name"):
                name = line.split(":", 1)[1].strip()
                if name:
                    return name
    except Exception:
        pass
    return None


def _read_live_state(pid: int | None) -> dict | None:
    """What the running session actually loaded (model/device) — engine.py
    writes it; only trusted when its pid matches the live one."""
    try:
        st = json.loads((system._state_dir() / "live.json").read_text())
        if isinstance(st, dict) and type(st.get("pid")) is int and st["pid"] == pid:
            return st
    except (OSError, ValueError):
        pass
    return None


def _read_level() -> dict | None:
    """The most recent input-level sample (``level``, ``ts``), or None if the
    level file is absent or unreadable. Written per chunk by the engine."""
    try:
        d = json.loads((system._state_dir() / "level.json").read_text())
        if isinstance(d, dict) and "level" in d and "ts" in d:
            return d
    except (OSError, ValueError):
        pass
    return None


def _model_label(cfg: dict, engine: str) -> str:
    """The `model` field of the status contract, engine-aware: whisper reports
    the model_name; granite and parakeet report their size labels (the repo id
    is an implementation detail). A running session's live.json always wins
    (below), so this is the pre-launch / stopped-state value."""
    if engine == "granite":
        from . import granite_asr
        return granite_asr.model_label(cfg)
    if engine == "parakeet":
        from . import parakeet_asr
        return parakeet_asr.model_label(cfg)
    return str(cfg["model_name"])


def _status_dict() -> dict:
    """Machine-readable session state — the contract GUIs and desktop
    applets consume (via `tays status --json`)."""
    running, pid = system._is_running()
    cfg = system._config.load_config()
    engine = str(cfg.get("engine", "whisper")).lower()
    st = {
        "app": "type-as-you-speak",
        "version": __version__,
        "running": running,
        "pid": pid if running else None,
        "state": "preparing" if running else "stopped",
        "engine": engine,
        "model": _model_label(cfg, engine),
        "device": cfg["device"],
        "strict_offline": None if running else cfg["strict_offline"],
        "network_guard": None,
        "level": None,
    }
    if running:
        # Input level for the applet meter: a number 0–1 while a session is
        # running and the sample is recent, null when absent or stale.
        lvl = _read_level()
        if lvl is not None and (time.time() - lvl["ts"]) <= LEVEL_STALE_S:
            st["level"] = lvl["level"]
        live = _read_live_state(pid)
        if live:
            if live.get("state") == "listening":
                st["state"] = "listening"
            st["strict_offline"] = live.get("strict_offline")
            st["network_guard"] = live.get("network_guard")
            if live.get("engine"):
                st["engine"] = live["engine"]
            if live.get("model"):
                st["model"] = live["model"]
            if live.get("device"):
                st["device"] = live["device"]
            if st["device"] in ("cuda", "rocm"):
                gpu = _gpu_name()
                if gpu:
                    st["gpu"] = gpu
    cpu = _cpu_name()
    if cpu:
        st["cpu"] = cpu
    return st


def _log_model_line() -> str:
    """Return the most recent 'model: …' line from the log (which model/device)."""
    try:
        with open(system._logfile(), "r", encoding="utf-8", errors="replace") as f:
            lines = f.readlines()
    except OSError:
        return "(no log yet)"
    for line in reversed(lines):
        if "model:" in line:
            return line.strip()
    return "(model line not found yet)"


def _log_tail(n: int = 6) -> list[str]:
    try:
        with open(system._logfile(), "r", encoding="utf-8", errors="replace") as f:
            return [line.rstrip("\n") for line in f.readlines()][-n:]
    except OSError:
        return []


def cmd_status(_args) -> int:
    as_json = getattr(_args, "json", False)
    if as_json:
        # Machine contract: stdout is JSON only; exit 0 regardless of state
        # (consumers key off the "running" field, not the exit code).
        print(json.dumps(_status_dict()))
        return 0
    running, pid = system._is_running()
    if not running:
        print("type-as-you-speak: not running")
        return 1
    print(f"type-as-you-speak: running (pid {pid})")
    print(f"  {_log_model_line()}")
    tail = _log_tail()
    if tail:
        print("  recent log:")
        for line in tail:
            print(f"    {line}")
    return 0
