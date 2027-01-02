"""The main window (``tays monitor``, ``monitor.py``) — previously 0% covered.

This pins the *contracts* the window is built on, especially the two that bit us
in the wild:

  * the live scope is fed by REASSIGNING the shared ``waveform.qml``'s
    ``samples`` property (``setProperty``), never by mutating it in place — the
    applet's blank-popup bug was exactly a mutation-only feed; and
  * the shared Start/Stop button is ``NoFocus`` so the dictation it is mirroring
    can't re-trigger it (the start/stop loop) - and so are the Help button and
    the panel's ✕, with F1 as the keyboard path (issue #243).

Everything is driven offscreen against a real ``MonitorWindow`` with the
``gui`` extra, using the same offscreen harness the other GUI tests use.
"""

import json
import time

import pytest

from gui_support import wait_until


# ---- fixtures ----------------------------------------------------------------


@pytest.fixture
def gui_env(idle_status, monkeypatch, tmp_path):
    """An offscreen QApplication plus the system/subprocess patches needed to
    construct a real settings/monitor window in a test (no GPU probes, no real
    ``tays`` subprocess). Yields the shared QApplication instance."""
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    monkeypatch.delenv("DICTATE_STRICT_OFFLINE", raising=False)

    from PySide6.QtWidgets import QApplication

    from type_as_you_speak import gpus, gui

    app = QApplication.instance() or QApplication([])
    # Avoid real GPU probing and real subprocess status calls at construction.
    monkeypatch.setattr(
        gpus, "probe_nvidia", lambda: gpus.GpuProbe(gpus.ProbeState.NONE)
    )
    monkeypatch.setattr(gpus, "probe_amd", lambda: gpus.GpuProbe(gpus.ProbeState.NONE))
    monkeypatch.setattr(gui.gui_system, "_gpu_count", lambda: 0)
    monkeypatch.setattr(gui.gui_system, "_model_available", lambda name: False)
    # The first-run signal matches the cache stub above: nothing cached,
    # the teaching language (#1083 QA walk) — pins override per state.
    monkeypatch.setattr(gui.gui_system, "_any_model_cached", lambda: False)
    yield app
    assert app is not None


@pytest.fixture
def make_monitor(gui_env, tmp_path, destroy_window, monkeypatch):
    """Build a real ``MonitorWindow`` with its state files pointed at a temp dir.
    The polling timers are stopped immediately so they don't race the direct
    method calls below; tests that need them running start them explicitly."""
    from type_as_you_speak import monitor as m
    from type_as_you_speak import state_files

    # The state protocol owns its paths and names (#697, #798): point the
    # owner at the temp dir, so the pane's files, the writer's files and
    # the meter markers are all the same ones — every surface resolves
    # through the owner, nothing is re-derived from an instance attribute.
    monkeypatch.setattr(state_files, "state_dir", lambda: tmp_path)

    made = []

    def factory(initial_tab: int = 0):
        win = m.MonitorWindow(initial_tab)
        for t in (win._t_wave, win._t_text, win._t_req):
            t.stop()
        win._status.stop()
        # #1046: a settings save applies the tray right away (#207) —
        # record the launch instead of spawning a real tray process in
        # the test environment (the autosave fixture's pattern).
        tray: list = []
        monkeypatch.setattr(win._settings, "_launch_tray", lambda: tray.append(1))
        win._launched_tray = tray
        made.append(win)
        return win

    yield factory
    for w in made:
        destroy_window(w)


# ---- helpers -----------------------------------------------------------------


class _FakeScopeRoot:
    """Records what the host writes into the shared scope, the way the QML
    root object does for ``setProperty``."""

    def __init__(self) -> None:
        self.props: dict = {}
        self.set_calls: list = []

    def setProperty(self, name, value) -> None:
        self.set_calls.append(name)
        self.props[name] = value


class _FakeWave:
    """A stand-in for ``gui_wave.ScopeView`` whose ``rootObject()`` records
    writes, so the feed contract is tested without depending on QML load timing."""

    def __init__(self) -> None:
        self.root = _FakeScopeRoot()

    def rootObject(self):
        return self.root


# ---- the live-scope feed (the contract that produced the blank popup) -------


def test_push_wave_reassigns_the_scope_samples(make_monitor, monkeypatch):
    mon = make_monitor()
    fake = _FakeWave()
    monkeypatch.setattr(mon, "wave", fake)
    mon._history.samples = []

    now = time.time()
    mon._push_wave(now, 0.5)

    # The host must REASSIGN samples (via setProperty) so the shared scope
    # re-notifies and repaints — a mutation-only feed would not call setProperty.
    assert "samples" in fake.root.set_calls, (
        "the scope must be fed by reassigning `samples`, not mutating it in place"
    )
    assert fake.root.props["samples"] == [{"ts": now, "lvl": 0.5}]
    assert fake.root.props["animating"] is True


def test_push_wave_clamps_the_level_to_unit_range(make_monitor, monkeypatch):
    mon = make_monitor()
    fake = _FakeWave()
    monkeypatch.setattr(mon, "wave", fake)
    now = time.time()

    mon._push_wave(now, 5.0)
    assert fake.root.props["samples"][-1]["lvl"] == 1.0, "level > 1.0 must clamp to 1.0"
    mon._push_wave(now, -3.0)
    assert fake.root.props["samples"][-1]["lvl"] == 0.0, "level < 0.0 must clamp to 0.0"


def test_push_wave_drops_samples_older_than_the_window(make_monitor, monkeypatch):
    mon = make_monitor()
    fake = _FakeWave()
    monkeypatch.setattr(mon, "wave", fake)
    mon._history.samples = []

    now = time.time()
    mon._push_wave(now - 10.0, 0.9)  # beyond the 6 s trace -> trimmed away
    mon._push_wave(now, 0.4)

    assert fake.root.props["samples"] == [{"ts": now, "lvl": 0.4}], (
        "samples older than the 6 s window must be trimmed from the ring"
    )


def test_push_wave_marks_stale_data_as_not_animating(make_monitor, monkeypatch):
    mon = make_monitor()
    fake = _FakeWave()
    monkeypatch.setattr(mon, "wave", fake)
    mon._history.samples = []

    # A sample more than 1 s old means the session is over: hold the trace, don't
    # keep animating. (In practice _tick_wave gates this, but the contract stands.)
    mon._push_wave(time.time() - 5.0, 0.5)
    assert fake.root.props["animating"] is False


def test_push_wave_is_safe_before_the_scope_has_loaded(make_monitor, monkeypatch):
    mon = make_monitor()

    class _NoRoot:
        def rootObject(self):
            return None

    monkeypatch.setattr(mon, "wave", _NoRoot())
    mon._history.samples = []
    mon._push_wave(time.time(), 0.5)  # must not raise, must not touch the ring
    assert mon._history.samples == []


# ---- the freshness gate on the live level ------------------------------------


def test_tick_wave_pushes_a_fresh_level(make_monitor, monkeypatch):
    mon = make_monitor()
    fake = _FakeWave()
    monkeypatch.setattr(mon, "wave", fake)
    mon._level_file.write_text(json.dumps({"ts": time.time(), "level": 0.7}))

    mon._tick_wave()
    assert fake.root.props["samples"][-1]["lvl"] == 0.7


def test_tick_wave_ignores_a_stale_level(make_monitor, monkeypatch):
    mon = make_monitor()
    fake = _FakeWave()
    monkeypatch.setattr(mon, "wave", fake)
    mon._history.samples = []
    mon._level_file.write_text(
        json.dumps({"ts": time.time() - 5.0, "level": 0.7})
    )  # session over

    mon._tick_wave()
    assert mon._history.samples == [], "a stale sample must not be pushed"
    assert fake.root.props == {}, "the scope must hold its last value, not reset"


def test_tick_wave_survives_a_missing_or_broken_level_file(make_monitor, monkeypatch):
    mon = make_monitor()
    fake = _FakeWave()
    monkeypatch.setattr(mon, "wave", fake)
    mon._level_file.unlink(missing_ok=True)

    mon._tick_wave()  # absent -> no crash
    mon._level_file.write_text("{ not json")
    mon._tick_wave()  # malformed -> no crash
    assert fake.root.props == {}


# ---- the transcript pane -----------------------------------------------------


def test_tick_text_shows_the_committed_text(make_monitor):
    mon = make_monitor()
    mon._transcript_file.write_text(json.dumps({"text": "hello world"}))

    mon._tick_text()
    assert mon.transcript.toPlainText() == "hello world"


def test_tick_text_only_updates_when_it_changes(make_monitor, monkeypatch):
    mon = make_monitor()
    mon._transcript_file.write_text(json.dumps({"text": "one"}))
    calls: list = []
    monkeypatch.setattr(mon.transcript, "setPlainText", lambda t: calls.append(t))

    mon._tick_text()
    mon._tick_text()  # unchanged -> no second update
    assert calls == ["one"]


def test_tick_text_survives_a_missing_or_broken_file(make_monitor):
    mon = make_monitor()
    mon._transcript_file.unlink(missing_ok=True)

    mon._tick_text()  # absent -> no crash
    mon._transcript_file.write_text("oops")
    mon._tick_text()  # malformed -> no crash


# ---- a second launch asking for a tab ---------------------------------------


def test_poll_request_switches_to_the_requested_tab_and_consumes(make_monitor):
    mon = make_monitor()
    mon._req_file.write_text("settings")

    mon._poll_request()
    assert mon.tabs.currentIndex() == 2
    assert not mon._req_file.exists(), "the request must be consumed once applied"


def test_poll_request_targets_the_about_tab(make_monitor):
    mon = make_monitor()
    mon._req_file.write_text("about:123")

    mon._poll_request()
    assert mon.tabs.currentIndex() == 6


@pytest.mark.parametrize(
    "name,index",
    [
        ("corrections", 4),
        ("typing_stability", 5),
        ("advanced", 5),
        ("history", 1),
    ],
)
def test_poll_request_targets_the_flattened_settings_tabs(make_monitor, name, index):
    mon = make_monitor()
    mon._req_file.write_text(f"{name}:123")

    mon._poll_request()
    assert mon.tabs.currentIndex() == index


def test_poll_request_refuses_unknown_tabs_loudly(make_monitor, monkeypatch):
    # #801: an unknown tab name must not silently route to the first tab —
    # the old .get(tab, 0) fell back there, so a typo'd or stale request
    # "worked" while showing the wrong page. The refusal is loud (a log
    # line) and the strip stays where it is; the request is still consumed
    # (it was a real write, and re-refusing it every poll would spam).
    logged: list = []
    from type_as_you_speak import system

    monkeypatch.setattr(system, "_log_line", logged.append)
    mon = make_monitor(initial_tab=2)

    mon._req_file.write_text("nonsense")
    mon._poll_request()
    assert mon.tabs.currentIndex() == 2, "an unknown tab must not move the strip"
    assert not mon._req_file.exists(), "the request must be consumed once refused"
    assert any("nonsense" in line for line in logged), "the refusal must be logged"


def test_tab_index_covers_the_cli_boundary_vocabulary():
    # #801: TAB_INDEX is the one name→index map, and the CLI's argparse
    # --tab choices validate the same vocabulary at the boundary — every
    # name the map knows is accepted by the parser, and an unknown one is
    # rejected there (which is what makes the map's lookup total for CLI
    # input). Pinned behaviourally: no argparse privates, no PySide6.
    from type_as_you_speak import cli
    from type_as_you_speak import monitor as m

    parser = cli.build_parser()
    for name in m.TAB_INDEX:
        assert parser.parse_args(["monitor", "--tab", name]).tab == name
    with pytest.raises(SystemExit):
        parser.parse_args(["monitor", "--tab", "nonsense"])


def test_tab_index_matches_the_built_tab_strip(make_monitor):
    # #801: the map's indices must span exactly the strip MonitorWindow
    # builds — a tab added without a map entry (or a map entry past the
    # strip) fails here rather than misrouting a request in production.
    from type_as_you_speak import monitor as m

    mon = make_monitor()
    assert max(m.TAB_INDEX.values()) + 1 == mon.tabs.count()
    assert all(0 <= i < mon.tabs.count() for i in m.TAB_INDEX.values())


def test_tab_changes_publish_the_active_tab(make_monitor):
    # #1154: the start path's pill guard reads the published active tab —
    # the window opens on Live and every change republishes, so the guard
    # can tell "the Live tab renders the surface" from "merely open".
    from type_as_you_speak import monitor as m
    from type_as_you_speak import state_files

    mon = make_monitor()
    assert state_files.tab_file().read_text() == "monitor"  # opens on Live
    mon.tabs.setCurrentIndex(m.TAB_INDEX["system"])
    assert state_files.tab_file().read_text() == "system"
    mon.tabs.setCurrentIndex(m.TAB_INDEX["monitor"])
    assert state_files.tab_file().read_text() == "monitor"


def test_poll_request_ignores_an_empty_file_but_consumes_it(make_monitor):
    mon = make_monitor()
    start_tab = mon.tabs.currentIndex()
    mon._req_file.write_text("")

    mon._poll_request()
    assert mon.tabs.currentIndex() == start_tab
    assert not mon._req_file.exists()


# ---- actions -----------------------------------------------------------------


def test_copy_puts_the_transcript_on_the_clipboard(make_monitor):
    from PySide6.QtWidgets import QApplication

    mon = make_monitor()
    mon.transcript.setPlainText("hello")
    mon._copy()
    assert QApplication.clipboard().text() == "hello"


def test_copy_reports_when_there_is_nothing(make_monitor, monkeypatch):
    mon = make_monitor()
    mon.transcript.setPlainText("")
    msgs: list = []
    monkeypatch.setattr(mon.statusBar(), "showMessage", lambda *a: msgs.append(a))

    mon._copy()
    assert any("copy" in str(a).lower() for a in msgs)


def test_pin_toggles_stays_on_top_on_x11(make_monitor):
    """X11 honours the keep-above hint: the button toggles the flag. The
    Wayland path - where the flag would be ignored - is the next test."""
    from PySide6.QtCore import Qt

    mon = make_monitor()
    on_top = Qt.WindowType.WindowStaysOnTopHint

    mon._pin_toggled(True)
    assert mon.windowFlags() & on_top
    mon._pin_toggled(False)
    assert not (mon.windowFlags() & on_top)


@pytest.mark.parametrize(
    ("platform", "expected"),
    [("wayland", True), ("x11", False), ("offscreen", False), ("windows", False)],
)
def test_on_wayland_reads_the_qt_platform(monkeypatch, platform, expected):
    """The pin's platform switch follows the platform Qt actually runs on:
    native Wayland (xdg-shell, where no keep-above request exists) versus
    everything else (issue #267)."""
    from PySide6.QtGui import QGuiApplication

    from type_as_you_speak import monitor as m

    monkeypatch.setattr(QGuiApplication, "platformName", staticmethod(lambda: platform))
    assert m._on_wayland() is expected


def test_pin_button_explains_on_wayland_instead_of_toggling(make_monitor, monkeypatch):
    """Wayland regression (issue #267): the compositor ignores a client-side
    keep-above request, and changing window flags re-shows the window so it
    flashes and jumps back to the centre. There the button must not touch
    window flags at all - it explains the desktop-side alternative instead,
    and stays live so its context help still reaches the panel. #1029: this
    covers the non-KDE Wayland desktops - on KDE the button is gone from the
    row and the settings checkbox carries the path instead."""
    from PySide6.QtCore import Qt

    from type_as_you_speak import monitor as m

    monkeypatch.setattr(m, "_on_wayland", lambda: True)
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "GNOME")
    monkeypatch.delenv("DESKTOP_SESSION", raising=False)
    mon = make_monitor()
    on_top = Qt.WindowType.WindowStaysOnTopHint

    assert not mon.pin_btn.isCheckable()
    mon.pin_btn.click()
    assert not (mon.windowFlags() & on_top), "no flag churn: no re-show"
    assert not mon.pin_btn.isChecked()
    msg = mon.statusBar().currentMessage()
    assert "Wayland" in msg
    assert "desktop" in msg.lower()


def test_copy_and_pin_buttons_stream_help_to_the_panel(make_monitor, monkeypatch):
    """Issue #267: the Monitor tab's two buttons carry the same context help
    as its views - hover or Tab explains them in the Help panel. The help
    contract is desktop-independent, so the desktop is pinned: #1029 hides
    the pin on KDE, where the button is no longer an interactive control."""
    from PySide6.QtCore import QEvent
    from PySide6.QtWidgets import QApplication

    from type_as_you_speak import gui_data

    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "GNOME")
    monkeypatch.delenv("DESKTOP_SESSION", raising=False)
    mon = make_monitor()
    # both buttons are registered for help, carrying the shared TIPS text ...
    assert mon._help_targets[mon.copy_btn] == ("Copy", gui_data.TIPS["copy"])
    assert mon._help_targets[mon.pin_btn] == ("Pin on top", gui_data.TIPS["pin"])
    # ... and the panel is their only surface: no duplicate tooltips
    assert not mon.copy_btn.toolTip()
    assert not mon.pin_btn.toolTip()

    # hover (Enter) on Copy streams its help to the panel ...
    QApplication.sendEvent(mon.copy_btn, QEvent(QEvent.Type.Enter))
    assert mon._help._heading.text() == "Copy"
    assert mon._help._body.toPlainText() == gui_data.TIPS["copy"]

    # ... and focus (FocusIn) on Pin does the same
    QApplication.sendEvent(mon.pin_btn, QEvent(QEvent.Type.FocusIn))
    assert mon._help._heading.text() == "Pin on top"
    assert mon._help._body.toPlainText() == gui_data.TIPS["pin"]


def test_copy_control_is_the_diamond_icon(make_monitor):
    """#677/#682: the control is the card's diamond glyph with its word —
    carrying the accessible name the text had. #688: the diamond rides as
    a real button icon, centred with the word, so the text is the word."""
    mon = make_monitor()
    assert mon.copy_btn.text() == "Copy"
    assert mon.copy_btn.accessibleName() == "Copy"
    assert not mon.copy_btn.icon().isNull()


def test_shared_bar_keeps_status_and_help_only(make_monitor, monkeypatch):
    """#682/#991/#993/#1031: the shared bar keeps the status line and the
    Help toggle. #991 moved Start/Cancel to the global bottom row's right
    end on every tab; #993 completes the move — the Live card's contextual
    controls (Copy/Clear/Pin) join the row's left on the Live tab, Show
    Pill joins the always-present right zone, and the card hosts no action
    row of its own (#671 drift accepted: the card and the pill no longer
    mirror each other's full look — the window's UI language wins). #1031
    unbusies the row: Cancel left it entirely — the panel carries no Cancel
    button at all, and discard lives on the pill's row and `tays cancel`.
    The row's shape is desktop-independent, so the desktop is pinned:
    #1029 hides the pin on KDE, where this contract no longer holds."""
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "GNOME")
    monkeypatch.delenv("DESKTOP_SESSION", raising=False)
    mon = make_monitor()
    bar = mon._status.layout()
    bar_widgets = [bar.itemAt(i).widget() for i in range(bar.count())]
    assert mon._status.session_btn not in bar_widgets
    assert mon._status.cancel_btn is None, "Cancel left the Monitor's row (#1031)"
    assert mon._help_btn in bar_widgets
    # ... and they live on the global bottom row: contextual controls on
    # the left, the always-present zone (Show Pill, Start/Stop) on
    # the right, one stretch between (#993/#1031).
    row = mon._global_actions.layout()
    row_widgets = [row.itemAt(i).widget() for i in range(row.count())]
    row_widgets = [w for w in row_widgets if w is not None]
    assert row_widgets == [
        mon._settings_actions,
        mon.copy_btn,
        mon.clear_btn,
        mon.pin_btn,
        mon.pill_btn,
        mon._status.session_btn,
    ]
    # One stretch splits the row; the always-present zone sits past it.
    gaps = [i for i in range(row.count()) if row.itemAt(i).widget() is None]
    assert len(gaps) == 1, "exactly one stretch separates the groups"
    assert gaps[0] < row.indexOf(mon.pill_btn)
    # #993: the Monitor's card hosts no action row — its controls ride the
    # global row; the pill keeps its own row (the accepted drift).
    assert mon.card.actions is None
    assert mon.card._actions_row is None


def test_the_session_controls_are_reachable_on_every_tab(make_monitor):
    """#991: the global bottom row is present on every tab and carries
    Start/Stop everywhere — the first-run journey's "press Start" is
    reachable from the tab the journey leaves the user on, not only from
    Live. #1031: Cancel left the row (discard lives on the pill's row and
    `tays cancel`) — the panel carries no Cancel button at all."""
    from PySide6.QtWidgets import QApplication

    mon = make_monitor(initial_tab=0)
    mon.show()
    QApplication.processEvents()
    assert mon._status.cancel_btn is None, "Cancel left the row (#1031)"
    for index in range(mon.tabs.count()):
        mon.tabs.setCurrentIndex(index)
        QApplication.processEvents()
        assert not mon._global_actions.isHidden(), f"row hidden on tab {index}"
        assert not mon._status.session_btn.isHidden(), f"Start hidden on tab {index}"


def test_the_global_row_toggles_contextual_controls_per_tab(make_monitor, monkeypatch):
    """#993: the global row's left group is contextual — Copy/Clear/Pin
    show on the Live tab (index 0) only. The right zone never changes:
    Show Pill rides the row on every tab, including the sparse ones
    (History, About), so no tab holds a single lonely button. The toggling
    is desktop-independent, so the desktop is pinned (#1029's KDE row
    carries no pin at all)."""
    from PySide6.QtWidgets import QApplication

    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "GNOME")
    monkeypatch.delenv("DESKTOP_SESSION", raising=False)
    mon = make_monitor(initial_tab=0)
    mon.show()
    QApplication.processEvents()
    contextual = (mon.copy_btn, mon.clear_btn, mon.pin_btn)
    for index in range(mon.tabs.count()):
        mon.tabs.setCurrentIndex(index)
        QApplication.processEvents()
        live = index == 0  # TAB_INDEX["monitor"] — the Live tab
        for btn in contextual:
            assert btn.isVisible() is live, (
                f"tab {index}: {btn.text()} visibility wrong"
            )
        assert mon.pill_btn.isVisible(), f"tab {index}: Show Pill missing"


def test_the_global_row_fits_at_the_default_window_width(make_monitor, monkeypatch):
    """#993: offscreen-verified at the shipped window width (620px, the
    ``resize`` default) in both schemes — every control on the global row
    stays visible and inside the row: nothing clips at the right end when
    the contextual group and the always-present zone share the row. The
    fit is for the general trio, so the desktop is pinned (#1029's KDE
    row carries no pin — and fits all the easier)."""
    from PySide6.QtWidgets import QApplication

    from type_as_you_speak import gui_wave

    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "GNOME")
    monkeypatch.delenv("DESKTOP_SESSION", raising=False)
    mon = make_monitor(initial_tab=0)
    mon.resize(620, 480)
    mon.show()
    QApplication.processEvents()
    row = mon._global_actions
    controls = (
        mon.copy_btn,
        mon.clear_btn,
        mon.pin_btn,
        mon.pill_btn,
        mon._status.session_btn,
    )
    for dark in (False, True):
        monkeypatch.setattr(gui_wave, "scheme_is_dark", lambda d=dark: d)
        mon._apply_scheme_chrome()
        QApplication.processEvents()
        for btn in controls:
            assert btn.isVisible(), f"control hidden at 620px (dark={dark})"
            assert btn.x() + btn.width() <= row.width(), (
                f"{btn.text()} clips the row at 620px (dark={dark}): "
                f"{btn.x() + btn.width()} > {row.width()}"
            )
    # The settings tab carries the widest left group (state label /
    # Reset / Open config file) — check it shares the row without clipping.
    mon.tabs.setCurrentIndex(2)
    QApplication.processEvents()
    assert mon._settings_actions.isVisible()
    assert mon._settings_actions.x() + mon._settings_actions.width() <= row.width(), (
        "the settings action group clips the row at 620px"
    )


def test_pill_button_mirrors_the_pills_reality(make_monitor, monkeypatch):
    """#686: the Live row's pill button shows Show Pill while no pill
    runs and Hide Pill while one does — however it got there — with the
    accessible name carrying the word alone. #688: the ◎ rides as a real
    button icon, so the word alone is the text."""
    from type_as_you_speak import lifecycle

    mon = make_monitor()
    monkeypatch.setattr(lifecycle, "pill_up", lambda: False)
    mon._update_pill_button()
    assert mon.pill_btn.text() == "Show Pill"
    assert mon.pill_btn.accessibleName() == "Show Pill"
    monkeypatch.setattr(lifecycle, "pill_up", lambda: True)
    mon._update_pill_button()
    assert mon.pill_btn.text() == "Hide Pill"
    assert mon.pill_btn.accessibleName() == "Hide Pill"


def test_pill_button_drives_both_paths(make_monitor, monkeypatch):
    """#686: Show opens the pill through the dictation start's race-safe
    detached launch; Hide signals the pill process (lifecycle owns both
    paths, pidfd-guarded). The click routes on the live state."""
    from type_as_you_speak import lifecycle

    mon = make_monitor()
    calls: list = []
    monkeypatch.setattr(lifecycle, "show_pill", lambda: calls.append("show"))
    monkeypatch.setattr(lifecycle, "stop_pill", lambda: calls.append("hide"))
    monkeypatch.setattr(lifecycle, "pill_up", lambda: False)
    mon.pill_btn.click()
    monkeypatch.setattr(lifecycle, "pill_up", lambda: True)
    mon.pill_btn.click()
    assert calls == ["show", "hide"]


def test_the_show_pill_button_opens_the_pill_while_the_monitor_is_up(
    make_monitor, monkeypatch, tmp_path
):
    """#917: the manual path must bypass the #834 auto-launch guard — the
    button lives inside the Monitor, so a guard on monitor_up() made the
    click a permanent no-op while the Monitor was open (the maintainer's
    test walk). The seam is pinned at the boundary, never by patching the
    function under test: a held monitor.lock stands in for the open
    window and a patched Popen for the detached launch."""
    import sys

    from type_as_you_speak import gui_wave, lifecycle

    # The portal probe reads through subprocess; this test patches Popen for
    # the detached launch, so the probe is silenced to keep its busctl call
    # out of the patched Popen.
    monkeypatch.setattr(gui_wave, "_read_portal_scheme", lambda: None)
    holder = lifecycle._acquire_lock("monitor.pid", None)  # the open Monitor
    assert holder is not None
    spawned: list = []
    monkeypatch.setattr(
        lifecycle.subprocess, "Popen", lambda argv, **kw: spawned.append(argv)
    )
    mon = make_monitor()  # the pill is down: no pill.lock holder in tmp
    mon.pill_btn.click()
    assert len(spawned) == 1
    assert spawned[0] == [sys.executable, "-m", "type_as_you_speak", "pill"]
    lifecycle._release_lock(holder)


def test_every_row_control_carries_an_icon(make_monitor):
    """#688: every control on the Live row carries its glyph as a real
    button icon — Qt centres an icon with its text as one unit, fixing
    the inline glyphs' baseline offset."""
    mon = make_monitor()
    for btn in (
        mon.copy_btn,
        mon.clear_btn,
        mon.pill_btn,
        mon.pin_btn,
    ):
        assert not btn.icon().isNull(), "a row control lost its glyph"


def test_row_glyphs_ride_the_scheme(make_monitor, monkeypatch):
    """#688/#992: the copy diamond keeps the scheme's accent; the row's
    other glyphs (Clear, the pill button, Pin) ride the ink like their
    words — the pill button's accent comes off ITS WORD. #992: the row
    wears the full register, so the accent still appears in the hover/
    focus border — the register's affordance, not the control's identity.
    A scheme flip redraws every glyph. The glyph set is the general trio
    plus the pill, so the desktop is pinned (#1029's KDE row carries no
    pin)."""
    from type_as_you_speak import gui_wave

    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "GNOME")
    monkeypatch.delenv("DESKTOP_SESSION", raising=False)
    mon = make_monitor()
    glyphs = (mon.copy_btn, mon.clear_btn, mon.pill_btn, mon.pin_btn)
    monkeypatch.setattr(gui_wave, "scheme_is_dark", lambda: False)
    mon._restyle_action_buttons()
    assert "a413ec" in mon.copy_btn.styleSheet()
    sheet = mon.pill_btn.styleSheet()
    base, _, affordances = sheet.partition("QPushButton:hover")
    assert gui_wave.current_palette()["ink"] in base
    assert "a413ec" not in base, "the pill's word rides the ink, not the accent"
    assert "a413ec" in affordances, "the register's hover/focus border is the accent"
    light = [b.icon().pixmap(16).toImage() for b in glyphs]
    monkeypatch.setattr(gui_wave, "scheme_is_dark", lambda: True)
    mon._restyle_action_buttons()
    assert "dea6f7" in mon.copy_btn.styleSheet()
    dark = [b.icon().pixmap(16).toImage() for b in glyphs]
    assert all(one != two for one, two in zip(light, dark, strict=True)), (
        "the flip redraws every glyph"
    )


def test_the_help_button_carries_its_glyph(make_monitor, monkeypatch):
    """#1052: the Help toggle is a registered action control like the
    rest of the window — the help mark rides the one icon mechanism
    (#688: a real centred icon, Qt centres icon and text as one unit),
    not a bare word among glyphs. The glyph rides the ink like the
    utility toggles' (Clear, the pill button, Pin — #714's roles), and
    the scheme flip redraws it like every registered glyph."""
    from type_as_you_speak import gui_card, gui_wave

    mon = make_monitor()
    btn = mon._help_btn
    assert not btn.icon().isNull(), "the Help button carries no glyph"
    assert btn.property(gui_card.ACTION_KIND_PROPERTY) == "help"
    monkeypatch.setattr(gui_wave, "scheme_is_dark", lambda: False)
    mon._restyle_action_buttons()
    light = btn.icon().pixmap(16).toImage()
    monkeypatch.setattr(gui_wave, "scheme_is_dark", lambda: True)
    mon._restyle_action_buttons()
    dark = btn.icon().pixmap(16).toImage()
    assert light != dark, "the flip redraws the Help glyph"


def test_every_raised_control_wears_the_register(make_monitor):
    """#992: one styling language — every raised action control in the
    window wears the designed register (the panel step, the stroke border,
    the radius and the padding, every state), no native holdouts. The
    inline FLAT glyph controls keep their flat inline form in the
    register's colours (the History rows' ◇/✕, the pager ‹ ›); the
    dictation-key combo's own clear button is system chrome, not an app
    action — neither family is a native holdout."""
    from PySide6.QtWidgets import QApplication, QPushButton

    from type_as_you_speak import gui_wave

    mon = make_monitor()
    # The session button wears the register once a session state exists —
    # drive one in (the unavailable Toggle is pinned separately: no glyph,
    # muted word, register chrome — #688's stance extended by #992, since
    # its disabled Cancel neighbour wears the register too).
    mon._status._reader.updated.emit({"running": False})
    mon.show()
    QApplication.processEvents()
    t = gui_wave.current_palette()

    def assert_register(btn):
        sheet = btn.styleSheet()
        assert t["panel"] in sheet, f"{btn.text()!r} wears no panel step"
        assert t["stroke"] in sheet, f"{btn.text()!r} wears no stroke border"
        assert "border-radius: 8px" in sheet, f"{btn.text()!r} lost the radius"
        assert "padding: 6px 14px" in sheet, f"{btn.text()!r} lost the padding"
        for state in (":hover", ":focus", ":checked", ":pressed", ":disabled"):
            assert state in sheet, f"{btn.text()!r} lacks the {state} state"

    # Every QPushButton in the window is a raised action control.
    pushed = mon.findChildren(QPushButton)
    assert pushed, "the walk found no buttons at all"
    for btn in pushed:
        assert_register(btn)
    # The History page's two raised text controls are QToolButtons —
    # they wear the register like the push buttons do.
    history_page = mon._settings.page("history")
    for tb in (history_page.delete_all_btn, history_page.map_button):
        assert_register(tb)


def test_the_register_follows_the_scheme(make_monitor, monkeypatch):
    """#992: the register rides the scheme — a flip re-wears every
    control from the new palette (panel, stroke, ink), the settings
    action row included: one language means one flip path too."""
    from PySide6.QtWidgets import QApplication

    from type_as_you_speak import gui_wave

    mon = make_monitor()
    mon._status._reader.updated.emit({"running": False})  # a styled session state
    mon.show()
    QApplication.processEvents()
    settings = mon._settings
    monkeypatch.setattr(gui_wave, "scheme_is_dark", lambda: True)
    mon._apply_scheme_chrome()
    QApplication.processEvents()
    dark = gui_wave.current_palette()
    for btn in (
        settings.reset_btn,
        mon.copy_btn,
        mon._status.session_btn,
        mon._help_btn,
    ):
        sheet = btn.styleSheet()
        assert dark["panel"] in sheet, f"{btn.text()!r} kept the light panel"
        assert dark["stroke"] in sheet, f"{btn.text()!r} kept the light stroke"
    monkeypatch.setattr(gui_wave, "scheme_is_dark", lambda: False)
    mon._apply_scheme_chrome()
    QApplication.processEvents()
    light = gui_wave.current_palette()
    for btn in (
        settings.reset_btn,
        mon.copy_btn,
        mon._status.session_btn,
        mon._help_btn,
    ):
        assert light["panel"] in btn.styleSheet(), f"{btn.text()!r} kept the dark panel"


def test_pill_button_carries_its_help_tip(make_monitor):
    """#686: like every control on the row, the pill button reads in
    the Help panel — the ◎ has no native tooltip."""
    from PySide6.QtCore import QEvent
    from PySide6.QtWidgets import QApplication

    from type_as_you_speak import gui_data

    mon = make_monitor()
    assert mon.pill_btn.toolTip() == ""
    QApplication.sendEvent(mon.pill_btn, QEvent(QEvent.Type.FocusIn))
    assert mon._help._heading.text() == "Pill"
    assert mon._help._body.toPlainText() == gui_data.TIPS["pill_toggle"]


def test_live_row_actions_drive_the_shared_bar_engine(make_monitor):
    """#682/#1031: the relocated buttons keep the panel's action machinery —
    Start fires the same subprocess path the standalone bar uses. Cancel
    left the Monitor's row (#1031); its machinery stays pinned on the
    surfaces that carry it (the standalone panel's test, the pill's)."""
    mon = make_monitor()
    ran: list = []
    mon._status._run_session_action = lambda kind: ran.append(kind)
    # Show a running session first so the toggle is live.
    mon._status._show_status({"running": True})
    mon._status.session_btn.click()
    assert ran == ["toggle"]


def test_double_click_on_display_surfaces_toggles(make_monitor, monkeypatch):
    """#682: the wave band and the status line toggle dictation on a
    double click — the same affordance the pill carries."""
    from PySide6.QtCore import QEvent, QPoint, Qt
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtWidgets import QApplication

    mon = make_monitor()
    mon.show()
    toggles: list = []
    monkeypatch.setattr(mon._status, "toggle", lambda: toggles.append(1))

    def send(surface):
        centre = surface.mapToGlobal(QPoint(5, 5))
        QApplication.sendEvent(
            surface,
            QMouseEvent(
                QEvent.Type.MouseButtonDblClick,
                QPoint(5, 5),
                centre,
                Qt.MouseButton.LeftButton,
                Qt.MouseButton.LeftButton,
                Qt.KeyboardModifier.NoModifier,
            ),
        )

    send(mon.card.wave)
    send(mon.card.status_row)
    assert toggles == [1, 1]


def test_status_line_and_waveform_note_the_double_click(make_monitor):
    """#682: the help panel notes the affordance on both surfaces."""
    from type_as_you_speak import gui_data

    mon = make_monitor()
    assert mon._help_targets[mon.card.status_row] == (
        "Status line",
        gui_data.TIPS["status_line"],
    )
    assert "double click" in gui_data.TIPS["waveform"]


def test_wayland_pin_button_carries_the_wayland_tip(make_monitor, monkeypatch):
    """The Wayland variant explains why the button can't pin, then points at
    the detected desktop's own control (issue #267). #1029: KDE is no longer
    here - on KDE the button is gone from the row and the settings checkbox
    carries the desktop-side steps; this covers the desktops that keep the
    button."""
    from type_as_you_speak import gui_data, monitor as m

    monkeypatch.setattr(m, "_on_wayland", lambda: True)
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "GNOME")
    monkeypatch.delenv("DESKTOP_SESSION", raising=False)
    mon = make_monitor()
    tip = mon._help_targets[mon.pin_btn][1]
    assert tip.startswith(gui_data.TIPS["pin_wayland"])
    assert "Window on Top" in tip


@pytest.mark.parametrize(
    ("desktop", "expected"),
    [
        ("GNOME", "Window on Top"),
        ("X-Cinnamon", "window controls"),
    ],
    ids=["gnome", "generic-fallback"],
)
def test_pin_guidance_is_desktop_aware(make_monitor, monkeypatch, desktop, expected):
    """The Wayland explanation follows the detected desktop (issue #267):
    GNOME needs an extension, and everything else gets the generic pointer.
    #1029: KDE left this walk - on KDE the pin button is gone from the row
    and the settings checkbox carries the desktop-side steps instead."""
    from type_as_you_speak import monitor as m

    monkeypatch.setattr(m, "_on_wayland", lambda: True)
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", desktop)
    monkeypatch.delenv("DESKTOP_SESSION", raising=False)
    mon = make_monitor()
    mon.pin_btn.click()
    msg = mon.statusBar().currentMessage()
    assert msg.startswith("Pinning is up to the desktop on Wayland.")
    assert expected in msg


# ---- close cleans up every timer and owned resource -------------------------


def test_close_stops_the_polling_timers_and_shared_bar(make_monitor):
    mon = make_monitor()
    # The fixture stopped the timers; restart them to prove close() stops them.
    mon._t_wave.start()
    mon._t_text.start()
    mon._t_req.start()
    mon._status._timer.start()
    mon._settings._timer.start()
    assert mon._t_wave.isActive() and mon._status._timer.isActive()

    mon.close()
    assert not mon._t_wave.isActive()
    assert not mon._t_text.isActive()
    assert not mon._t_req.isActive()
    assert not mon._status._timer.isActive()
    assert not mon._settings._timer.isActive()


def test_close_shuts_down_an_in_flight_download(make_monitor):
    mon = make_monitor()
    shut: list = []

    class _Download:
        def shutdown(self) -> None:
            shut.append(1)

    mon._settings._download = _Download()
    mon.close()
    assert shut == [1], "the monitor owns the embedded settings' download lifetime"


# ---- window structure: one flat level, one implementation, no duplication ----


def test_window_has_one_flat_tab_strip(make_monitor):
    mon = make_monitor()
    assert mon.tabs.count() == 7
    # #677: History sits next to Live; the settings family follows,
    # About stays last.
    assert [mon.tabs.tabText(i) for i in range(7)] == [
        "Live",
        "History",
        "Model && device",
        "System",
        "Corrections",
        "Typing/Stability",
        "About",
    ]


def test_settings_tabs_wrap_the_shared_settings_pages(make_monitor):
    """Issue #224: the settings-family pages are scroll-wrapped so their
    heights no longer prop the window up - but the wrap must not duplicate or
    replace the page. Each tab is a QScrollArea whose ``widget()`` IS the same
    page object the settings window builds (one implementation, not a copy)."""
    from PySide6.QtWidgets import QScrollArea

    mon = make_monitor()
    for index, key in (
        (1, "history"),
        (2, "model"),
        (3, "system"),
        (4, "corrections"),
        (5, "typing_stability"),
    ):
        tab = mon.tabs.widget(index)
        assert isinstance(tab, QScrollArea), (
            f"tab {mon.tabs.tabText(index)} must be scroll-wrapped so a short "
            "window scrolls the page instead of cropping it"
        )
        assert tab.widget() is mon._settings.page(key), (
            "the wrapped page must be the SAME page the settings window "
            "builds - one implementation, not a copy"
        )


def test_no_tab_hides_a_nested_tab_widget(make_monitor):
    """The #222 contract: one navigation level — no window shows tabs within
    tabs. No tab page may itself contain a tab widget."""
    from PySide6.QtWidgets import QTabWidget

    mon = make_monitor()
    for i in range(mon.tabs.count()):
        nested = mon.tabs.widget(i).findChildren(QTabWidget)
        assert not nested, f"tab {mon.tabs.tabText(i)} contains nested tabs"


def test_settings_window_is_a_hidden_helper_not_a_tab(make_monitor):
    mon = make_monitor()
    assert mon._settings.parent() is mon, (
        "the embedded settings window is a hidden logic owner, composed "
        "through its pages — never shown itself"
    )
    assert all(mon.tabs.widget(i) is not mon._settings for i in range(mon.tabs.count()))


def test_action_row_shows_only_on_the_settings_tabs(make_monitor):
    """One window, switched through every tab — pins the initial state and the
    switching without building a QML-hosting window per tab."""
    mon = make_monitor(initial_tab=0)
    assert mon._settings_actions.isHidden()  # Monitor: hidden
    for index in range(5):
        mon.tabs.setCurrentIndex(index)
        assert mon._settings_actions.isHidden() == (index not in mon._SETTINGS_TABS), (
            f"the Save row must show on tab {index} only if it is a settings-family tab"
        )


def test_about_tab_is_the_shared_about_view(make_monitor):
    from PySide6.QtWidgets import QScrollArea

    from type_as_you_speak import gui_settings

    mon = make_monitor()
    tab = mon.tabs.widget(6)
    assert isinstance(tab, QScrollArea), (
        "About is scroll-wrapped like the rest of the settings family: its "
        "command table must not prop the window's height floor up"
    )
    assert isinstance(tab.widget(), gui_settings.AboutView)


def test_monitor_scope_is_the_shared_waveform_qml(make_monitor):
    from pathlib import Path

    mon = make_monitor()
    assert Path(mon._wave_qml_path).name == "waveform.qml"
    assert Path(mon._wave_qml_path).is_file(), (
        "the monitor must ship and load the shared waveform.qml"
    )


def test_start_stop_button_cannot_take_focus(make_monitor):
    from PySide6.QtCore import Qt

    mon = make_monitor()
    assert mon._status.session_btn.focusPolicy() == Qt.FocusPolicy.NoFocus, (
        "a focusable Start/Stop would be re-triggered by the dictation it mirrors "
        "(the start/stop loop)"
    )
    # #1031: Cancel left the Monitor's row entirely — there is no button
    # to guard here; the surfaces that still carry it pin their own guard
    # (the standalone panel's test).
    assert mon._status.cancel_btn is None


def test_help_button_and_its_close_cannot_take_focus(make_monitor):
    """Issue #243: the Help button is checkable and the panel carries a ✕ -
    if either holds focus, the dictated space/enter the window mirrors
    toggles the panel open and shut with every word (the flash)."""
    from PySide6.QtCore import Qt

    mon = make_monitor()
    assert mon._help_btn.focusPolicy() == Qt.FocusPolicy.NoFocus, (
        "a focusable Help button is toggled open and shut by the dictation it mirrors"
    )
    assert mon._help._close_btn.focusPolicy() == Qt.FocusPolicy.NoFocus, (
        "a focusable ✕ is closed by the dictation it mirrors"
    )


def test_f1_toggles_the_help_panel(make_monitor):
    """F1 is the keyboard path NoFocus takes away from the Help button
    (issue #243): F1 is never part of dictated text, so the shortcut cannot
    be re-triggered by the session it mirrors. Shown window only - Qt
    delivers shortcuts through the focused window's shortcut map."""
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QKeyEvent
    from PySide6.QtWidgets import QApplication

    mon = make_monitor()
    mon.show()
    # The shortcut map only matches once the window is exposed - one event-
    # loop pass after show() (probed: a shown-but-unprocessed window takes
    # no shortcuts).
    QApplication.processEvents()

    def press_f1():
        QApplication.sendEvent(
            mon,
            QKeyEvent(QEvent.Type.KeyPress, Qt.Key_F1, Qt.KeyboardModifier.NoModifier),
        )

    press_f1()
    assert mon._help_open and mon._help.isVisible()
    assert mon._help_btn.isChecked()
    press_f1()
    assert not mon._help_open and not mon._help.isVisible()
    assert not mon._help_btn.isChecked()


def test_window_opens_on_the_requested_tab(make_monitor):
    assert make_monitor(initial_tab=1).tabs.currentIndex() == 1
    mon = make_monitor(initial_tab=3)
    assert mon.tabs.currentIndex() == 3
    assert not mon._settings_actions.isHidden(), (
        "a settings-family initial tab must start with the action row shown"
    )


# ---- issue #224: proportions, min-width floor, naming -------------------------


def test_window_title_uses_the_dictation_name(make_monitor):
    """The title names the product both ways: "Dictation" first, the full
    project name and the version in parentheses - the same header the About
    tab shows on its first line."""
    from type_as_you_speak import __version__

    mon = make_monitor()
    assert mon.windowTitle() == f"tays Dictation ({__version__})"


def test_status_bar_opens_on_an_idle_placeholder(make_monitor):
    """The bar never sits blank on load: it opens stating the idle state."""
    mon = make_monitor()
    assert mon.statusBar().currentMessage() == "tays Dictation: stopped"


def test_waveform_pane_leads_the_transcript(make_monitor):
    """Issue #224: the scope leads the split and the transcript follows - the
    waveform pane is the bigger of the two (it used to be the other way)."""
    from PySide6.QtWidgets import QApplication

    mon = make_monitor()  # opens on the Monitor tab (index 0)
    mon.show()
    for _ in range(3):
        QApplication.processEvents()
    assert mon.wave.height() > mon.transcript.height()


def test_settings_tabs_have_no_horizontal_scrollbar(make_monitor):
    """Issue #224: the window carries a minimum-width floor computed from the
    content, so shrinking never crops a settings page sideways. At the narrowest
    the window will go, no settings tab may show a horizontal scrollbar - About
    included (its command table is scroll-wrapped with the rest)."""
    from PySide6.QtWidgets import QApplication, QScrollArea

    mon = make_monitor()
    mon.show()
    QApplication.processEvents()

    # Shrink as far as asked; the window settles at its floor.
    mon.resize(120, 480)
    for _ in range(3):
        QApplication.processEvents()

    widest = max(
        mon.tabs.widget(i).widget().minimumSizeHint().width() for i in (1, 2, 3)
    )
    assert mon.width() >= widest, (
        f"window settled at {mon.width()}, below the widest page ({widest})"
    )
    for i in (1, 2, 3, 4):
        mon.tabs.setCurrentIndex(i)
        QApplication.processEvents()
        area = mon.tabs.widget(i)
        assert isinstance(area, QScrollArea)
        hs = area.horizontalScrollBar()
        assert not (hs.isVisible() and hs.maximum() > 0), (
            f"tab {mon.tabs.tabText(i)} shows a horizontal scrollbar"
        )


# ---- status-line routing (the embedded window is never visible) ---------------


def test_settings_status_messages_land_in_the_monitor_status_bar(make_monitor):
    """The embedded settings window has no visible status bar of its own —
    its messages (reloaded/saved, download results) must travel to the
    monitor's status bar via the feedback signal."""
    mon = make_monitor()
    mon._settings.reload()
    assert "reloaded" in mon.statusBar().currentMessage().lower()


def test_a_finished_session_leaves_the_bar_on_the_idle_words(make_monitor, monkeypatch):
    """Issue #224: the bar opens on the idle state's words and a session that
    ends shows the same words again - the CLI's stop line is terminal copy,
    and mirroring it left two names for one state side by side."""
    import subprocess

    mon = make_monitor()

    def fake_tays(*args):
        assert args == ("toggle",)
        return subprocess.CompletedProcess([], 0, "tays: stopped\n")

    monkeypatch.setattr(mon._settings, "_tays", fake_tays)
    mon._status._session_clicked()
    wait_until(lambda: not mon._status._action_in_flight)
    assert mon.statusBar().currentMessage() == "tays Dictation: stopped"


def test_a_started_session_keeps_the_cli_feedback_line(make_monitor, monkeypatch):
    """The other direction: a session that just started still reports the
    CLI's launch line - the idle words are the stopped state's, not the
    started one's."""
    import subprocess

    mon = make_monitor()

    reader = mon._status._reader
    monkeypatch.setattr(
        reader, "refresh", lambda **_: reader.updated.emit({"running": True})
    )

    def fake_tays(*args):
        assert args == ("toggle",)
        return subprocess.CompletedProcess([], 0, "session launched\n")

    monkeypatch.setattr(mon._settings, "_tays", fake_tays)
    mon._status._session_clicked()
    wait_until(lambda: not mon._status._action_in_flight)
    assert mon.statusBar().currentMessage() == "session launched"


def test_a_refused_start_shows_why_in_the_bar(make_monitor, monkeypatch):
    """#288 first-load walk: Start with nothing downloaded used to fall back
    to the idle words, swallowing the CLI's warning — the duck, the death
    and the restore all happened with no word in the UI. A non-zero exit
    with a reason must put that reason on the bar."""
    import subprocess

    mon = make_monitor()

    def fake_tays(*args):
        assert args == ("toggle",)
        return subprocess.CompletedProcess(
            [],
            2,
            "tays: Model is not cached. Use the GUI "
            "Download button or `tays download` before strict "
            "offline dictation.\n",
        )

    monkeypatch.setattr(mon._settings, "_tays", fake_tays)
    mon._status._session_clicked()
    wait_until(lambda: not mon._status._action_in_flight)
    assert "not cached" in mon.statusBar().currentMessage()


def test_a_first_open_with_nothing_cached_points_at_download(make_monitor):
    """#288 fresh-install walk: the first open with no model to dictate
    must not rely on a status-bar line nobody reads — it switches to the
    Model tab and flashes the Download button once. The guidance waits
    for the window to land (a flash during the first paint is invisible);
    tests fire it without waiting out the timer."""
    mon = make_monitor()
    mon.show()
    assert mon._guidance_timer.isActive()
    mon._first_run_guidance()
    assert mon.tabs.currentIndex() == 2  # Model & device
    assert mon._settings.dl_btn.graphicsEffect() is not None


def test_a_first_open_with_a_cached_model_stays_put(make_monitor, monkeypatch):
    """Dictation can start: there is nothing to guide anyone to."""
    from type_as_you_speak import gui_system

    monkeypatch.setattr(gui_system, "_model_available", lambda name: True)
    mon = make_monitor()
    mon.show()
    mon._first_run_guidance()
    assert mon.tabs.currentIndex() == 0  # Live — untouched
    assert mon._settings.dl_btn.graphicsEffect() is None


def test_the_guidance_flashes_even_when_the_model_tab_is_already_open(
    make_monitor,
):
    # `tays gui` opens on the settings pages — the flash still fires, the
    # tab simply doesn't move.
    mon = make_monitor(initial_tab=2)
    mon.show()
    mon._first_run_guidance()
    assert mon.tabs.currentIndex() == 2
    assert mon._settings.dl_btn.graphicsEffect() is not None


def test_a_refused_start_relabels_the_bar_and_guides(make_monitor, monkeypatch):
    """#288 walk: the bar speaks "Dictation:", never the CLI's
    "tays:" — and a refusal points at the Download button,
    so the warning and the fix arrive together."""
    import subprocess

    mon = make_monitor()
    mon.show()

    def fake_tays(*args):
        assert args == ("toggle",)
        return subprocess.CompletedProcess(
            [],
            2,
            "tays: Model is not cached. Use the GUI "
            "Download button or `tays download` before strict "
            "offline dictation.\n",
        )

    monkeypatch.setattr(mon._settings, "_tays", fake_tays)
    mon._status._session_clicked()
    wait_until(lambda: not mon._status._action_in_flight)
    message = mon.statusBar().currentMessage()
    assert message.startswith("tays Dictation: ")
    assert "not cached" in message
    assert mon.tabs.currentIndex() == 2  # the refusal guided the window too
    assert mon._settings.dl_btn.graphicsEffect() is not None


def _stub_engine(mon, monkeypatch, engine, tools_missing, model_cached):
    """Point the guidance predicate at a fixed engine state, hermetically:
    the radio value, the tools check and the cache check are all stubbed so
    the test needs neither the torch chain nor a model download. The stubs
    target the controller — the rule's data owner since #803 (the window's
    delegates route to it at call time, so this is the one seam)."""
    lc = mon._settings._lifecycle
    monkeypatch.setattr(lc, "_engine_value", lambda: engine)
    monkeypatch.setattr(
        lc, "_tools_missing", lambda: ["torch"] if tools_missing else []
    )
    monkeypatch.setattr(lc, "_gpu_tools_gap", lambda: False)
    monkeypatch.setattr(lc, "_model_cached", lambda name: model_cached)


def test_a_torch_engine_with_missing_tools_flashes_install_not_download(
    make_monitor,
    monkeypatch,
):
    """#288 walk: granite with the model already downloaded but the tools
    missing refused Start — the guidance must point at Install system
    tools, the button the refusal names, not Download."""
    mon = make_monitor()
    _stub_engine(mon, monkeypatch, "granite", tools_missing=True, model_cached=True)
    mon.show()
    mon._first_run_guidance()
    assert mon.tabs.currentIndex() == 2
    assert mon._settings.install_btn.graphicsEffect() is not None
    assert mon._settings.dl_btn.graphicsEffect() is None


def test_tools_come_before_a_missing_model(make_monitor, monkeypatch):
    """Both blockers at once: the documented order (Install system tools,
    then Download / verify) picks the target — one rule, every engine."""
    mon = make_monitor()
    _stub_engine(mon, monkeypatch, "parakeet", tools_missing=True, model_cached=False)
    mon.show()
    mon._first_run_guidance()
    assert mon._settings.install_btn.graphicsEffect() is not None
    assert mon._settings.dl_btn.graphicsEffect() is None


def test_a_torch_engine_with_tools_but_no_model_flashes_download(
    make_monitor,
    monkeypatch,
):
    mon = make_monitor()
    _stub_engine(mon, monkeypatch, "parakeet", tools_missing=False, model_cached=False)
    mon.show()
    mon._first_run_guidance()
    assert mon._settings.dl_btn.graphicsEffect() is not None
    assert mon._settings.install_btn.graphicsEffect() is None


def test_a_ready_engine_gets_no_guidance(make_monitor, monkeypatch):
    """Tools present, model cached — dictation can start: nothing to
    point at, whichever engine it is."""
    mon = make_monitor()
    _stub_engine(mon, monkeypatch, "granite", tools_missing=False, model_cached=True)
    mon.show()
    mon._first_run_guidance()
    assert mon.tabs.currentIndex() == 0  # untouched
    assert mon._settings.dl_btn.graphicsEffect() is None
    assert mon._settings.install_btn.graphicsEffect() is None


# ---- the first-run journey (#990): callout row, step guide, advance -------


def test_a_blocked_first_open_begins_the_journey_and_raises_the_callout(
    make_monitor,
):
    """#990: the flash gets attention; the callout row communicates it.
    A blocked first open begins the journey (Step 1) and the row rises
    beside the pointed-at control — Download for whisper — with the
    first-model language; the install slot stays hidden."""
    from PySide6.QtWidgets import QApplication

    mon = make_monitor()
    mon.show()
    QApplication.processEvents()
    mon._first_run_guidance()
    s = mon._settings
    assert s.journey_state() == (True, 1)
    assert s.callout_download.isVisible(), "the callout did not rise"
    assert not s.callout_install.isVisible()
    assert s.callout_download.text() == (
        "Whisper is chosen by default (small.en — good everyday balance "
        "- the default for most people; it needs nothing extra). Choose "
        "Download to fetch it; it stays on this machine. You may pick "
        "another engine instead."
    )


def test_the_callout_moves_to_install_for_a_tooling_engine(make_monitor, monkeypatch):
    """#990's consistency directive: the Install system tools button
    carries the same callout as Download — one mechanism, drawn beside
    whichever control the guidance points at, with the tooling-harness
    language."""
    from PySide6.QtWidgets import QApplication

    mon = make_monitor()
    _stub_engine(mon, monkeypatch, "granite", tools_missing=True, model_cached=True)
    mon.show()
    QApplication.processEvents()
    mon._first_run_guidance()
    s = mon._settings
    assert s.journey_state() == (True, 1)
    assert s.callout_install.isVisible(), "the callout did not move to Install"
    assert not s.callout_download.isVisible()
    assert s.callout_install.text() == (
        "Granite needs its system tools before the model can run. Choose "
        "Install system tools first, then Download."
    )


def test_choosing_a_tooling_engine_switches_the_callout_language(
    make_monitor, monkeypatch
):
    """#990: choosing another engine switches the row's language to the
    harness step and moves the callout to Install system tools — the
    engine radios' own hook (the controller's applicability pass)
    refreshes the row, no second mechanism."""
    from PySide6.QtWidgets import QApplication

    mon = make_monitor()
    lc = mon._settings._lifecycle
    state = {"engine": "whisper", "tools_missing": False}
    monkeypatch.setattr(lc, "_engine_value", lambda: state["engine"])
    monkeypatch.setattr(
        lc, "_tools_missing", lambda: ["torch"] if state["tools_missing"] else []
    )
    monkeypatch.setattr(lc, "_gpu_tools_gap", lambda: False)
    monkeypatch.setattr(lc, "_model_cached", lambda name: False)
    mon.show()
    QApplication.processEvents()
    mon._first_run_guidance()
    s = mon._settings
    assert s.callout_download.isVisible()
    # The user picks granite: the radios' hook runs the refresh.
    state["engine"] = "granite"
    state["tools_missing"] = True
    lc._apply_engine_state()
    QApplication.processEvents()
    assert s.callout_install.isVisible(), "the callout did not follow the engine"
    assert not s.callout_download.isVisible()
    assert "Granite needs its system tools" in s.callout_install.text()


def test_the_model_row_follows_the_slider_selection(make_monitor, monkeypatch):
    """#1080 walk: the row follows the selection, it does not linger —
    picking an uncached notch begins the journey and raises the row,
    moving to the cached model stands it down. The slider's own hook
    runs the same single implementations the engine radios use; the
    maintainer's walk found the row frozen on the stale choice."""
    from PySide6.QtWidgets import QApplication

    mon = make_monitor()
    lc = mon._settings._lifecycle
    monkeypatch.setattr(lc, "_model_cached", lambda name: name == "small.en")
    mon.show()
    QApplication.processEvents()
    s = mon._settings
    # The row lives on the Model & device tab — found by its title, the
    # tab order is the monitor's, not this test's assumption.
    model_tab = next(
        i for i in range(mon.tabs.count()) if "Model" in mon.tabs.tabText(i)
    )
    mon.tabs.setCurrentIndex(model_tab)
    QApplication.processEvents()
    slider = s._fields["model_name"]
    default_pos = slider.value()  # the everyday balance the walk starts from
    # A blocked pick begins the journey and raises the row.
    slider.setValue(slider.maximum())
    QApplication.processEvents()
    assert s.journey_state()[0], "the blocked pick did not begin the journey"
    assert s.callout_download.isVisible(), "the row did not rise on the pick"
    # Moving back to the cached model stands it down.
    slider.setValue(default_pos)
    QApplication.processEvents()
    assert not s.callout_download.isVisible(), "the row lingered on the stale pick"


def test_a_reload_does_not_begin_the_journey_on_the_model_slider(
    make_monitor, monkeypatch
):
    """#1028's lesson on the model row: a reload's programmatic set is
    not a user choice — the journey stays dismissed across a reload even
    with an uncached model selected. The non-default model matters: the
    reload's restore MOVES the slider, so its valueChanged fires under
    the guard and the guard is what holds."""
    from PySide6.QtWidgets import QApplication

    from type_as_you_speak import config, gui_data

    mon = make_monitor()
    lc = mon._settings._lifecycle
    monkeypatch.setattr(lc, "_model_cached", lambda name: False)
    mon.show()
    QApplication.processEvents()
    s = mon._settings
    s.journey_end()  # the dismissal is respected
    # A model the slider moves to: the last notch's name.
    last = gui_data._model_name_at(
        len(gui_data.MODEL_RANKS) - 1, gui_data.LANGUAGES[1][0]
    )
    path = config.user_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f'model_name = "{last}"\n', encoding="utf-8")
    s.reload()  # the programmatic slider set runs under the reload guard
    QApplication.processEvents()
    assert s.journey_state() == (False, 0), "a reload began the journey"
    assert s.callout_download.isHidden()


# ---- the #1083 QA walk: wording, verify, error ink, two-switch tracking ----


def test_the_step_one_wording_differentiates_an_existing_user_from_a_first_run(
    make_monitor, monkeypatch
):
    """#1083 QA walk: the step-1 language catered to first-run users even
    for an existing one — "fetch your first model" for a maintainer who
    already had models on the machine. The signal is the machine's cache:
    any model cached means the plain, actionable language (the model
    named, the action named — no engine lecture, no "first"); nothing
    cached keeps #990's teaching language."""
    from PySide6.QtWidgets import QApplication

    from type_as_you_speak import gui_system

    mon = make_monitor()
    lc = mon._settings._lifecycle
    state = {"any_cached": True}
    monkeypatch.setattr(lc, "_model_cached", lambda name: False)
    monkeypatch.setattr(gui_system, "_any_model_cached", lambda: state["any_cached"])
    mon.show()
    QApplication.processEvents()
    s = mon._settings
    slider = s._fields["model_name"]
    # The blocked pick begins the journey and raises the row.
    slider.setValue(slider.maximum())
    QApplication.processEvents()
    assert s.journey_state() == (True, 1)
    text = s.callout_download.text()
    assert text.startswith("large-v3 is not on this machine yet"), text
    assert "choose Download to fetch it" in text
    assert "first model" not in text
    assert "by default" not in text
    # The first-run half: nothing cached keeps the teaching language.
    state["any_cached"] = False
    lc.refresh_callouts()
    QApplication.processEvents()
    text = s.callout_download.text()
    assert "by default" in text
    assert "not on this machine" not in text


def test_the_step_one_callout_names_a_cached_sibling_size(make_monitor, monkeypatch):
    """#1164: the maintainer switched Cohere's size from the cached nano to
    2.0 and read the callout as the model having disappeared. When the
    selected size is not cached but another size of the same engine is,
    the callout names the cached one so the size change cannot read as a
    lost model."""
    from PySide6.QtWidgets import QApplication

    from type_as_you_speak import gui_system, torch_backend

    mon = make_monitor()
    s = mon._settings
    s._eng_btns["cohere"].setChecked(True)
    QApplication.processEvents()
    # The selected size (2.0) is not cached; the sibling (2.0-nano) is.
    monkeypatch.setattr(gui_system, "_any_model_cached", lambda: True)
    monkeypatch.setattr(
        gui_system, "_cohere_available", lambda name: name == "2.0-nano"
    )
    # Cohere's guidance target is the download button only while its torch
    # tools are present; without them the step-one row is the tools line and
    # this callout never rises. The test is about the model register, so the
    # fixture declares the tools present rather than reading the host's.
    monkeypatch.setattr(torch_backend, "missing_deps", lambda: [])
    # A blocked pick begins the journey and raises the row.
    s.cohere_slider.setValue(1)  # "2.0"
    QApplication.processEvents()
    text = s.callout_download.text()
    assert text.startswith("2.0 is not on this machine yet"), text
    assert "2.0-nano is cached on this machine" in text


def test_the_model_summary_names_a_cached_sibling_size(make_monitor, monkeypatch):
    """#1164: the compact line under the picker says the same — the
    selected size is not downloaded, but the engine's other cached size
    is named so it does not read as lost."""
    from PySide6.QtWidgets import QApplication

    from type_as_you_speak import gui_system

    mon = make_monitor()
    s = mon._settings
    s._eng_btns["cohere"].setChecked(True)
    QApplication.processEvents()
    monkeypatch.setattr(gui_system, "_any_model_cached", lambda: True)
    monkeypatch.setattr(
        gui_system, "_cohere_available", lambda name: name == "2.0-nano"
    )
    s.cohere_slider.setValue(1)  # "2.0"
    QApplication.processEvents()
    label = s.model_label.text()
    assert label.startswith("cohere-transcribe-2.0 · 4.3 GB · not downloaded"), label
    assert "2.0-nano is cached" in label


def test_no_sibling_mention_when_no_other_size_is_cached(make_monitor, monkeypatch):
    """#1164's negative: with no other size of the engine cached, the
    callout and the line stay silent about siblings."""
    from PySide6.QtWidgets import QApplication

    from type_as_you_speak import gui_system

    mon = make_monitor()
    s = mon._settings
    s._eng_btns["cohere"].setChecked(True)
    QApplication.processEvents()
    monkeypatch.setattr(gui_system, "_any_model_cached", lambda: True)
    monkeypatch.setattr(gui_system, "_cohere_available", lambda name: False)
    s.cohere_slider.setValue(1)  # "2.0"
    QApplication.processEvents()
    assert "is cached on this machine" not in s.callout_download.text()
    assert "not downloaded" in s.model_label.text()
    assert "is cached" not in s.model_label.text()


def test_the_step_one_pitch_reads_the_models_own_note(make_monitor, monkeypatch):
    """#1083 QA walk: large-v3 was pitched with small.en's "everyday
    balance" — the pitch clause reads the selected model's own note
    (setup.MODELS' third column, the fact's home) instead of a hardcoded
    one. The teaching language stays for the first-run user."""
    from PySide6.QtWidgets import QApplication

    mon = make_monitor()
    lc = mon._settings._lifecycle
    monkeypatch.setattr(lc, "_model_cached", lambda name: False)
    mon.show()
    QApplication.processEvents()
    s = mon._settings
    slider = s._fields["model_name"]
    default_pos = slider.value()  # small.en — the everyday balance
    slider.setValue(slider.maximum())  # large-v3 — the heaviest
    QApplication.processEvents()
    text = s.callout_download.text()
    assert "large-v3 — highest accuracy" in text, text
    assert "everyday balance" not in text
    slider.setValue(default_pos)
    QApplication.processEvents()
    text = s.callout_download.text()
    assert "small.en — good everyday balance" in text, text


def test_a_custom_model_names_itself_without_a_pitch(make_monitor, monkeypatch):
    """#1083 QA walk (the config edit): the maintainer's config carried an
    off-slider model name ("smalla.en") — the teaching language names it
    as-is; the pitch clause is the model's own note, and an unknown name
    has none, so the row never invents a pitch for it."""
    from PySide6.QtWidgets import QApplication

    from type_as_you_speak import config

    mon = make_monitor()
    lc = mon._settings._lifecycle
    monkeypatch.setattr(lc, "_model_cached", lambda name: False)
    path = config.user_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('model_name = "smalla.en"\n', encoding="utf-8")
    mon.show()
    QApplication.processEvents()
    mon._settings.reload()  # the off-slider name lands as the custom model
    QApplication.processEvents()
    mon._first_run_guidance()  # the blocked open begins the journey
    QApplication.processEvents()
    s = mon._settings
    assert s.journey_state() == (True, 1)
    text = s.callout_download.text()
    assert "(smalla.en; it needs nothing extra)" in text, text


def test_the_row_follows_two_model_switches_in_both_directions(
    make_monitor, monkeypatch
):
    """#1083 QA walk's "switch twice" finding, pinned both ways: the row's
    tracking is the choice's own — uncached to uncached keeps it (re-pointed
    at the new model), the cached model stands it down, and a later uncached
    pick raises it again. Nothing here is a stale row: every rise and
    stand-down follows the selection through the one refresh."""
    from PySide6.QtWidgets import QApplication

    mon = make_monitor()
    lc = mon._settings._lifecycle
    monkeypatch.setattr(lc, "_model_cached", lambda name: name == "small.en")
    mon.show()
    QApplication.processEvents()
    s = mon._settings
    # The row lives on the Model & device tab — found by its title.
    model_tab = next(
        i for i in range(mon.tabs.count()) if "Model" in mon.tabs.tabText(i)
    )
    mon.tabs.setCurrentIndex(model_tab)
    QApplication.processEvents()
    slider = s._fields["model_name"]
    default_pos = slider.value()  # small.en — the cached model
    # First switch: uncached — the journey begins, the row rises.
    slider.setValue(slider.maximum())
    QApplication.processEvents()
    assert s.journey_state()[0], "the blocked pick did not begin the journey"
    assert s.callout_download.isVisible()
    assert "large-v3" in s.callout_download.text()
    # Second switch: still uncached — the row stays, re-pointed.
    slider.setValue(slider.maximum() - 1)
    QApplication.processEvents()
    assert s.callout_download.isVisible(), (
        "the row vanished on the second uncached switch"
    )
    assert "large-v3-turbo" in s.callout_download.text()
    # The cached model: the row stands down.
    slider.setValue(default_pos)
    QApplication.processEvents()
    assert not s.callout_download.isVisible(), "the row lingered on the cached pick"
    # A later uncached pick: the row rises again.
    slider.setValue(default_pos + 1)  # medium.en
    QApplication.processEvents()
    assert s.callout_download.isVisible(), "the row did not rise again"
    assert "medium.en" in s.callout_download.text()


def test_verify_reports_on_the_model_tab_and_advances_in_its_own_words(
    make_monitor, monkeypatch
):
    """#1083 QA walk: Verify left the user with nothing — a flash, a
    status-line message that said "downloaded" for a run that downloaded
    nothing. A verify-only run (the model already cached, no repair)
    reports where the button is: the label says Verified, the status line
    agrees, and the journey's advance wears the verified wording."""
    from PySide6.QtWidgets import QApplication

    from type_as_you_speak import gui_settings as gs

    mon = make_monitor()
    lc = mon._settings._lifecycle
    monkeypatch.setattr(lc, "_model_cached", lambda name: True)

    class FakeJob:
        running = False

        def __init__(self, parent=None):
            self.finished = type("Sig", (), {"connect": lambda self, fn: None})()
            self.phase = type("Sig", (), {"connect": lambda self, fn: None})()

        def start(self, engine, model, *, force=False):
            self.running = True

        def deleteLater(self):
            pass

        def shutdown(self):
            pass

    monkeypatch.setattr(gs, "ModelDownload", FakeJob)
    mon.show()
    QApplication.processEvents()
    s = mon._settings
    # The #1084 stuck state the walk hit: the journey is active at Step 1
    # while the selected model is cached.
    s.journey_begin()
    assert s.journey_state() == (True, 1)
    s._download_clicked()  # the cached model: a verify-only run
    # The in-flight text claims no download that is not happening — the
    # same ruling as the outcome wording (#1085).
    assert lc.model_label.text() == "Verifying model files…", lc.model_label.text()
    lc._download_finished("ready", 0)
    QApplication.processEvents()
    assert s.journey_state() == (True, 2), "the advance did not fire"
    assert lc.model_label.text() == "Verified — model files complete and valid."
    # The status line carries the advance's own words — the row and the
    # bar agree through the one implementation.
    assert "press Start" in mon.statusBar().currentMessage()
    assert s.callout_download.text() == (
        "Model verified — press Start to dictate — or set up your key "
        "binding to dictate from anywhere."
    )
    assert "Download done" not in s.callout_download.text()


def test_a_download_failure_wears_the_error_ink_not_the_callout(
    make_monitor, monkeypatch
):
    """#1083 QA walk's ruling: "I don't want a callout for this — callouts
    tell the user an action is needed; use the theme color for error." The
    failure text wears the scheme's danger ink on the model row's labels —
    never the callout treatment — and success, cancel and the label's own
    refresh clear it. A scheme flip re-derives the ink through the
    existing flip path."""
    from PySide6.QtWidgets import QApplication

    from type_as_you_speak import gui_card, gui_wave

    mon = make_monitor()
    lc = mon._settings._lifecycle
    monkeypatch.setattr(lc, "_model_cached", lambda name: True)
    mon.show()
    QApplication.processEvents()
    # A failure: the ink rises on the label.
    lc._download_finished("unavailable", 3)
    QApplication.processEvents()
    assert lc.model_label.property(gui_card.ERROR_INK_PROPERTY) is True
    danger = gui_wave.current_palette()["danger"]
    assert danger in lc.model_label.styleSheet()
    # Cancel is benign — no ink, the message still reads.
    lc._download_finished("cancelled", -1)
    QApplication.processEvents()
    assert lc.model_label.property(gui_card.ERROR_INK_PROPERTY) is not True
    assert "cancelled" in lc.model_label.text()
    # A failure again, then a scheme flip: the ink re-derives.
    lc._download_finished("unavailable", 3)
    try:
        gui_wave.set_appearance("ayu-mirage")
        QApplication.processEvents()
        assert lc.model_label.property(gui_card.ERROR_INK_PROPERTY) is True
        assert gui_wave.current_palette()["danger"] in lc.model_label.styleSheet()
    finally:
        gui_wave.set_appearance(None)
        QApplication.processEvents()
    # Success clears the ink.
    lc._download_finished("ready", 0)
    QApplication.processEvents()
    assert lc.model_label.property(gui_card.ERROR_INK_PROPERTY) is not True


def test_a_rerun_after_a_failure_starts_clean(make_monitor, monkeypatch):
    """#1083 QA walk, self-review: the previous failure's ink goes with
    the text it described — a re-run's in-flight text wears no error ink,
    and it claims no download that is not happening. The click path
    overwrites the label; the ink must not bleed into the new run."""
    from PySide6.QtWidgets import QApplication

    from type_as_you_speak import gui_card, gui_settings as gs

    mon = make_monitor()
    lc = mon._settings._lifecycle
    monkeypatch.setattr(lc, "_model_cached", lambda name: False)

    class FakeJob:
        running = False

        def __init__(self, parent=None):
            self.finished = type("Sig", (), {"connect": lambda self, fn: None})()
            self.phase = type("Sig", (), {"connect": lambda self, fn: None})()

        def start(self, engine, model, *, force=False):
            self.running = True

        def deleteLater(self):
            pass

        def shutdown(self):
            pass

    monkeypatch.setattr(gs, "ModelDownload", FakeJob)
    mon.show()
    QApplication.processEvents()
    s = mon._settings
    # A failure: the ink rises.
    lc._download_finished("unavailable", 3)
    QApplication.processEvents()
    assert lc.model_label.property(gui_card.ERROR_INK_PROPERTY) is True
    # The re-run: the in-flight text wears no ink — the previous
    # failure's ink went with the text it described.
    s._download_clicked()
    QApplication.processEvents()
    assert lc.model_label.property(gui_card.ERROR_INK_PROPERTY) is not True, (
        "a run in flight after a failure still wears error ink"
    )
    # The download path's in-flight text claims the download it does.
    assert lc.model_label.text() == "Downloading and validating model…"


def test_a_problem_callout_is_visible_on_the_tab_holding_its_control(make_monitor):
    """#1080: the callout rises beside its control — on the tab that
    holds it. The maintainer's walk read "no callout" while on another
    tab; the row exists on the control's page, and this pin holds both
    hosts' contract: shown window + the control's tab = visible row."""
    from PySide6.QtWidgets import QApplication

    from type_as_you_speak import config

    path = config.user_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("cpu_threads = 80\n", encoding="utf-8")
    mon = make_monitor()
    mon.show()
    QApplication.processEvents()
    # The tab holding the control, found by its title (the order is the
    # monitor's, not this test's assumption).
    model_tab = next(
        i for i in range(mon.tabs.count()) if "Model" in mon.tabs.tabText(i)
    )
    mon.tabs.setCurrentIndex(model_tab)
    QApplication.processEvents()
    s = mon._settings
    callout = s._problem_callouts.get("cpu_threads")
    assert callout is not None, "no callout for the out-of-range spinner"
    assert callout.isVisible(), "the callout is not visible on its own tab"


def test_the_callout_flips_to_completion_and_the_global_start_flashes(
    make_monitor, monkeypatch
):
    """#990's journey advance: validated success while the journey is
    active flips the row to the completion language, the GLOBAL Start
    (the unified bottom row, #991/#993) flashes in place — no tab
    switch — and the status line says the same thing."""
    from PySide6.QtWidgets import QApplication

    mon = make_monitor()
    mon.show()
    QApplication.processEvents()
    mon._first_run_guidance()
    s = mon._settings
    lc = s._lifecycle
    monkeypatch.setattr(lc, "_model_cached", lambda name: True)
    # The download child reports the validated success — the real
    # outcome path, journey and all.
    lc._download_finished("ready", 0)
    QApplication.processEvents()
    assert s.journey_state() == (True, 2), "the step guide did not advance"
    assert s.callout_download.text() == (
        "Download done! Press Start to dictate — or set up your key "
        "binding to dictate from anywhere."
    )
    assert s.callout_download.isVisible()
    assert mon.tabs.currentIndex() == 2, "the advance must not switch tabs"
    assert mon._status.session_btn.graphicsEffect() is not None, (
        "the global Start did not flash"
    )
    assert "Press Start" in mon.statusBar().currentMessage()


def test_the_first_start_advances_the_guide_and_stands_the_callout_down(
    make_monitor, monkeypatch
):
    """#990: the first Start press completes Step 2 — the blocked-state
    guidance (flash + callout) stands down, and the step guide runs on
    to Step 3 (bind a shortcut), carried by the Help panel."""
    from PySide6.QtWidgets import QApplication

    mon = make_monitor()
    mon.show()
    QApplication.processEvents()
    mon._first_run_guidance()
    s = mon._settings
    lc = s._lifecycle
    monkeypatch.setattr(lc, "_model_cached", lambda name: True)
    lc._download_finished("ready", 0)
    QApplication.processEvents()
    assert s.journey_state() == (True, 2)
    # The session starts — the phase reader's real path.
    mon._show_phase({"state": "listening"})
    QApplication.processEvents()
    assert s.journey_state() == (True, 3), "the guide did not reach Step 3"
    assert not s.callout_download.isVisible(), "the callout stood down late"
    assert not s.callout_install.isVisible()


def test_a_blocked_engine_switch_at_step_three_steps_back_down(
    make_monitor, monkeypatch
):
    """#1156: Step 3 is not terminal against a new choice — the journey
    reached it on the first engine, and a switch to a blocked engine
    (tools missing) steps back down to Step 1: the callout row rises
    beside Install system tools and the guide re-points, instead of the
    row staying hidden and the Help panel keeping the stale engine's
    copy. The whisper reference behaviour, on the torch path."""
    from PySide6.QtWidgets import QApplication

    mon = make_monitor()
    state = {"engine": "whisper", "tools_missing": False, "model_cached": False}
    _stub_engine_state(monkeypatch, mon, state)
    mon.show()
    QApplication.processEvents()
    mon._guidance_timer.stop()
    mon._first_run_guidance()
    s = mon._settings
    lc = s._lifecycle
    # Resolve the first engine's blocker and press Start — Step 3.
    state["model_cached"] = True
    lc._download_finished("ready", 0)
    QApplication.processEvents()
    mon._show_phase({"state": "listening"})
    QApplication.processEvents()
    assert s.journey_state() == (True, 3)
    # The user switches to a torch engine whose tools are missing.
    state["engine"] = "cohere"
    state["tools_missing"] = True
    state["model_cached"] = False
    lc._apply_engine_state()
    lc.journey_note_user_choice()
    QApplication.processEvents()
    assert s.journey_state() == (True, 1), "the step-3 journey swallowed the switch"
    assert s.callout_install.isVisible(), "the callout did not rise on the switch"
    assert not s.callout_download.isVisible()


def test_dismissal_ends_the_journey_and_a_refused_start_begins_it_again(
    make_monitor,
):
    """#990: the ✕ dismissal is respected — the journey ends and the
    panel returns to its usual hover behaviour. A refused Start (the
    user is blocked again) begins the journey again."""
    from PySide6.QtWidgets import QApplication

    mon = make_monitor()
    mon.show()
    QApplication.processEvents()
    mon._first_run_guidance()
    s = mon._settings
    assert s.journey_state() == (True, 1)
    mon._help.closeRequested.emit()
    QApplication.processEvents()
    assert s.journey_state() == (False, 0)
    assert not s.callout_download.isVisible()
    # Blocked again: the refusal guidance begins the journey anew.
    mon._first_run_guidance()
    assert s.journey_state() == (True, 1)
    assert s.callout_download.isVisible()


# ---- the #1083 QA walk #2: the journey follows every choice ------------------
#
# The maintainer's second walk: "stopped testing. gave up." The journey row and
# the status messages did not follow his choices — a verified model kept saying
# "press Start" across an engine he never verified and a pick that blocked it
# again, and the model-family guidance landed in the status bar instead of the
# callout flow and went stale. The engine radios, the model slider and the
# language combo are ONE family (the selection surfaces); the fix is one shared
# re-derivation layer, pinned per defect below.


def _walk2_journey_at_step_two(mon, monkeypatch, cached=("small.en",)):
    """Bring a fresh monitor to the walk's start: a verified Step 2 on the
    default (cached) whisper model, on the Model tab. Returns the settings
    window. The cached set decides which notches block (``None`` caches
    everything, so no engine or notch blocks)."""
    from PySide6.QtWidgets import QApplication

    lc = mon._settings._lifecycle
    monkeypatch.setattr(
        lc,
        "_model_cached",
        (lambda name: True) if cached is None else (lambda name: name in cached),
    )
    mon.show()
    QApplication.processEvents()
    s = mon._settings
    model_tab = next(
        i for i in range(mon.tabs.count()) if "Model" in mon.tabs.tabText(i)
    )
    mon.tabs.setCurrentIndex(model_tab)
    QApplication.processEvents()
    lc.journey_begin()
    lc._journey_model_validated(verified=True)
    QApplication.processEvents()
    assert s.journey_state() == (True, 2)
    assert "Model verified" in s.callout_download.text()
    return s


def test_an_engine_switch_does_not_carry_the_verified_claim(make_monitor, monkeypatch):
    """#1083 QA walk #2: "I never verified Cohere but the msg is still
    there." The completion claim is scoped to the model it was earned on: at
    Step 2 on a verified whisper model, switching to a DIFFERENT (ready)
    engine must not keep claiming the whisper model is verified — and the
    status line's echo of it goes with the claim. The row stands down (the
    new engine's model is ready: no blocker to point at, no earned claim to
    show)."""
    from PySide6.QtWidgets import QApplication

    from type_as_you_speak import torch_backend

    mon = make_monitor()
    # The torch chain is present and every model cached: both engines ready.
    monkeypatch.setattr(torch_backend, "missing_deps", lambda: [])
    s = _walk2_journey_at_step_two(mon, monkeypatch, cached=None)
    # The maintainer's walk: switch to Cohere, which he never verified.
    s._eng_btns["cohere"].setChecked(True)
    QApplication.processEvents()
    assert not s.callout_download.isVisible(), (
        "the verified claim carried across the engine switch"
    )
    assert "Model verified" not in mon.statusBar().currentMessage(), (
        "the status line still claims a model that was not verified"
    )


def test_a_reblocked_pick_steps_the_journey_back_down(make_monitor, monkeypatch):
    """#1083 QA walk #2 (the #1084 step-2 re-block, confirmed live): the row
    never carries the "verified — press Start" claim over a pick that blocks
    it again. At Step 2 on a cached model, moving the slider to an uncached
    notch re-derives the journey to Step 1 — the blocking guidance rises and
    the stale completion claim (row and status line) goes with it."""
    from PySide6.QtWidgets import QApplication

    mon = make_monitor()
    s = _walk2_journey_at_step_two(mon, monkeypatch, cached=("small.en",))
    # The re-blocked pick: an uncached notch (the default is the only cached
    # one here, so every other notch blocks).
    slider = s._fields["model_name"]
    slider.setValue(slider.maximum())
    QApplication.processEvents()
    assert s.journey_state() == (True, 1), "the re-blocked pick kept Step 2"
    assert "Model verified" not in s.callout_download.text(), (
        "the stale completion claim survived the re-block"
    )
    assert s.callout_download.isVisible(), "the blocking guidance did not rise"
    assert "Model verified" not in mon.statusBar().currentMessage()


def test_a_language_pick_that_blocks_re_derives_the_journey(make_monitor, monkeypatch):
    """#1083 QA walk #2 (#1076 family): the language combo is a selection
    surface like the engine radios and the model slider. Picking a language
    whose multilingual twin is not cached blocks the model — the journey must
    re-derive to Step 1 and raise the blocking guidance beside the control,
    not leave a stale row and not drop the guidance to the status bar alone."""
    from PySide6.QtWidgets import QApplication

    from type_as_you_speak import gui_data

    mon = make_monitor()
    # small.en cached; its multilingual twin (small) is not.
    s = _walk2_journey_at_step_two(mon, monkeypatch, cached=("small.en",))
    # The language pick that blocks: Arabic flips the notch to the
    # multilingual twin (small), which is not cached.
    s.lang_combo.setCurrentText(gui_data._lang_display("ar"))
    QApplication.processEvents()
    assert s.journey_state() == (True, 1), "the blocking language pick kept Step 2"
    assert s.callout_download.isVisible(), "the blocking guidance did not rise"
    assert "Model verified" not in s.callout_download.text()


def test_a_pick_that_resolves_the_blocker_advances_the_journey(
    make_monitor, monkeypatch
):
    """#1084: the user's own choice resolving the blocker — moving the
    model slider to an already-cached model — stood the row down but left
    the journey at Step 1 forever, the Help panel's guide stale on "choose
    Download". The goal (a ready model) is met without a download, so the
    step advances to 2 and the guide follows it. The row half stays
    #1083's (no target, no row) and the completion language stays earned
    by a download or a verify run — the guide's Step 2 text carries the
    pick path's words."""
    from PySide6.QtWidgets import QApplication

    mon = make_monitor()
    # The default notch (small.en) does not cache: the journey begins at
    # Step 1 blocked; the tiny notch does.
    monkeypatch.setattr(
        mon._settings._lifecycle,
        "_model_cached",
        lambda name: name in ("tiny.en", "tiny"),
    )
    mon.show()
    QApplication.processEvents()
    s = mon._settings
    model_tab = next(
        i for i in range(mon.tabs.count()) if "Model" in mon.tabs.tabText(i)
    )
    mon.tabs.setCurrentIndex(model_tab)
    QApplication.processEvents()
    lc = mon._settings._lifecycle
    lc.journey_begin()
    assert s.journey_state() == (True, 1)
    # The pick that resolves: move to the cached notch.
    slider = s._fields["model_name"]
    slider.setValue(0)
    QApplication.processEvents()
    assert s.journey_state() == (True, 2), (
        "the pick that resolved the blocker left the journey at Step 1"
    )
    # The row stays stood down (#1083): no target, no row; and no
    # completion claim for a run that downloaded nothing.
    assert not s.callout_download.isVisible()
    assert "Download done" not in mon.statusBar().currentMessage()
    guide = s.journey_step_guide()
    assert guide is not None and "Step 2 of 3" in guide[0]
    assert "Press Start" in guide[0]


def test_the_twin_note_does_not_go_stale_when_the_language_returns(
    make_monitor, monkeypatch
):
    """#1083 QA walk #2: the model-family note must not linger in the status
    bar after the language returns to English — the stale line the maintainer
    hit ("same weird message in the status bar"). The note is re-derived on
    every language change: it rises for a non-English pick and stands down
    with the language, never outliving the choice that earned it."""
    from PySide6.QtWidgets import QApplication

    from type_as_you_speak import gui_data

    mon = make_monitor()
    lc = mon._settings._lifecycle
    # Both twins cached: the language pick never blocks, so the journey stays
    # out and the note is purely informational.
    monkeypatch.setattr(lc, "_model_cached", lambda name: True)
    mon.show()
    QApplication.processEvents()
    s = mon._settings
    # A non-English pick raises the model-family note.
    s.lang_combo.setCurrentText(gui_data._lang_display("ar"))
    QApplication.processEvents()
    assert "English-only" in mon.statusBar().currentMessage(), (
        "the model-family note did not rise"
    )
    # Returning to English stands it down — no stale line.
    s.lang_combo.setCurrentText(gui_data._lang_display("en"))
    QApplication.processEvents()
    assert "English-only" not in mon.statusBar().currentMessage(), (
        "the model-family note went stale after the language returned"
    )


def test_the_twin_note_stands_down_when_the_engine_leaves_whisper(
    make_monitor, monkeypatch
):
    """#1160: the model-family note belongs to the ACTIVE engine's
    language. A note raised under whisper must not survive an engine
    switch — the stale line the walk hit read "small.en is English-only
    ..." while the config named a different engine. The note is re-derived
    on the engine change alike: it stands down under a torch-chain engine
    and re-rises when whisper returns with its stored language."""
    from PySide6.QtWidgets import QApplication

    from type_as_you_speak import gui_data

    mon = make_monitor()
    lc = mon._settings._lifecycle
    monkeypatch.setattr(lc, "_model_cached", lambda name: True)
    mon.show()
    QApplication.processEvents()
    mon._guidance_timer.stop()
    s = mon._settings
    # A non-English pick under whisper raises the model-family note.
    s.lang_combo.setCurrentText(gui_data._lang_display("ar"))
    QApplication.processEvents()
    assert "English-only" in mon.statusBar().currentMessage(), (
        "the model-family note did not rise"
    )
    # Switching the engine to granite stands the note down.
    s._eng_btns["granite"].setChecked(True)
    QApplication.processEvents()
    assert "English-only" not in mon.statusBar().currentMessage(), (
        "the model-family note survived the engine switch"
    )
    # Back to whisper it re-derives from the stored language.
    s._eng_btns["whisper"].setChecked(True)
    QApplication.processEvents()
    assert "English-only" in mon.statusBar().currentMessage(), (
        "the model-family note did not re-rise for whisper"
    )


def test_a_blocked_language_pick_begins_the_journey_when_none_is_active(
    make_monitor, monkeypatch
):
    """#1076: a language pick that blocks the model begins the journey when
    none is active — the same rule the engine radios and the slider follow
    (#1028). The callout rises beside Download; the guidance is not confined
    to the status bar."""
    from PySide6.QtWidgets import QApplication

    from type_as_you_speak import gui_data

    mon = make_monitor()
    lc = mon._settings._lifecycle
    monkeypatch.setattr(lc, "_model_cached", lambda name: name == "small.en")
    mon.show()
    QApplication.processEvents()
    s = mon._settings
    model_tab = next(
        i for i in range(mon.tabs.count()) if "Model" in mon.tabs.tabText(i)
    )
    mon.tabs.setCurrentIndex(model_tab)
    QApplication.processEvents()
    assert s.journey_state() == (False, 0), "the walk starts with no journey"
    # The blocking language pick: Arabic's twin (small) is not cached.
    s.lang_combo.setCurrentText(gui_data._lang_display("ar"))
    QApplication.processEvents()
    assert s.journey_state() == (True, 1), "the blocked pick did not begin the journey"
    assert s.callout_download.isVisible(), "the callout did not rise on the pick"
    assert "Model verified" not in s.callout_download.text()


def test_the_callout_row_is_registered_for_help(make_monitor):
    """#970's lesson: every surface gets help. The callout row joins
    the hover stream with its own TIPS entry — one entry for the one
    mechanism, both slots registered to it."""
    from type_as_you_speak import gui_data

    mon = make_monitor()
    s = mon._settings
    assert "first_run_guidance" in gui_data.TIPS
    assert s._tips.get(s.callout_download) == gui_data.TIPS["first_run_guidance"]
    assert s._tips.get(s.callout_install) == gui_data.TIPS["first_run_guidance"]


def test_a_ready_engine_gets_no_journey(make_monitor, monkeypatch):
    """The usual user's journey never begins: a cached model means no
    guidance, no callout, no proactive panel — today's behaviour,
    unchanged."""
    mon = make_monitor()
    _stub_engine(mon, monkeypatch, "granite", tools_missing=False, model_cached=True)
    mon.show()
    mon._first_run_guidance()
    assert mon._settings.journey_state() == (False, 0)
    assert not mon._settings.callout_download.isVisible()
    assert not mon._settings.callout_install.isVisible()


# ---- the Help panel's step guide (#990 phase C) ------------------------------


def test_the_journey_opens_the_panel_with_step_one(make_monitor):
    """#990 ideas 4+7: the first-run user gets the Help panel opened
    with the step guide — "Step 1 of 3", the step the journey is at.
    Step 1's body is the callout row's own language (one wording, the
    guide mirrors the row), naming the default model."""
    from PySide6.QtWidgets import QApplication

    mon = make_monitor()
    mon.show()
    QApplication.processEvents()
    mon._first_run_guidance()
    assert mon._help.isVisible(), "the first-run user was not given the panel"
    assert mon._help._heading.text() == "Step 1 of 3 — Get your model"
    body = mon._help._body.toPlainText()
    assert body == mon._settings.callout_download.text(), (
        "the guide and the row must not disagree about step 1"
    )
    assert body.startswith("Whisper is chosen by default (small.en")


def test_step_one_names_the_tooling_step(make_monitor, monkeypatch):
    """#990: the panel's step guide reflects the same facts as the row —
    a tooling engine blocked on its tools reads the harness step in both
    surfaces."""
    from PySide6.QtWidgets import QApplication

    mon = make_monitor()
    _stub_engine(mon, monkeypatch, "granite", tools_missing=True, model_cached=True)
    mon.show()
    QApplication.processEvents()
    mon._first_run_guidance()
    assert mon._help._heading.text() == "Step 1 of 3 — Get your model"
    assert mon._help._body.toPlainText() == mon._settings.callout_install.text()
    assert "Granite needs its system tools" in mon._help._body.toPlainText()


def test_the_guide_advances_to_step_two_on_validation(make_monitor, monkeypatch):
    """#990: validated success advances the panel's guide — Step 2 of 3,
    press Start — the same advance the callout and the status line make."""
    from PySide6.QtWidgets import QApplication

    mon = make_monitor()
    mon.show()
    QApplication.processEvents()
    mon._first_run_guidance()
    s = mon._settings
    lc = s._lifecycle
    monkeypatch.setattr(lc, "_model_cached", lambda name: True)
    lc._download_finished("ready", 0)
    QApplication.processEvents()
    assert s.journey_state() == (True, 2)
    assert mon._help._heading.text() == "Step 2 of 3 — Press Start"
    assert mon._help._body.toPlainText() == (
        "Your model is ready. Press Start and speak — your words appear as you talk."
    )


def test_step_three_follows_the_first_start_and_the_desktop(make_monitor, monkeypatch):
    """#990: after the first Start the guide runs on to Step 3 (bind a
    shortcut), and its tail follows the detected desktop — the #267
    fragment pattern, detection is keybind's."""
    from PySide6.QtWidgets import QApplication

    from type_as_you_speak import keybind

    monkeypatch.setattr(keybind, "_detect_de", lambda: "kde")
    mon = make_monitor()
    mon.show()
    QApplication.processEvents()
    mon._first_run_guidance()
    s = mon._settings
    lc = s._lifecycle
    monkeypatch.setattr(lc, "_model_cached", lambda name: True)
    lc._download_finished("ready", 0)
    mon._show_phase({"state": "listening"})
    QApplication.processEvents()
    assert s.journey_state() == (True, 3)
    assert mon._help._heading.text() == "Step 3 of 3 — Bind a shortcut"
    body = mon._help._body.toPlainText()
    assert "Dictation key box records the combo" in body
    assert "KDE's own shortcut settings work too" in body


def test_step_three_on_an_apply_desktop_says_it_binds_right_away(
    make_monitor, monkeypatch
):
    """#990: the step guide's tail follows the desktop — XFCE, Sway and
    Hyprland get the binding applied right away (keybind.APPLY_DES), so
    Step 3 says so instead of pointing at steps to follow."""
    from PySide6.QtWidgets import QApplication

    from type_as_you_speak import keybind

    monkeypatch.setattr(keybind, "_detect_de", lambda: "xfce")
    mon = make_monitor()
    mon.show()
    QApplication.processEvents()
    mon._first_run_guidance()
    s = mon._settings
    lc = s._lifecycle
    monkeypatch.setattr(lc, "_model_cached", lambda name: True)
    lc._download_finished("ready", 0)
    mon._show_phase({"state": "listening"})
    QApplication.processEvents()
    assert s.journey_state() == (True, 3)
    body = mon._help._body.toPlainText()
    assert "Dictation key box records the combo" in body
    assert "The app binds it right away on Save." in body


def test_an_engine_that_becomes_ready_stands_the_callout_down(
    make_monitor, monkeypatch
):
    """#990: the callout row is a consumer of the guidance rule — when
    the engine becomes ready between fires (the target is gone), the row
    stands down rather than pointing at a blocker that no longer exists;
    the step guide carries the next move."""
    from PySide6.QtWidgets import QApplication

    mon = make_monitor()
    mon.show()
    QApplication.processEvents()
    mon._first_run_guidance()
    s = mon._settings
    assert s.callout_download.isVisible(), "the blocked callout did not rise"
    lc = s._lifecycle
    # The model lands in the cache between fires: the rule now points at
    # nothing, and the row follows it down.
    monkeypatch.setattr(lc, "_model_cached", lambda name: True)
    lc.refresh_callouts()
    QApplication.processEvents()
    assert not s.callout_download.isVisible()
    assert not s.callout_install.isVisible()


def test_a_view_close_keeps_the_journey_and_an_advance_earns_the_panel_back(
    make_monitor, monkeypatch
):
    """#990: the bar button is a view toggle, not a dismissal — the
    journey keeps its place, and an advance earns the panel back (the
    acceptance criterion: dismissal is respected — no re-pop until the
    journey advances or Start is refused)."""
    from PySide6.QtWidgets import QApplication

    mon = make_monitor()
    mon.show()
    QApplication.processEvents()
    mon._first_run_guidance()
    s = mon._settings
    mon._help_toggled(False)  # the bar button shuts the panel - a view toggle
    QApplication.processEvents()
    assert not mon._help.isVisible()
    assert s.journey_state() == (True, 1), "a view close is not a dismissal"
    lc = s._lifecycle
    monkeypatch.setattr(lc, "_model_cached", lambda name: True)
    lc._download_finished("ready", 0)
    QApplication.processEvents()
    assert s.journey_state() == (True, 2)
    assert mon._help.isVisible(), "the advance did not earn the panel back"
    assert mon._help._heading.text() == "Step 2 of 3 — Press Start"


def test_dismissal_ends_the_guide_and_hover_works_as_usual(make_monitor):
    """#990: after the ✕ the journey is over — the hover stream drives
    the panel as it always has, and nothing re-pops the step guide
    (the refusal path re-begins the journey, which is its own test)."""
    from PySide6.QtWidgets import QApplication

    mon = make_monitor()
    mon.show()
    QApplication.processEvents()
    mon._first_run_guidance()
    s = mon._settings
    mon._help.closeRequested.emit()
    QApplication.processEvents()
    assert s.journey_state() == (False, 0)
    assert not mon._help.isVisible()
    # The hover stream works as usual: a field's help is what the panel
    # carries now - the step guide is not re-pushed over it.
    s.help_tip.emit("Dictation key", "The key combo that runs tays toggle.")
    QApplication.processEvents()
    assert mon._help._body.toPlainText() == "The key combo that runs tays toggle."
    assert not mon._help.isVisible(), "hover must not re-pop a dismissed panel"
    # And a journey advance cannot fire any more: the guide is gone.
    assert s.journey_step_guide() is None


def test_a_ready_engine_never_opens_the_panel(make_monitor, monkeypatch):
    """The usual user's Help panel behaviour is unchanged: no proactive
    entry when a model is ready and no journey is active."""
    from PySide6.QtWidgets import QApplication

    mon = make_monitor()
    _stub_engine(mon, monkeypatch, "granite", tools_missing=False, model_cached=True)
    mon.show()
    QApplication.processEvents()
    was_open = mon._help.isVisible()
    mon._first_run_guidance()
    assert mon._help.isVisible() == was_open, "guidance opened the panel"
    assert mon._settings.journey_step_guide() is None


def test_the_callout_follows_the_scheme(make_monitor, monkeypatch):
    """#990: the callout's treatment bakes the scheme's tokens - a flip
    re-derives it through the row's one refresh, so both schemes are
    covered (the bound-method contract: no lambda on the bridge)."""
    from PySide6.QtWidgets import QApplication

    from type_as_you_speak import gui_wave

    mon = make_monitor()
    mon.show()
    QApplication.processEvents()
    mon._first_run_guidance()
    s = mon._settings
    monkeypatch.setattr(gui_wave, "scheme_is_dark", lambda: True)
    gui_wave.scheme_changed.emit(None)
    QApplication.processEvents()
    dark = gui_wave.current_palette()
    assert dark["tint"] in s.callout_download.styleSheet()
    assert dark["accent"] in s.callout_download.styleSheet()
    monkeypatch.setattr(gui_wave, "scheme_is_dark", lambda: False)
    gui_wave.scheme_changed.emit(None)
    QApplication.processEvents()
    light = gui_wave.current_palette()
    assert light["tint"] in s.callout_download.styleSheet()
    assert light["accent"] in s.callout_download.styleSheet()


def test_the_panel_does_not_cover_the_callout(make_monitor):
    """#990 acceptance: offscreen-verified layout — the Help panel is
    docked beside the tab strip, so the callout row inside the Model
    tab stays visible and unobscured at the shipped window width with
    both layers up at once."""
    from PySide6.QtCore import QRect
    from PySide6.QtWidgets import QApplication

    mon = make_monitor()
    mon.resize(620, 480)
    mon.show()
    QApplication.processEvents()
    mon._first_run_guidance()  # the callout up AND the panel open
    QApplication.processEvents()
    callout = mon._settings.callout_download
    assert callout.isVisible(), "the callout did not survive the layout"

    def _rect_in_window(widget) -> QRect:
        return QRect(
            widget.mapTo(mon, widget.rect().topLeft()),
            widget.mapTo(mon, widget.rect().bottomRight()),
        )

    assert not _rect_in_window(callout).intersects(_rect_in_window(mon._help)), (
        "the panel covers the callout row"
    )


def test_a_guide_request_applies_the_same_rule(make_monitor, monkeypatch):
    """#288 walk — one logic, every surface: a refused start from the
    tray, a keybind or the CLI writes a guide request instead of running
    the toggle in-window; the window that polls it points at the button
    that fixes the blocker, exactly like its own refused Start."""
    mon = make_monitor()
    _stub_engine(mon, monkeypatch, "granite", tools_missing=True, model_cached=True)
    mon.show()
    mon._req_file.write_text("guide:4242:1")
    mon._poll_request()
    assert mon.tabs.currentIndex() == 2
    assert mon._settings.install_btn.graphicsEffect() is not None
    assert not mon._req_file.exists()  # the request is consumed


def _spin_until_done(mon, timeout_s: float = 3.0) -> bool:
    """Run the real event loop until the flash's effect is gone. The
    guidance tests above check the button right after the call — the
    animation's finished signal only arrives once the loop actually
    ticks, which is exactly the ground the #288 walk RuntimeError was
    missed on."""
    from PySide6.QtWidgets import QApplication

    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        QApplication.processEvents()
        if mon._settings.dl_btn.graphicsEffect() is None:
            return True
        time.sleep(0.01)
    return False


def test_the_flash_runs_to_completion_without_an_error(make_monitor, monkeypatch):
    """#288 walk: a completed flash's cleanup raised "Internal C++ object
    already deleted" — setGraphicsEffect(None) deletes the effect (verified
    against PySide6 6.12), so the old done() deleted it a second time. The
    test runs the real loop to the finished signal, with the duration
    shortened, and captures whatever the slot would have printed."""
    import sys

    from type_as_you_speak import monitor as m

    monkeypatch.setattr(m, "_FLASH_DURATION_MS", 40)
    caught = []
    monkeypatch.setattr(sys, "excepthook", lambda *a: caught.append(a))
    mon = make_monitor()
    mon.show()
    mon._first_run_guidance()
    assert mon._settings.dl_btn.graphicsEffect() is not None  # started
    assert _spin_until_done(mon), "the flash never completed"
    assert caught == [], f"flash cleanup raised: {caught}"
    assert mon._settings.dl_btn.graphicsEffect() is None  # cleaned up


def test_closing_the_window_mid_flash_is_quiet(make_monitor, monkeypatch):
    """The window can close while a flash is still playing — the
    animation and its effect die with the widgets they belong to, and no
    cleanup error may surface."""
    import sys

    from PySide6.QtWidgets import QApplication
    from type_as_you_speak import monitor as m

    monkeypatch.setattr(m, "_FLASH_DURATION_MS", 5000)  # outlives the test
    caught = []
    monkeypatch.setattr(sys, "excepthook", lambda *a: caught.append(a))
    mon = make_monitor()
    mon.show()
    mon._first_run_guidance()
    QApplication.processEvents()
    mon.close()
    for _ in range(5):
        QApplication.processEvents()
    assert caught == [], f"closing mid-flash raised: {caught}"


# ---- Help panel (issue #230 — replaces the cropped status-bar line of #223) ---


def test_help_button_rides_the_shared_bar_and_toggles_the_panel(make_monitor):
    mon = make_monitor()
    mon.show()
    # The Help button sits at the end of the shared status line, right of
    # Start/Stop — one line, not the tab strip's corner.
    lay = mon._status.layout()
    assert lay.itemAt(lay.count() - 1).widget() is mon._help_btn
    # shut by default — the restored state must have closed it explicitly
    assert not mon._help_open and not mon._help.isVisible()
    mon._help_btn.click()
    assert mon._help_open and mon._help.isVisible()
    assert mon._help_btn.isChecked()
    mon._help_btn.click()
    assert not mon._help_open and not mon._help.isVisible()
    assert not mon._help_btn.isChecked()
    # shut again: the tabs reclaim the panel's space (no empty gap left)
    assert mon.tabs.width() == mon._middle.width()


def test_help_panel_sits_between_the_bar_and_the_action_row(make_monitor):
    """The panel is split in beside the tabs — below the shared status
    line, above the action row — the band those two rows frame. A dock
    could never do this: docks span the full window edge."""
    from PySide6.QtWidgets import QApplication

    mon = make_monitor()
    mon.resize(1000, 600)
    mon.show()
    mon.tabs.setCurrentIndex(1)  # Settings: the action row shows
    mon._help_btn.click()
    QApplication.processEvents()
    # The central layout stacks: shared bar -> splitter row -> global row.
    root = mon.centralWidget().layout()
    assert root.indexOf(mon._status) < root.indexOf(mon._middle)
    assert root.indexOf(mon._middle) < root.indexOf(mon._global_actions)
    # The splitter row holds exactly [tabs | help panel].
    assert mon._middle.count() == 2
    assert mon._middle.widget(0) is mon.tabs
    assert mon._middle.widget(1) is mon._help
    # Geometry: below the bar, above the global row — it overlaps neither.
    # (The panel's geometry is relative to the splitter, so shift it into
    # the central widget's frame before comparing.)
    mid = mon._middle.geometry()
    panel = mon._help.geometry()
    assert mid.top() + panel.top() >= mon._status.geometry().bottom()
    assert mid.top() + panel.bottom() <= mon._global_actions.geometry().top()


def test_hover_and_focus_stream_help_to_the_panel(make_monitor):
    """Mouse (Enter) and keyboard (FocusIn) both update the panel — the
    accessibility requirement of #223 — and hover no longer writes to the
    status bar: the panel replaces that line."""
    from PySide6.QtCore import QEvent
    from PySide6.QtWidgets import QApplication

    from type_as_you_speak import gui_data

    mon = make_monitor()
    # The bar opens on an idle placeholder (issue #224); hovering/focusing a
    # field must not disturb it - the Help panel is the only help surface.
    baseline = mon.statusBar().currentMessage()
    field = mon._settings._fields["cpu_threads"]
    QApplication.sendEvent(field, QEvent(QEvent.Type.Enter))
    assert mon._help._heading.text() == "CPU threads"
    assert mon._help._body.toPlainText() == gui_data.TIPS["cpu_threads"]
    # the panel is the only help surface now — the field carries no tooltip
    assert not field.toolTip()

    other = mon._settings._fields["type_ms"]
    QApplication.sendEvent(other, QEvent(QEvent.Type.FocusIn))
    assert mon._help._body.toPlainText() == gui_data.TIPS["type_ms"]
    assert mon.statusBar().currentMessage() == baseline


def test_monitor_tab_views_stream_help_to_the_panel(make_monitor):
    """The waveform and the transcript carry the same context help as the
    settings fields — the Monitor tab's views are explained too.

    The waveform is a QQuickWidget, and dispatching a synthetic hover event
    into it offscreen is unreliable (the QML scene may not have settled, and
    Qt can segfault before it does) — so its routing is exercised by calling
    the window's event filter directly, which is the code under test. Qt's
    delivery of Enter/FocusIn to an installed event filter is Qt's guarantee,
    already proven end-to-end below on the transcript (a plain widget) and by
    the settings-field test above."""
    from PySide6.QtCore import QEvent
    from PySide6.QtWidgets import QApplication

    from type_as_you_speak import gui_data

    mon = make_monitor()
    # both views are registered for help, carrying the shared TIPS text ...
    assert mon._help_targets[mon.wave] == ("Waveform", gui_data.TIPS["waveform"])
    assert mon._help_targets[mon.transcript] == (
        "Transcript",
        gui_data.TIPS["transcript"],
    )
    # ... and the panel is their only surface: no duplicate tooltips
    assert not mon.wave.toolTip()
    assert not mon.transcript.toolTip()

    # hover (Enter) on the waveform streams its help to the panel
    mon.eventFilter(mon.wave, QEvent(QEvent.Type.Enter))
    assert mon._help._heading.text() == "Waveform"
    assert mon._help._body.toPlainText() == gui_data.TIPS["waveform"]

    # focus (FocusIn) on the transcript does the same — via real Qt dispatch,
    # which is stable for a plain widget and proves the filter is installed
    QApplication.sendEvent(mon.transcript, QEvent(QEvent.Type.FocusIn))
    assert mon._help._heading.text() == "Transcript"
    assert mon._help._body.toPlainText() == gui_data.TIPS["transcript"]


def test_close_button_syncs_the_help_button(make_monitor):
    """The panel's own ✕ shuts it, exactly like the bar button."""
    mon = make_monitor()
    mon._help_btn.click()
    mon._help._close_btn.click()
    assert not mon._help_open and not mon._help_btn.isChecked()


def test_close_button_hugs_the_panel_right_edge(make_monitor):
    """The ✕ sits flush against the panel's right edge, level with the
    heading's first line. A push button reserves the style's ~80px minimum
    width, which floats the glyph well inside the edge and reads as
    misaligned at every window width — hence the compact tool button."""
    mon = make_monitor()
    mon.show()
    mon._help_btn.click()
    btn = mon._help._close_btn
    panel = mon._help
    assert btn.width() <= 40, f"close button too wide: {btn.width()}"
    # QRect.right() is inclusive (x + width - 1); compare exclusive ends
    assert btn.geometry().x() + btn.geometry().width() == panel.width() - 10
    assert btn.geometry().top() == panel._heading.geometry().top()


def test_window_hide_show_does_not_read_as_closing_the_panel(make_monitor):
    """Hiding and re-showing the window is not a panel action: the intent
    flag (and the button) must survive it."""
    mon = make_monitor()
    mon._help_btn.click()
    mon.hide()
    mon.show()
    assert mon._help_open and mon._help_btn.isChecked()


def test_help_state_persists_across_windows(make_monitor):
    from PySide6.QtWidgets import QApplication

    # #1068: the device labels grew — the CPU option names the detected
    # processor — and the tabs' minimum width grew with them, so the
    # window is wide enough that the 430 px panel still fits beside the
    # tabs' minimum on any runner's CPU name.
    first = make_monitor()
    first.resize(1600, 600)
    first.show()
    QApplication.processEvents()
    first._help_btn.click()  # open
    QApplication.processEvents()
    # Split to an exact 430 px panel: wide enough that the tabs' minimum
    # width cannot clamp it, and sized against the live widget space (the
    # splitter's handle is not widget space).
    avail = sum(first._middle.sizes())
    first._middle.setSizes([avail - 430, 430])
    first.close()  # closeEvent persists state + width

    second = make_monitor()
    assert second._help_open and second._help_btn.isChecked()  # restored open
    second.resize(1600, 600)
    second.show()
    # the first layout pass can reset the split, so the saved width is
    # applied once the window is on screen
    assert second._middle.sizes()[1] == 430


# ---- entry point -------------------------------------------------------------


def test_main_builds_and_runs_the_window(gui_env, monkeypatch):
    from PySide6.QtWidgets import QApplication

    from type_as_you_speak import monitor as m

    monkeypatch.setattr(QApplication, "exec", lambda self: 0)
    assert m.main(1) == 0


def test_sys_argv_returns_the_process_args():
    import sys

    from type_as_you_speak import monitor as m

    assert m.sys_argv() == sys.argv


def test_final_transcript_survives_stop_before_monitor_poll(
    make_monitor, monkeypatch, tmp_path
):
    from type_as_you_speak import state_files, system

    monkeypatch.setattr(
        state_files, "transcript_file", lambda: tmp_path / "transcript.json"
    )
    monkeypatch.setattr(system, "_state_dir", lambda: tmp_path)
    monkeypatch.setattr(system, "_pidfile", lambda: tmp_path / "live.pid")
    mon = make_monitor()
    state_files.write_transcript("first words")
    mon._tick_text()
    state_files.write_transcript("first words final sentence")
    system._remove_pid()
    mon._tick_text()
    assert mon.transcript.toPlainText() == "first words final sentence"
    reopened = make_monitor()
    reopened._tick_text()
    assert reopened.transcript.toPlainText() == "first words final sentence"
    assert (tmp_path / "transcript.json").stat().st_mode & 0o777 == 0o600


def test_monitor_clears_last_session_when_file_disappears(make_monitor):
    mon = make_monitor()
    mon._transcript_file.write_text(
        json.dumps({"text": "old session", "ts": time.time()})
    )
    mon._tick_text()
    mon._transcript_file.unlink()
    mon._tick_text()
    assert mon.transcript.toPlainText() == ""


def test_monitor_expires_transcript(make_monitor):
    mon = make_monitor()
    mon._transcript_file.write_text(
        json.dumps({"text": "synthetic old text", "ts": time.time() - 3601})
    )
    mon._tick_text()
    assert mon.transcript.toPlainText() == ""
    assert not mon._transcript_file.exists()


def test_next_session_clears_previous_transcript_and_level(make_monitor):
    from type_as_you_speak import state_files, system

    # make_monitor points the owner at its temp dir (#798): the writer,
    # the reset and the pane all resolve through it.
    state_files.write_transcript("previous session")
    state_files.level_file().write_text("{}")
    mon = make_monitor()
    mon._tick_text()
    system._reset_capture_state()
    mon._tick_text()
    assert mon.transcript.toPlainText() == ""
    assert not state_files.level_file().exists()
    state_files.write_transcript("new session")
    mon._tick_text()
    assert mon.transcript.toPlainText() == "new session"


@pytest.mark.parametrize("stamp", [float("nan"), float("inf"), time.time() + 7200])
def test_monitor_does_not_retain_invalid_transcript_timestamps(make_monitor, stamp):
    mon = make_monitor()
    mon._transcript_file.write_text(json.dumps({"text": "synthetic text", "ts": stamp}))
    mon._tick_text()
    assert mon.transcript.toPlainText() == ""
    assert not mon._transcript_file.exists()


def test_expiry_does_not_delete_a_replacement_transcript(make_monitor, monkeypatch):
    from type_as_you_speak import lifecycle

    mon = make_monitor()
    mon._transcript_file.write_text(
        json.dumps({"text": "expired", "ts": time.time() - 3601})
    )
    acquire = lifecycle._acquire_lock

    def replace_before_cleanup(*args, **kwargs):
        mon._transcript_file.write_text(
            json.dumps({"text": "fresh final commit", "ts": time.time()})
        )
        return acquire(*args, **kwargs)

    monkeypatch.setattr(lifecycle, "_acquire_lock", replace_before_cleanup)
    mon._tick_text()
    assert mon._transcript_file.exists()
    mon._tick_text()
    assert mon.transcript.toPlainText() == "fresh final commit"


def test_expiry_never_unlinks_while_a_session_owns_the_guard(make_monitor, monkeypatch):
    from type_as_you_speak import lifecycle

    mon = make_monitor()
    mon._transcript_file.write_text(
        json.dumps({"text": "expired", "ts": time.time() - 3601})
    )
    monkeypatch.setattr(lifecycle, "_acquire_lock", lambda *args, **kwargs: None)
    mon._tick_text()
    assert mon.transcript.toPlainText() == ""
    assert mon._transcript_file.exists()


def test_the_about_tab_feeds_the_help_panel(make_monitor):
    """The #285 walk, twice over: hovering a command row must show the
    reference in the Help area — the surface every other row in the window
    feeds — not in an in-page box, so the monitor's About tab omits the box
    and emits through the panel."""
    from PySide6.QtWidgets import QTableWidget

    from type_as_you_speak import cli

    win = make_monitor(6)  # the About tab
    table = win._about.findChildren(QTableWidget)[0]
    name, _summary, command = list(cli.iter_subcommands())[2]
    table.cellEntered.emit(2, 0)
    assert win._help._heading.text() == f"tays {name}"
    assert win._help._body.toPlainText() == cli.format_command_help(command)
    # Commands carry no mark (#937): the panel stays plain words — the
    # badge leads link tips only.
    assert "<img" not in win._help._body.toHtml()


def test_live_polling_follows_tab_and_window_visibility(make_monitor):
    from type_as_you_speak import state_files

    mon = make_monitor(initial_tab=1)
    mon._t_req.start()
    mon._status._timer.start()
    mon.show()
    assert not mon._t_wave.isActive() and not mon._t_text.isActive()
    mon._transcript_file.write_text(json.dumps({"text": "synthetic one"}))
    mon._level_file.write_text(json.dumps({"ts": time.time(), "level": 0.5}))
    # #802: the marker name comes from the owner, not re-derived from the
    # level file the viewer happens to hold open.
    marker = state_files.meter_file("monitor")
    assert not marker.exists()
    mon.tabs.setCurrentIndex(0)
    assert marker.exists()
    assert mon._t_wave.isActive() and mon._t_text.isActive()
    assert mon.transcript.toPlainText() == "synthetic one"
    assert mon._history.samples[-1][1] == 0.5
    mon.tabs.setCurrentIndex(1)
    assert not mon._t_wave.isActive() and not mon._t_text.isActive()
    assert not mon.wave.rootObject().property("animating")
    assert not mon.transcript.toPlainText()
    assert mon._t_req.isActive() and mon._status._timer.isActive()
    mon.tabs.setCurrentIndex(0)
    mon.hide()
    assert not mon._t_wave.isActive() and not mon._t_text.isActive()
    mon._transcript_file.write_text(json.dumps({"text": "synthetic two"}))
    mon.show()
    assert mon._t_wave.isActive() and mon._t_text.isActive()
    assert mon.transcript.toPlainText() == "synthetic two"
    assert len(mon._history.samples) == 1
    mon.close()
    assert not mon._t_wave.isActive() and not mon._t_text.isActive()


def test_live_timers_pause_while_minimised(make_monitor, gui_env):
    mon = make_monitor()
    mon.show()
    gui_env.processEvents()
    assert mon._t_wave.isActive()
    mon.showMinimized()
    gui_env.processEvents()
    assert not mon._t_wave.isActive() and not mon._t_text.isActive()
    mon.showNormal()
    gui_env.processEvents()
    assert mon._t_wave.isActive() and mon._t_text.isActive()


def test_hidden_monitor_preserves_expiry_without_loading_fresh_text(
    make_monitor, monkeypatch
):
    import os
    from type_as_you_speak import state_files

    mon = make_monitor()
    path = mon._transcript_file
    path.write_text(json.dumps({"text": "synthetic"}))
    with monkeypatch.context() as patch:
        patch.setattr(
            state_files,
            "read_transcript",
            lambda *a: pytest.fail("unexpected transcript read"),
        )
        mon._t_req.timeout.emit()
    stamp = time.time() - state_files.TRANSCRIPT_MAX_AGE_S - 1
    path.write_text(json.dumps({"text": "synthetic", "ts": time.time()}))
    os.utime(path, (stamp, stamp))
    mon._t_req.timeout.emit()
    assert path.exists()  # only the guarded reader can decide expiry
    path.write_text(json.dumps({"text": "synthetic", "ts": stamp}))
    os.utime(path, (stamp, stamp))
    mon._t_req.timeout.emit()
    assert not path.exists()
    assert mon.transcript.toPlainText() == ""


def test_wave_stops_repainting_on_missing_or_stale_samples(make_monitor, monkeypatch):
    mon = make_monitor()
    fake = _FakeWave()
    monkeypatch.setattr(mon, "wave", fake)
    for payload in [
        None,
        {"level": 0.4, "ts": time.time() - 5},
        [],
        {"ts": float("inf"), "level": 0.7},
    ]:
        mon._level_file.write_text(json.dumps({"ts": time.time(), "level": 0.3}))
        mon._tick_wave()
        count = len(mon._history.samples)
        mon._tick_wave()
        assert len(mon._history.samples) == count
        assert mon._t_wave.interval() == 33
        assert fake.root.props["animating"] is True
        before = list(mon._history.samples)
        if payload is None:
            mon._level_file.unlink()
        else:
            mon._level_file.write_text(json.dumps(payload))
        mon._tick_wave()
        assert fake.root.props["animating"] is False
        assert mon._history.samples == before
        assert mon._t_wave.interval() == 250


def test_rounded_level_timestamp_does_not_pause_the_wave(make_monitor, monkeypatch):
    from type_as_you_speak import monitor

    mon = make_monitor()
    monkeypatch.setattr(mon, "wave", _FakeWave())
    now = 123.0006
    monkeypatch.setattr(monitor.time, "time", lambda: now)
    mon._level_file.write_text(json.dumps({"ts": round(now, 3), "level": 0.3}))
    mon._tick_wave()
    assert mon._t_wave.interval() == 33
    assert mon._history.samples == [(round(now, 3), 0.3)]
    mon._level_file.write_text(json.dumps({"ts": now + 2, "level": 0.8}))
    mon._tick_wave()
    assert mon._t_wave.interval() == 250
    assert mon._history.samples == [(round(now, 3), 0.3)]


@pytest.mark.parametrize(
    ("editor", "key", "label"),
    [
        ("hw_area", "hotwords_file", "Hotwords file"),
        ("tails_area", "hallucination_tails_file", "Tails file"),
    ],
)
def test_correction_keyboard_path(gui_env, make_monitor, editor, key, label):
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QAccessible
    from PySide6.QtTest import QTest

    mon = make_monitor(4)  # Corrections (#677 order)
    mon.show()
    gui_env.processEvents()
    area = getattr(mon._settings, editor)
    field = mon._settings._fields[key]
    area.setPlainText("sample")
    area.setFocus()
    assert area.hasFocus()
    QTest.keyClick(area, Qt.Key.Key_Tab)
    assert field.hasFocus()
    assert area.toPlainText() == "sample"
    QTest.keyClick(field, Qt.Key.Key_Backtab, Qt.KeyboardModifier.ShiftModifier)
    assert area.hasFocus()

    for expected in (label, f"Browse for {label}", f"Open in editor — {label}"):
        focused = gui_env.focusWidget()
        assert focused is not None
        QTest.keyClick(focused, Qt.Key.Key_Tab)
        assert gui_env.focusWidget() is not None
        interface = QAccessible.queryAccessibleInterface(gui_env.focusWidget())
        assert interface.text(QAccessible.Text.Name) == expected


def test_accessible_view_names(make_monitor):
    from PySide6.QtGui import QAccessible

    mon = make_monitor()
    for widget, name in (
        (mon.transcript, "Transcript"),
        (mon._settings.model_slider, "Model size"),
    ):
        interface = QAccessible.queryAccessibleInterface(widget)
        assert interface.text(QAccessible.Text.Name) == name


def test_clear_button_presence_disabled_and_clears_the_pane(make_monitor):
    """#673: Clear sits on the Live tab's action row; it is disabled
    while nothing is shown and wipes the displayed transcript — the
    shared state file, so the pill's preview clears with it."""
    mon = make_monitor()
    mon.show()
    assert mon.clear_btn.text() == "Clear"
    assert mon.clear_btn.accessibleName() == "Clear"
    assert not mon.clear_btn.isEnabled(), "nothing shown — nothing to clear"

    mon._transcript_file.write_text(json.dumps({"text": "a note"}), encoding="utf-8")
    mon._tick_text()
    assert mon.clear_btn.isEnabled()
    mon.clear_btn.click()
    assert mon.transcript.toPlainText() == ""
    assert not mon.clear_btn.isEnabled()
    assert json.loads(mon._transcript_file.read_text())["text"] == ""


def test_no_cross_module_reach_into_settings_privates():
    # #803: the settings window's host interface is declared, not reached
    # into — the monitor drives it through guidance_target()/teardown(),
    # the StatusPanel through the owner's public status_line()/tays().
    # A ``_settings._``/``owner._`` access is the private web the audit
    # flagged: any rename degrades silently behind a swallow.
    import re
    from pathlib import Path

    from type_as_you_speak import gui_status, monitor

    msrc = Path(monitor.__file__).read_text(encoding="utf-8")
    gsrc = Path(gui_status.__file__).read_text(encoding="utf-8")
    assert not re.findall(r"self\._settings\._", msrc), (
        "the monitor must drive the settings window through its public interface"
    )
    assert not re.findall(r"owner\._", gsrc), (
        "StatusPanel must use the owner's declared public interface"
    )


def test_guidance_target_is_the_settings_window_public_rule(make_monitor, monkeypatch):
    # #803: the guidance rule lives with its data — the settings window
    # exposes it as guidance_target(); the monitor relays it instead of
    # re-deriving it from five privates and two button references.
    from type_as_you_speak import gui_system

    mon = make_monitor()
    s = mon._settings
    btn, what = s.guidance_target()
    assert btn is s.dl_btn, "nothing cached: point at the Download button"
    assert what == "the Download button"
    monkeypatch.setattr(gui_system, "_model_available", lambda name: True)
    assert s.guidance_target() == (None, ""), "a cached model: no guidance"


def test_monitor_close_runs_the_settings_teardown(make_monitor, monkeypatch):
    # #803: the monitor owns the embedded window's lifetime — closing
    # runs its teardown (timer stop + job shutdown) through the public
    # method, with no blanket swallow in between.
    mon = make_monitor()
    calls = []
    monkeypatch.setattr(mon._settings, "teardown", lambda: calls.append("teardown"))
    mon.close()
    assert calls == ["teardown"]


def test_the_pane_subtree_follows_the_palette_across_a_flip(make_monitor):
    # The tab strip's stylesheet stops Qt's app-palette propagation at the
    # QTabWidget, so without a nudge the pane keeps its build-time palette
    # while the chrome around it flips — the light-chrome-over-dark-pane
    # split of the #830 report. After a flip the pane must wear the active
    # table, like every other surface.
    from PySide6.QtGui import QColor, QPalette

    from type_as_you_speak import gui_wave

    W = QPalette.ColorRole.Window
    gui_wave.set_appearance("dracula")
    try:
        mon = make_monitor()
        gui_wave.set_appearance("light")
        pane = mon.tabs.currentWidget()
        assert pane.palette().color(W) == QColor(gui_wave.PALETTE_LIGHT["face"])
    finally:
        gui_wave.set_appearance(None)


# ---- the fixed window floor (#1023/#1037) ---------------------------------------


def test_the_window_carries_a_fixed_floor(make_monitor):
    """#1037: the Monitor window never shrinks below a fixed minimum.
    Before the fix the window carried no minimum at all — the effective
    floor followed the current tab, which is the #1023 jitter."""
    from PySide6.QtWidgets import QApplication

    mon = make_monitor()
    QApplication.processEvents()
    assert mon.minimumSize().width() > 0, (
        "the window carries no fixed minimum size — #1037"
    )


def test_the_floor_does_not_follow_the_current_tab(make_monitor):
    """#1023: switching tabs no longer moves the window's floor — the
    jitter was the minimum following the current page."""
    from PySide6.QtWidgets import QApplication

    mon = make_monitor()
    QApplication.processEvents()
    floors = []
    for i in range(mon.tabs.count()):
        mon.tabs.setCurrentIndex(i)
        QApplication.processEvents()
        floors.append(mon.minimumSize().width())
    assert all(floors), f"the floor is zero on some tab: {floors}"
    assert len(set(floors)) == 1, f"the floor follows the tab: {floors}"


def test_the_floor_covers_the_widest_page_with_the_help_panel_open(make_monitor):
    """#1037's derivation criterion: the floor comes from the widget
    minimums — the widest page's need plus the Help panel's own minimum —
    not from eyeballing a screenshot. The screenshot's state is Help
    open, so the floor must cover that state."""
    from PySide6.QtWidgets import QApplication

    from type_as_you_speak.gui_help import HelpPanel

    mon = make_monitor()
    QApplication.processEvents()
    widest = max(
        mon.tabs.widget(i).minimumSize().width() for i in range(mon.tabs.count())
    )
    floor = mon.minimumSize().width()
    assert floor >= widest + HelpPanel.MIN_WIDTH, (
        f"floor {floor} does not cover the widest page ({widest}) plus the "
        f"Help panel ({HelpPanel.MIN_WIDTH})"
    )


def test_at_the_floor_no_page_gets_a_horizontal_scrollbar(make_monitor):
    """#224's contract survives the floor: at the floor width every tab's
    page fits — help open or shut — the scroll areas never need a
    horizontal scrollbar."""
    from PySide6.QtWidgets import QApplication, QScrollArea

    mon = make_monitor()
    QApplication.processEvents()
    mon.resize(mon.minimumSize().width(), 480)
    QApplication.processEvents()
    for help_open in (False, True):
        mon._help.setVisible(help_open)
        QApplication.processEvents()
        for i in range(mon.tabs.count()):
            mon.tabs.setCurrentIndex(i)
            QApplication.processEvents()
            area = mon.tabs.widget(i)
            if isinstance(area, QScrollArea):
                assert area.widget().minimumSize().width() <= area.viewport().width(), (
                    f"{mon.tabs.tabText(i)} scrolls horizontally at the floor "
                    f"(help_open={help_open})"
                )


def test_the_window_geometry_is_stable_across_every_tab_pair(make_monitor):
    """#1023's regression contract, walked as the issue asks: every tab
    pair — at the floor width, switching tabs never changes the window's
    geometry. The stability test above pins the mechanism (the minimum);
    this one pins the observation (the size)."""
    from PySide6.QtWidgets import QApplication

    mon = make_monitor()
    QApplication.processEvents()
    floor = mon.minimumSize().width()
    assert floor > 0, "no floor to hold the geometry at — #1037"
    for i in range(mon.tabs.count()):
        mon.tabs.setCurrentIndex(i)
        mon.resize(floor, 480)
        QApplication.processEvents()
        geometry = (mon.width(), mon.height())
        for j in range(mon.tabs.count()):
            mon.tabs.setCurrentIndex(j)
            QApplication.processEvents()
            assert (mon.width(), mon.height()) == geometry, (
                f"switching {mon.tabs.tabText(i)} -> {mon.tabs.tabText(j)} "
                f"changed the geometry: {geometry} -> "
                f"{(mon.width(), mon.height())}"
            )


def test_reshowing_the_live_tab_requests_a_waveform_repaint(make_monitor):
    """#1024: the Live tab round-trip (dictation stopped, field frozen,
    navigate away and back) must request a fresh paint of the scope — the
    surface the compositor showed while hidden can be stale. The wave is a
    shared ScopeView; its showEvent bumps the QML's repaintRequest."""
    from PySide6.QtWidgets import QApplication

    from type_as_you_speak.monitor import TAB_INDEX

    mon = make_monitor()
    mon.show()
    QApplication.processEvents()
    mon.tabs.setCurrentIndex(TAB_INDEX["history"])
    QApplication.processEvents()
    root = mon.wave.rootObject()
    assert root is not None and isinstance(root.property("repaintRequest"), int), (
        "the shared scope has no repaintRequest hook — #1024"
    )
    before = root.property("repaintRequest")
    mon.tabs.setCurrentIndex(TAB_INDEX["monitor"])
    QApplication.processEvents()
    assert root.property("repaintRequest") > before, (
        "re-showing the Live tab did not request a waveform repaint — #1024"
    )


# ---- the guided path for a newly-chosen engine (#1028) ---------------------------


def _stub_engine_state(monkeypatch, mon, state):
    """The mutable engine-state stub (#1028 family): the radios' state, the
    tools check and the cache check read one dict, so a test can switch the
    engine mid-test the way the radios do."""
    lc = mon._settings._lifecycle
    monkeypatch.setattr(lc, "_engine_value", lambda: state["engine"])
    monkeypatch.setattr(
        lc, "_tools_missing", lambda: ["torch"] if state["tools_missing"] else []
    )
    monkeypatch.setattr(lc, "_gpu_tools_gap", lambda: False)
    monkeypatch.setattr(lc, "_model_cached", lambda name: state["model_cached"])


def test_choosing_a_blocked_engine_with_no_journey_begins_it(make_monitor, monkeypatch):
    """#1028: the maintainer picked Cohere and got no guide at all — the
    ready previous engine masked the newly-blocked one. A whisper model
    already cached means the first open finds the engine READY (no
    guidance, no journey); switching to a tooling engine whose tools are
    missing leaves the user blocked — and THAT begins the journey: the
    callout rises beside Install system tools in the tooling language."""
    from PySide6.QtWidgets import QApplication

    mon = make_monitor()
    state = {"engine": "whisper", "tools_missing": False, "model_cached": True}
    _stub_engine_state(monkeypatch, mon, state)
    mon.show()
    QApplication.processEvents()
    mon._first_run_guidance()
    s = mon._settings
    assert s.journey_state() == (False, 0), "a ready engine must not begin the journey"
    # The engine radios live on the Model tab — the user is there when
    # they choose; the ready first open above never switched.
    from type_as_you_speak.monitor import _MODEL_TAB_INDEX

    mon.tabs.setCurrentIndex(_MODEL_TAB_INDEX)
    # The user picks granite: the tools are missing — blocked.
    state["engine"] = "granite"
    state["tools_missing"] = True
    mon._settings._lifecycle.journey_note_user_choice()
    QApplication.processEvents()
    assert s.journey_state() == (True, 1), (
        "an engine switch that leaves the user blocked must begin the "
        "journey — the newly-blocked engine used to be masked by the "
        "ready previous one (#1028)"
    )
    assert s.callout_install.isVisible(), "the callout did not rise beside Install"
    assert not s.callout_download.isVisible()
    assert "Granite needs its system tools" in s.callout_install.text()


def test_the_engine_switch_conducts_the_step_guide(make_monitor, monkeypatch):
    """#1028's guided shape, the whisper journey's own (#990): the begin
    conducts — the Help panel opens with the step guide naming where the
    user is (Step 1) in the tooling language. The conduct is the
    monitor's half of the host relay, never a re-derivation."""
    from PySide6.QtWidgets import QApplication

    mon = make_monitor()
    state = {"engine": "whisper", "tools_missing": False, "model_cached": True}
    _stub_engine_state(monkeypatch, mon, state)
    mon.show()
    QApplication.processEvents()
    mon._first_run_guidance()
    assert mon._settings.journey_state() == (False, 0)
    # The engine radios live on the Model tab — the user is there when
    # they choose.
    from type_as_you_speak.monitor import _MODEL_TAB_INDEX

    mon.tabs.setCurrentIndex(_MODEL_TAB_INDEX)
    state["engine"] = "cohere"
    state["tools_missing"] = True
    mon._settings._lifecycle.journey_note_user_choice()
    QApplication.processEvents()
    assert mon._help.isVisible(), "the journey's begin must open the Help panel"
    assert mon._help._heading.text() == "Step 1 of 3 — Get your model"
    body = mon._help._body.toPlainText()
    assert body == mon._settings.callout_install.text(), (
        "the guide and the row must not disagree about step 1"
    )
    assert "Cohere needs its system tools" in body


def test_dismissal_then_a_blocked_engine_switch_begins_again(make_monitor, monkeypatch):
    """#1028 meets #990's dismissal rule: the ✕ ends the journey, but a
    LATER blocking event the user chose — an engine switch into a blocked
    engine — begins it again, exactly like a refused Start (the
    precedent test pins that half)."""
    from PySide6.QtWidgets import QApplication

    mon = make_monitor()
    state = {"engine": "whisper", "tools_missing": False, "model_cached": False}
    _stub_engine_state(monkeypatch, mon, state)
    mon.show()
    QApplication.processEvents()
    mon._first_run_guidance()
    s = mon._settings
    assert s.journey_state() == (True, 1)
    mon._help.closeRequested.emit()
    QApplication.processEvents()
    assert s.journey_state() == (False, 0), "the ✕ ends the journey (#990)"
    # A later blocking event the user chose begins it again (#990's
    # refused-Start precedent, carried by the engine switch).
    state["engine"] = "parakeet"
    state["tools_missing"] = True
    mon._settings._lifecycle.journey_note_user_choice()
    QApplication.processEvents()
    assert s.journey_state() == (True, 1), (
        "a chosen blocking event must begin the journey again (#1028)"
    )
    assert s.callout_install.isVisible()


def test_a_config_reload_does_not_begin_the_journey(make_monitor, monkeypatch):
    """#1028's boundary with #990: a config reload sets the engine
    programmatically (_set_engine → the radio's toggled), and a reload is
    not a blocking event the user chose — #1028's flag keeps the journey's
    begin silent for the programmatic set. Dismissal stays respected
    across reloads."""
    from PySide6.QtWidgets import QApplication

    mon = make_monitor()
    state = {"engine": "whisper", "tools_missing": False, "model_cached": False}
    _stub_engine_state(monkeypatch, mon, state)
    mon.show()
    QApplication.processEvents()
    mon._first_run_guidance()
    s = mon._settings
    mon._help.closeRequested.emit()
    QApplication.processEvents()
    assert s.journey_state() == (False, 0)
    # The reload path runs as reload() runs it: the programmatic set
    # fires the radios' toggled with the engine blocked — the journey
    # must NOT begin; the set carries no choice.
    state["engine"] = "granite"
    state["tools_missing"] = True
    mon._settings._lifecycle._set_engine("granite")
    QApplication.processEvents()
    assert s.journey_state() == (False, 0), (
        "a config reload must not re-pop the journey (#990's dismissal "
        "rule — the programmatic set is no user choice, #1028)"
    )


def test_a_real_radio_click_begins_the_journey_end_to_end(make_monitor, monkeypatch):
    """#1028's wiring, end to end: the user clicks the engine radio — the
    toggled hook (the lambda wiring: an _OwnerPage bound method as a slot
    corrupts the window's later connections during construction) runs the
    applicability pass AND the note, and the blocked choice begins the
    journey with the callout beside Install. Pins the wiring itself — the
    rule tests above call the hook directly."""
    from PySide6.QtWidgets import QApplication

    mon = make_monitor()
    state = {"engine": "whisper", "tools_missing": False, "model_cached": True}
    _stub_engine_state(monkeypatch, mon, state)
    mon.show()
    QApplication.processEvents()
    mon._first_run_guidance()
    s = mon._settings
    assert s.journey_state() == (False, 0)
    # The engine radios live on the Model tab — the user is there when
    # they click; the ready first open above never switched.
    from type_as_you_speak.monitor import _MODEL_TAB_INDEX

    mon.tabs.setCurrentIndex(_MODEL_TAB_INDEX)
    # Pin the radios to whisper so the click under test is a real move
    # (the window opens on the configured engine; the stub keeps the
    # pre-set silent — a ready engine begins nothing).
    s._eng_btns["whisper"].setChecked(True)
    QApplication.processEvents()
    # The user clicks granite: the tools are missing — blocked.
    state["engine"] = "granite"
    state["tools_missing"] = True
    s._eng_btns["granite"].click()
    QApplication.processEvents()
    assert s.journey_state() == (True, 1), (
        "a real radio click that leaves the user blocked must begin the "
        "journey — the wiring end to end (#1028)"
    )
    assert s.callout_install.isVisible()
    assert not s.callout_download.isVisible()


def test_tool_install_success_moves_the_callout_to_download(make_monitor, monkeypatch):
    """#1028's stall: a successful tool install left the journey's
    language stale — the callout kept saying "Choose Install system
    tools first" after the tools were installed. The success must move
    the callout to Download in the non-whisper language and re-push the
    step guide (the journey stays at Step 1 — the model is not there
    yet; the move it names has changed)."""
    from PySide6.QtWidgets import QApplication

    mon = make_monitor()
    state = {"engine": "granite", "tools_missing": True, "model_cached": False}
    _stub_engine_state(monkeypatch, mon, state)
    mon.show()
    QApplication.processEvents()
    mon._first_run_guidance()
    s = mon._settings
    assert s.journey_state() == (True, 1)
    assert s.callout_install.isVisible()
    # The install succeeds: the tools are present now.
    state["tools_missing"] = False
    mon._settings._lifecycle._install_finished("installed", 0)
    QApplication.processEvents()
    assert s.journey_state() == (True, 1), "the install does not advance the journey"
    assert s.callout_download.isVisible(), (
        "the callout did not follow the guidance rule to Download"
    )
    assert not s.callout_install.isVisible()
    assert s.callout_download.text() == (
        "Granite is chosen — choose Download to fetch your first "
        "model; it stays on this machine."
    )
    body = mon._help._body.toPlainText()
    assert "choose Download" in body, (
        "the step guide kept the stale install language after the tools "
        "were installed (#1028)"
    )
    # #1156: the status line names the ACTUAL next step — Verify has
    # nothing to check while the model is not on this machine.
    assert mon.statusBar().currentMessage() == (
        "Tools installed. Download the model, then Verify it."
    )


def test_the_install_line_keeps_verify_when_the_model_is_cached(
    make_monitor, monkeypatch
):
    """#1156's other half: with the model cached, the install line's
    Verify step is the real next one — the conditional wording only
    moves when the guidance rule actually points at Download."""
    from PySide6.QtWidgets import QApplication

    mon = make_monitor()
    state = {"engine": "granite", "tools_missing": True, "model_cached": True}
    _stub_engine_state(monkeypatch, mon, state)
    mon.show()
    QApplication.processEvents()
    mon._guidance_timer.stop()
    mon._first_run_guidance()
    state["tools_missing"] = False
    mon._settings._lifecycle._install_finished("installed", 0)
    QApplication.processEvents()
    assert mon.statusBar().currentMessage() == (
        "Tools installed. Select Verify to check the model."
    )


# ---- the KDE pin shape (#1029) --------------------------------------------------


def _pin_to_kde(monkeypatch):
    """Pin DE detection to KDE: the detector reads the standard env vars,
    so the vars are the hermetic seam — the pattern the Wayland guidance
    tests already use."""
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "KDE")
    monkeypatch.delenv("DESKTOP_SESSION", raising=False)


@pytest.mark.parametrize("wayland", [False, True], ids=["x11", "wayland"])
def test_kde_hides_the_pin_button_from_the_row(make_monitor, monkeypatch, wayland):
    """#1029: on KDE the Monitor's Pin on top button leaves the bottom row
    — the compositor-side path (the title-bar menu item, the persistent
    window rule) is carried by the settings checkbox and the Help panel
    instead. The hide covers both session types: the menu and the rule
    work on X11 and Wayland alike, and one shape for every KDE session
    beats two. The row keeps its other controls."""
    from PySide6.QtWidgets import QApplication

    from type_as_you_speak import monitor as m

    _pin_to_kde(monkeypatch)
    monkeypatch.setattr(m, "_on_wayland", lambda: wayland)
    mon = make_monitor()
    mon.show()
    QApplication.processEvents()
    # The button is never placed in the row: a shown parentless widget
    # would BE a stray top-level.
    assert mon.pin_btn.parent() is None, "the KDE row must not carry the pin"
    assert not mon.pin_btn.isVisible()
    assert mon.copy_btn.isVisible(), "the row's other controls stay"
    # ... so the tab walk must not resurrect it: _tab_changed's visibility
    # pass reads the shared row list, which never carries the unplaced pin.
    from type_as_you_speak.monitor import TAB_INDEX

    mon.tabs.setCurrentIndex(TAB_INDEX["history"])
    QApplication.processEvents()
    mon.tabs.setCurrentIndex(TAB_INDEX["monitor"])
    QApplication.processEvents()
    assert mon.pin_btn.parent() is None, "the tab walk resurrected the pin"
    assert not mon.pin_btn.isVisible(), "the tab walk showed the unplaced pin"
    assert mon.copy_btn.isVisible()


def test_kde_checkbox_check_opens_the_panel_with_the_steps(make_monitor, monkeypatch):
    """#1029: when a KDE user opts in, the Help panel carries the
    KDE-specific steps — the verified compositor-side path (the title-bar
    menu item, the persistent window rule). Checking the checkbox is the
    choice that earns the panel (#990's balance)."""
    from PySide6.QtWidgets import QApplication

    from type_as_you_speak import gui_data

    _pin_to_kde(monkeypatch)
    mon = make_monitor()
    mon.show()
    QApplication.processEvents()
    check = mon._settings._fields["keep_above"]
    check.setChecked(True)
    QApplication.processEvents()
    assert mon._help.isVisible(), "checking the box must open the Help panel"
    assert mon._help._body.toPlainText() == gui_data.TIPS["keep_above"]
    assert mon._help._heading.text() == "Keep the window above others"


def test_kde_reload_restores_the_checkbox_silently(make_monitor, monkeypatch):
    """#1029's reload boundary (#1028's lesson): a restore reads the
    stored state, it is not a choice — the panel stays shut across a
    reload of a stored opt-in, even when the widget had drifted off it."""
    from PySide6.QtWidgets import QApplication

    _pin_to_kde(monkeypatch)
    mon = make_monitor()
    mon.show()
    QApplication.processEvents()
    settings = mon._settings
    check = settings._fields["keep_above"]
    monkeypatch.setattr(settings, "_launch_tray", lambda: None)
    monkeypatch.setattr(settings, "_apply_dictation_key", lambda: None)
    # The real check is the choice that opens the panel ...
    check.setChecked(True)
    QApplication.processEvents()
    assert mon._help.isVisible(), "the choice opens the panel"
    # ... the user closes it again, and the choice saves.
    mon._set_help_open(False)
    settings.save()
    QApplication.processEvents()
    # The widget drifts off the stored value (an uncheck is no choice to
    # re-open anything), then a reload — the file watcher, a manual
    # refresh — restores the stored state under the guard.
    check.setChecked(False)
    QApplication.processEvents()
    assert not mon._help.isVisible()
    settings.reload()
    QApplication.processEvents()
    assert check.isChecked(), "the stored opt-in must come back"
    assert not mon._help.isVisible(), (
        "a reload must not re-open the panel — the restore is no choice "
        "(#1028's programmatic-set lesson, #1029)"
    )


# ---- the pill link (#1046) --------------------------------------------------


def _seed_pill_mode(value: bool) -> None:
    """Write pill_mode into the isolated config before the window builds —
    the construction-time reload is what loads it into the checkbox."""
    from type_as_you_speak import config

    path = config.user_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"pill_mode = {'true' if value else 'false'}\n", encoding="utf-8")


def test_show_pill_button_checks_the_setting_and_persists(make_monitor, monkeypatch):
    """#1046: the button and the Desktop checkbox are one switch — Show
    Pill opens the pill, checks the setting and persists at once. The
    write must land before the child the click spawns reads the file:
    the child records the setting open itself, and a stale false read
    back would echo as a conflict question (#1026's pending-edit path)."""
    from type_as_you_speak import config, lifecycle

    mon = make_monitor()
    calls: list = []
    monkeypatch.setattr(lifecycle, "pill_up", lambda: False)
    monkeypatch.setattr(lifecycle, "show_pill", lambda: calls.append("show"))
    monkeypatch.setattr(lifecycle, "stop_pill", lambda: calls.append("stop") or True)
    check = mon._settings._fields["pill_mode"]
    assert not check.isChecked()
    mon.pill_btn.click()
    assert calls == ["show"]
    assert check.isChecked(), "the button and the checkbox are one switch"
    assert config.load_config().get("pill_mode") is True, "the settle is immediate"


def test_hide_pill_button_unchecks_the_setting_and_persists(make_monitor, monkeypatch):
    """#1046: Hide Pill is the switch's other hand — the click ends the
    pill, clears the setting and persists, however the pill got up."""
    from type_as_you_speak import config, lifecycle

    _seed_pill_mode(True)
    mon = make_monitor()
    calls: list = []
    monkeypatch.setattr(lifecycle, "pill_up", lambda: True)
    monkeypatch.setattr(lifecycle, "show_pill", lambda: calls.append("show"))
    monkeypatch.setattr(lifecycle, "stop_pill", lambda: calls.append("stop") or True)
    check = mon._settings._fields["pill_mode"]
    assert check.isChecked(), "the seeded setting loads into the checkbox"
    mon.pill_btn.click()
    assert calls == ["stop"]
    assert not check.isChecked()
    assert config.load_config().get("pill_mode") is False


def test_show_pill_after_a_snooze_keeps_the_setting_on(make_monitor, monkeypatch):
    """#1046's one deliberate exception: ✕ "Just this time" closes the
    pill while the setting stays on (the next dictation opens it again).
    From the button's side that state is a checked setting with the pill
    down — Show Pill opens it again and the file does not churn."""
    from type_as_you_speak import config, lifecycle

    _seed_pill_mode(True)
    mon = make_monitor()
    calls: list = []
    monkeypatch.setattr(lifecycle, "pill_up", lambda: False)
    monkeypatch.setattr(lifecycle, "show_pill", lambda: calls.append("show"))
    monkeypatch.setattr(lifecycle, "stop_pill", lambda: calls.append("stop") or True)
    check = mon._settings._fields["pill_mode"]
    assert check.isChecked()
    before = config.user_config_path().read_text(encoding="utf-8")
    mon.pill_btn.click()
    assert calls == ["show"]
    assert check.isChecked()
    assert config.user_config_path().read_text(encoding="utf-8") == before, (
        "an already-on setting does not churn the file"
    )
