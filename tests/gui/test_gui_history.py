"""The transcript-history settings page (#409): the opt-in toggle, the
retention choice, the entry list with its delete controls, and the
purge-on-access contract the page exposes.

Synthetic fixtures only — every entry written here is invented, and the
data directory is isolated so the suite never sees the developer's real
store.
"""

import time

import pytest


@pytest.fixture
def history_env(idle_status, monkeypatch, tmp_path, destroy_window):
    """An offscreen QApplication plus the patches a real SettingsWindow
    needs at construction (no GPU probes, no modal dialogs, no tray
    process — the same contract as tests/gui/test_gui_save.py), with the
    data directory isolated so the History page never touches the real
    ~/.local/share."""
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.delenv("DICTATE_STRICT_OFFLINE", raising=False)
    monkeypatch.delenv("DICTATE_TRANSCRIPT_HISTORY", raising=False)
    monkeypatch.delenv("DICTATE_HISTORY_RETENTION", raising=False)

    from PySide6.QtWidgets import QApplication

    from type_as_you_speak import gui

    QApplication.instance() or QApplication([])
    monkeypatch.setattr(gui.gui_system, "_nvidia_gpu", lambda: None)
    monkeypatch.setattr(gui.gui_system, "_amd_gpu", lambda: None)
    monkeypatch.setattr(gui.gui_system, "_gpu_count", lambda: 0)
    monkeypatch.setattr(gui.gui_system, "_model_available", lambda name: False)
    monkeypatch.setattr(gui.gui_system, "_granite_available", lambda name: False)
    monkeypatch.setattr(gui.gui_system, "_parakeet_available", lambda name: False)
    monkeypatch.setattr(gui.QMessageBox, "critical", lambda *args: None)
    monkeypatch.setattr(gui.QMessageBox, "warning", lambda *args: None)
    monkeypatch.setattr(gui.QMessageBox, "information", lambda *args: None)
    monkeypatch.setattr(gui.SettingsWindow, "_launch_tray", lambda self: None)

    window = gui.SettingsWindow()
    window._timer.stop()
    yield window
    destroy_window(window)


# ---- the page: toggle, retention, location ----------------------------------


def test_history_page_offers_the_toggle_and_retention(history_env):
    page = history_env.page("history")
    assert set(page.fields) == {"transcript_history", "history_retention"}
    # #626: on by default, no retention.
    assert page.fields["transcript_history"].isChecked()
    assert page.fields["history_retention"].currentData() == "off"


def test_history_page_names_the_store_file(history_env):
    # The store is the user's plain-text file as much as it is the app's:
    # the page says where it lives.
    from type_as_you_speak import history

    page = history_env.page("history")
    page.refresh()
    assert str(history.store_path()) in page.location_label.text()


# ---- save / revert round trip --------------------------------------------------


def test_history_save_round_trip(history_env):
    from type_as_you_speak import config

    page = history_env.page("history")
    page.fields["transcript_history"].setChecked(True)
    combo = page.fields["history_retention"]
    combo.setCurrentIndex(combo.findData("7d"))
    history_env.save()

    cfg = config.load_config()
    assert cfg["transcript_history"] is True
    assert cfg["history_retention"] == "7d"
    # Revert shows the saved values again.
    history_env.reload()
    assert page.fields["transcript_history"].isChecked()
    assert combo.currentData() == "7d"


# ---- the entry list and its delete controls ------------------------------------


def test_history_lists_entries_with_delete_controls(history_env):
    from type_as_you_speak import history

    history.append("first dictation", now=1000.0)
    history.append("second dictation", now=2000.0)
    page = history_env.page("history")
    page.refresh()
    assert page.entry_texts() == ["first dictation", "second dictation"]
    assert len(page.delete_buttons) == 2

    # Per-entry delete removes that entry from the store — and the list
    # shows the store, not a copy of it.
    page.delete_buttons[0].click()
    assert [e["text"] for e in history.entries()] == ["second dictation"]
    assert page.entry_texts() == ["second dictation"]


def test_history_filter_and_copy(history_env):
    from PySide6.QtGui import QGuiApplication

    from type_as_you_speak import history

    history.append("alpha meeting notes", now=1000.0)
    history.append("beta shopping list", now=2000.0)
    history.append("alpha follow-up", now=3000.0)
    page = history_env.page("history")
    page.refresh()
    page.filter_edit.setText("ALPHA")
    assert page.entry_texts() == ["alpha meeting notes", "alpha follow-up"]
    assert "2 of 3" in page.count_label.text()
    page.copy_buttons[1].click()
    assert QGuiApplication.clipboard().text() == "alpha follow-up"
    # Clearing the filter restores the full view.
    page.filter_edit.setText("")
    assert page.entry_texts() == [
        "alpha meeting notes",
        "beta shopping list",
        "alpha follow-up",
    ]


def test_history_shows_new_entries_when_the_tab_is_shown(history_env):
    from type_as_you_speak import history

    history.append("before", now=1000.0)
    page = history_env.page("history")
    page.refresh()
    assert page.entry_texts() == ["before"]
    history.append("after", now=2000.0)
    # No timer: showing the tab re-reads the store.
    history_env.show()
    page.hide()
    page.show()
    assert page.entry_texts() == ["before", "after"]


def test_history_delete_all_empties_the_store(history_env):
    from type_as_you_speak import history

    history.append("one", now=1.0)
    history.append("two", now=2.0)
    page = history_env.page("history")
    page.refresh()
    page.delete_all_btn.click()
    assert history.entries() == []
    assert not history.store_path().exists()
    assert page.entry_texts() == []


def test_history_empty_store_says_so(history_env):
    page = history_env.page("history")
    page.refresh()
    assert page.entry_texts() == []
    assert page.empty_label.text()


# ---- purge-on-access retention ---------------------------------------------------


def test_history_refresh_applies_the_configured_retention(history_env):
    # Purge-on-access (#409): opening the history applies the configured
    # retention — no timer, no background process.
    from type_as_you_speak import config, history

    cfg_path = config.user_config_path()
    cfg_path.parent.mkdir(parents=True, exist_ok=True)
    cfg_path.write_text('history_retention = "7d"\n')
    now = time.time()
    history.append("fresh", now=now - 86400.0)  # one day old
    history.append("stale", now=now - 8 * 86400.0)  # eight days old

    page = history_env.page("history")
    page.refresh()
    assert page.entry_texts() == ["fresh"]
    assert [e["text"] for e in history.entries()] == ["fresh"]
