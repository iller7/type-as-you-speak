# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""The tays base layer: state-dir locations and logs, a safe runtime
environment (PATH, Wayland socket, ydotoold daemon), audio-output ducking,
session process liveness, and desktop notifications.

Every other cli module (lifecycle, status, setup, keybind, the cli facade)
reads these names through this module — ``system._notify(...)`` etc. — so a
test that patches ``cli.system.<name>`` reaches every caller. The
``_config`` / ``_privacy`` aliases live here too, as the single import point
the other modules share.
"""
import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

from . import config as _config
from . import privacy as _privacy

# The config/privacy aliases are this package's single import point: the other
# cli modules (lifecycle, status, setup, the cli facade) read them through
# this module, and tests patch ``cli.system._config`` / ``cli.system._privacy``.
# Declared so the F401 check treats them as intentional re-exports.
__all__ = ["_config", "_privacy"]


# ---- locations ----------------------------------------------------------------
def _state_dir() -> Path:
    xdg = os.environ.get("XDG_STATE_HOME", os.path.expanduser("~/.local/state"))
    d = Path(xdg) / "type-as-you-speak"
    d.mkdir(mode=0o700, parents=True, exist_ok=True)
    d.chmod(0o700)
    return d


def request_meter(path: Path) -> None:
    """Renew a private, empty marker. A closed or crashed viewer stops renewing it."""
    try:
        fd = os.open(path, os.O_CREAT | os.O_WRONLY | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
        try:
            os.utime(fd)
        finally:
            os.close(fd)
    except OSError:
        pass  # A meter is optional even on a read-only state directory.


def _pidfile() -> Path:
    return _state_dir() / "live.pid"


def _logfile() -> Path:
    path = _state_dir() / "live.log"
    path.touch(mode=0o600, exist_ok=True)
    path.chmod(0o600)
    return path


# Per-log size bound (bytes). Logs are append-only and are truncated only at
# moments when we are about to become — or launch — their writer: detached
# sessions and GUI children inherit the open descriptor, so deleting a file a
# writer still holds would leave an invisible, growing orphan (#26).
# Truncating keeps the inode and the 0600 mode; O_APPEND writers continue at
# the new EOF without gaps.
MAX_LOG_BYTES = 5 * 1024 * 1024


def _bounded_log(path: Path) -> None:
    """Cap log growth. Never breaks startup: errors are ignored."""
    try:
        if path.stat().st_size > MAX_LOG_BYTES:
            os.truncate(path, 0)
    except OSError:
        pass


def _log_line(msg: str) -> None:
    try:
        with open(_logfile(), "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%Y-%m-%dT%H:%M:%S')} {msg}\n")
    except OSError:
        pass


# ---- environment (safe when launched from a trimmed agent) --------------------
def _ensure_path() -> None:
    """Make the standard tool directories reachable. Launchers (hardware
    keys, background agents) may hand us a stripped or absent PATH in which
    case ydotool, wl-copy and friends would not be found. Existing entries
    keep their priority; only missing directories are added."""
    dirs = (os.path.expanduser("~/.local/bin"),
            "/usr/local/sbin", "/usr/local/bin", "/usr/sbin",
            "/usr/bin", "/sbin", "/bin")
    have = [d for d in os.environ.get("PATH", "").split(os.pathsep) if d]
    missing = [d for d in dirs if d not in have]
    if missing:
        os.environ["PATH"] = os.pathsep.join(have + missing)


def _detect_wayland_display(runtime_dir: str) -> str | None:
    """The live Wayland socket in the runtime dir (usually exactly one),
    or None when this session has none (X11, no compositor, …)."""
    for sock in sorted(Path(runtime_dir).glob("wayland-*")):
        if sock.is_socket():
            return sock.name
    return None


def _prepare_env() -> None:
    """Restore a known-good runtime so ffmpeg (Pulse), ydotool and wl-copy all
    work even when we're started by a background agent with a stripped env."""
    _ensure_path()
    os.environ.setdefault("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
    if not os.environ.get("WAYLAND_DISPLAY"):
        name = _detect_wayland_display(os.environ["XDG_RUNTIME_DIR"])
        if name:
            os.environ["WAYLAND_DISPLAY"] = name
    os.environ.setdefault(
        "YDOTOOL_SOCKET", f"{os.environ['XDG_RUNTIME_DIR']}/.ydotool_socket")


def _ensure_ydotool_daemon() -> None:
    """Make sure the ydotool daemon (ydotoold) is running — keystroke injection
    goes through it. Works without systemd: if it isn't running we start it
    detached. A no-op when the daemon is already up (e.g. the install.sh user
    service), and skipped entirely in dry-run mode (no typing happens then)."""
    if os.environ.get("DICTATE_DRY_RUN") == "1":
        return
    if not shutil.which("ydotool"):
        return  # typing unavailable anyway; nothing to start
    sock = Path(os.environ.get("YDOTOOL_SOCKET") or
                str(Path(os.environ["XDG_RUNTIME_DIR"]) / ".ydotool_socket"))
    if sock.is_socket():
        return
    exe = shutil.which("ydotoold")
    if not exe:
        _log_line("ydotool present but ydotoold daemon not found — typing unavailable")
        return
    try:
        with open(_logfile(), "ab") as log:
            subprocess.Popen([exe, "--socket-path", str(sock), "--socket-perm", "0600"],
                             stdout=log, stderr=subprocess.STDOUT,
                             stdin=subprocess.DEVNULL, start_new_session=True)
        for _ in range(50):
            if sock.is_socket():
                _log_line("started ydotoold daemon (detached)")
                return
            time.sleep(0.1)
        _log_line("started ydotoold; socket not up yet — will retry on next run")
    except Exception as e:
        _log_line(f"could not start ydotoold daemon: {type(e).__name__}")


# ---- audio output ducking (keep background audible but quiet while mic is live)
def _dry() -> bool:
    return os.environ.get("DICTATE_DRY_RUN") == "1"


def _mute(mute: bool) -> bool:
    """Legacy hard mute — only used when duck_volume_pct = 0."""
    if _dry():
        return False
    try:
        subprocess.run(["pactl", "set-sink-mute", "@DEFAULT_SINK@",
                        "1" if mute else "0"],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       timeout=5, check=True)
        return True
    except (OSError, subprocess.SubprocessError):
        return False


def _duck_state_file() -> Path:
    return _state_dir() / "duck.json"


def _read_duck_state() -> dict | None:
    try:
        return json.loads(_duck_state_file().read_text())
    except (OSError, ValueError):
        return None


def _write_duck_state(st: dict) -> bool:
    try:
        _state_dir().mkdir(parents=True, exist_ok=True)
        _duck_state_file().write_text(json.dumps(st))
        return True
    except OSError:
        return False


def _clear_duck_state() -> None:
    try:
        _duck_state_file().unlink()
    except OSError:
        pass


def _sink_volume_pct() -> int | None:
    try:
        out = subprocess.run(["pactl", "get-sink-volume", "@DEFAULT_SINK@"],
                             capture_output=True, text=True, timeout=5).stdout
        m = re.search(r"(\d+)%", out)
        return int(m.group(1)) if m else None
    except Exception:
        return None


def _sink_muted() -> bool | None:
    try:
        out = subprocess.run(["pactl", "get-sink-mute", "@DEFAULT_SINK@"],
                             env={**os.environ, "LC_ALL": "C"}, check=True,
                             capture_output=True, text=True, timeout=5).stdout
        return {"yes": True, "no": False, "off": False}.get(out.rsplit(":", 1)[-1].strip())
    except (OSError, subprocess.SubprocessError):
        return None


def _sink_set_volume(pct: int) -> None:
    try:
        subprocess.run(["pactl", "set-sink-volume", "@DEFAULT_SINK@", f"{pct}%"],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       timeout=5)
    except Exception:
        pass


def _ramp_volume(target_pct: int, ramp_ms: int) -> None:
    """Step the default sink's volume toward the target — a perceptually
    smooth fade rather than a jump (pactl has no native fade)."""
    cur = _sink_volume_pct()
    if cur is None or abs(cur - target_pct) < 1:
        return
    steps = max(2, min(12, int(ramp_ms) // 40))
    per = max(int(ramp_ms) / steps / 1000.0, 0.01)
    for i in range(1, steps + 1):
        _sink_set_volume(round(cur + (target_pct - cur) * i / steps))
        time.sleep(per)


def _duck_cfg() -> tuple[int, int]:
    cfg = _config.load_config()
    return (int(cfg.get("duck_volume_pct", 5)),
            int(cfg.get("duck_ramp_ms", 400)))


def _duck_on(pid: int) -> None:
    """Lower background audio for the duration of a session (ducking).
    duck_volume_pct = 0 keeps the legacy hard-mute behaviour. The previous
    volume is saved (state file, before the ramp) so a hard-killed session
    can still be undone — see _duck_restore_stale."""
    if _dry():
        return  # dry-run: no side effects on the user's audio
    st = _read_duck_state()
    if st and st.get("pid") and st["pid"] != pid and _alive(st["pid"]):
        return  # another live session already owns the duck state
    target, ramp = _duck_cfg()
    if _sink_muted() is not False:
        return  # Preserve an existing mute or an unknown prior state.
    if target <= 0:
        if _write_duck_state({"legacy_mute": True, "pid": pid}) and not _mute(True):
            _clear_duck_state()
        return
    cur = _sink_volume_pct()
    if cur is None or cur <= target:
        return  # no sink, or already quieter than the duck level
    if not _write_duck_state({"volume_pct": cur, "pid": pid}):
        return
    _ramp_volume(target, ramp)
    _log_line(f"ducked output to {target}% (was {cur}%)")


def _restore_duck(st: dict) -> bool:
    if st.get("legacy_mute"):
        if not _mute(False):
            return False
    else:
        _, ramp = _duck_cfg()
        _ramp_volume(int(st["volume_pct"]), ramp)
    _clear_duck_state()
    return True


def _duck_off() -> None:
    """Restore background audio after a session ends (no-op if nothing ducked)."""
    if _dry():
        return
    st = _read_duck_state()
    if st is None:
        return
    pid = st.get("pid")
    if pid is not None and pid != os.getpid() and _alive(pid):
        return  # a live session still owns the duck state
    if _restore_duck(st):
        _log_line("output volume restored")


def _duck_restore_stale() -> None:
    """A hard-killed session can leave the output ducked. On the next start,
    if the state file points at a dead session, restore the volume first."""
    if _dry():
        return
    st = _read_duck_state()
    if st is None:
        return
    pid = st.get("pid")
    if pid is not None and _alive(pid):
        return  # a live session owns it
    _log_line("restoring ducked volume left by a dead session")
    _restore_duck(st)


# ---- session process liveness --------------------------------------------------
def _read_pid() -> int | None:
    try:
        return int(_pidfile().read_text().strip())
    except (OSError, ValueError):
        return None


def _alive(pid: int) -> bool:
    if pid is None or pid <= 0:
        return False
    try:
        os.kill(pid, 0)
        return True
    except (ProcessLookupError, OverflowError):
        return False
    except PermissionError:
        return True


def _is_running() -> tuple[bool, int | None]:
    pid = _read_pid()
    if _alive(pid):
        if os.name == "posix":
            import fcntl

            try:
                with _pidfile().with_suffix(".lock").open("rb") as guard:
                    fcntl.flock(guard, fcntl.LOCK_SH | fcntl.LOCK_NB)
            except BlockingIOError:
                return True, pid
            except FileNotFoundError:
                pass
        else:
            return True, pid
    # Status readers cannot safely delete metadata: a new owner may publish
    # between this liveness check and unlink. Locked lifecycle cleanup owns it.
    return False, None


def _remove_pid(expected_pid: int | None = None) -> bool:
    """Remove session metadata under the session lock, preserving other owners."""
    if expected_pid is not None and _read_pid() != expected_pid:
        return False
    try:
        _pidfile().unlink()
    except OSError:
        pass
    try:
        (_state_dir() / "live.json").unlink()
    except OSError:
        pass
    for name in ("level.json", "level.ini"):
        try:
            (_state_dir() / name).unlink()
        except OSError:
            pass
    # Keep the final transcript for Monitor; the next session clears it and readers expire it.
    return True


def _reset_capture_state() -> None:
    """Clear the previous session only after the new owner acquires its lock."""
    for name in ("transcript.json", "level.json", "level.ini"):
        (_state_dir() / name).unlink(missing_ok=True)


# ---- notifications --------------------------------------------------------------
def _notify(summary: str, body: str) -> None:
    if _dry() or not shutil.which("notify-send"):
        return
    try:
        subprocess.run(["notify-send", "-a", "type-as-you-speak",
                        "-i", "audio-microphone", summary, body],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       timeout=5)
    except Exception:
        pass
