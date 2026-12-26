# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""The floating dictation pill (#452, mechanism B): a compact, frameless
window showing phase, the shared waveform and the full transcript (#651),
with Stop/Cancel while a session runs and a Copy button for the
transcript (#661). Since #647 it is its own
single-instance window — ``tays pill`` opens it, and starting a dictation
launches it whether or not the Monitor window is open, so it outlives the
Monitor and survives between dictations. It reads only the local state
files the engine already publishes (``live.json`` / ``level.json`` /
``transcript.json`` via the shared status reader) — strict-offline safe.

Wayland stacking stays the compositor's decision (#267): the pill never
claims to stay above other windows on Wayland. It snaps to a screen edge,
remembers its edge and offset in ``monitor.conf``, clicking its body
toggles dictation (like the tray), and it carries its own ✕ (right-click
also offers Quit): closing asks whether to hide the pill just this time
or turn it off until Settings brings it back (#660). Closing ends the
pill's process, so the next dictation respawns it (#659).

Requires the optional ``gui`` extra (PySide6); the core stays lean.
"""

from __future__ import annotations

import subprocess
import sys
import time

from PySide6.QtCore import (
    QObject,
    QPoint,
    QSettings,
    QThreadPool,
    QTimer,
    Qt,
    QUrl,
    Signal,
    Slot,
)
from PySide6.QtGui import QGuiApplication, QMouseEvent
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

import tomlkit

from . import cli, gui_wave, runtime, settings_store
from .config import user_config_path
from .gui_status import StatusReader
from .monitor_state import WaveHistory, read_level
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


def _close_choice_box(parent: QWidget | None) -> tuple[QMessageBox, list]:
    """#660: build (not show) the close prompt — the box plus its
    (button, choice) pairs, so tests can inspect the wording without
    entering a modal loop."""
    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Icon.Question)
    box.setWindowTitle(box.tr("Close the dictation pill"))
    box.setText(box.tr("Close the dictation pill?"))
    box.setInformativeText(
        box.tr(
            "Just this time hides the pill until the next dictation. "
            "Turn off stops it opening with dictations - to show it "
            'again, open Settings and turn on "Show the floating '
            'dictation pill".'
        )
    )
    once_btn = box.addButton(
        box.tr("Just this time"), QMessageBox.ButtonRole.AcceptRole
    )
    off_btn = box.addButton(box.tr("Turn off"), QMessageBox.ButtonRole.AcceptRole)
    cancel_btn = box.addButton(box.tr("Cancel"), QMessageBox.ButtonRole.RejectRole)
    box.setDefaultButton(cancel_btn)
    return box, [(once_btn, "once"), (off_btn, "always"), (cancel_btn, "")]


def _ask_close_choice(parent: QWidget | None) -> str:
    """#660: "once", "always", or "" when the user cancels — Escape and
    the default button both cancel, so a stray key never closes it."""
    box, choices = _close_choice_box(parent)
    box.exec()
    clicked = box.clickedButton()
    for button, choice in choices:
        if clicked is button:
            return choice
    return ""


def _persist_pill_off(parent: QWidget | None) -> None:
    """#660: "Turn off" writes pill_mode = false to the user config
    through the settings window's save path, keeping the file's comments
    and layout. A failed write warns and does not block the close: the
    pill then behaves as "just this time" and returns with the next
    dictation."""
    path = user_config_path()
    try:
        if path.is_file():
            doc = tomlkit.parse(path.read_text(encoding="utf-8"))
        else:
            doc = tomlkit.parse("pill_mode = false\n")
        doc["pill_mode"] = False
        settings_store.save_settings(
            [("config", path, tomlkit.dumps(doc))], path.parent
        )
    except Exception as exc:  # noqa: BLE001 - surfaced via a warning box
        box = QMessageBox(parent)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle(box.tr("Setting not saved"))
        box.setText(box.tr("Could not turn the pill off."))
        box.setInformativeText(
            box.tr(
                "The setting could not be saved, so the pill will open "
                "with the next dictation ({err}). To turn it off, open "
                'Settings and clear "Show the floating dictation '
                'pill".'
            ).format(err=exc)
        )
        box.exec()


class PillWindow(QMainWindow):
    """Frameless phase/waveform/transcript pill. Owns its status reader and
    action dispatch; the host (``cli.cmd_pill``, single-instance via the
    pill.pid lock) owns its lifetime."""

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
        self.setFixedSize(393, 168)
        self._action_in_flight = False
        self._last_status: dict | None = None
        self._last_text = ""

        central = QWidget(self)
        self.setCentralWidget(central)
        # #647: the pill is its own window — right-click on the body offers
        # Quit, the way the tray does. Closing it ends the process.
        central.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        central.customContextMenuRequested.connect(self._show_quit_menu)
        lay = QVBoxLayout(central)
        lay.setContentsMargins(10, 6, 8, 6)
        lay.setSpacing(6)

        # The phase row stays the drag handle (and click-to-toggle body);
        # the waveform and transcript below it are display-only (#651).
        # Spacing 6 (was 8) and the 393px width (was 340, #661): the ✕
        # (#660) and the Copy button (#661) have to fit the row's
        # minimums inside the fixed window.
        row = QHBoxLayout()
        row.setSpacing(6)
        self.grip = _GripLabel(central)
        self.grip.setText("● Idle")
        self.grip.setMinimumWidth(110)
        row.addWidget(self.grip)
        row.addStretch(1)

        self.stop_btn = QPushButton(self.tr("Stop"), central)
        self.stop_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.stop_btn.setEnabled(False)
        self.stop_btn.clicked.connect(lambda: self._run_action("toggle"))
        row.addWidget(self.stop_btn)

        self.cancel_btn = QPushButton(self.tr("Cancel"), central)
        self.cancel_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.clicked.connect(lambda: self._run_action("cancel"))
        row.addWidget(self.cancel_btn)

        # #661: the pill window takes no keyboard focus, so selection +
        # Ctrl-C can never work there — Copy is the keyboard-free path
        # to the transcript. Disabled while there is nothing to copy,
        # like Stop/Cancel.
        self.copy_btn = QToolButton(central)
        self.copy_btn.setText(self.tr("Copy"))
        self.copy_btn.setAutoRaise(True)
        self.copy_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.copy_btn.setEnabled(False)
        self.copy_btn.setAccessibleName(self.tr("Copy"))
        self.copy_btn.setToolTip(self.tr("Copy the transcript to the clipboard"))
        self.copy_btn.clicked.connect(self._copy_transcript)
        row.addWidget(self.copy_btn)

        # #660: the frameless pill carries its own ✕ — the help panel's
        # tool-button convention (auto-raise, no focus). Closing asks
        # first via _request_close.
        self.close_btn = QToolButton(central)
        self.close_btn.setText(self.tr("✕"))
        self.close_btn.setAutoRaise(True)
        self.close_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.close_btn.setAccessibleName(self.tr("Close"))
        self.close_btn.setToolTip(self.tr("Close the pill"))
        self.close_btn.clicked.connect(self._request_close)
        row.addWidget(self.close_btn)
        lay.addLayout(row)

        # The shared waveform (#651): the same scope the Monitor feeds, so
        # the pill and the Monitor cannot drift apart.
        self.wave = gui_wave.ScopeView(central)
        self.wave.setFixedHeight(44)
        self.wave.setSource(QUrl.fromLocalFile(gui_wave.wave_qml_path()))
        self.wave._fit()
        lay.addWidget(self.wave)

        # The full transcript (#651): every committed line, scrollable —
        # not the old grayed 48-char last line.
        self.transcript = QPlainTextEdit(central)
        self.transcript.setAccessibleName(self.tr("Transcript"))
        self.transcript.setReadOnly(True)
        self.transcript.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        lay.addWidget(self.transcript)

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

        # The waveform feed (#651): the pill renews its own meter lease, so
        # the engine keeps publishing levels while the pill is up.
        self._level_file = cli._state_dir() / "level.json"
        self._history = WaveHistory()
        self._next_meter_request = 0.0
        self._wave_timer = QTimer(self)
        self._wave_timer.setInterval(gui_wave.WAVE_ACTIVE_MS)
        self._wave_timer.timeout.connect(self._tick_wave)
        self._wave_timer.start()

        self._restore_position()

    # ---- status / text ---------------------------------------------------
    @Slot(object)
    def _show_status(self, st: dict | None) -> None:
        self._last_status = st
        running = bool(st and st.get("running"))
        state = (st or {}).get("state", "stopped")
        self.grip.setText("● " + PHASE_LABELS.get(state, "Idle"))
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
        # #661: Copy lives or dies with the transcript, every tick —
        # a new dictation can clear it to empty.
        self.copy_btn.setEnabled(bool(text))
        if text != self._last_text:
            self._last_text = text
            self.transcript.setPlainText(text)
            sb = self.transcript.verticalScrollBar()
            sb.setValue(sb.maximum())

    def _copy_transcript(self) -> None:
        """#661: the whole transcript to the clipboard — the same
        content the Monitor's Copy button puts there."""
        text = self.transcript.toPlainText()
        if text:
            QApplication.clipboard().setText(text)

    def _tick_wave(self) -> None:
        sample = read_level(self._level_file)
        if sample is None:
            gui_wave.freeze_wave(self.wave, self._history)
            interval = gui_wave.WAVE_IDLE_MS
        else:
            now = time.monotonic()
            if now >= self._next_meter_request:
                cli.system.request_meter(self._level_file.with_name("pill.meter"))
                self._next_meter_request = now + gui_wave.METER_RENEWAL_S
            gui_wave.push_wave(self.wave, self._history, *sample)
            interval = gui_wave.WAVE_ACTIVE_MS
        if self._wave_timer.interval() != interval:
            self._wave_timer.setInterval(interval)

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

    def _show_quit_menu(self, pos: QPoint) -> None:
        """#647: right-click Quit — the pill outlives dictations and the
        Monitor now, so it needs its own way out. #660: Quit takes the
        same close-choice path as the ✕. close() runs closeEvent (which
        persists the snapped position) and ends the process (#659)."""
        menu = QMenu(self)
        menu.addAction(self.tr("Quit")).triggered.connect(self._request_close)
        menu.exec(self.mapToGlobal(pos))

    def _request_close(self) -> None:
        """#660: every close path asks first — just this time, or off
        until the user turns the setting back on in Settings. Cancel
        keeps the pill open; an accepted close ends the process (#659)."""
        choice = _ask_close_choice(self)
        if choice == "once":
            self.close()
        elif choice == "always":
            _persist_pill_off(self)
            self.close()

    def closeEvent(self, event) -> None:  # noqa: N802
        self._timer.stop()
        self._text_timer.stop()
        self._wave_timer.stop()
        self._snap_and_save()
        super().closeEvent(event)
        # #659: a Qt::Tool window never triggers quitOnLastWindowClosed —
        # a close that only hid the window left the process (and its
        # pill.lock flock) alive, so the next dictation never respawned
        # the pill. End the event loop once the close is accepted: the
        # process exits, cmd_pill releases the lock in its finally, and
        # the next dictation opens the pill again.
        if event.isAccepted():
            app = QApplication.instance()
            if app is not None:
                app.quit()


def _on_wayland() -> bool:
    return QGuiApplication.platformName() == "wayland"


def main() -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    win = PillWindow()
    win.show()
    return app.exec()
