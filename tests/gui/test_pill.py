"""The floating dictation pill (#452): phase, the shared waveform and the
full transcript (#651), off-UI-thread actions, edge snap and position
persistence."""

import json
import subprocess
import threading
import time

import pytest
from PySide6.QtCore import QEvent, QPoint, QTimer, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication

from conftest import wait_until
from type_as_you_speak import cli, gui_wave


@pytest.fixture
def pill(idle_status, monkeypatch, tmp_path, destroy_window):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    monkeypatch.delenv("DICTATE_STRICT_OFFLINE", raising=False)
    QApplication.instance() or QApplication([])
    from type_as_you_speak import pill as pill_module

    win = pill_module.PillWindow()
    win.show()
    yield win
    win.close()
    destroy_window(win)


def test_pill_starts_idle_and_disabled(pill):
    # #671: the phase words live on the card's status line; the privacy
    # dot is the card's own label, so the text carries words only.
    assert pill.grip.text() == "Idle"
    assert not pill.stop_btn.isEnabled()
    assert not pill.cancel_btn.isEnabled()
    # #651: the shared waveform replaced the level bar.
    assert isinstance(pill.wave, gui_wave.ScopeView)
    assert pill.transcript.toPlainText() == ""


def test_pill_shows_processing_phase(pill):
    pill._show_status({"running": True, "state": "processing"})
    assert pill.grip.text() == "Processing…"
    assert pill.stop_btn.isEnabled()
    assert pill.cancel_btn.isEnabled()
    assert pill.stop_btn.text() == "Stop"
    pill._show_status({"running": True, "state": "listening"})
    assert pill.grip.text() == "Listening"


def test_pill_shows_the_ready_phase_before_speech(pill):
    # #649: model loaded and waiting — the pill says so before the user
    # talks, so "Preparing…" is never the last word on a slow first load.
    pill._show_status({"running": True, "state": "ready"})
    assert pill.grip.text() == "Ready — speak now"
    assert pill.stop_btn.isEnabled()


class _FakeScopeRoot:
    """Records what the host writes into the shared scope, the way the QML
    root object does for ``setProperty`` (same stand-in as the Monitor's)."""

    def __init__(self) -> None:
        self.props: dict = {}
        self.set_calls: list = []

    def setProperty(self, name, value) -> None:
        self.set_calls.append(name)
        self.props[name] = value


class _FakeWave:
    """A stand-in for ``gui_wave.ScopeView`` whose ``rootObject()`` records
    writes, so the pill's feed wiring is tested without QML load timing."""

    def __init__(self) -> None:
        self.root = _FakeScopeRoot()

    def rootObject(self):
        return self.root


# ---- the shared waveform (#651) ----------------------------------------------


def test_pill_wave_feeds_the_shared_scope(pill, monkeypatch):
    # The wave tick reads level.json and writes the same samples/animating
    # contract into the scope that the Monitor feeds.
    fake = _FakeWave()
    monkeypatch.setattr(pill, "wave", fake)
    pill._level_file.parent.mkdir(parents=True, exist_ok=True)
    pill._level_file.write_text(
        json.dumps({"level": 0.5, "ts": time.time()}), encoding="utf-8"
    )
    pill._tick_wave()
    ring = fake.root.props["samples"]
    assert len(ring) == 1
    assert ring[0]["lvl"] == 0.5
    assert fake.root.props["animating"] is True


def test_pill_wave_renews_its_own_meter_lease(pill):
    # #651: the pill keeps the engine publishing levels while its waveform
    # is up — with its own viewer marker, not the Monitor's.
    pill._level_file.parent.mkdir(parents=True, exist_ok=True)
    pill._level_file.write_text(
        json.dumps({"level": 0.25, "ts": time.time()}), encoding="utf-8"
    )
    pill._tick_wave()
    assert pill._level_file.with_name("pill.meter").is_file()
    assert not pill._level_file.with_name("monitor.meter").exists()


def test_pill_wave_freezes_when_the_level_goes_stale(pill, monkeypatch):
    fake = _FakeWave()
    monkeypatch.setattr(pill, "wave", fake)
    pill._level_file.parent.mkdir(parents=True, exist_ok=True)
    pill._level_file.write_text(
        json.dumps({"level": 0.5, "ts": time.time()}), encoding="utf-8"
    )
    pill._tick_wave()
    assert fake.root.props["animating"] is True
    # The session stopped: level.json ages past the freshness window.
    pill._level_file.write_text(
        json.dumps({"level": 0.0, "ts": time.time() - 5.0}), encoding="utf-8"
    )
    pill._tick_wave()
    assert fake.root.props["animating"] is False


def test_pill_action_runs_off_the_ui_thread(pill, monkeypatch):
    pill._show_status({"running": True, "state": "listening", "level": None})
    idents = []

    def fake_run(*args, **kwargs):
        idents.append(threading.get_ident())
        return subprocess.CompletedProcess(args, 0, "stopped\n")

    monkeypatch.setattr("type_as_you_speak.pill.subprocess.run", fake_run)
    pill.stop_btn.click()
    wait_until(lambda: not pill._action_in_flight)
    assert idents and idents[0] != threading.get_ident()


def test_pill_snaps_to_the_nearest_edge_and_persists(pill, monkeypatch, tmp_path):
    screen = QApplication.primaryScreen()
    area = screen.availableGeometry()
    pill.move(area.left() + 8, area.top() + 8)
    pill._snap_and_save()
    assert pill.pos().y() == area.top()
    assert pill.pos().x() == area.left() + 8
    from PySide6.QtCore import QSettings

    from type_as_you_speak.config import user_config_path

    s = QSettings(
        str(user_config_path().parent / "monitor.conf"), QSettings.Format.IniFormat
    )
    assert s.value("pill/edge") == "top"
    assert s.value("pill/offset", type=int) == 8


def test_pill_quit_menu_closes_the_window(pill, monkeypatch):
    # #647: the pill is its own process now — right-click on the body
    # offers Quit, the way the tray does. Closing the window is what ends
    # the process (and persists the snapped position). #660: Quit asks
    # the close choice like the ✕ does — "once" closes it.
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtWidgets import QMenu

    from type_as_you_speak import pill as pill_module

    class _RecordingMenu(QMenu):
        """The real menu with an inert exec: QMenu.exec opens a modal
        event loop, which a test must never enter. A Python subclass
        overrides it reliably — patching the shiboken type's exec does
        not intercept instance calls."""

        last = None
        execed = False

        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            _RecordingMenu.last = self

        def exec(self, *args, **kwargs):
            _RecordingMenu.execed = True
            return None

    monkeypatch.setattr(pill_module, "QMenu", _RecordingMenu)
    asked: list = []
    monkeypatch.setattr(
        pill_module, "_ask_close_choice", lambda parent: asked.append(parent) or "once"
    )
    central = pill.centralWidget()
    assert central.contextMenuPolicy() == Qt.ContextMenuPolicy.CustomContextMenu
    central.customContextMenuRequested.emit(QPoint(5, 5))
    assert _RecordingMenu.execed, "right-click did not open the quit menu"
    actions = _RecordingMenu.last.actions()
    assert len(actions) == 1
    assert "Quit" in actions[0].text()
    assert pill.isVisible()
    actions[0].trigger()
    assert asked == [pill]
    assert not pill.isVisible()


def test_close_button_asks_before_closing(pill, monkeypatch):
    # #660: the frameless pill carries its own ✕ — the same tool-button
    # convention as the help panel. Activating it prompts (just this
    # time / turn off / cancel); "once" closes the pill.
    from type_as_you_speak import pill as pill_module

    asked: list = []
    monkeypatch.setattr(
        pill_module, "_ask_close_choice", lambda parent: asked.append(parent) or "once"
    )
    assert pill.close_btn.text() == "✕"
    assert pill.close_btn.isEnabled()
    assert pill.close_btn.accessibleName() == "Close"
    pill.close_btn.click()
    assert asked == [pill]
    assert not pill.isVisible()


def test_turn_off_persists_pill_mode_false(pill, monkeypatch, tmp_path):
    # #660: "Turn off" writes pill_mode = false through the settings
    # window's save path — the file's comments and other keys survive.
    from type_as_you_speak import pill as pill_module
    from type_as_you_speak.config import user_config_path

    config_path = user_config_path()
    config_path.parent.mkdir(parents=True, exist_ok=True)
    config_path.write_text(
        '# my dictation setup\npill_mode = true\nmodel = "small"\n',
        encoding="utf-8",
    )
    monkeypatch.setattr(pill_module, "_ask_close_choice", lambda parent: "always")
    pill.close_btn.click()
    text = config_path.read_text(encoding="utf-8")
    assert "# my dictation setup" in text
    assert 'model = "small"' in text
    assert "pill_mode = false" in text
    assert not pill.isVisible()


def test_cancel_keeps_the_pill_open(pill, monkeypatch):
    # #660: cancel keeps the pill exactly as it was.
    from type_as_you_speak import pill as pill_module

    monkeypatch.setattr(pill_module, "_ask_close_choice", lambda parent: "")
    pill.close_btn.click()
    assert pill.isVisible()


def test_close_prompt_points_to_settings():
    # #660: the prompt must carry the way back — the exact Settings
    # checkbox label — and default to keeping the pill open.
    from PySide6.QtWidgets import QMessageBox

    from type_as_you_speak import pill as pill_module

    box, choices = pill_module._close_choice_box(None)
    text = box.informativeText()
    assert "Settings" in text
    assert "Show the floating dictation pill" in text
    assert [(button.text(), choice) for button, choice in choices] == [
        ("Just this time", "once"),
        ("Turn off", "always"),
        ("Cancel", ""),
    ]
    cancel = choices[-1][0]
    assert box.defaultButton() is cancel
    assert box.buttonRole(cancel) == QMessageBox.ButtonRole.RejectRole


def test_copy_button_copies_the_full_transcript(pill, monkeypatch, tmp_path):
    # #661: the pill window takes no keyboard focus, so select-all +
    # Ctrl-C can never work there — the Copy button is the
    # keyboard-free path, and it copies the whole transcript.
    app = QApplication.instance()
    monkeypatch.setattr(cli, "_state_dir", lambda: tmp_path)
    text = "first line\n" + "word " * 30 + "\nlast line"
    (tmp_path / "transcript.json").write_text(
        json.dumps({"text": text}), encoding="utf-8"
    )
    assert not pill.copy_btn.isEnabled(), "Copy must start disabled"
    pill._tick_text()
    assert pill.copy_btn.isEnabled()
    pill.copy_btn.click()
    assert app.clipboard().text() == text


def test_copy_button_stays_disabled_when_empty(pill, monkeypatch, tmp_path):
    # #661: no transcript text — no copy control to press.
    monkeypatch.setattr(cli, "_state_dir", lambda: tmp_path)
    (tmp_path / "transcript.json").write_text(
        json.dumps({"text": ""}), encoding="utf-8"
    )
    pill._tick_text()
    assert not pill.copy_btn.isEnabled()


def test_pill_shows_the_full_transcript(pill, monkeypatch, tmp_path):
    # #651: the entire transcript in the pane — not a grayed 48-char last line.
    monkeypatch.setattr(cli, "_state_dir", lambda: tmp_path)
    long_line = "word " * 30  # 150 chars — past the old 48-char cut
    text = f"first line\n{long_line}\nlast line"
    (tmp_path / "transcript.json").write_text(
        json.dumps({"text": text}), encoding="utf-8"
    )
    pill._tick_text()
    assert pill.transcript.toPlainText() == text
    # Newest text stays in view, like the Monitor pane.
    sb = pill.transcript.verticalScrollBar()
    assert sb.value() == sb.maximum()


def test_close_ends_the_event_loop(pill):
    """#659: a Qt::Tool window never triggers quitOnLastWindowClosed —
    close() alone hid the window while the process (and its pill.lock
    flock) stayed alive, so the next dictation never respawned the pill.
    Closing must end the event loop, and with it the process. The
    watchdog stands in for a hang: if the loop only ends on the watchdog,
    the close did not end it and the test fails instead of hanging."""
    app = QApplication.instance()
    expired: list[bool] = []

    def watchdog_fired() -> None:
        expired.append(True)
        app.quit()

    watchdog = QTimer()
    watchdog.setSingleShot(True)
    watchdog.timeout.connect(watchdog_fired)
    watchdog.start(3000)
    QTimer.singleShot(0, pill.close)
    app.exec()
    watchdog.stop()
    assert not expired, "close() did not end the event loop — the watchdog had to"


def _mouse_event(widget, etype, gpos, button, buttons):
    local = widget.mapFromGlobal(gpos)
    return QMouseEvent(
        etype, local, gpos, button, buttons, Qt.KeyboardModifier.NoModifier
    )


@pytest.mark.parametrize("part", ["wave", "status_row", "transcript"])
def test_pill_drag_from_display_surfaces(pill, part):
    # #676: the whole body drags — the display-only surfaces move the
    # window exactly like the top bar did.
    surface = getattr(pill.card, part)
    before = pill.pos()
    centre = surface.mapToGlobal(QPoint(surface.width() // 2, surface.height() // 2))
    QApplication.sendEvent(
        surface,
        _mouse_event(
            surface,
            QEvent.Type.MouseButtonPress,
            centre,
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.LeftButton,
        ),
    )
    moved = centre + QPoint(60, 40)
    QApplication.sendEvent(
        surface,
        _mouse_event(
            surface,
            QEvent.Type.MouseMove,
            moved,
            Qt.MouseButton.NoButton,
            Qt.MouseButton.LeftButton,
        ),
    )
    QApplication.sendEvent(
        surface,
        _mouse_event(
            surface,
            QEvent.Type.MouseButtonRelease,
            moved,
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.NoButton,
        ),
    )
    assert pill.pos() == before + QPoint(60, 40)


def test_pill_top_bar_drag_moves_and_click_toggles(pill):
    # The top bar keeps both gestures: press+move drags without toggling;
    # a click without movement toggles.
    clicks: list[int] = []
    pill.card.top_bar._on_click = lambda: clicks.append(1)
    grip = pill.card.top_bar
    before = pill.pos()
    centre = grip.mapToGlobal(QPoint(grip.width() // 2, grip.height() // 2))
    moved = centre + QPoint(60, 40)
    QApplication.sendEvent(
        grip,
        _mouse_event(
            grip,
            QEvent.Type.MouseButtonPress,
            centre,
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.LeftButton,
        ),
    )
    QApplication.sendEvent(
        grip,
        _mouse_event(
            grip,
            QEvent.Type.MouseMove,
            moved,
            Qt.MouseButton.NoButton,
            Qt.MouseButton.LeftButton,
        ),
    )
    QApplication.sendEvent(
        grip,
        _mouse_event(
            grip,
            QEvent.Type.MouseButtonRelease,
            moved,
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.NoButton,
        ),
    )
    assert pill.pos() == before + QPoint(60, 40)
    assert not clicks, "a drag must not fire the click-to-toggle"
    QApplication.sendEvent(
        grip,
        _mouse_event(
            grip,
            QEvent.Type.MouseButtonPress,
            centre,
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.LeftButton,
        ),
    )
    QApplication.sendEvent(
        grip,
        _mouse_event(
            grip,
            QEvent.Type.MouseButtonRelease,
            centre,
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.NoButton,
        ),
    )
    assert clicks == [1], "a click without movement must toggle"
    assert pill.pos() == before + QPoint(60, 40)


def test_pill_size_and_wave_minimum(pill):
    # #676: a little wider and taller window; the wave band's minimum
    # grows with it so the bars stay readable.
    assert (pill.width(), pill.height()) == (440, 300)
    assert pill.card.wave.minimumHeight() >= 84


def test_copy_control_is_the_scheme_accent_diamond(pill, monkeypatch):
    """#677: the pill's copy control is the card's purple diamond —
    scheme-styled, muted while disabled."""
    from type_as_you_speak import gui_wave

    assert pill.copy_btn.text() == "◇"
    assert pill.copy_btn.accessibleName() == "Copy"
    # Light scheme: the accent, with the muted step kept for the disabled
    # state the pill's rule requires.
    monkeypatch.setattr(gui_wave, "scheme_is_dark", lambda: False)
    pill._apply_copy_icon()
    style = pill.copy_btn.styleSheet()
    assert "a413ec" in style
    assert ":disabled" in style and "5f5c77" in style
    # A scheme flip restyles the diamond live.
    monkeypatch.setattr(gui_wave, "scheme_is_dark", lambda: True)
    pill._apply_copy_icon()
    assert "dea6f7" in pill.copy_btn.styleSheet()


def test_pill_preview_clears_with_the_shared_state_file(pill, monkeypatch, tmp_path):
    """#673: the pill keeps Copy only (compact transport row) — its
    preview clears because it reads the same state file the Monitor's
    Clear writes."""
    monkeypatch.setattr(cli, "_state_dir", lambda: tmp_path)
    text = "a note worth keeping"
    (tmp_path / "transcript.json").write_text(
        json.dumps({"text": text}), encoding="utf-8"
    )
    pill._tick_text()
    assert pill.transcript.toPlainText() == text
    # The Monitor's Clear writes the empty text into the same file.
    (tmp_path / "transcript.json").write_text(
        json.dumps({"text": ""}), encoding="utf-8"
    )
    pill._tick_text()
    assert pill.transcript.toPlainText() == ""
    assert not pill.copy_btn.isEnabled()
