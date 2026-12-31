# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""Session status: the machine-readable status contract (shared with Qt views
and exposed to desktop applets via `tays status --json`), the human-readable status
command, and the model/GPU/CPU lookups behind them.

Liveness and the shared config alias are read through the base layer
(system), so a patch on ``cli.system.<name>`` reaches this module too.
"""

import json
import math
import os
import subprocess
import time

from . import __version__
from . import config, gpus, runtime, state_files, system, toolchain, wiring
from .engines import diagnostic_model

# A level sample older than this is treated as absent (null) — the engine
# normally publishes at least every 300 ms while audio flows.
LEVEL_STALE_S = 0.7


def _gpu_name() -> str | None:
    """Human-readable GPU name for the descriptive status line — the
    detection owner's (#784): NVIDIA first, then AMD, cached, with failed
    probes never read as absence. The parsing and the failure contract
    live in gpus.py; this is the status surface's delegation."""
    return gpus.gpu_name()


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
        out = subprocess.run(
            ["lscpu"], capture_output=True, text=True, timeout=5
        ).stdout
        for line in out.splitlines():
            if line.lower().startswith("model name"):
                name = line.split(":", 1)[1].strip()
                if name:
                    return name
    except Exception:
        pass
    return None


# The vendor keys the Device row's CPU option can wear a mark for (#1068):
# the /proc/cpuinfo vendor_id strings mapped to the CPU_MARKS list.
_CPU_VENDORS = {
    "AuthenticAMD": "amd",
    "GenuineIntel": "intel",
}


def _cpu_vendor() -> str | None:
    """The processor's vendor key (#1068) — the Device row's CPU option
    wears the vendor's mark when it is known. Mirrors _cpu_name()'s
    sources: /proc/cpuinfo's vendor_id first, lscpu's Vendor ID as the
    fallback. An unlisted vendor — or a machine that reports none
    (aarch64 boards have no vendor_id line) — reads None: the caller
    falls back to the generic chip, never a wrong vendor's mark."""
    try:
        with open("/proc/cpuinfo", encoding="utf-8", errors="replace") as f:
            for line in f:
                if line.lower().startswith("vendor_id"):
                    vendor = line.split(":", 1)[1].strip()
                    return _CPU_VENDORS.get(vendor)
    except OSError:
        pass
    try:
        out = subprocess.run(
            ["lscpu"], capture_output=True, text=True, timeout=5
        ).stdout
        for line in out.splitlines():
            if line.lower().startswith("vendor id"):
                vendor = line.split(":", 1)[1].strip()
                return _CPU_VENDORS.get(vendor)
    except Exception:
        pass
    return None


def _read_live_state(pid: int | None) -> dict | None:
    """What the running session actually loaded (model/device) — the session
    publishes it (``state_files.write_live_state``); only trusted when its pid
    matches the live one."""
    st = state_files.read_live_state()
    if st is not None and type(st.get("pid")) is int and st["pid"] == pid:
        return st
    return None


def _read_level() -> dict | None:
    """The most recent input-level sample (``level``, ``ts``), or None if the
    level file is absent, unreadable or malformed."""
    try:
        d = json.loads(state_files.level_file().read_text())
        if isinstance(d, dict):
            level, ts = d.get("level"), d.get("ts")
            if (
                type(level) in (int, float)
                and 0 <= level <= 1
                and type(ts) in (int, float)
                and math.isfinite(ts)
            ):
                return d
    except (OSError, ValueError, OverflowError):
        pass
    return None


def _model_label(cfg: dict, engine: str) -> str:
    """The `model` field of the status contract, engine-aware: whisper reports
    the model_name; granite, parakeet and cohere report their size labels (the
    repo id is an implementation detail). A running session's live.json always
    wins (below), so this is the pre-launch / stopped-state value."""
    if engine == "granite":
        from . import granite_asr

        return granite_asr.model_label(cfg)
    if engine == "parakeet":
        from . import parakeet_asr

        return parakeet_asr.model_label(cfg)
    if engine == "cohere":
        from . import cohere_asr

        return cohere_asr.model_label(cfg)
    return str(cfg["model_name"])


def _session_status(cfg: dict) -> tuple[dict, bool]:
    """Return the session snapshot and whether the live session uses a GPU."""
    running, pid = system._is_running()
    live = None
    engine = str(cfg.get("engine")).lower()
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
        if lvl is not None and -0.001 <= time.time() - lvl["ts"] <= LEVEL_STALE_S:
            st["level"] = lvl["level"]
        live = _read_live_state(pid)
        if live:
            if live.get("state") in state_files.PHASES_RUNNING:
                st["state"] = live["state"]
            st["strict_offline"] = live.get("strict_offline")
            st["network_guard"] = live.get("network_guard")
            if live.get("engine"):
                st["engine"] = live["engine"]
            if live.get("model"):
                st["model"] = live["model"]
            if live.get("device"):
                st["device"] = live["device"]
    # Settings can change mid-session. Only the matching live process knows its active lag.
    lag = (live or {}).get("commit_lag_s") if running else cfg.get("commit_lag_s")
    st["commit_lag_s"] = None
    if running:
        if type(lag) in (int, float) and 0 <= lag < math.inf:
            st["commit_lag_s"] = lag
    else:
        try:
            effective = config.commit_lag_for(float(lag), engine)
            if math.isfinite(effective):
                st["commit_lag_s"] = effective
        except (TypeError, ValueError, OverflowError):
            pass
    # Source-first wiring disclosure (issue #469): every surface — tray,
    # settings, applet, GNOME extension — reports where this install lives
    # and which checkout a wiring points at, so drift is visible before a
    # session misbehaves. Additive keys (#436 pattern): older consumers
    # ignore unknown fields. They live here, not only in _status_dict(),
    # because the Qt surfaces read this snapshot directly.
    disclosure = wiring.report()
    st["install_path"] = disclosure["install_path"]
    st["wired_checkout"] = disclosure["wired_checkout"]
    st["wiring_mismatch"] = disclosure["wiring_mismatch"]
    # #911: the build identity of the running code — the short commit a
    # source checkout runs, null for a packaged install (never fabricated;
    # the version is then the identity). The human line renders the same
    # field, so scripts and people read one contract.
    st["build"] = disclosure["build"]
    return st, bool(live and st["device"] in toolchain.GPU_DEVICES)


def _proc_rss_kb(pid: int):
    """VmRSS from /proc/<pid>/status in kB — None when unreadable (a dead
    pid, a non-Linux platform): the disclosure reports None, never an
    estimate (#427)."""
    try:
        with open(f"/proc/{pid}/status", encoding="ascii") as f:
            for line in f:
                if line.startswith("VmRSS:"):
                    return int(line.split()[1])
    except (OSError, ValueError, IndexError):
        pass
    return None


def _resident_status(cfg: dict) -> dict:
    """The resident-engine disclosure (#427): whether the optional warm-model
    holder is enabled, whether it is running (its pid), its MEASURED RSS from
    /proc and the idle bound. The memory cost is disclosed, never hidden.

    The pid file is the holder's lock metadata (lifecycle._acquire_lock's
    "resident.pid" pair); a stale file with a dead pid discloses None, not
    the dead holder."""
    holder_pid = None
    rss_kb = None
    try:
        pid = int((system._state_dir() / "resident.pid").read_text().strip())
    except (OSError, ValueError):
        pid = None
    if pid is not None and system._alive(pid):
        holder_pid = pid
        rss_kb = _proc_rss_kb(pid)
    return {
        "enabled": bool(cfg.get("resident_engine")),
        "holder_pid": holder_pid,
        "rss_kb": rss_kb,
        "idle_s": runtime.HOLDER_IDLE_S,
    }


def _resident_line(resident: dict) -> str:
    """The human-readable twin of the status JSON's resident key (#427)."""
    if not resident["enabled"]:
        return "  resident engine: off"
    if resident["holder_pid"] is not None:
        detail = f"holder pid {resident['holder_pid']}"
        if resident["rss_kb"] is not None:
            detail += f", RSS {resident['rss_kb']} kB"
        return f"  resident engine: on ({detail}, idle {resident['idle_s']:g} s)"
    return f"  resident engine: on (holder not running, idle {resident['idle_s']:g} s)"


def _status_dict() -> dict:
    """Preserve the CLI and applet JSON contract, including hardware labels."""
    cfg = system._config.load_config()
    st, uses_gpu = _session_status(cfg)
    # Additive key (#436): configuration problems the session would absorb
    # silently. Older consumers ignore unknown fields; the applet may show
    # them next to the state line. #897: the corrections malformed counts
    # join the same list — counts only, never line content.
    st["warnings"] = (
        system._config.config_warnings() + system._config.corrections_warnings()
    )
    # Additive key (#427): the optional resident engine's memory cost.
    st["resident"] = _resident_status(cfg)
    if uses_gpu:
        gpu = _gpu_name()
        if gpu:
            st["gpu"] = gpu
    cpu = _cpu_name()
    if cpu:
        st["cpu"] = cpu
    return st


def _install_disclosure_lines(disclosure: dict) -> list[str]:
    """The human-readable twin of the status JSON's disclosure keys (issue
    #469): which build this is (#18-B), where this install lives, and a
    warning when a source-first wiring points at a different checkout —
    the drift made visible. The build identity (#911) rides between them:
    the short commit a source checkout runs, omitted entirely for a
    packaged install — never a fabricated hash."""
    lines = [
        f"  version: {__version__}",
    ]
    if disclosure.get("build"):
        lines.append(f"  build: {disclosure['build']}")
    lines.append(f"  installed at: {disclosure['install_path']}")
    wired = disclosure["wired_checkout"]
    if wired:
        if disclosure["wiring_mismatch"]:
            lines.append(
                f"  warning: source-first wiring points at {wired} but this "
                f"install runs from {disclosure['install_path']}"
            )
        else:
            lines.append(f"  source-first wiring: {wired}")
    return lines


def _status_human() -> tuple[list[str], int]:
    """The human report as lines + the exit code (#867): `tays status`
    prints them, `tays debug` embeds them in full. One implementation,
    two surfaces — the dataset must never fork the report."""
    running, pid = system._is_running()
    # #897: the corrections malformed counts join the same list (counts
    # only, never line content), so both status modes carry them.
    warnings = system._config.config_warnings() + system._config.corrections_warnings()
    disclosure = wiring.report()
    resident = _resident_status(system._config.load_config())
    lines: list[str] = []
    if not running:
        lines.append("tays: not running")
        lines += _install_disclosure_lines(disclosure)
        lines.append(_resident_line(resident))
        lines += [f"  warning: {warning}" for warning in warnings]
        # #877: a stopped session is the report, not a failure — exit 0 in
        # both states, the contract --json already carried (status.py's JSON
        # branch: consumers read the state, never the exit code) and the one
        # stop/cancel report in the same state. Scripts polling under set -e
        # treat the normal stopped state as information.
        return lines, 0
    lines.append(f"tays: running (pid {pid})")
    lines += _install_disclosure_lines(disclosure)
    lines.append(_resident_line(resident))
    live = _read_live_state(pid) or {}
    model, device = live.get("model"), live.get("device")
    if isinstance(model, str) and device in ("cpu", "cuda", "rocm"):
        lines.append(f"  model: {diagnostic_model(model)} on {device}")
    else:
        lines.append("  preparing")
    lines += [f"  warning: {warning}" for warning in warnings]
    return lines, 0


def cmd_status(_args) -> int:
    as_json = getattr(_args, "json", False)
    if as_json:
        # Machine contract: stdout is JSON only; exit 0 regardless of state
        # (consumers key off the "running" field, not the exit code).
        status = _status_dict()
        # Only the visible popup needs a local file URL. Older CLIs ignore this request.
        if os.environ.get("TAYS_PLASMA_METER") == "1" and status["running"]:
            system.request_meter(state_files.meter_file("plasma"))
            status["meter_url"] = state_files.plasma_level_file().absolute().as_uri()
        print(json.dumps(status))
        return 0
    lines, rc = _status_human()
    for line in lines:
        print(line)
    return rc
