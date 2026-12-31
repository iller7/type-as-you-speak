"""#1035: the save state lives in the status bar, not the action row.

#1026 placed the save-state label in the bottom row beside Reset and Open
config file; the maintainer's pass overturned the placement — status
information belongs in the status bar, and the row carries actions. The
repo's vocabulary points at the shared bar ("Above the settings sits the
shared status bar", settings-window.md). One implementation serves both
hosts: the panel owns the slot, the settings window owns the state and
feeds it through ``save_state_changed``.

The state's CONTRACT (the three words, the settle timing) is #1026's and
stays pinned in tests/gui/test_gui_autosave.py; this file pins the
location, the feed, and the help entry's move.
"""

import pytest
from gui_support import wait_until


@pytest.fixture
def settings(idle_status, monkeypatch, tmp_path, destroy_window):
    """The standalone settings window, offscreen and hermetic — the same
    construction contract tests/gui/test_gui_autosave.py uses."""
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.delenv("DICTATE_STRICT_OFFLINE", raising=False)
    from PySide6.QtWidgets import QApplication
    from type_as_you_speak import gpus, gui

    QApplication.instance() or QApplication([])
    monkeypatch.setattr(
        gpus, "probe_nvidia", lambda: gpus.GpuProbe(gpus.ProbeState.NONE)
    )
    monkeypatch.setattr(gpus, "probe_amd", lambda: gpus.GpuProbe(gpus.ProbeState.NONE))
    monkeypatch.setattr(gui.gui_system, "_gpu_count", lambda: 0)
    monkeypatch.setattr(gui.gui_system, "_model_available", lambda name: False)
    monkeypatch.setattr(gui.gui_system, "_granite_available", lambda name: False)
    monkeypatch.setattr(gui.gui_system, "_parakeet_available", lambda name: False)
    monkeypatch.setattr(gui.QMessageBox, "critical", lambda *a: None)
    monkeypatch.setattr(gui.QMessageBox, "warning", lambda *a: None)
    monkeypatch.setattr(gui.QMessageBox, "information", lambda *a: None)
    window = gui.SettingsWindow()
    yield window
    window._autosave_timer.stop()
    destroy_window(window)


@pytest.fixture
def make_monitor(idle_status, monkeypatch, tmp_path, destroy_window):
    """A real MonitorWindow offscreen with its state files in a temp dir
    (the construction contract tests/gui/test_monitor_window.py uses),
    polling timers stopped."""
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    monkeypatch.delenv("DICTATE_STRICT_OFFLINE", raising=False)
    from PySide6.QtWidgets import QApplication

    from type_as_you_speak import gpus, gui, monitor as m, state_files

    QApplication.instance() or QApplication([])
    monkeypatch.setattr(
        gpus, "probe_nvidia", lambda: gpus.GpuProbe(gpus.ProbeState.NONE)
    )
    monkeypatch.setattr(gpus, "probe_amd", lambda: gpus.GpuProbe(gpus.ProbeState.NONE))
    monkeypatch.setattr(gui.gui_system, "_gpu_count", lambda: 0)
    monkeypatch.setattr(gui.gui_system, "_model_available", lambda name: False)
    monkeypatch.setattr(gui.gui_system, "_granite_available", lambda name: False)
    monkeypatch.setattr(gui.gui_system, "_parakeet_available", lambda name: False)
    monkeypatch.setattr(state_files, "state_dir", lambda: tmp_path)

    made = []

    def factory():
        win = m.MonitorWindow(0)
        for t in (win._t_wave, win._t_text, win._t_req):
            t.stop()
        win._status.stop()
        made.append(win)
        return win

    yield factory
    for w in made:
        destroy_window(w)


def _spin_field(window):
    """A spin box with headroom above its current value (the #1026 lesson:
    no_repeat_ngram_size tops out at 5 and clamps the driver)."""
    from PySide6.QtWidgets import QSpinBox

    for w in window.findChildren(QSpinBox):
        if w.maximum() >= w.value() + 5:
            return w
    raise AssertionError("no spin box with headroom")


def test_the_row_carries_actions_only(settings):
    """#1035: the save-state label left the action row — the row is Reset
    and Open config file, nothing else. The label's attribute is gone
    from the window; the slot lives in the panel."""
    assert not hasattr(settings, "save_state_label"), (
        "the save-state label is still in the action row — #1035 moved it "
        "to the status bar"
    )
    assert settings._status.state_label.text() == settings.save_state_text()


def test_the_bar_follows_the_window_state(settings):
    """The feed is alive in the standalone host: an edit unsettles the
    window's state and the bar's slot carries the same words."""
    spin = _spin_field(settings)
    spin.setValue(spin.value() + 1)
    wait_until(lambda: settings.save_state_text() == "Unsaved changes")
    assert settings._status.state_label.text() == "Unsaved changes"


def test_monitor_bar_shows_the_embedded_state(make_monitor):
    """One implementation, both hosts: the Monitor's bar carries the
    embedded settings window's save state — including the initial sync
    (the embedded window's construction emit predates the connection) —
    and the feed stays alive across a later edit."""
    mon = make_monitor()
    assert mon._status.state_label.text() == mon._settings.save_state_text()
    assert mon._settings.save_state_text() == "All changes saved"
    # The Monitor lifts the embedded pages into its own tab widget
    # (addTab reparents them), so the fields live in the Monitor's tree —
    # the embedded window's connections ride the widgets across the move.
    spin = _spin_field(mon)
    spin.setValue(spin.value() + 1)
    wait_until(lambda: mon._settings.save_state_text() == "Unsaved changes")
    assert mon._status.state_label.text() == "Unsaved changes"


def test_the_bar_label_streams_help(settings):
    """#1025's contract moves with the label: it streams its explanation
    from the panel's registry (the label is a view, not a scanned
    control, so the scan does not pin it — this test does)."""
    from type_as_you_speak import gui_data

    panel = settings._status
    label = panel.state_label
    assert label in panel._help_tips
    title, tip = panel._help_tips[label]
    assert title == "Save state"
    assert tip == gui_data.TIPS["save_state"]


def test_the_settled_state_fades_after_its_hold(settings, monkeypatch):
    """#1049: the settled state has a lifetime — "All changes saved"
    appears, holds its few seconds, then fades out gradually. The
    pending state stays visible: it is the signal the bar exists to
    carry. Driven through the real feed (the edit unsettles, the
    debounce settles, the hold expires, the fade runs) with the
    constants tuned short — the words stay the single source of truth,
    and "disappears" means invisible, not removed from the layout."""
    from type_as_you_speak.gui_status import StatusPanel

    monkeypatch.setattr(StatusPanel, "SAVE_STATE_HOLD_MS", 60)
    monkeypatch.setattr(StatusPanel, "SAVE_STATE_FADE_MS", 60)
    panel = settings._status
    label = panel.state_label

    spin = _spin_field(settings)
    spin.setValue(spin.value() + 1)
    wait_until(lambda: settings.save_state_text() == "Unsaved changes")
    assert label.graphicsEffect() is None, (
        "the pending state must not fade — it is the signal the bar exists to carry"
    )

    wait_until(lambda: settings.save_state_text() == "All changes saved")
    wait_until(lambda: label.graphicsEffect() is not None, timeout=2.0)
    wait_until(lambda: label.graphicsEffect().opacity() <= 0.01, timeout=2.0)
    assert label.text() == "All changes saved", (
        "the fade hides the words, it does not remove them"
    )
    assert not label.isHidden(), "the label keeps its layout space"


def test_a_new_state_cancels_the_fade_and_restores_the_label(settings, monkeypatch):
    """#1049: a state change cancels any running hold/fade and resets
    opacity before the new words land — the pending word lands fully
    visible and schedules no fade of its own."""
    from type_as_you_speak.gui_status import StatusPanel

    monkeypatch.setattr(StatusPanel, "SAVE_STATE_HOLD_MS", 60)
    monkeypatch.setattr(StatusPanel, "SAVE_STATE_FADE_MS", 60)
    panel = settings._status
    label = panel.state_label

    panel.set_save_state("All changes saved", True)
    wait_until(lambda: label.graphicsEffect() is not None)
    # The new state lands mid-fade (the hold just expired, the animation
    # is running or done either way — the door must clean up both).
    panel.set_save_state("Not saved", False)
    assert label.graphicsEffect() is None, (
        "the cancelled fade must leave the label fully visible"
    )
    assert label.text() == "Not saved"
    assert not panel._save_settle_hold.isActive(), "the pending state schedules no fade"


def test_the_window_reports_settledness_alongside_its_words(settings):
    """#1049: settled-ness rides the signal — the panel does not know
    the words, so the window's door carries an explicit settled flag at
    each call site (translation-safe: two states could share a
    translation, so the words are never compared). The state machine
    itself is untouched: ``save_state_text()`` stays the single source
    of truth."""
    seen: list[tuple[str, bool]] = []
    settings.save_state_changed.connect(
        lambda text, settled: seen.append((text, settled))
    )
    assert settings.save_state_settled() is True, "the initial state is the settled one"

    spin = _spin_field(settings)
    spin.setValue(spin.value() + 1)
    wait_until(lambda: settings.save_state_text() == "Unsaved changes")
    assert (settings.save_state_text(), settings.save_state_settled()) == (
        "Unsaved changes",
        False,
    )

    wait_until(lambda: settings.save_state_text() == "All changes saved")
    assert (settings.save_state_text(), settings.save_state_settled()) == (
        "All changes saved",
        True,
    )
    assert seen[0] == ("Unsaved changes", False)
    assert seen[-1] == ("All changes saved", True)


def test_the_initial_sync_fades_too(make_monitor, monkeypatch):
    """#1049: the initial sync gets the same treatment — the first
    "All changes saved" also fades after its hold. Its settled-ness
    arrives through ``save_state_settled()`` (the source's construction
    emit predates the connection), through the Monitor's adoption of the
    embedded window's state."""
    from type_as_you_speak.gui_status import StatusPanel

    monkeypatch.setattr(StatusPanel, "SAVE_STATE_HOLD_MS", 60)
    monkeypatch.setattr(StatusPanel, "SAVE_STATE_FADE_MS", 60)
    mon = make_monitor()
    label = mon._status.state_label
    assert label.text() == "All changes saved"
    wait_until(lambda: label.graphicsEffect() is not None, timeout=2.0)
    wait_until(lambda: label.graphicsEffect().opacity() <= 0.01, timeout=2.0)
    assert label.text() == "All changes saved", (
        "the fade hides the words, it does not remove them"
    )
