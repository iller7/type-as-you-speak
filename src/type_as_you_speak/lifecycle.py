# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""Session lifecycle: the single-instance lock and the start / stop / toggle
commands.

The commands orchestrate the shared base layer (system) and the status
reporting (status), and read those names through the owning module so tests
can patch the owner (``cli.system.<name>`` / ``cli.status.<name>``).
"""

from contextlib import nullcontext
import json
import os
import select
import signal
import subprocess
import sys
import time
from pathlib import Path

if os.name == "posix":
    import fcntl

from . import console, readback, runtime, state_files, status, system


def source_environment_lock():
    """Hold the source installer's marker for the lifetime of this command, including detached children that run the CLI again."""
    if os.name != "posix":
        return nullcontext()
    environment = Path(sys.prefix).resolve()
    if environment.parent.name != "environments" or not environment.name.startswith(
        "source-"
    ):
        return nullcontext()
    marker = environment / ".tays-source-v1"
    if not marker.is_file() or marker.is_symlink():
        # A detached child may arrive after cleanup has removed the marker.
        if (environment.parent.parent / ".install.lock").is_file():
            raise OSError("Missing source environment marker")
        return nullcontext()
    lock = marker.open("rb")
    try:
        fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
        if not os.path.samefile(lock.fileno(), marker):
            raise OSError("Source environment changed during startup")
    except BaseException:
        lock.close()
        raise
    return lock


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


def _owns_guard(path: Path, pid: int) -> bool:
    """Match the PID to the kernel's exclusive flock on this exact inode."""
    if _read_pid_file(path) != pid:
        return False
    try:
        info = path.with_suffix(".lock").stat()
        key = f"{os.major(info.st_dev):02x}:{os.minor(info.st_dev):02x}:{info.st_ino}"
        with open("/proc/locks", encoding="ascii") as locks:
            return any(
                line.split()[1:6] == ["FLOCK", "ADVISORY", "WRITE", str(pid), key]
                for line in locks
            )
    except OSError:
        return False


def _wait_for_exit(fd: int, seconds: int) -> bool:
    poller = select.poll()
    poller.register(fd, select.POLLIN)
    return bool(poller.poll(seconds * 1000))


def _stop_owner(
    path: Path, pid: int, *, escalate: bool, sig: int = signal.SIGTERM
) -> bool:
    """Pin one process across both signals. Never fall back to a bare PID.

    ``sig`` is the first signal sent: SIGTERM for stop, SIGUSR1 for cancel
    (#458). Escalation is always SIGKILL — a session too wedged to see the
    first signal is killed rather than left half-stopped. A killed session
    commits nothing either, which is exactly what cancel wants.
    """
    if (
        pid <= 0
        or pid == os.getpid()
        or not hasattr(os, "pidfd_open")
        or not hasattr(signal, "pidfd_send_signal")
    ):
        return False
    try:
        fd = os.pidfd_open(pid)
        try:
            if not _owns_guard(path, pid):
                return False
            signal.pidfd_send_signal(fd, sig)
            if escalate and not _wait_for_exit(fd, 6):
                if not _owns_guard(path, pid):
                    return False
                signal.pidfd_send_signal(fd, signal.SIGKILL)
                return _wait_for_exit(fd, 1)
            return True
        finally:
            os.close(fd)
    except (OSError, OverflowError):
        return False


def tray_pid() -> int | None:
    """The running tray icon's pid, None when no tray holds the lock. The
    tray process owns tray.pid for its entire lifetime (#1205): a stale
    pidfile from a dead tray reads as not running."""
    pid = _read_pid_file(system._state_dir() / "tray.pid")
    return pid if pid is not None and system._alive(pid) else None


def stop_tray() -> bool:
    """The tray process owns tray.lock for its entire lifetime."""
    path = system._state_dir() / "tray.pid"
    pid = tray_pid()
    return pid is not None and _stop_owner(path, pid, escalate=False)


def stop_pill() -> bool:
    """The pill process owns pill.lock for its entire lifetime (#686).

    The Monitor's "Hide Pill" button calls this: the pill's SIGTERM
    handler closes it through the normal close path — position saved, no
    confirmation, the button being the explicit choice. Never a bare-PID
    signal: the pidfd + flock-inode guard leaves an unrelated process
    behind a stale pidfile alone."""
    path = system._state_dir() / "pill.pid"
    pid = _read_pid_file(path)
    return pid is not None and _stop_owner(path, pid, escalate=False)


# ---- commands -------------------------------------------------------------------
def _start_blocked_hint(engine: str, model: str | None) -> str:
    """Why the selected engine cannot start right now, or "" when it can.

    First-load walk (#288): pressing Start with nothing downloaded ducked
    the output, died inside the detached child and restored the volume —
    with no word in the UI. The check runs before the duck and before the
    spawn, so a refusal carries its own instruction: the CLI prints it,
    the Monitor's status bar shows it, the tray gets a notification.
    `model` is the whisper --model override (the torch-chain engines read
    their model from the config). Mirrors what the engines would do
    anyway — a model the session could still reach (any rung of whisper's
    GPU ladder, or the on-start download of a non-strict session) is not
    a refusal.
    """
    cfg = system._config.load_config()
    if engine == "granite":
        from . import granite_asr

        if granite_asr.missing_deps():
            return granite_asr.tools_missing_message()
        if cfg.get("strict_offline") and not granite_asr.cached_granite(
            cfg.get("granite_model")
        ):
            return granite_asr.not_cached_message()
        return ""
    if engine == "parakeet":
        from . import parakeet_asr

        if parakeet_asr.missing_deps():
            return parakeet_asr.tools_missing_message()
        if cfg.get("strict_offline") and not parakeet_asr.cached_parakeet(
            cfg.get("parakeet_model")
        ):
            return parakeet_asr.not_cached_message()
        return ""
    if engine == "cohere":
        from . import cohere_asr

        if cohere_asr.missing_deps():
            return cohere_asr.tools_missing_message()
        if cfg.get("strict_offline") and not cohere_asr.cached_cohere(
            cfg.get("cohere_model")
        ):
            return cohere_asr.not_cached_message()
        return ""
    # whisper (and anything unknown — the engines fail on their own later)
    if engine == "whisper" and cfg.get("device") == "cuda":
        # (#854) A forced CUDA device with no runtime the engine can dlopen
        # kills every session inside the detached child — and the tray
        # discards toggle's output, so the user sees silence (the field
        # failure: three days of "dictation is not working at all"). Refuse
        # pre-spawn like the #288 walk. Not strict-gated: the runtime is a
        # locked wheel, never a session download. `auto` keeps the #648
        # degradation — refusing there would take away working CPU
        # dictation. The card probe is the owner's (#784) and the soname
        # fact the #785 owner's (cuda.py); an unconfirmed card is not this
        # refusal — that failure belongs to the device ladder.
        from . import cuda, gpus, models

        if gpus.probe_nvidia().found and not models.cuda_runtime_present():
            return (
                'device = "cuda" forces the GPU, but the CUDA runtime the '
                f"engine loads ({cuda.CUBLAS_SONAME}) is missing, so no "
                "session can start on the GPU. The engine loads the CUDA 12 "
                "runtime — a system CUDA 13 install does not provide it. Run "
                "`tays setup` for the guided fix (development checkout: "
                "`uv sync --locked --extra gui --extra cuda`)."
            )
    if not cfg.get("strict_offline"):
        return ""
    from . import model_cache, models

    name = model or cfg.get("model_name")
    if cfg.get("device") == "cpu":
        ladder = [name]
    else:
        ladder = models.fallback_ladder(name)
    if not any(model_cache.cached_model_path(c) for c in ladder):
        return models.NOT_CACHED_HINT
    return ""


def _request_window_guidance() -> None:
    """A refused start also guides an open Monitor window — the same rule
    as the in-window refusal: point at the button that fixes it (#288
    walk — one logic, every surface). The tray, a keybind and the CLI all
    discard toggle's output, so the window is told through the request
    file it already polls (the second-launch protocol of ``tays
    monitor``). The monitor.pid lock decides "open": held → a window is
    alive to guide; free → nothing to guide, and the lock is given back
    at once. ``pid=None`` so the probe never writes pid metadata — the
    pid file belongs to whoever holds the window, not to the probe."""
    lock = _acquire_lock("monitor.pid", None)
    if lock is not None:
        _release_lock(lock)
        return
    try:
        req = f"guide:{os.getpid()}:{int(time.time() * 1000)}"
        (system._state_dir() / "window.request").write_text(req)
    except OSError:
        pass


def pill_up() -> bool:
    """True when a pill process is running (#686) — the Monitor's Show/Hide
    button reads it on its 1 s tick, however the pill got up (this module's
    start path, ``tays pill``, a previous session). A non-mutating probe of
    the same lock: held means up; acquiring and giving it back changes
    nothing, pid metadata belongs to the process that takes ownership."""
    lock = _acquire_lock("pill.pid", None)
    if lock is None:
        return True
    _release_lock(lock)
    return False


def monitor_up() -> bool:
    """True when the Monitor window is open (#834) — the same non-mutating
    monitor.pid probe the refusal-guide path uses. The start path's pill
    guard pairs it with the published active tab (#1154): a held lock only
    means a window is alive; the pill skips only while the Live tab
    actually renders the surface."""
    lock = _acquire_lock("monitor.pid", None)
    if lock is None:
        return True
    _release_lock(lock)
    return False


def tray_up() -> bool:
    """True when the tray process is running (#924) — the same non-mutating
    tray.pid probe as pill_up/monitor_up: held means up, and acquiring and
    giving the lock back changes nothing (pid metadata belongs to the
    owning process). The Monitor's start path reads it to reconcile the
    saved ``tray_visible`` against a dead process: "Quit tray icon" hides
    the icon for now without writing config, so the config is the source of
    truth and the next app start brings the icon back."""
    lock = _acquire_lock("tray.pid", None)
    if lock is None:
        return True
    _release_lock(lock)
    return False


def _spawn_pill() -> None:
    """The detached launch both paths share: the pill outlives the caller
    (#647), so it starts in its own session with its log appended.
    Best-effort: a failed launch never blocks what it only accompanies."""
    try:
        pill_log = system._state_dir() / "pill.log"
        system._bounded_log(pill_log)
        out = open(pill_log, "ab")
        try:
            subprocess.Popen(
                [sys.executable, "-m", "type_as_you_speak", "pill"],
                stdout=out,
                stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL,
                start_new_session=True,
                env=system._privacy.python_environment(),
            )
        finally:
            out.close()
    except OSError:
        pass


def _monitor_live_visible() -> bool:
    """Whether the open Monitor's Live tab is the visible surface (#1154):
    the Monitor publishes its active tab on every change. A missing file
    reads as Live — the window opens on the Live tab, so a missing file
    means the default (or a failed write), and the guard's safe direction
    is the one that never doubles the surface."""
    try:
        return state_files.tab_file().read_text().strip() == "monitor"
    except OSError:
        return True


def _ensure_pill() -> None:
    """#647: the auto path — starting a dictation launches the pill
    detached unless one is already up, or the Monitor's Live tab actually
    renders the surface (#834: a duplicate would only re-centre on Wayland
    and read as a glitch; #1154: a Monitor open on another tab renders
    nothing, so the pill the checked setting promised still opens). The
    manual path is show_pill(). The pill.pid probe keeps a running pill
    from spawning a second process; the child re-checks the same lock, so
    any race stays harmless."""
    if pill_up():
        return  # a pill is already running — nothing to do
    if monitor_up() and _monitor_live_visible():
        return
    _spawn_pill()


def show_pill() -> None:
    """#917: the manual path — the Monitor's Show Pill button and anything
    else that opens the pill by hand. It opens the pill even while the
    Monitor is up, guarded only by a pill that is already up (the button
    reads Hide in that state). The #834 guard suppresses only the auto
    launch, whose duplicate-surface rationale does not apply to an
    explicit click: the button lives inside the Monitor, so the guard
    would otherwise make it a permanent no-op."""
    if pill_up():
        return
    _spawn_pill()


def _allow_start(strict_offline: bool) -> bool:
    if strict_offline:
        from . import offline

        try:
            offline.enforce()
        except RuntimeError as error:
            console.fail(str(error))
            return False
    return True


def _override_env(_args) -> dict[str, str]:
    """The per-run overrides as env for a fresh process — config._ENV_MAP
    maps DICTATE_MODEL/DICTATE_ENGINE back onto the config keys at load."""
    env: dict[str, str] = {}
    model = getattr(_args, "model", None)
    engine = getattr(_args, "engine", None)
    if model:
        env["DICTATE_MODEL"] = model
    if engine:
        env["DICTATE_ENGINE"] = engine
    return env


def _stale_override(_args) -> bool:
    """True when a per-run override is not yet what this process's session
    runtime reads. runtime.CFG and the globals derived from it load once at
    import (runtime.py), and the CLI imports runtime before cmd_start runs —
    so setting DICTATE_* in os.environ here would silently not apply: the
    session would run the import-time config while the preflight's fresh
    load validated the override (#793). Equal means this process already
    reads the override and needs no restart; a fresh process always answers
    False, its runtime having loaded with the override in its env."""
    model = getattr(_args, "model", None)
    if model and runtime.CFG.get("model_name") != model:
        return True
    engine = getattr(_args, "engine", None)
    return bool(engine) and str(runtime.CFG.get("engine")) != engine


def _reexec_with_overrides(_args) -> int:
    """Replace this process with a fresh `tays start` carrying the overrides
    in its env — the mechanism cmd_toggle's detached child already uses
    (#793). The child's runtime loads config at import with DICTATE_MODEL/
    DICTATE_ENGINE present, so the session runs exactly what the preflight
    validates. Same pid, same terminal, same stdio; the exec'd process takes
    the lock, ducks and runs the session itself. Only reached when the exec
    failed."""
    env = {**os.environ, **_override_env(_args)}
    argv = [sys.executable, "-m", "type_as_you_speak", *sys.argv[1:]]
    try:
        os.execve(sys.executable, argv, env)
    except OSError as error:
        console.fail(f"cannot restart with the per-run overrides: {error}")
        return 1
    return 1  # unreachable — execve does not return


def cmd_start(_args) -> int:
    if _stale_override(_args):
        # The override this process's import-time runtime cannot see:
        # restart so the session runs what the user asked for (#793).
        return _reexec_with_overrides(_args)
    strict_offline = system._config.load_config()["strict_offline"]
    if not _allow_start(strict_offline):
        return 2
    # Config problems the session would absorb silently (#436): show them
    # before the engine starts, so a forgotten key is seen while the fix
    # still costs nothing. JSON mode keeps its contract — the status dict
    # carries the same warnings.
    if not getattr(_args, "json", False):
        for warning in system._config.config_warnings():
            print(f"tays: {warning}")
    system._prepare_env()
    # The session lock's filename is the owner's (#798); the lock mechanism
    # itself stays here.
    lock = _acquire_lock(state_files.pid_file().name, os.getpid())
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
            print(f"tays: already running (pid {running_pid}) — use 'tays stop' first")
        return 0
    restore_audio = False
    try:
        system._reset_capture_state()
        # Refuse a start the engine cannot run (#288 first-load walk) BEFORE
        # the duck and the START line: a refused start must not touch the
        # volume, and the reason belongs in the log/terminal, not a dead
        # child's silence. The override is visible to this read: the re-exec'd
        # process carries it in its env (#793), and when no restart was
        # needed the import-time runtime already equals it.
        cfg = system._config.load_config()
        engine = cfg.get("engine")
        hint = _start_blocked_hint(engine, cfg.get("model_name"))
        if hint:
            console.fail(hint)
            return 2
        if cfg.get("pill_mode"):
            # #647: the pill is its own window — launch it here, the one
            # chokepoint every start surface (CLI, toggle, tray, keybind,
            # applet) passes through.
            _ensure_pill()
        system._ensure_ydotool_daemon()
        system._bounded_log(
            system._logfile()
        )  # cap the previous sessions' log before appending
        system._log_line(f"START (foreground) pid={os.getpid()}")
        system._duck_restore_stale()  # a hard-killed session may have left output ducked
        restore_audio = True
        system._duck_on(os.getpid())
        from . import engine

        # Use the policy chosen at startup even if the settings file changes.
        engine.CFG["strict_offline"] = strict_offline
        try:
            rc = engine.main()
        except Exception as error:
            # Detached stderr is the session log. A backend traceback can contain its inputs.
            from .engines import crash_fingerprint, error_detail
            from .typing import notify_session_failed

            system._log_line(f"session crash: {crash_fingerprint(error)}")
            message = (
                f"Dictation interrupted: {error_detail(error)}. "
                "Check the audio device and model."
            )
            console.fail(message)
            # #869: the dying child answers the ready promise itself — the
            # generalised failure notification, so a non-prep death is
            # never log-only (the #858 pattern on every death path).
            notify_session_failed(message)
            return 2
    finally:
        try:
            if system._remove_pid(os.getpid()) and restore_audio:
                system._duck_off()
        finally:
            _release_lock(lock)
    # Speech readback (#441): fires ONLY after the pid is removed and the
    # duck ramp is done — the readback never fights the duck — and only on
    # the delivered (exit 0) path: cancelled and crashed sessions
    # never speak. Fire-and-forget; never raises.
    if rc == 0:
        readback.fire()
    return rc


def _cleanup_session(expected_pid: int | None = None) -> None:
    """Clean stale session state only while no successor owns the guard."""
    lock = _acquire_lock(state_files.pid_file().name)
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
            print("tays: not running")
        return 0
    return _stop_session(_args, pid)


def _stop_session(args, pid: int) -> int:
    as_json = getattr(args, "json", False)
    system._log_line(f"STOP (manual) session_pid={pid}")
    stopped = _stop_owner(system._pidfile(), pid, escalate=True)
    if not stopped and system._is_running() == (True, pid):
        console.fail("cannot confirm session shutdown")
        if as_json:
            print(json.dumps(status._status_dict()))
        return 1
    _cleanup_session(pid)
    if as_json:
        print(json.dumps(status._status_dict()))
        return 0
    system._notify("Dictation", "Stopped.")
    print("tays: stopped")
    return 0


def cmd_cancel(_args) -> int:
    """Abort the running session and discard everything held for it (#458).

    Stop finalises and commits what was said; cancel throws it away — pending
    audio and uncommitted words — without injecting anything. The session is
    told via SIGUSR1 (see ``_cancel_session``); the surfaces (tray, applet,
    extension, Monitor) all drive this one command.
    """
    as_json = getattr(_args, "json", False)
    running, pid = system._is_running()
    if not running:
        # Same stale-state sweep as stop: clear a leftover pid/level if the
        # session is already gone, then report honestly.
        _cleanup_session()
        if as_json:
            print(json.dumps(status._status_dict()))
        else:
            print("tays: not running")
        return 0
    return _cancel_session(pid, as_json)


def _cancel_session(pid: int, as_json: bool) -> int:
    system._log_line(f"CANCEL (manual) session_pid={pid}")
    # SIGUSR1 makes the session discard its pending audio and held text instead
    # of committing them (session._on_signal / run_session's cancel path).
    # Escalate to SIGKILL if the session is wedged in a decode and never sees
    # the signal — a killed session commits nothing either.
    cancelled = _stop_owner(system._pidfile(), pid, escalate=True, sig=signal.SIGUSR1)
    if not cancelled and system._is_running() == (True, pid):
        console.fail("cannot confirm session shutdown")
        if as_json:
            print(json.dumps(status._status_dict()))
        return 1
    # _remove_pid clears live.pid / live.json / level.json / level.ini under
    # the lock and keeps the final transcript. On the graceful path the
    # session discarded its pending audio before exiting; a session wedged
    # past SIGUSR1 is killed instead, so its buffer can linger — owner-only
    # (0600) and cleared by the next session's _reset_capture_state, the
    # same as any crash. A stale live.json cannot confuse a surface: readers
    # only trust it when its pid matches the live one.
    _cleanup_session(pid)
    if as_json:
        print(json.dumps(status._status_dict()))
        return 0
    system._notify("Dictation", "Cancelled.")
    print("tays: cancelled")
    return 0


def cmd_toggle(_args) -> int:
    running, pid = system._is_running()
    if running:
        return _stop_session(_args, pid)

    cfg = system._config.load_config()
    if not _allow_start(cfg["strict_offline"]):
        return 2
    system._prepare_env()

    # Refuse a start the engine cannot run before anything is touched
    # (#288 first-load walk): no duck, no detached child, no "Preparing
    # dictation…" — the reason goes to stdout (the Monitor's status bar
    # shows it) and to a notification (the tray discards toggle's output),
    # and an open window is asked to guide (see _request_window_guidance).
    engine = getattr(_args, "engine", None) or cfg.get("engine")
    hint = _start_blocked_hint(engine, getattr(_args, "model", None))
    if hint:
        if not getattr(_args, "json", False):
            system._notify("Dictation not started", hint)
            _request_window_guidance()
        print(f"tays: {hint}")
        return 2

    # Start a detached session so this keypress command returns immediately.
    env = system._privacy.python_environment()
    if cfg["strict_offline"]:
        env["DICTATE_STRICT_OFFLINE"] = "1"
    if getattr(_args, "model", None):
        env["DICTATE_MODEL"] = _args.model  # the engine picks this up via DICTATE_MODEL
    if getattr(_args, "engine", None):
        env["DICTATE_ENGINE"] = _args.engine
    system._bounded_log(
        system._logfile()
    )  # cap the previous sessions' log before appending
    try:
        out = open(system._logfile(), "ab")
    except OSError as e:
        console.fail(f"cannot open log: {type(e).__name__}")
        return 1
    if not getattr(_args, "json", False):
        # #771/#774: the flow is preparing -> ready. The body promises the
        # go-ahead notification that actually fires at preparation end —
        # never the dropped first-speech Listening prompt.
        system._notify(
            "Preparing dictation…",
            "You'll get a notification when the model is ready — start speaking then.",
        )
    try:
        child = subprocess.Popen(
            [sys.executable, "-m", "type_as_you_speak", "start"],
            stdout=out,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            start_new_session=True,
            env=env,
        )
    except Exception as e:
        console.fail(f"failed to launch session: {type(e).__name__}")
        return 1
    finally:
        out.close()

    time.sleep(1.2)
    if child.poll() is not None:
        _cleanup_session(child.pid)
        console.fail(
            f"session failed to start "
            f"(exit {child.returncode}); see {system._logfile()}"
        )
        if getattr(_args, "json", False):
            print(json.dumps(status._status_dict()))
        return 1
    system._log_line(f"START (detached) child_pid={child.pid}")
    if getattr(_args, "json", False):
        print(json.dumps(status._status_dict()))
        return 0
    print(
        "Dictation session launched. You'll get a notification when ready; "
        "press the key again to stop."
    )
    return 0
