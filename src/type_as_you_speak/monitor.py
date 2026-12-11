# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""The main window (``tays monitor``): a shared bar above three tabs.

Layout (one window, no duplication):

  ┌─────────────────────────────────────────────────────────────┐
  │ [shared bar]  ● Listening — small.en on RTX 5090   [Start]   │  <- the
  ├─────────────────────────────────────────────────────────────┤   settings'
  │  Monitor    Settings    About                                 │   status line
  │  ┌─────────────────────────────────────────────────────────┐ │   + Start/Stop,
  │  │ (tab content)                                            │ │   shared by
  │  │  Monitor  : waveform + transcript + Copy + Pin           │ │   every tab —
  │  │  Settings : General / Corrections / Advanced + Save      │ │   any future
  │  │  About    : version, license, links                      │ │   tab inherits
  │  └─────────────────────────────────────────────────────────┘ │
  └─────────────────────────────────────────────────────────────┘

The shared bar and the Settings tab are the SAME ``gui_settings.SettingsWindow``
(one embedded instance drives both), and the About tab is the same
``AboutView`` the standalone ``tays gui`` window uses — so there is one
implementation of the status line, the Start/Stop, and the About content, not
a copy per tab.

Passive — it is NOT the typing target. The engine types into whatever window is
focused; this window only MIRRORS the session by reading the files the engine
already writes:
  * ``transcript.json`` — the committed text (drives the transcript pane)
  * ``level.json``      — the live voice level, ~30×/sec (drives the waveform)
``transcript.json`` and ``level.json`` persist after stop, so the last
transcript stays Copyable and the waveform holds its last value.

Requires the optional ``gui`` extra (PySide6); the core stays lean.
"""
import json
import time

from PySide6.QtCore import QPointF, Qt, QTimer
from PySide6.QtGui import QBrush, QColor, QLinearGradient, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (
    QApplication, QHBoxLayout, QMainWindow, QPushButton, QPlainTextEdit,
    QTabWidget, QVBoxLayout, QWidget,
)

from . import __version__
from . import cli
from . import gui_settings

# ---- waveform look & feel ----------------------------------------------------
_WAVE_SECONDS = 6.0        # how many seconds of history are shown
# The raw level clusters in ~0.4–0.9 for speech, which reads as a flat band.
# Stretch it so quiet speech sits near the baseline and loud speech runs the
# full height — clear peaks and troughs instead of a uniform strip.
_WAVE_FLOOR = 0.30
_WAVE_SPAN = 0.70
_WAVE_MAX = 400            # sample cap (well above 6 s at ~30–40 Hz)

# Two-tone "glow": bright teal at the loud extremes, steel blue where it is
# quiet, symmetric around the centre line (so the amplitude reads as colour).
_WAVE_BRIGHT = QColor("#7ff5ea")
_WAVE_MID = QColor("#1b4b6b")
_WAVE_EDGE = QColor("#bffbf5")
_WAVE_FACE = QColor("#10141c")
_WAVE_AXIS = QColor("#2a3342")


def _wave_display(level: float) -> float:
    """Map a 0–1 level to 0–1 display height with the contrast stretch."""
    v = (level - _WAVE_FLOOR) / _WAVE_SPAN
    return max(0.0, min(1.0, v))


class Waveform(QWidget):
    """A scrolling oscilloscope of voice level.

    Samples are stored by TIMESTAMP and plotted at ``x = right − (now − ts) ·
    px/sec``. That is what makes it scroll smoothly: every repaint re-positions
    the whole trace against the current time, so it glides left at a constant
    real-time rate instead of jumping a bar per sample (the old stutter)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._samples: list[tuple[float, float]] = []
        self._last_fresh = 0.0
        self.setMinimumHeight(72)

    def push(self, ts: float, level: float) -> None:
        self._samples.append((float(ts), max(0.0, min(1.0, float(level)))))
        self._last_fresh = float(ts)
        if len(self._samples) > _WAVE_MAX:
            del self._samples[:len(self._samples) - _WAVE_MAX]
        cutoff = time.time() - _WAVE_SECONDS
        while self._samples and self._samples[0][0] < cutoff:
            self._samples.pop(0)

    def active(self) -> bool:
        """True while a live session is pushing fresh samples (<1 s old)."""
        return self._last_fresh > 0 and (time.time() - self._last_fresh) < 1.0

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        mid = h / 2.0

        p.fillRect(self.rect(), _WAVE_FACE)
        p.setPen(QPen(_WAVE_AXIS, 1))
        p.drawLine(0, int(round(mid)), w, int(round(mid)))   # centre line

        now = time.time()
        px_per_sec = w / _WAVE_SECONDS
        pts = []
        for ts, lvl in self._samples:
            x = w - (now - ts) * px_per_sec
            if x < -1.0:
                continue
            yoff = _wave_display(lvl) * (mid - 2.0)
            pts.append((x, mid - yoff, x, mid + yoff))
        if len(pts) >= 2:
            poly = QPolygonF()
            for x, yt, xb, yb in pts:
                poly.append(QPointF(x, yt))
            for x, yt, xb, yb in reversed(pts):
                poly.append(QPointF(xb, yb))

            grad = QLinearGradient(0.0, 0.0, 0.0, float(h))
            grad.setColorAt(0.0, _WAVE_BRIGHT)
            grad.setColorAt(0.5, _WAVE_MID)
            grad.setColorAt(1.0, _WAVE_BRIGHT)
            p.setBrush(QBrush(grad))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawPolygon(poly)

            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(_WAVE_EDGE, 1.5))
            top = [QPointF(x, yt) for x, yt, xb, yb in pts]
            bot = [QPointF(x, yb) for x, yt, xb, yb in pts]
            p.drawPolyline(QPolygonF(top))
            p.drawPolyline(QPolygonF(bot))
        p.end()


class MonitorWindow(QMainWindow):
    def __init__(self, initial_tab: int = 0) -> None:
        super().__init__()
        self.setWindowTitle(f"type-as-you-speak {__version__}")
        icon = self._icon()
        if icon:
            self.setWindowIcon(icon)

        state_dir = cli._state_dir()
        self._level_file = state_dir / "level.json"
        self._transcript_file = state_dir / "transcript.json"
        self._req_file = state_dir / "window.request"
        self._last_req = None
        self._last_text = ""

        # One embedded settings window, reused twice (no duplication):
        #   * it is the SETTINGS tab (General / Corrections / Advanced + Save);
        #   * it DRIVES the shared bar (its _tays/_status_line are what the
        #     Start/Stop and the live status line call).
        self._settings = gui_settings.SettingsWindow(embedded=True)
        self._settings.setWindowFlags(Qt.WindowType.Widget)

        # Shared bar (status line + Start/Stop) above every tab — the same
        # implementation the standalone settings window uses.
        self._status = gui_settings.StatusPanel(self._settings, self)

        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.addWidget(self._status)
        self._status.sessionFeedback.connect(self.statusBar().showMessage)

        self.tabs = QTabWidget()
        root.addWidget(self.tabs, 1)
        self.tabs.addTab(self._build_monitor_tab(), self.tr("Monitor"))   # 0
        self.tabs.addTab(self._settings, self.tr("Settings"))            # 1
        self.tabs.addTab(gui_settings.AboutView(self), self.tr("About"))  # 2
        self.tabs.setCurrentIndex(initial_tab)

        self.resize(620, 480)

        # Fast: live voice level -> the scope (33 Hz). Only fresh samples are
        # pushed, so a stopped session freezes the last trace, not resets it.
        self._t_wave = QTimer(self)
        self._t_wave.setInterval(33)
        self._t_wave.timeout.connect(self._tick_wave)
        self._t_wave.start()
        # Medium: committed text -> the transcript pane (updated on change).
        self._t_text = QTimer(self)
        self._t_text.setInterval(400)
        self._t_text.timeout.connect(self._tick_text)
        self._t_text.start()
        # Slow: a "switch tab" request from a second launch (e.g. the applet).
        self._t_req = QTimer(self)
        self._t_req.setInterval(1000)
        self._t_req.timeout.connect(self._poll_request)
        self._t_req.start()

        self._tick_text()

    def _icon(self):
        try:
            from . import gui_system
            return gui_system._icon()
        except Exception:
            return None

    def _build_monitor_tab(self) -> QWidget:
        w = QWidget()
        root = QVBoxLayout(w)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(8)

        self.wave = Waveform()
        root.addWidget(self.wave, 2)

        self.transcript = QPlainTextEdit()
        self.transcript.setReadOnly(True)
        self.transcript.setPlaceholderText(
            "Start a session — the words you dictate appear here as they commit.")
        root.addWidget(self.transcript, 3)

        # No Start/Stop here: the shared bar above the tabs owns it.
        actions = QHBoxLayout()
        actions.addStretch(1)
        self.copy_btn = QPushButton(self.tr("Copy"))
        self.copy_btn.clicked.connect(self._copy)
        self.pin_btn = QPushButton(self.tr("Pin on top"))
        self.pin_btn.setCheckable(True)
        self.pin_btn.toggled.connect(self._pin_toggled)
        actions.addWidget(self.copy_btn)
        actions.addWidget(self.pin_btn)
        root.addLayout(actions)
        return w

    # ---- timers: read the engine's published state (no subprocess) ---------
    def _tick_wave(self) -> None:
        try:
            if self._level_file.is_file():
                data = json.loads(self._level_file.read_text())
                ts = float(data.get("ts", 0))
                # Freshness gate: a live session writes this ~30x/sec, so a
                # sample <1 s old means it's running; a stale one (session over)
                # is ignored and the scope holds its last value.
                if time.time() - ts < 1.0:
                    self.wave.push(ts, float(data.get("level", 0.0)))
                    self.wave.update()
        except (OSError, ValueError, TypeError):
            pass

    def _tick_text(self) -> None:
        try:
            if self._transcript_file.is_file():
                text = str(json.loads(self._transcript_file.read_text()).get("text", ""))
                if text != self._last_text:
                    self._last_text = text
                    self.transcript.setPlainText(text)
                    sb = self.transcript.verticalScrollBar()
                    sb.setValue(sb.maximum())               # keep newest in view
        except (OSError, ValueError, TypeError):
            pass

    def _poll_request(self) -> None:
        """A second launch (e.g. the applet) writes the tab it wants; apply it
        and bring this window forward, then consume it."""
        try:
            if self._req_file.is_file():
                content = self._req_file.read_text().strip()
                if content and content != self._last_req:
                    self._last_req = content
                    tab = content.split(":", 1)[0]
                    index = {"monitor": 0, "settings": 1, "about": 2}.get(tab, 0)
                    self.tabs.setCurrentIndex(index)
                    self.raise_()
                    self.activateWindow()
                try:
                    self._req_file.unlink()
                except OSError:
                    pass
        except OSError:
            pass

    # ---- actions -------------------------------------------------------------
    def _copy(self) -> None:
        text = self.transcript.toPlainText()
        if text:
            QApplication.clipboard().setText(text)
            self.statusBar().showMessage(self.tr("Copied to clipboard"), 2000)
        else:
            self.statusBar().showMessage(self.tr("Nothing to copy yet"), 2000)

    def _pin_toggled(self, on: bool) -> None:
        flags = self.windowFlags()
        if on:
            flags |= Qt.WindowType.WindowStaysOnTopHint
        else:
            flags &= ~Qt.WindowType.WindowStaysOnTopHint
        self.setWindowFlags(flags)
        self.show()

    def closeEvent(self, event) -> None:
        for t in (self._t_wave, self._t_text, self._t_req):
            t.stop()
        self._status.stop()                      # shared bar's status timer
        # Clean up the embedded settings window (any in-flight download) — we
        # own its lifetime here.
        try:
            self._settings._timer.stop()
            if self._settings._download is not None:
                self._settings._download.shutdown()
        except Exception:
            pass
        super().closeEvent(event)


def main(initial_tab: int = 0) -> int:
    app = QApplication.instance() or QApplication(sys_argv())
    win = MonitorWindow(initial_tab)
    win.show()
    return app.exec()


def sys_argv() -> list[str]:
    import sys
    return sys.argv
