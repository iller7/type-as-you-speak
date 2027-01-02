# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""The system tray icon (``tays tray``) — the always-present surface on
EVERY desktop: it is on by default everywhere (``tray_visible = true``),
and the freedesktop StatusNotifier icon is the standard place for an
app's always-present icon. KDE users who want the icon inside the panel
can add the Plasma applet instead (org.iller7.tays, ``install.sh
--applet``, which runs inside ``plasmashell`` with no extra process);
the two can coexist, and the tray icon is the one that works everywhere.

  * the icon is grey while a session is stopped, red while one is live —
    using the applet's icons and a one-line tooltip refreshed from local state at 1 Hz;
  * a left-click is the quick dictate control (issue #221): stopped →
    start dictation (``tays toggle``) AND open the Monitor window
    (``tays monitor --detach`` — single-instance: it opens when closed
    and comes forward when already open); recording → stop it (``tays
    toggle``) and leave the Monitor window as it is — it keeps the
    transcript visible after the session ends. There is deliberately no
    app-drawn popup: an xdg_popup needs a transient parent a tray
    process does not have, and a toplevel's position is the
    compositor's to decide — on Wayland such a popup can only appear
    wherever the desktop feels like, mid-screen and next to nothing.
    The Monitor window is the visual surface on every desktop.
    A double left-click arrives as two activations (kwin does — checked
    with dbus-monitor); the pair counts as one click — load-bearing,
    two toggles inside one gesture would start and stop at once.
  * a right-click menu (Start/Stop, Monitor, Settings, Quit) mirrors the
    applet's short contextual menu.

Passive like everything else here: it reads the state the engine already
publishes and drives the CLI (``tays toggle`` / ``tays monitor
--detach``) — it never touches the microphone or the keyboard itself.

Single instance via the ``tray.pid`` lock (see ``cmd_tray`` in cli.py): a
second launch is a clean no-op, which is also how "ensure it is running"
works from the settings window.
"""

import subprocess
import sys
import time
from pathlib import Path

from PySide6.QtCore import QObject, QTimer
from PySide6.QtGui import QGuiApplication, QIcon
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from . import addons, console, gui_data, gui_wave, privacy, session_log
from .autostart import install_status_icons
from .gui_status import StatusReader
from .gui_wave import PHASE_SHORT

# The icons/ folder is the package's copy of the applet's mic pair, so a
# wheel install (and every deb/rpm that installs one) can find it.
_ICONS = Path(__file__).resolve().parent / "icons"


def _icon_file(name: str) -> QIcon | None:
    p = _ICONS / name
    return QIcon(str(p)) if p.is_file() else None


def _tray_icons() -> tuple[QIcon | None, QIcon | None]:
    """(idle, active) — the grey and red mic pair. The icon theme is the
    primary source (setup and the installer place the pair there, and the
    KDE applet installs beside it), so the StatusNotifier wire carries a
    resolvable IconName and hosts that render by theme name show the real
    icon (#1146); the packaged SVGs are the fallback for a stripped
    install, and a theme icon only as a last resort."""
    idle = QIcon.fromTheme("type-as-you-speak-idle")
    if idle.isNull():
        idle = _icon_file("type-as-you-speak-idle.svg") or QIcon.fromTheme("microphone")
    active = QIcon.fromTheme("type-as-you-speak-active")
    if active.isNull():
        active = _icon_file("type-as-you-speak-active.svg") or QIcon.fromTheme(
            "media-recorder"
        )
    return idle, active


def _status_text(st: dict) -> str:
    """The one-line status for the tooltip — the applet's words (compact,
    no privacy suffix), so every desktop reads the same line. A source-first
    wiring (issue #469) appends its disclosure: the wired checkout, or a
    warning when the wiring disagrees with the running install."""
    model = st.get("model", "?")
    dev = str(st.get("device", "?"))
    if st.get("running"):
        gpu = st.get("gpu")
        if gpu:
            on = f"{gpu} ({dev.upper()})"
        elif dev == "cpu":
            cpu = st.get("cpu")
            on = f"{cpu} (CPU)" if cpu else "CPU"
        else:
            on = dev.upper()
        # The owner's compact family (#797) — the same words the applet
        # mirrors; the complete map makes the fallback unreachable for any
        # vocabulary state (the drift guard keeps it that way).
        phase = PHASE_SHORT.get(st.get("state"), "Preparing")
        text = f"● {phase} - {model} on {on}"
    else:
        cpu = st.get("cpu")
        extra = gui_data.stopped_device_tail(dev, cpu)
        text = f"● Stopped - {model} (device: {dev}{extra})"
    wired = st.get("wired_checkout")
    if wired:
        if st.get("wiring_mismatch"):
            text += (
                f" - WARNING: source-first wiring points at {wired} but this "
                f"runs from {st.get('install_path', '?')}"
            )
        else:
            text += f" - source-first: {wired}"
    return text


class TrayIcon(QObject):
    """The tray icon and its click behaviour.

    Owns the ``QSystemTrayIcon`` and drives it from the 1 Hz status poll,
    so there is exactly one place the state lives. No window of its own:
    the left-click drives the CLI (start/stop + the Monitor window), and
    the right-click menu is the desktop's own.
    """

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._icon_idle, self._icon_active = _tray_icons()
        self._running: bool | None = None  # None = not polled yet
        self._last_trigger: float | None = None  # monotonic — double-click dedup
        # The history-visibility cache (#807): the flag changes only when
        # the settings window saves, so the 1 Hz poll re-parses the config
        # only when config.toml's mtime moves. None mtime = no file; the
        # None flag = not computed yet (a cached False must survive).
        self._history_mtime: int | None = None
        self._history_enabled: bool | None = None

        # ---- the tray icon itself ------------------------------------------
        self.tray_icon = QSystemTrayIcon(self._icon_idle or QIcon(), self)
        self.tray_icon.setToolTip("tays Dictation")
        self.tray_icon.activated.connect(self._activated)
        self._build_menu()

        # 1 Hz: session state -> icon + tooltip + menu label. The applet
        # polls at 2 s and the settings bar at 1 s; the tray icon is the
        # product's face on every desktop, so it uses the bar's cadence.
        self._t_status = QTimer(self)
        self._t_status.setInterval(1000)
        self._reader = StatusReader(self)
        self._reader.updated.connect(self._show_status)
        self._t_status.timeout.connect(self._reader.refresh)
        self._t_status.start()

    # ---- right-click menu (the applet's short contextual menu, plus Quit) --
    def _build_menu(self) -> None:
        # No QWidget parent exists anymore (the icon owns no window); the
        # attribute reference keeps the menu alive for the process lifetime —
        # setContextMenu does not take ownership.
        m = self._menu = QMenu()
        self.act_session = m.addAction(self.tr("Start dictation"))
        self.act_session.triggered.connect(lambda: self._run("toggle"))
        # Cancel (#458) sits beside Start/Stop and only while a session runs:
        # it discards the session (nothing typed) where Stop finalises it.
        self.act_cancel = m.addAction(self.tr("Cancel dictation"))
        self.act_cancel.triggered.connect(lambda: self._run("cancel"))
        self.act_cancel.setVisible(False)
        self.act_monitor = m.addAction(self.tr("Monitor"))
        self.act_monitor.triggered.connect(lambda: self._run("monitor", "--detach"))
        self.act_settings = m.addAction(self.tr("Settings"))
        self.act_settings.triggered.connect(
            lambda: self._run("monitor", "--settings", "--detach")
        )
        self.act_history = m.addAction(self.tr("History"))
        self.act_history.triggered.connect(
            lambda: self._run("monitor", "--tab", "history", "--detach")
        )
        self._refresh_history_visibility()
        m.addSeparator()
        self.act_about = m.addAction(self.tr("About"))
        self.act_about.triggered.connect(
            lambda: self._run("monitor", "--tab", "about", "--detach")
        )
        quit_action = m.addAction(self.tr("Quit tray icon"))
        quit_action.triggered.connect(lambda: QApplication.instance().quit())
        self.tray_icon.setContextMenu(m)

    def _refresh_history_visibility(self) -> None:
        # History only while the feature is on: the menu reflects the
        # saved config, refreshed on each status poll like the icon.
        # The flag changes only when the settings window saves, so the
        # full config parse runs only when config.toml's mtime moves
        # (#807) — a 1 Hz poll must not re-parse the config for a
        # boolean. An appearing/vanishing file (None mtime) invalidates
        # like any other move.
        from .config import load_config, user_config_path

        try:
            mtime: int | None = user_config_path().stat().st_mtime_ns
        except OSError:
            mtime = None
        if mtime == self._history_mtime and self._history_enabled is not None:
            enabled = self._history_enabled
        else:
            try:
                enabled = bool(load_config().get("transcript_history", True))
            except Exception:
                enabled = True
            self._history_mtime = mtime
            self._history_enabled = enabled
        self.act_history.setVisible(enabled)

    # ---- one-shot commands (the applet's exact command set) ----------------
    def _run(self, *args: str) -> None:
        """A one-shot ``tays`` command (toggle / monitor), launched in its
        own session so the icon is never held open for the child."""
        subprocess.Popen(
            [sys.executable, "-m", "type_as_you_speak", *args],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            stdin=subprocess.DEVNULL,
            start_new_session=True,
            env=privacy.python_environment(),
        )

    # ---- left-click: the quick dictate control ------------------------------
    def _activated(self, reason) -> None:
        # Trigger is the left click on every desktop; Context (right) is
        # handled by the context menu.
        if reason != QSystemTrayIcon.ActivationReason.Trigger:
            return
        # A double left-click arrives as two Activates (kwin does — checked
        # with dbus-monitor, issue #221): the pair counts as one click. The
        # guard is load-bearing here — two toggles inside one gesture would
        # start the session and stop it again immediately.
        now = time.monotonic()
        if (
            self._last_trigger is not None
            and now - self._last_trigger
            < QGuiApplication.styleHints().mouseDoubleClickInterval() / 1000.0
        ):
            return
        self._last_trigger = now
        if self._running:
            # Recording: stop it. The Monitor window stays as it is — it
            # keeps the transcript visible after the session ends.
            self._run("toggle")
        else:
            # Stopped (or not polled yet): start dictation and open the
            # Monitor window — single-instance, so it opens when closed
            # and comes forward when already open.
            self._run("toggle")
            self._run("monitor", "--detach")

    def tray_available(self) -> bool:
        """True once the desktop has actually shown the icon (a desktop with
        no StatusNotifier host reports False — main() then says so and exits)."""
        return self.tray_icon.isVisible()

    # ---- the status poll: icon swap + tooltip + menu label -------------------
    def _show_status(self, st: dict | None) -> None:
        if st is None:
            return  # Keep the last known state on a transient read error.
        self._refresh_history_visibility()
        # The version shares the tooltip with the status line (issue #469):
        # every surface discloses which build it is, next to the wiring.
        version = st.get("version")
        title = f"tays Dictation ({version})" if version else "tays Dictation"
        tooltip = title + " - " + _status_text(st).lstrip("● ").strip()
        if tooltip != self.tray_icon.toolTip():
            self.tray_icon.setToolTip(tooltip)
        running = bool(st.get("running"))
        if running != self._running:  # update only on a state change
            self._running = running
            self.tray_icon.setIcon(self._icon_active if running else self._icon_idle)
            self.act_session.setText(
                self.tr("Stop dictation") if running else self.tr("Start dictation")
            )
            self.act_cancel.setVisible(running)


# Qt platforms that can never show a desktop surface (#732): on these,
# QSystemTrayIcon.isVisible() reports True anyway, so the availability
# check in main() cannot catch a headless launch — the tray would run
# forever with no visible surface and no message (and every test run that
# spawned a detached tray leaked one such process). Refuse before the icon
# is built instead.
_HEADLESS_PLATFORMS = frozenset({"offscreen", "minimal"})


def _ensure_status_icons() -> None:
    """#1196: the status pair must be in the theme before the icons are
    built. A checkout, or a theme an uninstall emptied, misses the themed
    lookup and the StatusNotifier wire carries a nameless icon — hosts
    that render by theme name then show it statically, never red. The
    install is best effort and idempotent; the packaged SVGs stay the
    fallback when the copy fails."""
    install_status_icons()


def main() -> int:
    session_log.install_qt_message_handler()  # #964: one sink for every GUI child
    _ensure_status_icons()
    app = QApplication.instance() or QApplication(sys.argv)
    gui_wave.install_app_identity(app)
    gui_wave.apply_app_palette()
    platform = app.platformName()
    if platform in _HEADLESS_PLATFORMS:
        console.fail(
            "the tray icon needs a desktop session - "
            f"the Qt platform '{platform}' is headless, so no icon can "
            "appear. Start the tray from a desktop session instead."
        )
        return 1
    addon = addons.active_panel_addon()
    if addon is not None:
        # The panel add-on is the active surface on this desktop: the tray
        # defers to it so the panel shows one icon, not two (#1207). This
        # is the expected exit, not a failure.
        print(
            console.note(
                f"the {addon} panel add-on is the active surface - the tray "
                "defers to it so the panel shows one icon, not two."
            )
        )
        return 0
    icon = TrayIcon()
    icon.tray_icon.show()
    if not icon.tray_available():
        console.fail(
            "no system tray is available on this desktop "
            "(no StatusNotifier host) - use `tays monitor` or bind `tays toggle`."
        )
        icon.tray_icon.hide()
        return 1
    return app.exec()
