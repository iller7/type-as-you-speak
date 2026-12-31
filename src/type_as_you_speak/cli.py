# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""The `tays` command-line interface.

Commands
  start   Run a live dictation session in the foreground (blocking). Lowers background audio and restores session changes on exit.
  stop    Stop the running session (it commits pending text, then exits).
  toggle  One-key behaviour — stop if running, else start a detached session.
          This is the command to bind to your Dictation key.
  status  Show session state and the current model and device.
  logs    Tail the bounded session log — --follow keeps streaming new lines.
  setup   Check system requirements (GUI session, ydotool, deps), write a sample config file for you to edit, and install the desktop panel add-on (KDE applet / GNOME extension) for the detected desktop.
  doctor  Read-only readiness report: desktop, input tools, audio, model, keybind and config warnings.

The session is always managed via a PID file in the XDG state dir
(~/.local/state/type-as-you-speak/live.pid), so start/stop/status are
consistent no matter how `tays` was launched.

Single-instance: on POSIX, `start` and the settings window each hold an
exclusive flock on a persistent lock file (live.lock / gui.lock); the kernel
releases the lock when the holder dies, so a hard-killed session or
window self-heals with no stale-lock cleanup.

This module is now a thin facade over the focused submodules:

  system    — locations/logs, safe env, ydotoold, ducking, liveness, notify
  lifecycle — single-instance lock + the start / stop / toggle commands
  status    — `tays status`, the JSON status contract, GPU/CPU lookups
  logs      — `tays logs`, tailing the bounded session log
  setup     — `tays setup` / `download` / `models`
  keybind   — `tays keybind` desktop steps
  doctor    — `tays doctor`, the read-only readiness report
  debug     — `tays debug`, the read-only full diagnostic dataset (#867)
  bug-report — `tays bug-report`, saves the bundle and opens GitHub's prefilled bug form (#970)
  wiring    — `tays use-checkout` / `use-snapshot`, source-first wiring (#469)
  uninstall — `tays uninstall`, route-aware consented removal (#555)

All of those names are re-exported here so ``import type_as_you_speak.cli``
and ``cli.<name>`` keep working (tests, tooling, the gui module).
"""

import argparse
import os
import subprocess
import sys
import shutil  # noqa: F401  (re-exported for cli.shutil)
import time  # noqa: F401  (re-exported for cli.time)
import tomllib

from . import TAGLINE, __version__
from . import config as _config
from . import privacy as _privacy

from . import (
    devices,
    engines,
    system,
    lifecycle,
    status,
    setup,
    keybind,
    doctor,
    logs,
    session_log,
    settings_store,
    wiring,
    uninstall,
)
from .system import (
    _state_dir,
    _pidfile,
    _logfile,
    MAX_LOG_BYTES,
    _bounded_log,
    _log_line,
    _ensure_path,
    _detect_wayland_display,
    _prepare_env,
    _ensure_ydotool_daemon,
    _dry,
    _mute,
    _duck_state_file,
    _read_duck_state,
    _write_duck_state,
    _clear_duck_state,
    _sink_volume_pct,
    _sink_muted,
    _sink_set_volume,
    _ramp_volume,
    _duck_cfg,
    _duck_on,
    _restore_duck,
    _duck_off,
    _duck_restore_stale,
    _notify,
    _read_pid,
    _alive,
    _is_running,
    _remove_pid,
)
from .lifecycle import (
    _NullLock,
    _read_pid_file,
    _acquire_lock,
    _release_lock,
    cmd_start,
    cmd_stop,
    cmd_cancel,
    cmd_toggle,
)
from .status import (
    _gpu_name,
    _cpu_name,
    _read_live_state,
    _status_dict,
    cmd_status,
)
from .logs import cmd_logs, _positive_lines, DEFAULT_TAIL_LINES
from .setup import (
    _session,
    cmd_setup,
    _sample_config_text,
    cmd_download,
    _MODELS,
    cmd_models,
)
from .devices import cmd_devices
from .doctor import cmd_doctor
from .debug import cmd_debug
from .bug_report import cmd_bug_report
from .wiring import cmd_use_checkout, cmd_use_snapshot
from .keybind import (
    _DE_ALIASES,
    _detect_de,
    _toggle_command,
    _KEYBIND_STEPS,
    cmd_keybind,
)

# Public surface re-exported for back-compat (tests, tooling, `cli.<name>`).
# Declared so `from type_as_you_speak.cli import *` and the F401 check both
# treat these as intentional re-exports, not unused imports.
__all__ = [
    # owner modules
    "system",
    "lifecycle",
    "status",
    "setup",
    "keybind",
    "devices",
    "doctor",
    "logs",
    "wiring",
    "uninstall",
    # shared aliases
    "_config",
    "_privacy",
    "__version__",
    # system (locations, logs, env, ducking, liveness, notify)
    "_state_dir",
    "_pidfile",
    "_logfile",
    "MAX_LOG_BYTES",
    "_bounded_log",
    "_log_line",
    "_ensure_path",
    "_detect_wayland_display",
    "_prepare_env",
    "_ensure_ydotool_daemon",
    "_dry",
    "_mute",
    "_duck_state_file",
    "_read_duck_state",
    "_write_duck_state",
    "_clear_duck_state",
    "_sink_volume_pct",
    "_sink_muted",
    "_sink_set_volume",
    "_ramp_volume",
    "_duck_cfg",
    "_duck_on",
    "_restore_duck",
    "_duck_off",
    "_duck_restore_stale",
    "_notify",
    "_read_pid",
    "_alive",
    "_is_running",
    "_remove_pid",
    # lifecycle (lock + session commands)
    "_NullLock",
    "_read_pid_file",
    "_acquire_lock",
    "_release_lock",
    "cmd_start",
    "cmd_stop",
    "cmd_cancel",
    "cmd_toggle",
    # status (reporting + commands)
    "_gpu_name",
    "_cpu_name",
    "_read_live_state",
    "_status_dict",
    "cmd_status",
    # logs (bounded session log reader)
    "_positive_lines",
    "DEFAULT_TAIL_LINES",
    "cmd_logs",
    # setup (setup/download/models)
    "_session",
    "cmd_setup",
    "_sample_config_text",
    "cmd_download",
    "_MODELS",
    "cmd_models",
    # keybind
    "_DE_ALIASES",
    "_detect_de",
    "_toggle_command",
    "_KEYBIND_STEPS",
    "cmd_keybind",
    # devices (input-device listing + selection)
    "cmd_devices",
    # doctor (read-only readiness report)
    "cmd_doctor",
    "cmd_debug",
    # bug-report (save the bundle, open GitHub's prefilled bug form)
    "cmd_bug_report",
    # wiring (source-first wiring: use-checkout / use-snapshot)
    "cmd_use_checkout",
    "cmd_use_snapshot",
    # uninstall (route-aware, consented removal)
    "cmd_uninstall",
    # facade
    "cmd_gui",
    "cmd_monitor",
    "cmd_tray",
    "build_parser",
    "main",
    # re-exported stdlib
    "subprocess",
    "shutil",
    "time",
]


def cmd_gui(args) -> int:
    """``tays gui`` is an alias: it opens the Monitor window on the settings
    pages — one window, one settings surface (issue #232). It rides the
    monitor's single-instance protocol verbatim: no window open yet → open it
    on the settings pages (Model & device first); one already open → switch
    it there and raise it instead of opening a second one.

    The GUI is an optional extra so the core stays lean — if its dependencies
    are missing, the monitor path says so and points at the fix.

    ``--detach`` launches the window in its own session and returns
    immediately, so the caller isn't held open for the lifetime of the
    window."""
    return cmd_monitor(
        argparse.Namespace(settings=True, detach=getattr(args, "detach", False))
    )


def _reconcile_tray_on_start() -> None:
    """#924: starting the app reconciles the tray surface. "Quit tray icon"
    hides the icon for now and writes no config, so the saved ``tray_visible``
    is the source of truth: config visible + no tray process → best-effort
    launch, reusing the autostart/settings ``tays tray --detach`` path (a
    second launch is a clean no-op via the tray.pid lock). Reconciles at app
    start only, not at settings open — a settings-open check would relaunch
    the icon seconds after an explicit in-session Quit. Best effort by
    contract: a failed launch never blocks or fails the window."""
    try:
        if not system._config.load_config().get("tray_visible", True):
            return
        if lifecycle.tray_up():
            return
        subprocess.Popen(
            [sys.executable, "-m", "type_as_you_speak", "tray", "--detach"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            stdin=subprocess.DEVNULL,
            start_new_session=True,
            env=system._privacy.python_environment(),
        )
    except Exception:
        pass  # best effort: the window must open regardless


def cmd_monitor(_args) -> int:
    """Open the main window: one flat tab strip — Monitor (waveform +
    transcript), the settings pages (Model & device, System,
    Corrections, Typing/Stability) and About. Passive — the engine types
    into the focused window; this just shows and controls it.

    ``--settings`` opens on the settings pages (Model & device first). If a
    window is already open, a
    new invocation switches that window to the requested tab and raises it
    instead of opening a second one (single instance, via the monitor.pid lock).

    Like ``gui``, it is an optional extra (PySide6). ``--detach`` (used by the
    Plasma applet) launches it in its own session and returns immediately, so
    the caller isn't held open for the lifetime of the window."""
    tab = getattr(_args, "tab", None) or (
        "settings" if getattr(_args, "settings", False) else "monitor"
    )
    if getattr(_args, "detach", False):
        try:
            monitor_log = system._state_dir() / "monitor.log"
            system._bounded_log(monitor_log)
            out = open(monitor_log, "ab")
            cmd = [sys.executable, "-m", "type_as_you_speak", "monitor"]
            if tab == "settings":
                cmd.append("--settings")
            elif tab != "monitor":
                cmd += ["--tab", tab]
            subprocess.Popen(
                cmd,
                stdout=out,
                stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL,
                start_new_session=True,
                env=system._privacy.python_environment(),
            )
            return 0
        except Exception as e:
            print(f"tays: failed to launch window: {e!r}", file=sys.stderr)
            return 1
    # The launcher pointed this child's stdout/stderr at monitor.log; stamp
    # every line it writes there (#964, like the tray's #953) — its own
    # prints and Qt's category messages alike — so the log orders and
    # correlates like every surface.
    session_log.install_timestamped_streams()
    # Single instance: one window. Checked before the window is imported so the
    # already-open path works even where the 'gui' extra is missing.
    lock = lifecycle._acquire_lock("monitor.pid", os.getpid())
    if lock is None:
        # A window is already open — tell it to show the requested tab and come
        # forward, rather than opening a second one.
        holder = lifecycle._read_pid_file(system._state_dir() / "monitor.pid") or "?"
        req = f"{tab}:{os.getpid()}:{int(time.time() * 1000)}"
        try:
            (system._state_dir() / "window.request").write_text(req)
        except OSError:
            pass
        print(
            f"tays: window already open (pid {holder}) - bringing it to the {tab} tab"
        )
        return 0
    # #924: this process owns a fresh window — reconcile the tray surface
    # (best effort; a failed launch never blocks or fails the window).
    _reconcile_tray_on_start()
    try:
        try:
            from . import monitor
        except ImportError as e:
            missing = e.name or "PySide6"
            print(
                f"The window needs the 'gui' extra (missing: {missing}).",
                file=sys.stderr,
            )
            print(
                "Install it with:  pip install 'tays[gui]'",
                file=sys.stderr,
            )
            return 1
        # The tab name→index map has one owner (#801): monitor.TAB_INDEX.
        # argparse's --tab choices validate the vocabulary at the
        # boundary, so this lookup is total for CLI input.
        return monitor.main(monitor.TAB_INDEX[tab])
    finally:
        lifecycle._release_lock(lock)


def cmd_tray(_args) -> int:
    """Show the system tray icon — the always-present surface on every
    desktop: a grey/red status icon; a left-click is the quick dictate
    control (start dictation + open the Monitor window, or stop it —
    the Monitor window stays open); the right-click menu carries
    Start/Stop, Monitor, Settings and Quit (see tray.py for the design).

    Single instance via the tray.pid lock — a second launch (or the settings
    window's "ensure it is running" path) is a clean no-op, which is exactly
    the behaviour that makes "start it if not running" safe.

    Like ``gui``/``monitor`` it is an optional extra (PySide6); the refusal
    happens before the import so it works even where the extra is missing.
    ``--detach`` (used by the autostart entry and the settings window)
    launches the icon in its own session and returns immediately."""
    if getattr(_args, "detach", False):
        try:
            tray_log = system._state_dir() / "tray.log"
            system._bounded_log(tray_log)
            out = open(tray_log, "ab")
            subprocess.Popen(
                [sys.executable, "-m", "type_as_you_speak", "tray"],
                stdout=out,
                stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL,
                start_new_session=True,
                env=system._privacy.python_environment(),
            )
            return 0
        except Exception as e:
            print(
                f"tays: failed to launch the tray icon: {e!r}",
                file=sys.stderr,
            )
            return 1
    # The launcher pointed this child's stdout/stderr at tray.log; stamp
    # every line it writes there (#953) — its own prints and Qt's category
    # messages alike — so the log orders and correlates like every surface.
    session_log.install_timestamped_streams()
    lock = lifecycle._acquire_lock("tray.pid", os.getpid())
    if lock is None:
        holder = lifecycle._read_pid_file(system._state_dir() / "tray.pid") or "?"
        print(f"tays: tray icon already running (pid {holder})")
        return 0
    try:
        try:
            from . import tray
        except ImportError as e:
            missing = e.name or "PySide6"
            print(
                f"The tray icon needs the 'gui' extra (missing: {missing}).",
                file=sys.stderr,
            )
            print(
                "Install it with:  pip install 'tays[gui]'",
                file=sys.stderr,
            )
            return 1
        return tray.main()
    finally:
        lifecycle._release_lock(lock)


def _record_pill_open() -> None:
    """#1046: the pill's state and the setting never visibly disagree —
    every actor that opens the pill by hand leaves the setting on, so
    the Desktop checkbox follows the pill up. The record skips when the
    file already agrees: the GUI's own save lands before the child it
    spawns starts, and a dictation launch always had the setting on.
    Best-effort, like the pill's "Turn off" twin: a failed record never
    blocks the open, and the reason rides stderr."""
    # Deferred: tomlkit is a gui-extra dependency — the core CLI must
    # import without it, and this runs only once the pill module (and
    # with it the extra) has loaded.
    import tomlkit

    path = _config.user_config_path()
    try:
        text = path.read_text(encoding="utf-8") if path.is_file() else ""
        if text and tomllib.loads(text).get("pill_mode"):
            return  # the file already agrees — no echo, no churn
        doc = tomlkit.parse(text)
        doc["pill_mode"] = True
        settings_store.save_settings(
            [("config", path, tomlkit.dumps(doc))], path.parent
        )
    except Exception as exc:  # noqa: BLE001 - the open matters more than the record
        print(f"tays: could not record the pill setting: {exc!r}", file=sys.stderr)


def cmd_pill(_args) -> int:
    """Show the floating dictation pill — its own single-instance window
    (#647), independent of the Monitor: session phase, the shared waveform
    and the full transcript, with Stop/Cancel while a session runs.

    Single instance via the pill.pid lock — a second launch (a new
    dictation with the pill already up, or a manual ``tays pill`` while it
    runs) is a clean no-op, which is exactly the behaviour that makes
    "start it if not running" safe.

    Like ``gui``/``monitor``/``tray`` it is an optional extra (PySide6);
    the refusal happens before the import so it works even where the extra
    is missing. ``--detach`` launches the pill in its own session and
    returns immediately — the dictation start path uses it so the pill
    outlives the start command."""
    if getattr(_args, "detach", False):
        try:
            pill_log = system._state_dir() / "pill.log"
            system._bounded_log(pill_log)
            out = open(pill_log, "ab")
            subprocess.Popen(
                [sys.executable, "-m", "type_as_you_speak", "pill"],
                stdout=out,
                stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL,
                start_new_session=True,
                env=system._privacy.python_environment(),
            )
            return 0
        except Exception as e:
            print(
                f"tays: failed to launch the pill: {e!r}",
                file=sys.stderr,
            )
            return 1
    # The launcher pointed this child's stdout/stderr at pill.log; stamp
    # every line it writes there (#964, like the tray's #953).
    session_log.install_timestamped_streams()
    lock = lifecycle._acquire_lock("pill.pid", os.getpid())
    if lock is None:
        holder = lifecycle._read_pid_file(system._state_dir() / "pill.pid") or "?"
        print(f"tays: pill already running (pid {holder})")
        return 0
    try:
        try:
            from . import pill as pill_module
        except ImportError as e:
            missing = e.name or "PySide6"
            print(
                f"The pill needs the 'gui' extra (missing: {missing}).",
                file=sys.stderr,
            )
            print(
                "Install it with:  pip install 'tays[gui]'",
                file=sys.stderr,
            )
            return 1
        # #1046: the pill is opening — leave the setting on, however this
        # process got here (a manual ``tays pill``, the Monitor's button,
        # the text-delivery fallback). The GUI actors write the setting
        # themselves; the skip inside keeps their write from echoing.
        _record_pill_open()
        return pill_module.main()
    finally:
        lifecycle._release_lock(lock)


def cmd_uninstall(_args) -> int:
    """``tays uninstall`` — route-aware, consented removal (issue #555).

    The twin of the setup fixer's consent pattern: detect the install route
    (snapshot tree, source-first wiring, distro package, pipx), print the
    exact plan, and apply only the approved steps. Declining — or a
    non-interactive run — leaves the system exactly as it was. Steps the
    app cannot own (the distro package manager, pipx, the add-ons) are
    printed as exact commands and never executed. See uninstall.py."""
    return uninstall.uninstall()


def build_parser() -> argparse.ArgumentParser:
    # clig.dev: lead with examples. A newcomer should see what to run before a
    # flag list. The block renders verbatim (RawDescriptionHelpFormatter keeps
    # the description and epilog as written), so the padding below is the
    # alignment on screen; the commands are real invocations, not placeholders.
    examples = [
        ("tays setup", "first run: check requirements, write config"),
        ("tays toggle", "start or stop dictation (bind this to a key)"),
        ("tays doctor", "read-only readiness report"),
        ("tays start --model small.en", "run one session with a specific model"),
        ("tays logs --follow", "stream the session log as it grows"),
        ("tays status --json", "machine-readable session state for scripts"),
    ]
    pad = max(len(cmd) for cmd, _ in examples) + 2
    epilog = (
        "examples:\n"
        + "".join(f"  {cmd:<{pad}}{desc}\n" for cmd, desc in examples)
        + (
            "\nRun 'tays <command> --help' for a command's options. Exit codes "
            "and full details are documented in the manual: man 1 tays."
        )
    )
    p = argparse.ArgumentParser(
        prog="tays",
        description=TAGLINE,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=epilog,
    )
    p.add_argument(
        "--version", action="version", version=f"tays Dictation {__version__}"
    )
    sub = p.add_subparsers(dest="cmd")
    st = sub.add_parser("start", help="run a live session in the foreground")
    st.add_argument(
        "--model",
        default=None,
        metavar="NAME",
        help="model for this run (e.g. small.en, medium.en) - overrides your config",
    )
    st.add_argument(
        "--engine",
        default=None,
        choices=engines.names(),
        help="recognition engine for this run - overrides your config",
    )
    st.set_defaults(func=cmd_start)
    sp = sub.add_parser("stop", help="stop the running session")
    sp.add_argument(
        "--json",
        action="store_true",
        help="print machine-readable JSON status on stdout",
    )
    sp.set_defaults(func=cmd_stop)
    ca = sub.add_parser(
        "cancel",
        help="abort the running session, discarding pending audio and held "
        "text - nothing is typed (stop instead finalises what was said)",
    )
    ca.add_argument(
        "--json",
        action="store_true",
        help="print machine-readable JSON status on stdout",
    )
    ca.set_defaults(func=cmd_cancel)
    tg = sub.add_parser("toggle", help="stop if running, else start (bind to a key)")
    tg.add_argument(
        "--model",
        default=None,
        metavar="NAME",
        help="model for the session you start (ignored when stopping)",
    )
    tg.add_argument(
        "--engine",
        default=None,
        choices=engines.names(),
        help="engine for the session you start (ignored when stopping)",
    )
    tg.add_argument(
        "--json",
        action="store_true",
        help="print machine-readable JSON status on stdout",
    )
    tg.set_defaults(func=cmd_toggle)
    spst = sub.add_parser("status", help="show session state and the model in use")
    spst.add_argument(
        "--json",
        action="store_true",
        help="print machine-readable JSON status on stdout",
    )
    spst.set_defaults(func=cmd_status)
    lg = sub.add_parser("logs", help="tail the bounded session log")
    lg.add_argument(
        "--follow",
        action="store_true",
        help="keep streaming new lines as the session writes them (like tail -f)",
    )
    lg.add_argument(
        "--lines",
        type=_positive_lines,
        default=DEFAULT_TAIL_LINES,
        metavar="N",
        help=f"lines of the tail to show (default: {DEFAULT_TAIL_LINES})",
    )
    lg.set_defaults(func=cmd_logs)
    setup_cmd = sub.add_parser(
        "setup",
        help="check requirements, write sample config and install the desktop panel add-on",
    )
    setup_cmd.add_argument(
        "--download-model",
        action="store_true",
        help="download the configured model during setup",
    )
    setup_cmd.add_argument(
        "--fix-input",
        action="store_true",
        help="apply the input-stack fix (packages, scoped /dev/uinput rule, "
        "user daemon) without prompting - explicit consent for unattended runs",
    )
    setup_cmd.add_argument(
        "--fix-gpu",
        action="store_true",
        help="install the locked CUDA runtime into the app's environment when "
        "an NVIDIA card is present (or print the AMD/ROCm guidance) without "
        "prompting - explicit consent for unattended runs",
    )
    setup_cmd.add_argument(
        "--fix-docs",
        action="store_true",
        help="install the docs-build toolchain (Ruby + Bundler) in a source "
        "checkout without prompting - explicit consent for unattended runs",
    )
    setup_cmd.add_argument(
        "--no-addons",
        action="store_true",
        help="skip installing the desktop panel add-on (KDE applet / GNOME "
        "extension) for the detected desktop",
    )
    setup_cmd.set_defaults(func=cmd_setup)
    download = sub.add_parser(
        "download", help="explicitly download a model for offline dictation"
    )
    download.add_argument(
        "model", nargs="?", help="model name; defaults to your configured model"
    )
    download.add_argument(
        "--engine",
        default=None,
        choices=engines.names(),
        help="engine whose model to download (default: your configured engine)",
    )
    download.add_argument(
        "--force",
        action="store_true",
        help="redownload Hub model files to repair a corrupt cache",
    )
    download.add_argument(
        "--cleanup",
        action="store_true",
        help="download the optional session-end cleanup model (#455) instead "
        "of an engine model — the pass is currently disabled and the session "
        "ignores cleanup_model",
    )
    download.set_defaults(func=cmd_download)
    md = sub.add_parser(
        "models", help="list the available models and sizes for an engine"
    )
    md.add_argument(
        "--engine",
        default=None,
        choices=engines.names(),
        help="engine to list (default: your configured engine)",
    )
    md.set_defaults(func=cmd_models)
    uc = sub.add_parser(
        "use-checkout",
        help="make a source checkout authoritative for the tray, menu and PATH "
        "(source-first wiring)",
    )
    uc.add_argument("path", help="path to the type-as-you-speak checkout")
    uc.set_defaults(func=cmd_use_checkout)
    us = sub.add_parser(
        "use-snapshot",
        help="revert source-first wiring — the snapshot install takes over again",
    )
    us.set_defaults(func=cmd_use_snapshot)
    dv = sub.add_parser(
        "devices",
        help="list the capture sources dictation can read from, and the current one",
    )
    dv.set_defaults(func=cmd_devices)
    dc = sub.add_parser(
        "doctor",
        help="read-only readiness report: desktop, input tools, audio, model, keybind, config warnings",
    )
    dc.add_argument(
        "--json",
        action="store_true",
        help="machine-readable report on stdout (exit code stays 0)",
    )
    dc.set_defaults(func=cmd_doctor)
    dbg = sub.add_parser(
        "debug",
        help="read-only full diagnostic dataset: state dir, desktop, doctor+status in full, config vs disk vs log, log signature inventory, caches (--decode adds a real-path decode)",
    )
    dbg.add_argument(
        "--decode",
        action="store_true",
        help="run the real-path decode (model load + throwaway decode on the configured engine/device); never runs without it",
    )
    dbg.set_defaults(func=cmd_debug)
    br = sub.add_parser(
        "bug-report",
        help="save your diagnostics and open GitHub's bug report form, prefilled with your environment",
    )
    br.add_argument(
        "--output",
        metavar="PATH",
        help="where to save the diagnostics file (default: a timestamped tays-bug-report-*.txt in the working directory)",
    )
    br.set_defaults(func=cmd_bug_report)
    gp = sub.add_parser(
        "gui",
        help="alias: open the Monitor window on the Settings tab (optional 'gui' extra)",
    )
    gp.add_argument(
        "--detach",
        action="store_true",
        help="launch the window in its own session and return immediately",
    )
    gp.set_defaults(func=cmd_gui)
    mo = sub.add_parser(
        "monitor",
        help="open the main window (Monitor + Settings tabs, optional 'gui' extra)",
    )
    mo.add_argument(
        "--detach",
        action="store_true",
        help="launch in its own session and return immediately (used by the panel applet)",
    )
    mo.add_argument("--settings", action="store_true", help="open on the Settings tab")
    mo.add_argument(
        "--tab",
        choices=[
            "monitor",
            "settings",
            "model",
            "system",
            "corrections",
            "typing_stability",
            "advanced",
            "history",
            "about",
        ],
        default=None,
        help="open on the named tab (e.g. --tab history)",
    )
    mo.set_defaults(func=cmd_monitor)
    pl = sub.add_parser(
        "pill",
        help="show the floating dictation pill in its own window — "
        "independent of the Monitor (optional 'gui' extra)",
    )
    pl.add_argument(
        "--detach",
        action="store_true",
        help="launch the pill in its own session and return immediately",
    )
    pl.set_defaults(func=cmd_pill)
    tp = sub.add_parser(
        "tray",
        help="show the system tray icon for GNOME, XFCE, … (optional 'gui' extra)",
    )
    tp.add_argument(
        "--detach",
        action="store_true",
        help="launch the icon in its own session and return immediately (used by the autostart entry)",
    )
    tp.set_defaults(func=cmd_tray)
    kb = sub.add_parser(
        "keybind", help="print the steps to bind a Dictation key for your desktop"
    )
    kb.add_argument(
        "--de",
        default=None,
        metavar="DE",
        help="target desktop: kde|gnome|sway|hyprland|xfce|generic (default: auto-detect)",
    )
    kb.add_argument(
        "--push-to-talk",
        action="store_true",
        help="print hold-to-talk steps instead: the start/stop pair for the "
        "desktops that deliver key release events (Sway, Hyprland); the "
        "toggle stays the default",
    )
    kb.set_defaults(func=cmd_keybind)
    un = sub.add_parser(
        "uninstall",
        help="remove this installation — detect the route, print the plan, "
        "apply only what you approve",
    )
    un.set_defaults(func=cmd_uninstall)
    return p


def iter_subcommands():
    """(name, summary, parser) triples in registration order, straight from
    ``build_parser()``: the About table, the generated reference and the
    per-command help all read this one surface, so no hand-written copy of a
    command's text can drift from it (issue #285)."""
    parser = build_parser()
    for action in parser._actions:
        # argparse exposes registered commands through its subparser action;
        # the per-command summaries live on its choice pseudo-actions.
        if isinstance(action, argparse._SubParsersAction):
            summaries = {c.dest: c.help for c in action._choices_actions}
            for name, command in action.choices.items():
                yield name, summaries.get(name, ""), command


def format_command_help(command: argparse.ArgumentParser) -> str:
    """The command's help as plain text: the same words a terminal sees
    with colour off, for the consumers that are not a TTY — the About
    table's reference and the generated reference page. Terminal `--help`
    keeps its colour; only these consumers opt out.

    The switch is the parser's own ``color`` attribute: ``_get_formatter``
    feeds it into the formatter after construction, so a formatter-side
    override would be clobbered. Pre-3.14 argparse never colourises at
    all, so there is nothing to switch off there.
    """
    if not hasattr(command, "color"):
        return command.format_help().rstrip()
    original = command.color
    command.color = False
    try:
        return command.format_help().rstrip()
    finally:
        command.color = original


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if not getattr(args, "func", None):
        build_parser().print_help()
        return 0
    if sys.platform != "linux" and args.cmd in {
        "start",
        "stop",
        "cancel",
        "toggle",
        "status",
        "setup",
        "keybind",
        "devices",
        "doctor",
        "use-checkout",
        "use-snapshot",
        "uninstall",
    }:
        print(
            "Desktop integration currently requires Linux. macOS and Windows are not supported yet.",
            file=sys.stderr,
        )
        return 2
    try:
        environment = lifecycle.source_environment_lock()
    except OSError:
        print(
            "Cannot lock the source environment. Retry with the current tays launcher.",
            file=sys.stderr,
        )
        return 1
    try:
        with environment:
            return args.func(args)
    except KeyboardInterrupt:
        print("\ninterrupted", file=sys.stderr)
        return 130


if __name__ == "__main__":
    sys.exit(main())
