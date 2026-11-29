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
    """Take the single-instance lock on <state_dir>/<filename>.

    POSIX: an exclusive, non-blocking flock on the file — the kernel
    releases it when the holding process exits (even if hard-killed), so
    a dead session or window self-heals with no stale-lock cleanup. The
    holder's pid is written into the file so status and refusal messages
    can name it.

    Windows: no flock — falls back to the pidfile-liveness check
    (documented limitation: a narrow start/start race remains).

    Returns an open handle (call _release_lock to give it up), or None
    if a live process already holds the lock.
    """
    system._state_dir()
    path = system._state_dir() / filename
    if os.name == "posix":
        f = path.open("a+")
        try:
            fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            f.close()
            return None
        if pid is not None:
            f.seek(0)
            f.truncate()
            f.write(f"{pid}\n")
            f.flush()   # other fds (status, refusal messages) must see it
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
    if getattr(_args, "model", None):
        # Per-run model override. Must be set BEFORE the engine is imported —
        # the engine reads its config (and DICTATE_MODEL) at import time.
        os.environ["DICTATE_MODEL"] = _args.model
    system._bounded_log(system._logfile())   # cap the previous sessions' log before appending
    system._log_line(f"START (foreground) pid={os.getpid()}")
    system._duck_restore_stale()   # a hard-killed session may have left output ducked
    system._duck_on(os.getpid())
    try:
        from . import engine
        # Use the policy chosen at startup even if the settings file changes.
        engine.CFG["strict_offline"] = strict_offline
        return engine.main()
    finally:
        _release_lock(lock)
        system._remove_pid()
        system._duck_off()  # engine already restores on exit; idempotent safety net


def cmd_stop(_args) -> int:
    as_json = getattr(_args, "json", False)
    running, pid = system._is_running()
    if not running:
        system._duck_off()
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
    system._remove_pid()
    system._duck_off()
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
        system._duck_off()  # it may have ducked before dying; be safe
        print(f"type-as-you-speak: session failed to start "
              f"(exit {child.returncode}); see {system._logfile()}", file=sys.stderr)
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
