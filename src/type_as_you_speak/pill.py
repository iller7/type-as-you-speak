# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""The floating dictation pill (#452, mechanism B): a compact, frameless
Monitor-window companion showing phase, live level and the last committed
line, with Stop/Cancel while a session runs. It reads only the local state
files the engine already publishes (``live.json`` / ``level.json`` /
``transcript.json`` via the shared status reader) — strict-offline safe.

Wayland stacking stays the compositor's decision (#267): the pill never
claims to stay above other windows on Wayland. It snaps to a screen edge,
remembers its edge and offset in ``monitor.conf``, and clicking its body
toggles dictation, like the tray.

Requires the optional ``gui`` extra (PySide6); the core stays lean.
"""

from __future__ import annotations

import subprocess
import sys

from PySide6.QtCore import (
    QObject,
    QPoint,
    QSettings,
    QThreadPool,
    QTimer,
    Qt,
    Signal,
    Slot,
)
from PySide6.QtGui import QGuiApplication, QMouseEvent
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QProgressBar,
    QPushButton,
    QWidget,
)

from . import cli, runtime
from .config import user_config_path
from .gui_status import StatusReader
from .privacy import python_environment

# Phase words — one mapping, shared by every surface that shows phase.
PHASE_LABELS = {
    "stopped": "Idle",
    "preparing": "Preparing…",
    "ready": "Ready — speak now",
    "listening": "Listening",
    "processing": "Processing…",
}

_SNAP_PX = 24
_DEFAULT_EDGE = "top"


class _ActionDone(QObject):
    """Carrier for one toggle/cancel subprocess (#582 pattern)."""

    done = Signal(str, object)


class _GripLabel(QLabel):
    """The pill's body: drag to move, click (no drag) to toggle."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self._dragging: QPoint | None = None
        self._moved = False
        self.setMouseTracking(True)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._dragging = event.globalPosition().toPoint() - self.window().pos()
            self._moved = False
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self._dragging is not None:
            self._moved = True
            self.window().move(event.globalPosition().toPoint() - self._dragging)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self._dragging is not None and not self._moved:
            self.window()._toggle_requested()  # type: ignore[attr-defined]
        self._dragging = None
        super().mouseReleaseEvent(event)


class PillWindow(QMainWindow):
    """Frameless phase/level pill. Owns its status reader and action
    dispatch; the host (``monitor.main``) owns its lifetime."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.tr("Dictation pill"))
        flags = (
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        if not _on_wayland():
            # xdg-shell has no keep-above request; on X11 the hint works.
            flags |= Qt.WindowType.WindowStaysOnTopHint
        self.setWindowFlags(flags)
        self.setFixedSize(340, 64)
        self._action_in_flight = False
        self._last_status: dict | None = None

        central = QWidget(self)
        self.setCentralWidget(central)
        lay = QHBoxLayout(central)
        lay.setContentsMargins(10, 6, 8, 6)
        lay.setSpacing(8)

        self.grip = _GripLabel(central)
        self.grip.setText("● Idle")
        self.grip.setMinimumWidth(110)
        lay.addWidget(self.grip)

        self.level = QProgressBar(central)
        self.level.setRange(0, 100)
        self.level.setTextVisible(False)
        self.level.setFixedWidth(70)
        lay.addWidget(self.level)

        self.last_line = QLabel(central)
        self.last_line.setText("")
        self.last_line.setStyleSheet("color: palette(mid);")
        lay.addWidget(self.last_line, 1)

        self.stop_btn = QPushButton(self.tr("Stop"), central)
        self.stop_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.stop_btn.setEnabled(False)
        self.stop_btn.clicked.connect(lambda: self._run_action("toggle"))
        lay.addWidget(self.stop_btn)

        self.cancel_btn = QPushButton(self.tr("Cancel"), central)
        self.cancel_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.clicked.connect(lambda: self._run_action("cancel"))
        lay.addWidget(self.cancel_btn)

        self._reader = StatusReader(self)
        self._reader.updated.connect(self._show_status)
        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._reader.refresh)
        self._reader.refresh()
        self._timer.start()

        self._text_timer = QTimer(self)
        self._text_timer.setInterval(400)
        self._text_timer.timeout.connect(self._tick_text)
        self._text_timer.start()

        self._restore_position()

    # ---- status / text ---------------------------------------------------
    @Slot(object)
    def _show_status(self, st: dict | None) -> None:
        self._last_status = st
        running = bool(st and st.get("running"))
        state = (st or {}).get("state", "stopped")
        self.grip.setText("● " + PHASE_LABELS.get(state, "Idle"))
        level = st.get("level") if st else None
        self.level.setValue(int(round((level or 0.0) * 100)))
        busy = self._action_in_flight
        self.stop_btn.setEnabled(running and not busy)
        self.cancel_btn.setEnabled(running and not busy)
        self.stop_btn.setText(self.tr("Stop") if running else self.tr("Start"))

    def _tick_text(self) -> None:
        try:
            text = runtime._read_transcript(
                cli._state_dir() / "transcript.json"
            ).strip()
        except Exception:
            return
        last = text.splitlines()[-1] if text else ""
        if last != self.last_line.text():
            self.last_line.setText(last[:48])

    # ---- actions (off the UI thread, #582) -------------------------------
    def _toggle_requested(self) -> None:
        self._run_action("toggle")

    def _run_action(self, kind: str) -> None:
        if self._action_in_flight:
            return
        self._action_in_flight = True
        self.stop_btn.setEnabled(False)
        self.cancel_btn.setEnabled(False)
        carrier = _ActionDone(self)
        carrier.done.connect(self._action_done)

        def work() -> None:
            try:
                carrier.done.emit(
                    kind,
                    subprocess.run(
                        [sys.executable, "-m", "type_as_you_speak", kind],
                        capture_output=True,
                        text=True,
                        timeout=30,
                        env=python_environment(),
                    ),
                )
            except Exception as e:  # noqa: BLE001 - surfaced via status refresh
                carrier.done.emit(kind, e)

        QThreadPool.globalInstance().start(work)

    @Slot(str, object)
    def _action_done(self, kind: str, payload) -> None:
        self._action_in_flight = False
        self._reader.refresh(force=True)

    # ---- drag / snap / persist -------------------------------------------
    def _settings(self) -> QSettings:
        path = user_config_path().parent / "monitor.conf"
        return QSettings(str(path), QSettings.Format.IniFormat)

    def _restore_position(self) -> None:
        s = self._settings()
        edge = str(s.value("pill/edge", _DEFAULT_EDGE))
        offset = s.value("pill/offset", 80, int)
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            return
        area = screen.availableGeometry()
        if edge == "left":
            self.move(area.left(), area.top() + offset)
        elif edge == "right":
            self.move(area.right() - self.width(), area.top() + offset)
        elif edge == "bottom":
            self.move(area.left() + offset, area.bottom() - self.height())
        else:  # top
            self.move(area.left() + offset, area.top())

    def _snap_and_save(self) -> None:
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            return
        area = screen.availableGeometry()
        x, y = self.pos().x(), self.pos().y()
        edge, offset = _DEFAULT_EDGE, x - area.left()
        if y - area.top() <= _SNAP_PX:
            edge, offset = "top", x - area.left()
            self.move(x, area.top())
        elif area.bottom() - (y + self.height()) <= _SNAP_PX:
            edge, offset = "bottom", x - area.left()
            self.move(x, area.bottom() - self.height())
        elif x - area.left() <= _SNAP_PX:
            edge, offset = "left", y - area.top()
            self.move(area.left(), y)
        elif area.right() - (x + self.width()) <= _SNAP_PX:
            edge, offset = "right", y - area.top()
            self.move(area.right() - self.width(), y)
        s = self._settings()
        s.setValue("pill/edge", edge)
        s.setValue("pill/offset", offset)
        s.sync()

    def closeEvent(self, event) -> None:  # noqa: N802
        self._timer.stop()
        self._text_timer.stop()
        self._snap_and_save()
        super().closeEvent(event)


def _on_wayland() -> bool:
    return QGuiApplication.platformName() == "wayland"


def main() -> int:
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication(sys.argv)
    win = PillWindow()
    win.show()
    return app.exec()
