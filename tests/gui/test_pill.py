"""The floating dictation pill (#452): phase, the shared waveform and the
full transcript (#651), off-UI-thread actions, edge snap and position
persistence."""

import json
import subprocess
import threading
import time

import pytest
from PySide6.QtCore import QEvent, QPoint, QThreadPool, QTimer, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication

from gui_support import wait_until
from type_as_you_speak import gui_wave, state_files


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
    # #888: the idle_status double emits on the event loop (the production
    # contract — the real refresh lands via a queued connection), so let
    # that emit land once here: the pill is in its post-construction state
    # by the time a test sees it, as the synchronous double used to
    # deliver during construction.
    wait_until(lambda: win.stop_btn.isEnabled())
    yield win
    # #682: every close routes through the confirmation — teardown closes
    # directly, without the dialog.
    win._close_confirmed = True
    try:
        win.close()
    except RuntimeError:
        pass  # the test deleted the C++ object already (#1143)
    destroy_window(win)


def test_pill_starts_idle_with_start_pressable(pill):
    # #671: the phase words live on the card's status line; the privacy
    # dot is the card's own label, so the text carries words only.
    assert pill.phase_label.text() == "Idle"
    # #703: idle Start is pressable — the Live tab's stance — so a
    # dictation can be started from the pill; Cancel stays down while
    # idle (there is no session to discard).
    assert pill.stop_btn.isEnabled()
    assert pill.stop_btn.text() == "Start"
    assert not pill.cancel_btn.isEnabled()
    # #651: the shared waveform replaced the level bar.
    assert isinstance(pill.wave, gui_wave.ScopeView)
    assert pill.transcript.toPlainText() == ""


def test_pill_shows_processing_phase(pill):
    pill._show_status({"running": True, "state": "processing"})
    assert pill.phase_label.text() == "Processing…"
    assert pill.stop_btn.isEnabled()
    assert pill.cancel_btn.isEnabled()
    assert pill.stop_btn.text() == "Stop"
    pill._show_status({"running": True, "state": "listening"})
    assert pill.phase_label.text() == "Listening"


def test_pill_shows_the_ready_phase_before_speech(pill):
    # #649: model loaded and waiting — the pill says so before the user
    # talks, so "Preparing…" is never the last word on a slow first load.
    pill._show_status({"running": True, "state": "ready"})
    assert pill.phase_label.text() == "Ready — speak now"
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


def test_pill_close_during_action_leaks_no_worker_exception(pill, monkeypatch, capfd):
    # #1105: the action carrier must outlive the closed pill. Parented, it
    # is deleted with the window and the queued subprocess result then
    # emits on a deleted source — the uncaught pool-task exception that
    # landed in pill.log.
    started, release = threading.Event(), threading.Event()

    def fake_run(*args, **kwargs):
        started.set()
        assert release.wait(5)
        return subprocess.CompletedProcess(args, 0, "stopped\n")

    monkeypatch.setattr("type_as_you_speak.pill.subprocess.run", fake_run)
    try:
        pill._run_action("toggle")
        wait_until(lambda: started.is_set())
        from shiboken6 import delete

        delete(pill)
        # The window is already deleted: the fixture teardown's close()
        # must not call into C++ again.
        pill.close = lambda: None
    finally:
        release.set()
    assert QThreadPool.globalInstance().waitForDone(3000)
    assert "Signal source has been deleted" not in capfd.readouterr().err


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


def test_pill_does_not_persist_compositor_placement_on_wayland(
    pill, monkeypatch, tmp_path
):
    # #834: on Wayland a client cannot place its window and pos() reports
    # wherever the compositor put it — noise, not intent — so closing must
    # not store it as a remembered spot.
    from PySide6.QtCore import QSettings

    from type_as_you_speak import pill as pill_module
    from type_as_you_speak.config import user_config_path

    monkeypatch.setattr(pill_module, "_on_wayland", lambda: True)
    screen = QApplication.primaryScreen()
    area = screen.availableGeometry()
    pill.move(area.left() + 30, area.top() + 30)
    pill._snap_and_save()
    s = QSettings(
        str(user_config_path().parent / "monitor.conf"), QSettings.Format.IniFormat
    )
    assert s.value("pill/edge") is None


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


def test_decoration_close_asks_before_closing(pill, monkeypatch):
    # #682/#660: the native decoration's ✕ posts a close request with no
    # button behind it — every close path routes through the same
    # confirmation; "once" closes the pill.
    from type_as_you_speak import pill as pill_module

    asked: list = []
    monkeypatch.setattr(
        pill_module, "_ask_close_choice", lambda parent: asked.append(parent) or "once"
    )
    pill.close()  # what the decoration's ✕ does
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
    pill.close()
    text = config_path.read_text(encoding="utf-8")
    assert "# my dictation setup" in text
    assert 'model = "small"' in text
    assert "pill_mode = false" in text
    assert not pill.isVisible()


def test_cancel_keeps_the_pill_open(pill, monkeypatch):
    # #660: cancel keeps the pill exactly as it was — including a close
    # request from the decoration (#682).
    from type_as_you_speak import pill as pill_module

    monkeypatch.setattr(pill_module, "_ask_close_choice", lambda parent: "")
    pill.close()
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


def test_close_choice_box_wears_the_scheme_tokens():
    """#1158: the confirmation dialog wears the scheme's tokens directly —
    surface, body ink and buttons from one palette — because the platform
    style renders parts of a QMessageBox outside the app palette's reach
    (the mixed-ink dialog under a dark theme: dark surface, dark body
    text, light buttons). Both schemes, one implementation."""
    from type_as_you_speak import gui_wave, pill as pill_module

    try:
        for scheme, tokens in (
            ("dark", gui_wave.THEMES["dark"]),
            ("light", gui_wave.PALETTE_LIGHT),
        ):
            gui_wave.set_appearance(scheme)
            box, _choices = pill_module._close_choice_box(None)
            style = box.styleSheet()
            assert f"background: {tokens['face']}" in style, scheme
            assert f"color: {tokens['ink']}" in style, scheme
            assert f"background: {tokens['panel']}" in style, scheme
    finally:
        gui_wave.set_appearance(None)


def test_copy_button_copies_the_full_transcript(pill, monkeypatch, tmp_path):
    # #661: the pill window takes no keyboard focus, so select-all +
    # Ctrl-C can never work there — the Copy button is the
    # keyboard-free path, and it copies the whole transcript.
    app = QApplication.instance()
    monkeypatch.setattr(
        state_files, "transcript_file", lambda: tmp_path / "transcript.json"
    )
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
    monkeypatch.setattr(
        state_files, "transcript_file", lambda: tmp_path / "transcript.json"
    )
    (tmp_path / "transcript.json").write_text(
        json.dumps({"text": ""}), encoding="utf-8"
    )
    pill._tick_text()
    assert not pill.copy_btn.isEnabled()


def test_pill_shows_the_full_transcript(pill, monkeypatch, tmp_path):
    # #651: the entire transcript in the pane — not a grayed 48-char last line.
    monkeypatch.setattr(
        state_files, "transcript_file", lambda: tmp_path / "transcript.json"
    )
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


def test_close_ends_the_event_loop(pill, monkeypatch):
    """#659: closing must end the event loop, and with it the process —
    otherwise the pill.lock flock stays alive and the next dictation never
    respawns the pill. #682: the close routes through the confirmation like
    every other path; "once" is what ends it. The watchdog stands in for a
    hang: if the loop only ends on the watchdog, the close did not end it
    and the test fails instead of hanging."""
    from type_as_you_speak import pill as pill_module

    monkeypatch.setattr(pill_module, "_ask_close_choice", lambda parent: "once")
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


def _send(surface, etype):
    centre = surface.mapToGlobal(QPoint(surface.width() // 2, surface.height() // 2))
    QApplication.sendEvent(
        surface,
        _mouse_event(
            surface, etype, centre, Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton
        ),
    )


@pytest.mark.parametrize("part", ["wave", "status_row"])
def test_double_click_on_display_surfaces_toggles(pill, part, monkeypatch):
    # #682: the display-only surfaces carry the toggle — the shared card
    # installs the same affordance the Monitor's Live tab has.
    ran: list = []
    monkeypatch.setattr(pill, "_run_action", lambda kind: ran.append(kind))
    _send(getattr(pill.card, part), QEvent.Type.MouseButtonDblClick)
    assert ran == ["toggle"]


def test_single_click_does_not_toggle(pill, monkeypatch):
    # #682: a single click on a display-only surface is inert.
    ran: list = []
    monkeypatch.setattr(pill, "_run_action", lambda kind: ran.append(kind))
    _send(pill.card.wave, QEvent.Type.MouseButtonPress)
    assert not ran


def test_transcript_keeps_selection_and_does_not_toggle(pill, monkeypatch):
    # #682: the transcript is not a toggle surface — selection stays the
    # mouse's (the #676 drag filter that swallowed its presses is gone).
    ran: list = []
    monkeypatch.setattr(pill, "_run_action", lambda kind: ran.append(kind))
    _send(pill.card.transcript, QEvent.Type.MouseButtonDblClick)
    assert not ran


def test_pill_is_a_decorated_window(pill):
    # #682: the pill carries the desktop's own decorations — no frameless
    # hint, and the title-bar hints are there (a Tool window asks for none;
    # the Tool flag itself is Window|StaysOnTop, which the X11 keep-above
    # hint shares, so the decoration hints are the honest check). It still
    # takes no keyboard focus (#661).
    flags = pill.windowFlags()
    assert not flags & Qt.WindowType.FramelessWindowHint
    assert flags & Qt.WindowType.WindowTitleHint
    assert flags & Qt.WindowType.WindowDoesNotAcceptFocus


def test_pill_action_row_mirrors_the_live_row(pill):
    # #682/#703: Copy and Clear lead; Cancel and Start/Stop sit at the
    # row's right end (Start/Stop rightmost) — the placement the Monitor's
    # Live row carries too, through gui_card's one helper. The walk of
    # 2026-12-27 caught the pill's lilac Start sitting mid-row and
    # disabled at idle: the right-end placement and the idle-pressable
    # Start are the Live tab's stance, now shared.
    items = [pill.card.actions.itemAt(i) for i in range(pill.card.actions.count())]
    buttons = [it.widget() for it in items if it.widget() is not None]
    assert buttons == [pill.copy_btn, pill.clear_btn, pill.cancel_btn, pill.stop_btn]
    # The session controls sit at the row's END: a stretch (an item with
    # no widget) separates them from the leading controls.
    cancel_item = next(it for it in items if it.widget() is pill.cancel_btn)
    assert items[items.index(cancel_item) - 1].widget() is None
    assert pill.copy_btn.text() == "Copy"
    assert not pill.copy_btn.icon().isNull()


def test_pill_restyls_when_the_appearance_changes(pill, tmp_path):
    """#1155: the pill lives in its own process, so the settings save's
    emit never reaches it — its tick re-checks the config's mtime and a
    moved appearance restyles the card through the bridge, the same path
    the main window takes. An unchanged file stays quiet."""
    import os

    from type_as_you_speak import gui_wave

    cfg = tmp_path / "type-as-you-speak"
    cfg.mkdir()
    config_file = cfg / "config.toml"
    config_file.write_text('appearance = "light"\n', encoding="utf-8")
    os.utime(config_file, ns=(1_000_000_000_000_000_000,) * 2)
    try:
        pill._refresh_appearance()
        assert pill.card._tokens is gui_wave.PALETTE_LIGHT
        config_file.write_text('appearance = "dracula"\n', encoding="utf-8")
        os.utime(config_file, ns=(2_000_000_000_000_000_000,) * 2)
        pill._refresh_appearance()
        assert pill.card._tokens is gui_wave.THEMES["dracula"]
        pill._refresh_appearance()  # same mtime — the tick must not re-read
        assert pill.card._tokens is gui_wave.THEMES["dracula"]
    finally:
        gui_wave.set_appearance(None)


def test_pill_start_is_pressable_while_idle(pill, monkeypatch):
    # #703: the Live tab's stance carried to the pill — idle Start is
    # enabled and pressing it starts dictation; only an action in flight
    # keeps it down. The old rule left the pill's Start disabled while
    # idle: the row's right-end button did nothing.
    calls = []

    def fake_run(*args, **kwargs):
        calls.append(args)
        return subprocess.CompletedProcess(args, 0, "stopped\n")

    monkeypatch.setattr("type_as_you_speak.pill.subprocess.run", fake_run)
    pill._show_status({"running": False, "state": "stopped", "level": None})
    assert pill.stop_btn.isEnabled(), "idle Start must be pressable, like the Live tab"
    assert pill.stop_btn.text() == "Start"
    pill.stop_btn.click()
    wait_until(lambda: not pill._action_in_flight)
    assert calls, "clicking idle Start fires the toggle action"
    # Cancel stays down while idle — there is no session to discard.
    pill._show_status({"running": False, "state": "stopped", "level": None})
    assert not pill.cancel_btn.isEnabled()


def test_pill_size_and_wave_minimum(pill):
    # #676: a little wider and taller window; the wave band's minimum
    # grows with it so the bars stay readable.
    assert (pill.width(), pill.height()) == (440, 300)
    assert pill.card.wave.minimumHeight() >= 84


def test_copy_control_is_the_scheme_accent_diamond(pill, monkeypatch):
    """#677/#682, DRY follow-up to #689: the pill's copy control is the
    card's purple diamond with its word — the glyph now a real centred
    icon from gui_card's one table, scheme-styled and muted while
    disabled, exactly like the Monitor's Live row's."""
    from type_as_you_speak import gui_wave

    assert pill.copy_btn.text() == "Copy"
    assert pill.copy_btn.accessibleName() == "Copy"
    # Light scheme: the accent, with the muted step kept for the disabled
    # state the pill's rule requires.
    monkeypatch.setattr(gui_wave, "scheme_is_dark", lambda: False)
    pill._apply_row_chrome()
    style = pill.copy_btn.styleSheet()
    assert "a413ec" in style
    assert ":disabled" in style and "5f5c77" in style
    # A scheme flip restyles the control live.
    monkeypatch.setattr(gui_wave, "scheme_is_dark", lambda: True)
    pill._apply_row_chrome()
    assert "dea6f7" in pill.copy_btn.styleSheet()


def test_stop_glyph_follows_the_state(pill, monkeypatch):
    """The maintainer's 2026-12-27 pick (#714) on the pill too: ◼ in
    amber while it offers Stop, ▶ in accent while Start — from gui_card's
    one table, the same mapping the shared status bar uses."""
    from type_as_you_speak import gui_card, gui_wave

    monkeypatch.setattr(gui_wave, "scheme_is_dark", lambda: False)
    t = gui_wave.current_palette()
    pill.stop_btn.setText("Stop")
    pill._apply_row_chrome()
    assert (
        pill.stop_btn.icon().pixmap(16).toImage()
        == gui_card.glyph_icon("◼", t["amber"]).pixmap(16).toImage()
    )
    pill.stop_btn.setText("Start")
    pill._apply_row_chrome()
    assert (
        pill.stop_btn.icon().pixmap(16).toImage()
        == gui_card.glyph_icon("▶", t["accent"]).pixmap(16).toImage()
    )


def test_pill_window_carries_the_app_icon(pill):
    """#715: the decoration's icon is the package's app icon — the same
    copy gui_system serves the Monitor and the Settings window — not the
    desktop's fallback (the maintainer's 2026-12-27 screenshot)."""
    from type_as_you_speak import gui_system

    icon = gui_system._icon()
    assert icon is not None
    assert pill.windowIcon().pixmap(16).toImage() == icon.pixmap(16).toImage()


def test_pill_clear_wipes_the_shared_state_file(pill, monkeypatch, tmp_path):
    """#673/#682: the pill's Clear writes the empty text into the same
    state file the Monitor's Clear writes — every live surface reads it, so
    the panes clear together. Disabled while nothing is shown."""
    monkeypatch.setattr(
        state_files, "transcript_file", lambda: tmp_path / "transcript.json"
    )
    text = "a note worth keeping"
    (tmp_path / "transcript.json").write_text(
        json.dumps({"text": text}), encoding="utf-8"
    )
    pill._tick_text()
    assert pill.transcript.toPlainText() == text
    assert pill.clear_btn.isEnabled()
    pill.clear_btn.click()
    assert json.loads((tmp_path / "transcript.json").read_text())["text"] == ""
    assert pill.transcript.toPlainText() == ""
    assert not pill.clear_btn.isEnabled()
    assert not pill.copy_btn.isEnabled()


def test_pill_preview_clears_with_the_shared_state_file(pill, monkeypatch, tmp_path):
    """#673: the pill's preview clears because it reads the same state
    file the Monitor's Clear writes."""
    monkeypatch.setattr(
        state_files, "transcript_file", lambda: tmp_path / "transcript.json"
    )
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


# ---- the Monitor's Show/Hide Pill control (#686) ---------------------------


def test_pill_up_probes_without_taking_ownership(monkeypatch, tmp_path):
    """#686: the Monitor's button reads pill_up() every tick — a
    non-mutating probe of the same lock the dictation start uses."""
    from type_as_you_speak import lifecycle

    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    assert lifecycle.pill_up() is False
    # A process holding the lock (this test stands in for the pill):
    # the probe sees it up and changes nothing.
    lock = lifecycle._acquire_lock("pill.pid", None)
    assert lock is not None
    assert lifecycle.pill_up() is True
    lifecycle._release_lock(lock)
    assert lifecycle.pill_up() is False


def test_show_pill_bypasses_the_monitor_guard_but_the_auto_path_keeps_it(
    monkeypatch, tmp_path
):
    """#917: the two paths share the detached launch but not the guards —
    the dictation start's auto launch stays suppressed while the Monitor
    is up (#834: its Live tab already renders the surface), while the
    manual path opens the pill anyway: the Show Pill button lives inside
    the Monitor, so the guard would make it a permanent no-op. Pinned at
    the boundary: a held monitor.lock and a patched Popen."""
    import sys

    from type_as_you_speak import lifecycle

    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    spawned: list = []
    monkeypatch.setattr(
        lifecycle.subprocess, "Popen", lambda argv, **kw: spawned.append(argv)
    )
    holder = lifecycle._acquire_lock("monitor.pid", None)  # the open Monitor
    assert holder is not None
    lifecycle._ensure_pill()
    assert spawned == []  # #834 unchanged: no doubled surface
    lifecycle.show_pill()
    assert len(spawned) == 1
    assert spawned[0] == [sys.executable, "-m", "type_as_you_speak", "pill"]
    lifecycle._release_lock(holder)
    lifecycle._ensure_pill()
    assert len(spawned) == 2  # Monitor closed: the auto path opens it


def test_auto_path_opens_the_pill_when_the_monitor_sits_on_another_tab(
    monkeypatch, tmp_path
):
    """#1154: the #834 guard skips the auto-launched pill only while the
    Live tab actually renders the surface — the Monitor publishes its
    active tab, and a Monitor open on another tab renders nothing, so the
    pill the checked setting promised still opens."""
    from type_as_you_speak import lifecycle, state_files

    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    spawned: list = []
    monkeypatch.setattr(
        lifecycle.subprocess, "Popen", lambda argv, **kw: spawned.append(argv)
    )
    holder = lifecycle._acquire_lock("monitor.pid", None)  # the open Monitor
    assert holder is not None
    state_files.tab_file().parent.mkdir(parents=True, exist_ok=True)
    state_files.tab_file().write_text("system", encoding="utf-8")
    lifecycle._ensure_pill()
    assert len(spawned) == 1  # the System tab renders no dictation surface
    state_files.tab_file().write_text("monitor", encoding="utf-8")
    lifecycle._ensure_pill()
    assert len(spawned) == 1  # Live renders the surface — no doubled pill
    lifecycle._release_lock(holder)


def test_stop_pill_signals_the_lock_holder(monkeypatch, tmp_path):
    """#686: Hide Pill signals the lock holder — the pidfd +
    flock-inode guard, never a bare PID."""
    import os
    import sys

    from type_as_you_speak import lifecycle

    if not hasattr(os, "pidfd_open") or sys.platform != "linux":
        pytest.skip("Linux pidfds and /proc/locks")
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    script = """
import os, time
from type_as_you_speak import lifecycle
lock = lifecycle._acquire_lock("pill.pid", os.getpid())
assert lock
print("ready", flush=True)
time.sleep(10)
"""
    with subprocess.Popen(
        [sys.executable, "-c", script], stdout=subprocess.PIPE, text=True
    ) as proc:
        try:
            assert proc.stdout.readline().strip() == "ready"
            assert lifecycle.stop_pill()
            assert proc.wait(timeout=5) == -15
        finally:
            if proc.poll() is None:
                proc.terminate()


def test_stop_pill_ignores_an_unrelated_live_process(monkeypatch, tmp_path):
    """#686: a stale pidfile behind an unrelated live process is not
    the lock holder — the guard refuses to signal it."""
    from type_as_you_speak import lifecycle

    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    state = tmp_path / "type-as-you-speak"
    state.mkdir(parents=True)
    proc = subprocess.Popen(["sleep", "30"])
    try:
        (state / "pill.pid").write_text(f"{proc.pid}\n")
        assert lifecycle.stop_pill() is False
        assert proc.poll() is None, "the unrelated process must live"
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()


def test_stop_pill_is_a_noop_without_a_live_holder(monkeypatch, tmp_path):
    """#686: no pidfile, nothing to hide."""
    from type_as_you_speak import lifecycle

    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    assert lifecycle.stop_pill() is False


def test_signal_hide_closes_without_the_dialog(pill, monkeypatch):
    """#686: the Monitor's Hide Pill signals the pill process; the
    handler closes through the normal close path — the button is the
    explicit choice, so no confirmation — and the position saves on
    the way out."""
    from type_as_you_speak import pill as pill_module

    monkeypatch.setattr(
        pill_module,
        "_ask_close_choice",
        lambda *_a: pytest.fail("the signal hide must not ask"),
    )
    import signal as signal_module

    saved = signal_module.getsignal(signal_module.SIGTERM)
    try:
        pill_module._hide_on_signal(pill)
        assert pill._close_confirmed
        assert not pill.isVisible()
    finally:
        signal_module.signal(signal_module.SIGTERM, saved)


def test_the_signal_handler_stays_quiet_on_a_deleted_window(pill):
    """#1143: SIGTERM can land while teardown is already in progress —
    the closure holds the Python wrapper, not a liveness guarantee. With
    the C++ object gone the handler must stay quiet instead of raising
    inside shiboken."""
    from shiboken6 import delete

    from type_as_you_speak import pill as pill_module

    delete(pill)
    pill_module._hide_on_signal(pill)  # must not raise


def test_teardown_restores_the_default_sigterm_disposition(pill):
    """#1143: after an accepted close the disposition is the default
    again, so a late signal during interpreter shutdown cannot reach the
    handler that closes the window."""
    import signal as signal_module

    from type_as_you_speak import pill as pill_module

    saved = signal_module.getsignal(signal_module.SIGTERM)
    try:
        pill_module._hide_on_signal(pill)  # the accepted close begins teardown
        assert signal_module.getsignal(signal_module.SIGTERM) is signal_module.SIG_DFL
    finally:
        signal_module.signal(signal_module.SIGTERM, saved)


# ---- placeholder-screen recovery (#828) -----------------------------------------


def test_pill_born_on_the_placeholder_recovers_on_a_real_screen(pill):
    """#828: a pill spawned while the compositor had no outputs landed on
    Qt's placeholder screen and never mapped — the process lived on
    holding the single-instance lock, so nothing respawned it. Once a
    real screen is present, the recovery repositions onto it and shows
    the pill, once."""
    from PySide6.QtGui import QGuiApplication

    pill._born_on_placeholder = True  # the birth state: no outputs then
    pill.hide()  # a window that never mapped is not visible
    assert not pill.isVisible()
    pill._recover_if_stuck()
    assert pill.isVisible()
    area = QGuiApplication.primaryScreen().availableGeometry()
    # Repositioned onto the real screen (the default edge is top, offset 80).
    assert pill.pos() == QPoint(area.left() + 80, area.top())
    assert not pill._born_on_placeholder  # recovered once, not repeatedly


def test_pill_recovery_leaves_a_healthy_pill_alone(pill):
    """#828: a pill not born stuck is never touched — the screen watch
    must not reposition or re-show a healthy window; the user's
    placement is theirs, and occlusion is not invisibility."""
    assert not pill._born_on_placeholder  # offscreen: a real screen at birth
    pill.hide()
    pill._recover_if_stuck()
    assert not pill.isVisible()  # recovery did nothing


def test_pill_recovery_waits_while_no_real_screen_exists(pill, monkeypatch):
    """#828: the placeholder itself has null geometry — recovery must not
    act while the only screen is a placeholder (or absent)."""
    from PySide6.QtCore import QRect
    from PySide6.QtGui import QGuiApplication

    pill._born_on_placeholder = True
    pill.hide()

    class _Placeholder:
        def geometry(self):
            return QRect()  # null, exactly like QPlatformPlaceholderScreen

        def availableGeometry(self):
            return QRect()  # the fake stands in for the whole interface

    monkeypatch.setattr(
        QGuiApplication, "primaryScreen", staticmethod(lambda: _Placeholder())
    )
    pill._recover_if_stuck()
    assert not pill.isVisible()

    monkeypatch.setattr(QGuiApplication, "primaryScreen", staticmethod(lambda: None))
    pill._recover_if_stuck()
    assert not pill.isVisible()


def test_screen_events_schedule_the_deferred_recovery(pill):
    """#828: the wiring, end to end — screenAdded/primaryScreenChanged
    land on the window-owned one-shot timer (the screen list settles in
    the same burst), and the deferred pass runs the recovery."""
    from PySide6.QtGui import QGuiApplication

    pill._born_on_placeholder = True
    pill.hide()
    app = QGuiApplication.instance()
    app.screenAdded.emit(None)
    app.primaryScreenChanged.emit(None)
    wait_until(pill.isVisible)
    assert not pill._born_on_placeholder


def test_just_this_time_leaves_the_setting_on(pill, monkeypatch):
    """#660/#1046: the snooze — "Just this time" closes the pill and
    leaves the setting on (the next dictation opens it again). Under the
    link it is the one deliberate exception: checked while the pill is
    down, and the file does not churn."""
    from type_as_you_speak import pill as pill_module
    from type_as_you_speak.config import user_config_path

    config_path = user_config_path()
    config_path.parent.mkdir(parents=True, exist_ok=True)
    config_path.write_text("# my dictation setup\npill_mode = true\n", encoding="utf-8")
    monkeypatch.setattr(pill_module, "_ask_close_choice", lambda parent: "once")
    pill.close()
    assert not pill.isVisible()
    text = config_path.read_text(encoding="utf-8")
    assert "# my dictation setup" in text
    assert "pill_mode = true" in text, "the snooze leaves the setting on"
