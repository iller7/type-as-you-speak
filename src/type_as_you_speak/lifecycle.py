# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""Session lifecycle: the single-instance lock and the start / stop / toggle
commands.

The commands orchestrate the shared base layer (system) and the status
reporting (status), and read those names through the owning module so tests
can patch the owner (``cli.system.<name>`` / ``cli.status.<name>``).
"""
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

if os.name == "posix":
    import fcntl

from . import status, system


# ---- single-instance lock -------------------------------------------------------
class _NullLock:
    """Placeholder lock handle on Windows, where flock is unavailable."""

    def close(self) -> None:
        pass


def _read_pid_file(path: Path) -> int | None:
    """Read a pid from any pidfile in the state dir (None if absent/invalid)."""
    try:
        return int(path.read_text().strip())
    except (OSError, ValueError):
        return None


def _acquire_lock(filename: str, pid: int | None = None):
    """Lock a persistent sibling inode; filename contains only PID metadata.

    POSIX lock files (live.lock / gui.lock) must never be unlinked: another
    caller may already have one open. Closing the handle, including on a
    forced process exit, releases ownership. PID metadata is written only
    after acquisition. Windows retains its limited PID-liveness fallback.
    """
    path = system._state_dir() / filename
    if os.name == "posix":
        f = path.with_suffix(".lock").open("a+")
        try:
            fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            f.close()
            return None
        try:
            if pid is not None:
                path.write_text(f"{pid}\n")
        except BaseException:
            f.close()
            raise
        return f
    existing = _read_pid_file(path)
    if existing is not None and existing != os.getpid() and system._alive(existing):
        return None
    if pid is not None:
        path.write_text(f"{pid}\n")
    return _NullLock()


def _release_lock(lock) -> None:
    """Give up a lock from _acquire_lock (no-op when it is None)."""
    if lock is not None:
        lock.close()


def stop_tray() -> bool:
    """Stop a running tray icon process (if any). True if one was signalled.

    The tray holds the ``tray.pid`` lock (see ``cmd_tray`` in cli.py). A
    missing or dead pid means there is nothing to stop — the normal case
    when the setting is switched off on a desktop that never started it.
    """
    pid = _read_pid_file(system._state_dir() / "tray.pid")
    if pid is None or pid == os.getpid():
        return False
    if not system._alive(pid):
        return False
    try:
        os.kill(pid, signal.SIGTERM)
    except ProcessLookupError:
        return False
    return True


# ---- commands -------------------------------------------------------------------
def cmd_start(_args) -> int:
    strict_offline = system._config.load_config()["strict_offline"]
    if strict_offline:
        from . import offline
        try:
            offline.enforce()
        except RuntimeError as error:
            print(str(error), file=sys.stderr)
            return 2
    system._prepare_env()
    lock = _acquire_lock("live.pid", os.getpid())
    if lock is None:
        # Single-instance: a second engine would listen to the same mic and
        # both would type into the focused window — everything typed twice.
        # (Observed: two sessions interleaved in live.log, phrases stamped
        # 2-3x each.) The correct action is 'tays stop' or 'tays toggle'.
        # The flock makes this check atomic: a concurrent `start` that lost
        # the race gets None here instead of slipping past our check.
        running_pid = system._read_pid() or "?"
        if getattr(_args, "json", False):
            print(json.dumps(status._status_dict()))
        else:
            print(f"type-as-you-speak: already running (pid {running_pid}) "
                  f"— use 'tays stop' first")
        return 0
    try:
        if getattr(_args, "model", None):
            # Per-run model override. Must be set BEFORE the engine is imported —
            # the engine reads its config (and DICTATE_MODEL) at import time.
            # For engine=qwen the model name is a Qwen size (0.6b/1.7b) and
            # lands in DICTATE_QWEN_MODEL, not DICTATE_MODEL.
            if str(system._config.load_config().get("engine", "whisper")).lower() == "qwen":
                os.environ["DICTATE_QWEN_MODEL"] = _args.model
            else:
                os.environ["DICTATE_MODEL"] = _args.model
        system._bounded_log(system._logfile())   # cap the previous sessions' log before appending
        system._log_line(f"START (foreground) pid={os.getpid()}")
        system._duck_restore_stale()   # a hard-killed session may have left output ducked
        system._duck_on(os.getpid())
        from . import engine
        # Use the policy chosen at startup even if the settings file changes.
        engine.CFG["strict_offline"] = strict_offline
        return engine.main()
    finally:
        try:
            if system._remove_pid(os.getpid()):
                system._duck_off()
        finally:
            _release_lock(lock)


def _last_log_line(path) -> str:
    """The last non-empty line of a session log (or "" if there is none).

    A failed session's final log line is its cause — the engine prints the
    error (with the fix) as its last action before exiting. cmd_toggle
    echoes it so callers (the applet shows the last stderr line, terminals
    read it directly) see the actual problem, not just 'see <logfile>'.
    """
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            lines = f.readlines()
    except OSError:
        return ""
    for line in reversed(lines):
        s = line.strip()
        if s:
            return s
    return ""


def _cleanup_session(expected_pid: int | None = None) -> None:
    """Clean stale session state only while no successor owns the guard."""
    lock = _acquire_lock("live.pid")
    if lock is None:
        return
    try:
        if system._remove_pid(expected_pid):
            system._duck_off()
    finally:
        _release_lock(lock)


def cmd_stop(_args) -> int:
    as_json = getattr(_args, "json", False)
    running, pid = system._is_running()
    if not running:
        _cleanup_session()
        if as_json:
            print(json.dumps(status._status_dict()))
        else:
            print("type-as-you-speak: not running")
        return 0
    system._log_line(f"STOP (manual) session_pid={pid}")
    try:
        os.kill(pid, signal.SIGTERM)
    except ProcessLookupError:
        pass
    for _ in range(60):  # up to 6 s for it to commit pending text and exit
        if not system._alive(pid):
            break
        time.sleep(0.1)
    if system._alive(pid):
        try:
            os.kill(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        # Signal delivery is asynchronous; let the kernel release the guard
        # before attempting forced-stop metadata/audio cleanup.
        for _ in range(20):
            if not system._alive(pid):
                break
            time.sleep(0.05)
    _cleanup_session(pid)
    if as_json:
        print(json.dumps(status._status_dict()))
        return 0
    system._notify("Dictation", "Stopped — output volume restored.")
    print("type-as-you-speak: stopped")
    return 0


def cmd_toggle(_args) -> int:
    system._prepare_env()
    running, _pid = system._is_running()
    if running:
        return cmd_stop(_args)

    # Start a detached session so this keypress command returns immediately.
    env = system._privacy.python_environment()
    if getattr(_args, "model", None):
        # Engine-aware like cmd_start: a qwen engine takes a Qwen size.
        if str(system._config.load_config().get("engine", "whisper")).lower() == "qwen":
            env["DICTATE_QWEN_MODEL"] = _args.model
        else:
            env["DICTATE_MODEL"] = _args.model   # the engine picks this up via DICTATE_MODEL
    system._bounded_log(system._logfile())   # cap the previous sessions' log before appending
    try:
        out = open(system._logfile(), "ab")
    except OSError as e:
        print(f"type-as-you-speak: cannot open log: {e}", file=sys.stderr)
        return 1
    if not getattr(_args, "json", False):
        system._notify("Preparing dictation…", "Wait for the Listening notification before speaking.")
    try:
        child = subprocess.Popen(
            [sys.executable, "-m", "type_as_you_speak", "start"],
            stdout=out, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
            start_new_session=True,
            env=env,
        )
    except Exception as e:
        print(f"type-as-you-speak: failed to launch session: {e!r}",
              file=sys.stderr)
        return 1
    finally:
        out.close()

    time.sleep(1.2)
    if child.poll() is not None:
        _cleanup_session(child.pid)
        print(f"type-as-you-speak: session failed to start "
              f"(exit {child.returncode}); see {system._logfile()}", file=sys.stderr)
        # The actual cause is the child's last log line (it goes to the log,
        # not our stderr). Echo it LAST: the applet surfaces the final
        # stderr line, and that line carries the fix (download / install).
        cause = _last_log_line(system._logfile())
        if cause:
            print(f"  cause: {cause}", file=sys.stderr)
        if getattr(_args, "json", False):
            print(json.dumps(status._status_dict()))
        return 1
    system._log_line(f"START (detached) child_pid={child.pid}")
    if getattr(_args, "json", False):
        print(json.dumps(status._status_dict()))
        return 0
    print("Dictation session launched. Wait for the Listening notification before speaking. "
          "Press the key again to stop.")
    return 0
