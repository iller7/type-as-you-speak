# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""The floating dictation pill (#452, mechanism B): a compact window in the
documentation illustration's card language (#671 — the shared
``gui_card.DictationCard`` the Monitor's Live tab renders from too), showing
phase, the shared waveform and the full transcript (#651). Since #682 it
carries the desktop's own window decorations — the title bar moves it (a
client-side drag cannot move a Wayland window) — and its action row mirrors
the Monitor's Live row: Copy, Start/Stop, Cancel, Clear. Since #647 it is
its own single-instance window — ``tays pill`` opens it, and starting a
dictation launches it whether or not the Monitor window is open, so it
outlives the Monitor and survives between dictations. It reads only the
local state files the engine already publishes (``live.json`` /
``level.json`` / ``transcript.json`` via the shared status reader) —
strict-offline safe. Since #828 a pill born on Qt's placeholder screen
(the compositor had no outputs — a lock or a hotplug) recovers itself
when a real screen arrives, instead of living on invisible while it
holds the single-instance lock.

Wayland stacking stays the compositor's decision (#267): the pill never
claims to stay above other windows on Wayland. It snaps to a screen edge
when closed and remembers the edge and offset in ``monitor.conf``;
double-clicking the waveform or the status line toggles dictation (#682),
and every close path — the decoration's ✕ included — asks whether to hide
the pill just this time or turn it off until Settings brings it back
(#660); right-click also offers Quit. Closing ends the pill's process, so
the next dictation respawns it (#659).

Requires the optional ``gui`` extra (PySide6); the core stays lean.
"""

from __future__ import annotations

import signal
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
from PySide6.QtGui import QGuiApplication, QScreen
from PySide6.QtWidgets import (
    QApplication,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

import tomlkit

from . import (
    gui_card,
    gui_system,
    gui_wave,
    session_log,
    settings_store,
    state_files,
    system,
)
from .config import monitor_conf_path, user_config_path
from .gui_status import StatusReader
from .gui_wave import PHASE_LABELS
from .monitor_state import SCOPE_MAX_AGE_S, WaveHistory, read_level
from .transcript_pane import TranscriptPane
from .privacy import python_environment

_SNAP_PX = 24
_DEFAULT_EDGE = "top"


class _ActionDone(QObject):
    """Carrier for one toggle/cancel subprocess (#582 pattern). Unparented
    like _Result (#1105): it outlives the closed pill until the worker
    finishes, so a late result lands nowhere instead of raising on a
    deleted source."""

    done = Signal(str, object)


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
    gui_wave.style_message_box(box)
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
    """Phase/waveform/transcript pill in a normally decorated window. Owns
    its status reader and action dispatch; the host (``cli.cmd_pill``,
    single-instance via the pill.pid lock) owns its lifetime."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.tr("Dictation pill"))
        # The decoration's icon is the package's app icon, the same copy
        # the Monitor and the Settings window set (#715) — without it the
        # desktop falls back to a theme icon of its own.
        icon = gui_system._icon()
        if icon:
            self.setWindowIcon(icon)
        # #682: a normally decorated window — the desktop's title bar moves
        # and closes it (no frameless hint, no Tool window). The pill still
        # takes no keyboard focus (#661: the copy control is the
        # keyboard-free path), and on X11 the keep-above hint works.
        flags = Qt.WindowType.WindowDoesNotAcceptFocus
        if not _on_wayland():
            # xdg-shell has no keep-above request; on X11 the hint works.
            flags |= Qt.WindowType.WindowStaysOnTopHint
        self.setWindowFlags(flags)
        # #671: the card's rounded corners show through the window.
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        # #676: a little wider and taller than the first cut, so the wave
        # band and the transcript box both get longer.
        self.setFixedSize(440, 300)
        self._action_in_flight = False
        self._last_status: dict | None = None
        # The tray's history-cache pattern (#807) turned on the config's
        # mtime (#1155): the appearance re-check re-reads the config only
        # when the file moves — a 1 Hz poll must not re-parse it every
        # tick. None mtime = no file; the first tick records it without
        # acting (the cache is already warm from startup).
        self._config_mtime: int | None = None
        # #682: the decoration's ✕ closes without a button behind it —
        # the confirmation flag decides whether closeEvent proceeds or
        # asks the close-choice question first.
        self._close_confirmed = False

        central = QWidget(self)
        self.setCentralWidget(central)
        # #647: the pill is its own window — right-click on the body offers
        # Quit, the way the tray does. Closing it ends the process.
        central.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        central.customContextMenuRequested.connect(self._show_quit_menu)
        lay = QVBoxLayout(central)
        lay.setContentsMargins(0, 0, 0, 0)

        # #671: the docs illustration's card — the same shared widget the
        # Monitor's Live tab renders from. #682: no faux top bar — the
        # window's native decoration carries the title and moves the
        # window; the display-only surfaces toggle on a double click.
        self.card = gui_card.DictationCard(central)
        lay.addWidget(self.card)
        self.phase_label = self.card.status  # the phase line (#651 wording)
        self.card.set_double_click_toggle(self._toggle_requested)
        self.card.wave.setMinimumHeight(84)

        # #682/#703: the action row mirrors the Monitor's Live row —
        # Copy and Clear lead; Cancel and Start/Stop sit at the row's
        # right end (Start/Stop rightmost), placed through gui_card's one
        # helper. DRY follow-up to #689: the row's glyphs and colours
        # ride gui_card's one table (style_action_button), the same
        # calls the Monitor's row makes — no inline glyph in the word any
        # more, and the two rows cannot drift. #661: the pill window takes
        # no keyboard focus, so selection + Ctrl-C can never work there —
        # the copy control is the keyboard-free path to the transcript.
        # Disabled while there is nothing to copy, like Clear.
        self.copy_btn = QPushButton(self.tr("Copy"))
        self.copy_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.copy_btn.setEnabled(False)
        self.copy_btn.setAccessibleName(self.tr("Copy"))
        self.copy_btn.setToolTip(self.tr("Copy the transcript to the clipboard"))
        self.copy_btn.clicked.connect(self._copy_transcript)
        self.card.actions.addWidget(self.copy_btn)

        # #682: Clear wipes the displayed transcript by hand, exactly like
        # the Monitor's — every surface reads the same state file, so the
        # panes clear together. Disabled while nothing is shown.
        self.clear_btn = QPushButton(self.tr("Clear"), self.card)
        self.clear_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.clear_btn.setEnabled(False)
        self.clear_btn.setToolTip(self.tr("Clear the displayed transcript"))
        self.clear_btn.clicked.connect(self._clear_transcript)
        self.card.actions.addWidget(self.clear_btn)

        self.stop_btn = QPushButton(self.tr("Stop"), self.card)
        self.stop_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.stop_btn.setEnabled(False)
        self.stop_btn.clicked.connect(lambda: self._run_action("toggle"))

        self.cancel_btn = QPushButton(self.tr("Cancel"), self.card)
        self.cancel_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.clicked.connect(lambda: self._run_action("cancel"))
        # #703: the session controls go through the shared placement
        # helper — the Live row's right-end placement, one call, so the
        # two rows cannot drift again.
        gui_card.place_session_controls_end(
            self.card.actions, self.cancel_btn, self.stop_btn
        )
        gui_wave.scheme_changed.connect(self._apply_row_chrome)
        self._apply_row_chrome()

        # The shared waveform (#651, restyled #671): the same scope the
        # Monitor feeds, so the pill and the Monitor cannot drift apart.
        # #676: no longer pinned to a fixed height — the taller window
        # lets the band breathe (the card's stretch leads the split).
        self.wave = self.card.wave
        self.wave.setSource(QUrl.fromLocalFile(gui_wave.wave_qml_path()))
        self.wave._fit()

        # The full transcript (#651): every committed line, scrollable —
        # not the old grayed 48-char last line.
        self.transcript = self.card.transcript
        self.transcript.setAccessibleName(self.tr("Transcript"))
        self.transcript.setFocusPolicy(Qt.FocusPolicy.NoFocus)

        # #699: the polling loop and the clear write are shared with the
        # Monitor's Live tab. The pill's Copy lives or dies with the
        # transcript (#661); Clear wipes the shared file (#673) — both ride
        # the same tick.
        self._transcript = TranscriptPane(
            self.transcript, [self.copy_btn, self.clear_btn]
        )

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
        self._level_file = state_files.level_file()
        self._history = WaveHistory()
        self._next_meter_request = 0.0
        self._wave_timer = QTimer(self)
        self._wave_timer.setInterval(gui_wave.WAVE_ACTIVE_MS)
        self._wave_timer.timeout.connect(self._tick_wave)
        self._wave_timer.start()

        self._restore_position()

        # #828: a pill shown while the compositor has no outputs (screen
        # lock, DRM hotplug) lands on Qt's placeholder screen — null
        # geometry — and never maps, yet the process lives on holding the
        # single-instance lock, so the Monitor's pill_up() check no-ops
        # and the pill never reappears. Remember the birth state and watch
        # the screens: a real one arriving repositions and re-shows the
        # stuck pill. A pill not born stuck is never touched, and nothing
        # here ever ends the process.
        self._born_on_placeholder = not _screen_is_real(QGuiApplication.primaryScreen())
        # The one-shot is window-owned: it dies with the window instead of
        # firing into a deleted object. Zero interval = the next
        # event-loop turn, by which the screen list has settled (the
        # placeholder leaves in the same burst as the real screen arrives).
        self._recover_timer = QTimer(self)
        self._recover_timer.setSingleShot(True)
        self._recover_timer.timeout.connect(self._recover_if_stuck)
        app = QGuiApplication.instance()
        if app is not None:
            # Instance-level connects: PySide6 class-level access returns
            # a bare Signal without .connect.
            app.screenAdded.connect(self._schedule_recovery)
            app.primaryScreenChanged.connect(self._schedule_recovery)

    # ---- status / text ---------------------------------------------------
    @Slot(object)
    def _show_status(self, st: dict | None) -> None:
        self._last_status = st
        self._refresh_appearance()
        running = bool(st and st.get("running"))
        state = (st or {}).get("state", "stopped")
        # #671: the privacy dot is the card's own label; the phase line
        # carries the words only.
        self.phase_label.setText(PHASE_LABELS.get(state, "Idle"))
        busy = self._action_in_flight
        # #703: Start is pressable while idle, exactly like the Live
        # tab's — the pill is a place to START dictation, not only to
        # watch it. An action in flight keeps it down: a second click
        # would race the child already running. Cancel stays down while
        # idle — there is no session to discard.
        self.stop_btn.setEnabled(not busy)
        self.cancel_btn.setEnabled(running and not busy)
        word = self.tr("Stop") if running else self.tr("Start")
        if self.stop_btn.text() != word:
            # #689's stance on the pill too: the glyph and its colour
            # follow the state switch (gui_card's one table).
            self.stop_btn.setText(word)
            self._apply_row_chrome()

    def _refresh_appearance(self) -> None:
        """#1155: the pill lives in its own process, so the settings save's
        emit never reaches it — the config's mtime decides when to re-read
        (the tray's #807 pattern), and a moved appearance restyles through
        the one bridge path (the card and the row are connected to it) plus
        the app palette for the native chrome — the same pair the settings
        save applies."""
        from .config import user_config_path

        try:
            mtime: int | None = user_config_path().stat().st_mtime_ns
        except OSError:
            mtime = None
        if mtime == self._config_mtime:
            return
        self._config_mtime = mtime
        if gui_wave.refresh_appearance():
            gui_wave.apply_app_palette()

    def _tick_text(self) -> None:
        # #661: Copy lives or dies with the transcript, every tick —
        # a new dictation can clear it to empty. #682: Clear with it.
        # #699: the loop itself is shared with the Monitor's Live tab.
        self._transcript.tick()

    def _clear_transcript(self) -> None:
        """#682: wipe the displayed transcript by hand, exactly like the
        Monitor's Clear — every live surface reads the same state file, so
        the panes clear together (#699: the write and the re-read are the
        shared pane's)."""
        self._transcript.clear()

    def _apply_row_chrome(self) -> None:
        """#671/#689 follow-up (DRY): the row's glyphs and colours ride
        gui_card's one table — the same calls the Monitor's Live row
        makes — so the two rows cannot drift. The scheme flip restyles
        the whole row live; the host keeps its own behaviour (NoFocus
        per #661, the tooltips, the disabled states)."""
        gui_card.style_action_button(self.copy_btn, "copy")
        gui_card.style_action_button(self.cancel_btn, "cancel")
        gui_card.style_action_button(self.clear_btn, "clear")
        kind = gui_card.session_kind(
            self.stop_btn.text(), self.tr("Stop"), self.tr("Start")
        )
        if kind is None:
            # #992: the unavailable Toggle keeps the register's chrome
            # (muted word, no glyph) — the same stance the shared bar
            # takes, so the two rows cannot drift.
            gui_card.style_unavailable_button(self.stop_btn)
        else:
            gui_card.style_action_button(self.stop_btn, kind)

    def _copy_transcript(self) -> None:
        """#661: the whole transcript to the clipboard — the same
        content the Monitor's Copy button puts there."""
        text = self.transcript.toPlainText()
        if text:
            QApplication.clipboard().setText(text)

    def _tick_wave(self) -> None:
        sample = read_level(self._level_file, max_age_s=SCOPE_MAX_AGE_S)
        if sample is None:
            gui_wave.freeze_wave(self.wave, self._history)
            interval = gui_wave.WAVE_IDLE_MS
        else:
            now = time.monotonic()
            if now >= self._next_meter_request:
                system.request_meter(state_files.meter_file("pill"))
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
        carrier = _ActionDone()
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
        return QSettings(str(monitor_conf_path()), QSettings.Format.IniFormat)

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
        # #834: on Wayland a client cannot position its own window (xdg-shell
        # has no arbitrary-placement request) and ``pos()`` reports wherever
        # the compositor happened to put the window — noise, not intent. There
        # is nothing honest to persist, so we do not: the pill is placed by the
        # compositor and pinned with compositor window rules instead.
        if _on_wayland():
            return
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

    # ---- placeholder-screen recovery (#828) --------------------------------
    def _schedule_recovery(self, *_args) -> None:
        """#828: a screen event only schedules the deferred pass — the
        screen list settles in the same burst (the placeholder leaves as
        the real screen arrives), and acting mid-emission would see half
        of it. The window-owned one-shot timer carries the delay."""
        self._recover_timer.start()

    def _recover_if_stuck(self) -> None:
        """#828: the recovery itself — a pill born on the placeholder
        screen repositions onto the real screen and shows itself, once.
        A pill not born stuck is left exactly as it is: occlusion is not
        invisibility, and the user's placement is theirs. Nothing here
        ever ends the process — a kill-watchdog would take out healthy
        occluded pills, while re-showing is the safe operation."""
        if not self._born_on_placeholder:
            return
        if not _screen_is_real(QGuiApplication.primaryScreen()):
            return  # still no real output: nowhere to show
        self._restore_position()
        self.show()
        self.raise_()
        self._born_on_placeholder = False

    def _show_quit_menu(self, pos: QPoint) -> None:
        """#647: right-click Quit — the pill outlives dictations and the
        Monitor now, so it needs its own way out. #660/#682: Quit takes the
        same close-choice path as the decoration's ✕ (close() routes
        through closeEvent's confirmation). An accepted close persists the
        snapped position and ends the process (#659)."""
        menu = QMenu(self)
        menu.addAction(self.tr("Quit")).triggered.connect(self.close)
        menu.exec(self.mapToGlobal(pos))

    def closeEvent(self, event) -> None:  # noqa: N802
        # #660/#682: every close path asks first — just this time, or off
        # until the user turns the setting back on in Settings. The native
        # decoration's ✕ lands here too (a close request carries no button
        # behind it): Cancel keeps the pill open; an accepted close ends
        # the process (#659).
        if not self._close_confirmed:
            choice = _ask_close_choice(self)
            if choice in ("once", "always"):
                if choice == "always":
                    _persist_pill_off(self)
                self._close_confirmed = True
            else:
                event.ignore()
                return
        self._timer.stop()
        self._text_timer.stop()
        self._wave_timer.stop()
        self._snap_and_save()
        super().closeEvent(event)
        # #659: end the event loop once the close is accepted: the
        # process exits, cmd_pill releases the lock in its finally, and
        # the next dictation opens the pill again.
        if event.isAccepted():
            app = QApplication.instance()
            if app is not None:
                app.quit()
            # #1143: teardown has begun — restore the default disposition
            # so a late SIGTERM landing during interpreter shutdown cannot
            # reach the handler that closes this window.
            signal.signal(signal.SIGTERM, signal.SIG_DFL)


def _on_wayland() -> bool:
    return QGuiApplication.platformName() == "wayland"


def _screen_is_real(screen: QScreen | None) -> bool:
    """#828: Qt's placeholder screen — created when the compositor has no
    outputs — has null geometry (qtbase's QPlatformPlaceholderScreen),
    and isPlaceholder() is not public API; a real screen always reports
    a valid geometry, so geometry is the reliable test."""
    return screen is not None and screen.geometry().isValid()


def _hide_on_signal(win: PillWindow) -> None:
    """#686: "Hide Pill" from another surface (the Monitor's Live row)
    ends this process with SIGTERM (lifecycle.stop_pill). The handler
    closes through the normal close path — the button is the explicit
    choice, so no confirmation — and closeEvent still saves the position
    on the way out. The engine installs its stop handlers the same way.
    A signal can land while teardown is already in progress (#1143): the
    closure holds the Python wrapper, not a liveness guarantee, so the
    handler checks the C++ object is still alive and stays quiet when it
    is not — closing a deleted window raised inside shiboken."""
    try:
        from shiboken6 import isValid
    except ImportError:  # pragma: no cover - gui extra not installed
        isValid = None
    if isValid is not None and not isValid(win):
        return
    win._close_confirmed = True
    win.close()


def main() -> int:
    # #964: Qt's category messages ride the log family like the tray's.
    session_log.install_qt_message_handler()
    app = QApplication.instance() or QApplication(sys.argv)
    gui_wave.install_app_identity(app)
    gui_wave.apply_app_palette()
    win = PillWindow()
    win.show()
    # #686: the Monitor's Hide Pill button signals this process — close
    # gracefully rather than die on the default disposition, which would
    # skip the position save.
    signal.signal(signal.SIGTERM, lambda *_a: _hide_on_signal(win))
    return app.exec()
