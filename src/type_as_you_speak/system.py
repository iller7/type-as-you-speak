# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""The tays base layer: the state directory's existence guarantee (its
location is owned by ``state_files``) and logs, a safe runtime environment
(PATH, Wayland socket, ydotoold daemon), audio-output ducking, session
process liveness, and desktop notifications.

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
import sys
import tempfile
import time
from pathlib import Path

from . import autostart
from . import config as _config
from . import engines
from . import gpus
from . import privacy as _privacy
from . import session_log
from . import state_files

# The config/privacy aliases are this package's single import point: the other
# cli modules (lifecycle, status, setup, the cli facade) read them through
# this module, and tests patch ``cli.system._config`` / ``cli.system._privacy``.
# Declared so the F401 check treats them as intentional re-exports.
__all__ = ["_config", "_privacy"]


# ---- locations ----------------------------------------------------------------
def _state_dir() -> Path:
    """The state directory, guaranteed to exist and owner-only. The location
    itself is owned by ``state_files`` (#697); this is the exists-at-0700
    guarantee the cli surfaces build on."""
    d = state_files.state_dir()
    d.mkdir(mode=0o700, parents=True, exist_ok=True)
    d.chmod(0o700)
    return d


def ensure_state_dir() -> Path:
    """Public face of ``_state_dir`` for callers outside the CLI (#698):
    the same exists-at-0700 guarantee. A wrapper, not an alias, so a test
    that patches ``_state_dir`` still redirects this call."""
    return _state_dir()


def request_meter(path: Path) -> None:
    """Renew a private, empty marker. A closed or crashed viewer stops renewing it."""
    try:
        fd = os.open(
            path, os.O_CREAT | os.O_WRONLY | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600
        )
        try:
            os.utime(fd)
        finally:
            os.close(fd)
    except OSError:
        pass  # A meter is optional even on a read-only state directory.


def _pidfile() -> Path:
    return state_files.pid_file()


def _session_log() -> Path:
    """The bounded session log's path WITHOUT creating it: read-only
    consumers (``tays logs``) report a missing log instead of writing one
    into existence. ``_logfile`` below is the writer-side twin."""
    return _state_dir() / "live.log"


def _logfile() -> Path:
    path = _session_log()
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
    """The lifecycle lines ride the family's one writer (#1133):
    ``session_log.log`` owns the stamp, the mute gate (#965) and the
    destinations; this module owns the file side — the registered sink
    below — and keeps the declared seam name."""
    session_log.log(msg)


def _append_log_file(line: str) -> None:
    """Append one ready stamped line to the bounded log: the file family
    keeps the 0600 guarantee and the cap, the writer owns the stamp."""
    try:
        with open(_logfile(), "a", encoding="utf-8") as f:
            f.write(f"{line}\n")
    except OSError:
        pass


def _log_writer_mirrors() -> bool:
    """Whether the family's ``[live]`` mirror prints: off when this
    process's stderr already is the session log — a detached session,
    whose launcher points the descriptor at it — where the file append
    is the record and the mirror would double every line (#1133)."""
    try:
        here = os.fstat(sys.stderr.fileno())
        there = os.stat(_session_log())
        return (here.st_dev, here.st_ino) != (there.st_dev, there.st_ino)
    except OSError:
        return True


# The one writer (#1133): session_log.log owns the diagnostic line and
# registers here, where the file facts live. The decision is made once,
# at import: a detached session's launcher has already pointed stderr at
# the log, and no later rewiring of sys.stderr changes that.
session_log.set_file_sink(_append_log_file, mirror_stderr=_log_writer_mirrors())


# ---- environment (safe when launched from a trimmed agent) --------------------
def _ensure_path() -> None:
    """Make the standard tool directories reachable. Launchers (hardware
    keys, background agents) may hand us a stripped or absent PATH in which
    case ydotool, wl-copy and friends would not be found. Existing entries
    keep their priority; only missing directories are added."""
    dirs = (
        os.path.expanduser("~/.local/bin"),
        "/usr/local/sbin",
        "/usr/local/bin",
        "/usr/sbin",
        "/usr/bin",
        "/sbin",
        "/bin",
    )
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
        "YDOTOOL_SOCKET", f"{os.environ['XDG_RUNTIME_DIR']}/.ydotool_socket"
    )


def _ensure_ydotool_daemon() -> None:
    """Make sure the ydotool daemon (ydotoold) is running — keystroke injection
    goes through it. Works without systemd: if it isn't running we start it
    detached. A no-op when the daemon is already up (e.g. the install.sh user
    service), and skipped entirely in dry-run mode (no typing happens then)."""
    if _dry():
        return
    if not shutil.which("ydotool"):
        return  # typing unavailable anyway; nothing to start
    sock = Path(
        os.environ.get("YDOTOOL_SOCKET")
        or str(Path(os.environ["XDG_RUNTIME_DIR"]) / ".ydotool_socket")
    )
    if sock.is_socket():
        return
    exe = shutil.which("ydotoold")
    if not exe:
        _log_line("ydotool present but ydotoold daemon not found — typing unavailable")
        return
    try:
        with open(_logfile(), "ab") as log:
            subprocess.Popen(
                [exe, "--socket-path", str(sock), "--socket-perm", "0600"],
                stdout=log,
                stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL,
                start_new_session=True,
            )
        for _ in range(50):
            if sock.is_socket():
                _log_line("started ydotoold daemon (detached)")
                return
            time.sleep(0.1)
        _log_line("started ydotoold; socket not up yet — will retry on next run")
    except Exception as e:
        _log_line(f"could not start ydotoold daemon: {engines.crash_fingerprint(e)}")


# ---- audio output ducking (keep background audible but quiet while mic is live)
def _dry() -> bool:
    return os.environ.get("DICTATE_DRY_RUN") == "1"


def _pactl(*args: str) -> str | None:
    """An empty reply is a successful write. None means the command failed."""
    try:
        return subprocess.run(
            ["pactl", *args],
            env={**os.environ, "LC_ALL": "C"},
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=5,
            check=True,
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError, UnicodeError):
        return None


def _mute(mute: bool, sink: str = "@DEFAULT_SINK@") -> bool:
    """Legacy hard mute — only used when duck_volume_pct = 0."""
    return (
        not _dry() and _pactl("set-sink-mute", sink, "1" if mute else "0") is not None
    )


def _duck_state_file() -> Path:
    return _state_dir() / "duck.json"


# Support boosted desktop volumes without replaying arbitrary gain from a damaged file.
_MAX_DUCK_VOLUME_PCT = 150


def _read_duck_state() -> dict | None:
    try:
        state = json.loads(_duck_state_file().read_text())
        if not isinstance(state, dict):
            return None
        if "pid" in state and (
            type(state["pid"]) is not int or not 0 < state["pid"] < 2**31
        ):
            return None
        if "sink" in state and not _valid_sink(state["sink"]):
            return None
        if state.get("legacy_mute") is not True:
            volume = state.get("volume_pct")
            if type(volume) is not int or not 0 <= volume <= _MAX_DUCK_VOLUME_PCT:
                return None
        return state
    except (OSError, ValueError):
        return None


def _write_duck_state(st: dict) -> bool:
    tmp = None
    # A device name can identify hardware. Publish only a complete, owner-only file.
    try:
        path = _duck_state_file()
        with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False) as out:
            tmp = Path(out.name)
            json.dump(st, out)
        tmp.replace(path)
        return True
    except OSError:
        if tmp is not None:
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass
        return False


def _clear_duck_state() -> None:
    try:
        _duck_state_file().unlink()
    except OSError:
        pass


def _valid_sink(name: object) -> bool:
    # Only accept concrete names. A default alias could point to another device later.
    return (
        isinstance(name, str)
        and not name.isdecimal()
        and re.fullmatch(r"[a-zA-Z0-9_.][a-zA-Z0-9_.-]*", name) is not None
    )


def _sink_volume_pct(sink: str = "@DEFAULT_SINK@") -> int | None:
    match = re.search(r"(?<![\d-])(\d{1,3})%", _pactl("get-sink-volume", sink) or "")
    if match is None:
        return None
    volume = int(match.group(1))
    return volume if volume <= _MAX_DUCK_VOLUME_PCT else None


def _sink_muted(sink: str = "@DEFAULT_SINK@") -> bool | None:
    out = _pactl("get-sink-mute", sink) or ""
    return {"yes": True, "no": False, "off": False}.get(out.rsplit(":", 1)[-1].strip())


def _sink_set_volume(pct: int, sink: str = "@DEFAULT_SINK@") -> bool:
    return _pactl("set-sink-volume", sink, f"{pct}%") is not None


def _ramp_volume(target_pct: int, ramp_ms: int, sink: str = "@DEFAULT_SINK@") -> bool:
    """Stop on the first failed step so recovery can retry the original volume."""
    cur = _sink_volume_pct(sink)
    if cur is None:
        return False
    if cur == target_pct:
        return True
    steps = max(2, min(12, int(ramp_ms) // 40))
    per = max(int(ramp_ms) / steps / 1000.0, 0.01)
    for i in range(1, steps + 1):
        if not _sink_set_volume(round(cur + (target_pct - cur) * i / steps), sink):
            return False
        time.sleep(per)
    return True


def _duck_cfg() -> tuple[int, int]:
    cfg = _config.load_config()
    return (int(cfg.get("duck_volume_pct")), int(cfg.get("duck_ramp_ms")))


def _duck_on(pid: int) -> None:
    """Lower background audio for the duration of a session (ducking).
    duck_volume_pct = 0 keeps the legacy hard-mute behaviour. The previous
    volume is saved (state file, before the ramp) so a hard-killed session
    can still be undone — see _duck_restore_stale."""
    if _dry():
        return  # dry-run: no side effects on the user's audio
    # Startup already attempted stale recovery. Never replace a pending restore
    # with the partially faded volume or another device's settings.
    if _read_duck_state() is not None:
        return
    target, ramp = _duck_cfg()
    sink = _pactl("get-default-sink")
    if not _valid_sink(sink) or _sink_muted(sink) is not False:
        return  # Preserve an existing mute or an unknown prior state.
    if target <= 0:
        if _write_duck_state(
            {"legacy_mute": True, "pid": pid, "sink": sink}
        ) and not _mute(True, sink):
            _clear_duck_state()
        return
    cur = _sink_volume_pct(sink)
    if cur is None or cur <= target:
        return  # no sink, or already quieter than the duck level
    if not _write_duck_state({"volume_pct": cur, "pid": pid, "sink": sink}):
        return
    if _ramp_volume(target, ramp, sink) and _sink_volume_pct(sink) == target:
        _log_line(f"ducked output to {target}% (was {cur}%)")
    else:
        # A sink write can be denied server-side even when pactl exits 0 (the
        # Flatpak-sandbox case on #25), and a ramp can fail on an exit status.
        # Read the sink back so a duck that never landed is visible, not silent.
        _log_line("warning: output ducking did not take effect")


def _restore_duck(st: dict) -> bool:
    # Older sessions did not record an output name.
    sink = st.get("sink", "@DEFAULT_SINK@")
    if st.get("legacy_mute") is True:
        if not _mute(False, sink):
            return False
    else:
        _, ramp = _duck_cfg()
        if not _ramp_volume(st["volume_pct"], ramp, sink):
            return False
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
    # The file set belongs to the owner (#798): clear_live_state and
    # clear_level swallow the same OSErrors these unlinks used to.
    state_files.clear_live_state()
    state_files.clear_level()
    # Keep the final transcript for Monitor; the next session clears it and readers expire it.
    return True


def _reset_capture_state() -> None:
    """Clear the previous session only after the new owner acquires its lock."""
    state_files.clear_transcript()
    state_files.clear_level()


# ---- notifications --------------------------------------------------------------
def _notify(summary: str, body: str) -> None:
    if _dry() or not shutil.which("notify-send"):
        return
    try:
        subprocess.run(
            [
                "notify-send",
                "-a",
                "tays Dictation",
                "-i",
                # The app's own icon: installed by the desktop writer into
                # the user's hicolor theme, so it resolves on every theme
                # instead of a hard-coded name that degrades to a broken
                # glyph (#1157).
                autostart.APP_ICON_NAME,
                summary,
                body,
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=5,
        )
    except Exception:
        pass


# The once-per-session flag: the session child is one process per session,
# so module state IS the session scope (#909's "exactly one").
_CPU_FALLBACK_NOTIFIED = False


def _notify_cpu_fallback(category: str) -> None:
    """A session that lands on CPU after a GPU attempt must be visible
    outside live.log (#909): the user watches a slow session and believes
    it is on the GPU, while the log carries the truth nobody reads. One
    notification per session, the classified category and the doctor
    pointer — never a backend message (#784's rule). A machine with no card
    (detection certain) is the documented auto rung, not a failure: it
    stays silent. An uncertain probe (#784: never read as absence) still
    notifies — a false alarm beats silence."""
    global _CPU_FALLBACK_NOTIFIED
    if _CPU_FALLBACK_NOTIFIED:
        return
    probe = gpus.probe_nvidia()
    if probe.state is gpus.ProbeState.NONE:
        return
    _CPU_FALLBACK_NOTIFIED = True
    if probe.state is gpus.ProbeState.UNKNOWN:
        detail = f"GPU detection failed ({probe.reason})"
    else:
        detail = f"The GPU was unavailable ({category})"
    _notify(
        "Dictation runs on CPU",
        f"{detail} — the session decodes on the CPU instead. "
        "Run `tays doctor` for the device report.",
    )
