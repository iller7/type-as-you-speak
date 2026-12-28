"""#699: the Monitor's Live tab and the pill render the transcript through
one shared pane. The twin tests drive both surfaces through the same file
states and pin that they agree; the unit tests pin the shared pane's own
contract (strip, clear-through-the-owner, reset, path seam)."""

import json

import pytest


@pytest.fixture
def pane_env(idle_status, monkeypatch, tmp_path):
    """Offscreen QApplication plus the transcript file pointed at a temp
    dir — the monitor resolves it at construction, the pill per tick."""
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    monkeypatch.delenv("DICTATE_STRICT_OFFLINE", raising=False)

    from PySide6.QtWidgets import QApplication

    from type_as_you_speak import gpus, gui, state_files

    app = QApplication.instance() or QApplication([])
    # No real GPU probing at construction (the gui_env patches).
    monkeypatch.setattr(
        gpus, "probe_nvidia", lambda: gpus.GpuProbe(gpus.ProbeState.NONE)
    )
    monkeypatch.setattr(gpus, "probe_amd", lambda: gpus.GpuProbe(gpus.ProbeState.NONE))
    monkeypatch.setattr(gui.gui_system, "_gpu_count", lambda: 0)
    monkeypatch.setattr(gui.gui_system, "_model_available", lambda name: False)

    transcript = tmp_path / "transcript.json"
    monkeypatch.setattr(state_files, "transcript_file", lambda: transcript)
    yield transcript
    assert app is not None


@pytest.fixture
def both_surfaces(pane_env, destroy_window):
    """A real MonitorWindow (Live tab) and PillWindow, timers stopped so
    the tests tick directly."""
    from type_as_you_speak import monitor as monitor_module
    from type_as_you_speak import pill as pill_module

    mon = monitor_module.MonitorWindow(0)
    pill = pill_module.PillWindow()
    for timer in (mon._t_wave, mon._t_text, mon._t_req):
        timer.stop()
    mon._status.stop()
    pill._timer.stop()
    pill._text_timer.stop()

    yield mon, pill

    # #682: the pill routes every close through a confirmation dialog —
    # teardown closes directly, without the dialog (the pill fixture's
    # stance).
    pill._close_confirmed = True
    destroy_window(mon)
    destroy_window(pill)


def _write(path, text):
    path.write_text(json.dumps({"text": text}), encoding="utf-8")


# ---- the twin contract -------------------------------------------------------


@pytest.mark.parametrize(
    "state",
    ["missing", "empty", "note", "whitespace", "garbage"],
)
def test_both_surfaces_render_the_same_file_state(both_surfaces, pane_env, state):
    """One file state, one rendering: the panes agree on the text and on
    whether Clear is pressable. Whitespace-only is nothing to show; a
    garbage or missing file reads as empty (the reader's contract)."""
    mon, pill = both_surfaces
    if state == "empty":
        _write(pane_env, "")
    elif state == "note":
        _write(pane_env, "a note worth keeping")
    elif state == "whitespace":
        _write(pane_env, "  \n  ")
    elif state == "garbage":
        pane_env.write_text("not json at all", encoding="utf-8")
    # "missing": no file at all.

    mon._tick_text()
    pill._tick_text()

    assert mon.transcript.toPlainText() == pill.transcript.toPlainText()
    assert mon.clear_btn.isEnabled() == pill.clear_btn.isEnabled()
    if state == "note":
        assert mon.transcript.toPlainText() == "a note worth keeping"
        assert mon.clear_btn.isEnabled()
    else:
        assert mon.transcript.toPlainText() == ""
        assert not mon.clear_btn.isEnabled()


def test_both_surfaces_clear_together(both_surfaces, pane_env):
    """#673/#682: each surface's Clear writes the shared file, so the
    other surface's next tick shows it empty."""
    mon, pill = both_surfaces
    _write(pane_env, "a note worth keeping")
    mon._tick_text()
    pill._tick_text()
    assert mon.transcript.toPlainText() == "a note worth keeping"

    pill.clear_btn.click()  # the pill wipes the shared file
    mon._tick_text()  # the monitor's next tick shows it gone
    assert mon.transcript.toPlainText() == ""
    assert not mon.clear_btn.isEnabled()

    _write(pane_env, "another note")
    mon._tick_text()
    pill._tick_text()
    mon.clear_btn.click()  # ... and the monitor's Clear reaches the pill
    pill._tick_text()
    assert pill.transcript.toPlainText() == ""
    assert not pill.clear_btn.isEnabled()


def test_a_hidden_then_shown_monitor_redraws(both_surfaces, pane_env):
    """Hiding the Live tab resets the shared pane (#699), and the next
    tick redraws from the file — the remembered text was forgotten."""
    mon, _pill = both_surfaces
    _write(pane_env, "a note worth keeping")
    mon._tick_text()
    mon._set_live_visible(False)
    assert mon.transcript.toPlainText() == ""
    mon._tick_text()
    assert mon.transcript.toPlainText() == "a note worth keeping"


# ---- the shared pane's own contract ------------------------------------------


def test_the_pane_strips_and_forgets(pane_env):
    """Strip is the shared semantics (#699): surrounding whitespace is not
    shown. reset() forgets the remembered text, so the next tick redraws
    even when the file did not change."""
    from PySide6.QtWidgets import QPushButton, QTextEdit

    from type_as_you_speak.transcript_pane import TranscriptPane

    pane = QTextEdit()
    button = QPushButton()
    controller = TranscriptPane(pane, [button])

    _write(pane_env, "  padded  ")
    controller.tick()
    assert pane.toPlainText() == "padded"
    assert button.isEnabled()

    controller.reset()
    assert pane.toPlainText() == ""
    controller.tick()  # same file — reset forgot it, so it redraws
    assert pane.toPlainText() == "padded"


def test_the_pane_clear_writes_through_the_owner(pane_env):
    """Clear is the owner's write (#697): the file carries the writer's
    stamp, and the pane re-reads it empty."""
    from PySide6.QtWidgets import QTextEdit

    from type_as_you_speak.transcript_pane import TranscriptPane

    pane = QTextEdit()
    controller = TranscriptPane(pane)
    _write(pane_env, "a note worth keeping")
    controller.tick()

    controller.clear()
    assert json.loads(pane_env.read_text(encoding="utf-8"))["text"] == ""
    assert pane.toPlainText() == ""


def test_the_pane_follows_its_path_getter(pane_env, tmp_path):
    """The monitor binds the getter to its own attribute, so rebinding the
    attribute redirects the pane without rebuilding it."""
    from PySide6.QtWidgets import QTextEdit

    from type_as_you_speak.transcript_pane import TranscriptPane

    other = tmp_path / "other.json"
    pane = QTextEdit()
    holder = {"path": pane_env}
    controller = TranscriptPane(pane, path_getter=lambda: holder["path"])

    _write(pane_env, "from the canonical file")
    controller.tick()
    assert pane.toPlainText() == "from the canonical file"

    _write(other, "from the rebound file")
    holder["path"] = other
    controller.tick()
    assert pane.toPlainText() == "from the rebound file"
