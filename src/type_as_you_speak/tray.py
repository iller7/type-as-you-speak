# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""The system tray icon (``tays tray``) — the always-present surface for
desktops without the Plasma applet (GNOME, XFCE, Cinnamon, MATE, …).

KDE Plasma keeps its plasmoid (org.iller7.tays, which runs inside
``plasmashell`` with no extra process); everywhere else the freedesktop
StatusNotifier tray icon is the standard place for an app's always-present
icon, and this is it:

  * the icon is grey while a session is stopped, red while one is live —
    the same pair the applet uses, polled from ``tays status --json`` at
    1 Hz (the exact contract the applet and the settings bar already use);
  * a left-click shows a compact popup — a ``Qt.Popup`` closes itself on
    any outside click — with the live voice-level scope, a one-line status
    and the three controls:
      - the scope is the SAME shared ``waveform.qml`` the Monitor window
        hosts (one implementation, not two), fed from the engine's
        ``level.json`` with the same 1 s freshness gate;
      - Start/Stop drives ``tays toggle``, Monitor drives
        ``tays monitor --detach``, Settings drives
        ``tays monitor --settings --detach`` — the same one-shot commands
        the applet drives;
  * a right-click menu (Start/Stop, Monitor, Settings, Quit) mirrors the
    applet's short contextual menu.

Every control in the popup is ``NoFocus``: the shared Start/Stop button
has exactly this guard because a focused button re-triggers ``tays toggle``
on every transcribed space/enter (the start/stop loop the settings bar and
the applet both document). Passive like everything else here: it reads the
state the engine already publishes and drives the CLI — it never touches
the microphone or the keyboard.

Single instance via the ``tray.pid`` lock (see ``cmd_tray`` in cli.py): a
second launch is a clean no-op, which is also how "ensure it is running"
works from the settings window.
"""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QCursor, QIcon
from PySide6.QtWidgets import (
    QApplication, QHBoxLayout, QLabel, QMenu, QPushButton, QSystemTrayIcon,
    QVBoxLayout, QWidget,
)

from . import cli
from . import privacy
from .monitor import _ScopeView, _WAVE_SECONDS

# The live scope is one shared QML file next to this module — the same file
# the monitor window loads (the panel applet carries its own copy inside
# the plasmoid, which must stay self-contained), so the surfaces cannot
# drift. The icons/ folder is the package's copy of the applet's mic pair,
# so a wheel install (and every deb/rpm that installs one) can find it.
_QML = os.path.join(os.path.dirname(os.path.abspath(__file__)), "waveform.qml")
_ICONS = Path(__file__).resolve().parent / "icons"


def _icon_file(name: str) -> QIcon | None:
    p = _ICONS / name
    return QIcon(str(p)) if p.is_file() else None


def _tray_icons() -> tuple[QIcon | None, QIcon | None]:
    """(idle, active) — the grey and red mic pair. The packaged SVGs are the
    primary source; a theme icon is only a fallback for a stripped install."""
    idle = _icon_file("type-as-you-speak-idle.svg") or QIcon.fromTheme("microphone")
    active = _icon_file("type-as-you-speak-active.svg") or QIcon.fromTheme("media-recorder")
    return idle, active


def _status_text(st: dict) -> str:
    """The one-line status for the popup and tooltip — the applet's words
    (compact, no privacy suffix), so every desktop reads the same line."""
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
        phase = "Listening" if st.get("state") == "listening" else "Preparing"
        return f"● {phase} — {model} on {on}"
    cpu = st.get("cpu")
    extra = f" — {cpu}" if cpu and dev in ("cpu", "auto") else ""
    return f"● Stopped — {model} (device: {dev}{extra})"


class TrayIcon(QWidget):
    """The tray icon plus its click-shown popup.

    One widget (the popup, hidden until clicked) owns the
    ``QSystemTrayIcon`` and drives both from the 1 Hz status poll, so there
    is exactly one place the state lives.
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowFlags(
            Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)

        self._icon_idle, self._icon_active = _tray_icons()
        self._running: bool | None = None   # None = not polled yet

        # ---- popup layout: scope, one-line status, the three controls -----
        v = QVBoxLayout(self)
        v.setContentsMargins(10, 10, 10, 10)
        v.setSpacing(8)

        self.wave = _ScopeView()
        self.wave.setMinimumHeight(64)
        self.wave.setSource(QUrl.fromLocalFile(_QML))
        self.wave._fit()
        v.addWidget(self.wave)

        self.status_label = QLabel("● Stopped")
        self.status_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        v.addWidget(self.status_label)

        row = QHBoxLayout()
        row.setSpacing(6)

        def _btn(text: str, *args: str) -> QPushButton:
            b = QPushButton(self.tr(text))
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            b.clicked.connect(lambda *_a, a=args: self._run(*a))
            return b

        self.session_btn = _btn("Start", "toggle")
        self.monitor_btn = _btn("Monitor", "monitor", "--detach")
        self.settings_btn = _btn("Settings", "monitor", "--settings", "--detach")
        for b in (self.session_btn, self.monitor_btn, self.settings_btn):
            row.addWidget(b, 1)
        v.addLayout(row)
        self.resize(300, 200)

        # ---- the tray icon itself ------------------------------------------
        self.tray_icon = QSystemTrayIcon(self._icon_idle or QIcon(), self)
        self.tray_icon.setToolTip("type-as-you-speak")
        self.tray_icon.activated.connect(self._activated)
        self._build_menu()

        # 1 Hz: session state -> icon + status line. The applet polls at 2 s
        # and the settings bar at 1 s; the tray icon is the product's face on
        # these desktops, so it uses the bar's cadence.
        self._t_status = QTimer(self)
        self._t_status.setInterval(1000)
        self._t_status.timeout.connect(self._tick_status)
        self._t_status.start()
        # 33 ms: the live level ring — the same cadence and freshness gate
        # as the monitor's scope feed, so the two scopes move identically.
        self._t_wave = QTimer(self)
        self._t_wave.setInterval(33)
        self._t_wave.timeout.connect(self._tick_wave)
        self._t_wave.start()

        self._wave_samples: list[tuple[float, float]] = []
        self._wave_fresh = 0.0
        self._level_file = cli._state_dir() / "level.json"

    # ---- right-click menu (the applet's short contextual menu, plus Quit) --
    def _build_menu(self) -> None:
        m = QMenu(self)
        self.act_session = m.addAction(self.tr("Start dictation"))
        self.act_session.triggered.connect(lambda: self._run("toggle"))
        self.act_monitor = m.addAction(self.tr("Monitor"))
        self.act_monitor.triggered.connect(lambda: self._run("monitor", "--detach"))
        self.act_settings = m.addAction(self.tr("Settings"))
        self.act_settings.triggered.connect(lambda: self._run("monitor", "--settings", "--detach"))
        m.addSeparator()
        quit_action = m.addAction(self.tr("Quit tray icon"))
        quit_action.triggered.connect(lambda: QApplication.instance().quit())
        self.tray_icon.setContextMenu(m)

    # ---- one-shot commands (the applet's exact command set) ----------------
    def _run(self, *args: str) -> None:
        """A one-shot ``tays`` command (toggle / monitor), launched in its
        own session so the icon is never held open for the child."""
        subprocess.Popen(
            [sys.executable, "-m", "type_as_you_speak", *args],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            stdin=subprocess.DEVNULL, start_new_session=True,
            env=privacy.python_environment())

    # ---- popup show/hide ------------------------------------------------------
    def _activated(self, reason) -> None:
        # Trigger is the left click on every desktop; Context (right) is
        # handled by the context menu.
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self._toggle_popup()

    def _toggle_popup(self) -> None:
        if self.isVisible():
            self.hide()
            return
        pos = QCursor.pos()
        self.move(pos.x() - self.width() // 2, pos.y() + 10)
        self.show()

    def tray_available(self) -> bool:
        """True once the desktop has actually shown the icon (a desktop with
        no StatusNotifier host reports False — main() then says so and exits)."""
        return self.tray_icon.isVisible()

    # ---- the status poll: icon swap + status line -----------------------------
    def _status_json(self) -> dict:
        """One ``tays status --json`` call — the same contract the applet and
        the settings bar use (a fresh subprocess per poll)."""
        p = subprocess.run(
            [sys.executable, "-m", "type_as_you_speak", "status", "--json"],
            capture_output=True, text=True, timeout=10,
            env=privacy.python_environment())
        return json.loads(p.stdout)

    def _tick_status(self) -> None:
        try:
            st = self._status_json()
        except Exception:
            return                      # keep the last known state
        running = bool(st.get("running"))
        self.status_label.setText(_status_text(st))
        if running != self._running:    # swap the icon only on a state change
            self._running = running
            self.tray_icon.setIcon(self._icon_active if running else self._icon_idle)
            self.tray_icon.setToolTip(
                "type-as-you-speak — " + _status_text(st).lstrip("● ").strip())
            self.act_session.setText(
                self.tr("Stop dictation") if running else self.tr("Start dictation"))

    # ---- the level ring: identical to the monitor's scope feed ----------------
    def _push_wave(self, ts: float, level: float) -> None:
        root = self.wave.rootObject()
        if root is None:
            return
        self._wave_samples.append((float(ts), max(0.0, min(1.0, float(level)))))
        cutoff = time.time() - _WAVE_SECONDS
        while self._wave_samples and self._wave_samples[0][0] < cutoff:
            self._wave_samples.pop(0)
        self._wave_fresh = float(ts)
        animating = (time.time() - self._wave_fresh) < 1.0
        ring = [{"ts": t, "lvl": lvl} for t, lvl in self._wave_samples]
        root.setProperty("samples", ring)
        root.setProperty("animating", animating)

    def _tick_wave(self) -> None:
        try:
            if self._level_file.is_file():
                data = json.loads(self._level_file.read_text())
                ts = float(data.get("ts", 0))
                # Freshness gate: a live session writes this ~30x/sec, so a
                # sample <1 s old means it's running; a stale one (session
                # over) is ignored and the scope holds its last value.
                if time.time() - ts < 1.0:
                    self._push_wave(ts, float(data.get("level", 0.0)))
        except (OSError, ValueError, TypeError):
            pass


def main() -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    icon = TrayIcon()
    icon.tray_icon.show()
    if not icon.tray_available():
        print(
            "type-as-you-speak: no system tray is available on this desktop "
            "(no StatusNotifier host) — use `tays monitor` or bind `tays toggle`.",
            file=sys.stderr)
        icon.tray_icon.hide()
        return 1
    return app.exec()
