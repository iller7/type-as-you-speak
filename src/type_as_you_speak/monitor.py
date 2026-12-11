# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""The live monitor window (``tays monitor``).

A passive window that shows what the dictation engine is doing WITHOUT being
the typing target. The engine types into whatever window is focused (your
editor); this window simply MIRRORS the session by reading the files the
engine already writes, so it never needs — and never grabs — keyboard focus:

  * ``transcript.json`` — the committed text (drives the transcript pane)
  * ``level.json``      — the live voice level, ~30×/sec (drives the waveform)
  * ``live.json``       — running state + model/device (drives the status line)

``transcript.json`` and ``level.json`` persist after stop (only ``live.json``
is cleared), so the last transcript stays visible and Copyable after a session
ends, and the waveform freezes at its last value instead of resetting.

Requires the optional ``gui`` extra (PySide6); the core stays lean.
"""
import json
import subprocess
import sys
import time

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QApplication, QHBoxLayout, QLabel, QMainWindow, QPushButton,
    QPlainTextEdit, QVBoxLayout, QWidget,
)

from . import __version__
from . import cli
from . import privacy
from .config import load_config

# Waveform contrast: the raw level clusters in ~0.4–0.9 for speech, which read
# as a flat band (the "hard to differentiate" complaint). Stretch it so quiet
# speech sits near the baseline and loud speech runs the full height, giving
# clear peaks and troughs. Tunable in one place if you want it punchier.
_WAVE_FLOOR = 0.30
_WAVE_SPAN = 0.70
_WAVE_MAX = 120          # samples kept (~6 s at the 20 Hz poll)


def _wave_display(level: float) -> float:
    """Map a 0–1 level to 0–1 display height with the contrast stretch."""
    v = (level - _WAVE_FLOOR) / _WAVE_SPAN
    return max(0.0, min(1.0, v))


class Waveform(QWidget):
    """A scrolling oscilloscope: the rolling voice-level history drawn as
    centred vertical bars (newest on the right, oldest scrolling off the
    left). Passive — it only repaints when the level timer pushes a sample."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._history: list[float] = []
        self.setMinimumHeight(72)

    def push(self, level: float) -> None:
        self._history.append(max(0.0, min(1.0, float(level))))
        if len(self._history) > _WAVE_MAX:
            del self._history[:len(self._history) - _WAVE_MAX]
        self.update()

    def clear(self) -> None:
        self._history.clear()
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        mid = h / 2.0

        p.fillRect(self.rect(), QColor("#171a22"))        # dark scope face
        p.setPen(QPen(QColor("#39404f"), 1))
        p.drawLine(0, int(mid), w, int(mid))              # centre baseline

        n = len(self._history)
        if n >= 2:
            visible = min(n, max(2, w // 2))              # ≤ ~1 px per bar
            step = (w - 4) / (visible - 1) if visible > 1 else 0
            hist = self._history[-visible:]
            p.setPen(QPen(QColor("#39d3c3"), 2))          # voice = teal
            for i, lvl in enumerate(hist):
                x = 2 + i * step
                half = _wave_display(lvl) * (mid - 2.0)
                p.drawLine(int(x), int(mid - half), int(x), int(mid + half))
        p.end()


class MonitorWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(f"type-as-you-speak — monitor {__version__}")

        state_dir = cli._state_dir()
        self._level_file = state_dir / "level.json"
        self._transcript_file = state_dir / "transcript.json"
        self._live_file = state_dir / "live.json"
        self._last_text = ""

        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(8)

        self.status_label = QLabel("● —")
        root.addWidget(self.status_label)

        self.wave = Waveform()
        root.addWidget(self.wave, 2)

        self.transcript = QPlainTextEdit()
        self.transcript.setReadOnly(True)
        self.transcript.setPlaceholderText(
            "Start a session — the words you dictate appear here as they commit.")
        root.addWidget(self.transcript, 3)

        actions = QHBoxLayout()
        self.session_btn = QPushButton("Start")
        self.session_btn.clicked.connect(self._session_clicked)
        actions.addWidget(self.session_btn)

        self.copy_btn = QPushButton("Copy")
        self.copy_btn.clicked.connect(self._copy)
        self.pin_btn = QPushButton("Pin on top")
        self.pin_btn.setCheckable(True)
        self.pin_btn.toggled.connect(self._pin_toggled)
        actions.addStretch(1)
        actions.addWidget(self.copy_btn)
        actions.addWidget(self.pin_btn)
        root.addLayout(actions)

        self.resize(560, 440)

        # Fast: live voice level → the scope (only fresh samples, so a stopped
        # session freezes the last waveform instead of redrawing every tick).
        self._t_level = QTimer(self)
        self._t_level.setInterval(50)                       # 20 Hz
        self._t_level.timeout.connect(self._tick_level)
        self._t_level.start()
        # Medium: committed text → the transcript pane (updated only on change).
        self._t_text = QTimer(self)
        self._t_text.setInterval(500)
        self._t_text.timeout.connect(self._tick_text)
        self._t_text.start()
        # Slow: running state + model → the status line.
        self._t_status = QTimer(self)
        self._t_status.setInterval(1000)
        self._t_status.timeout.connect(self._refresh_status)
        self._t_status.start()

        self._refresh_status()
        self._tick_text()

    # ---- timers: read the engine's published state (no subprocess) ---------
    def _tick_level(self) -> None:
        try:
            if self._level_file.is_file():
                data = json.loads(self._level_file.read_text())
                # Freshness gate: a live session writes this ~30×/sec, so a
                # sample <1 s old means it's running; a stale one (session over)
                # is ignored and the scope holds its last value.
                if time.time() - float(data.get("ts", 0)) < 1.0:
                    self.wave.push(float(data.get("level", 0.0)))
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

    def _refresh_status(self) -> None:
        try:
            live = json.loads(self._live_file.read_text()) if self._live_file.is_file() else None
        except (OSError, ValueError):
            live = None
        if live is not None:
            word = "Listening" if live.get("state") == "listening" else "Preparing"
            model = live.get("model") or "?"
            device = live.get("device") or ""
            extra = f" on {device}" if device else ""
            self.status_label.setText(f"● {word} — {model}{extra}")
            self.session_btn.setText("Stop")
        else:
            self.status_label.setText(f"● Stopped — {load_config().get('model_name', '?')}")
            self.session_btn.setText("Start")

    # ---- actions -------------------------------------------------------------
    def _tays(self, *args: str) -> None:
        try:
            subprocess.run(
                [sys.executable, "-m", "type_as_you_speak", *args],
                capture_output=True, text=True, timeout=30,
                env=privacy.python_environment())
        except (subprocess.SubprocessError, OSError):
            pass

    def _session_clicked(self) -> None:
        self._tays("toggle")
        self._refresh_status()

    def _copy(self) -> None:
        text = self.transcript.toPlainText()
        if text:
            QApplication.clipboard().setText(text)
            self.statusBar().showMessage("Copied to clipboard", 2000)
        else:
            self.statusBar().showMessage("Nothing to copy yet", 2000)

    def _pin_toggled(self, on: bool) -> None:
        flags = self.windowFlags()
        if on:
            flags |= Qt.WindowType.WindowStaysOnTopHint
        else:
            flags &= ~Qt.WindowType.WindowStaysOnTopHint
        self.setWindowFlags(flags)
        self.show()

    def closeEvent(self, event) -> None:
        for t in (self._t_level, self._t_text, self._t_status):
            t.stop()
        super().closeEvent(event)


def main() -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    win = MonitorWindow()
    win.show()
    return app.exec()
