"""The history mind map (#678): the History tab's Map button and the
read-only window it opens — a projection of the store, never a second
store. Synthetic entries only, data directory isolated (the history_env
fixture, shared with tests/gui/test_gui_history.py)."""

import time


def test_history_page_offers_the_map_button(history_env):
    page = history_env.page("history")
    assert page.map_button.text() == "Map…"
    assert page.map_button.toolTip()  # the hover says what it does
    assert page.map_window is None  # the window is built on first open


def test_map_button_opens_the_window_once(history_env):
    page = history_env.page("history")
    page.map_button.click()
    win = page.map_window
    assert win is not None
    assert win.isVisible()
    assert win.windowTitle() == "History map"
    # A second click raises the same window — the map never stacks.
    page.map_button.click()
    assert page.map_window is win


def test_map_window_projects_the_store(history_env):
    from type_as_you_speak import history

    history.append("first dictation", now=1000.0)
    history.append("something else entirely", now=2000.0)
    history.append("the first dictation again", now=3000.0)
    page = history_env.page("history")
    page.refresh()
    page.map_button.click()
    m = page.map_window.view.current_map()
    assert m.total == 3
    assert m.shown == 3
    # The chain links every consecutive pair; the similar first and last
    # entries (not consecutive — the chain already owns those pairs) carry
    # the word-overlap link too.
    assert sorted(e.kind for e in m.edges) == ["semantic", "temporal", "temporal"]


def test_map_window_caption_says_what_it_shows(history_env):
    from type_as_you_speak import history

    for i in range(150):
        history.append(
            f"session {i} about thing{i} and detail{i}z", now=1000.0 + i * 60.0
        )
    page = history_env.page("history")
    page.refresh()
    page.map_button.click()
    win = page.map_window
    assert win.view.current_map().total == 150
    # The cap is visible, not silent: the caption names both numbers.
    assert "100" in win.caption_label.text()
    assert "150" in win.caption_label.text()


def test_map_window_empty_state(history_env):
    page = history_env.page("history")
    page.map_button.click()
    win = page.map_window
    assert win.view.current_map().total == 0
    assert win.caption_label.text()  # the empty state says something


def test_map_window_reads_the_saved_retention(history_env, monkeypatch):
    # Purge-on-access applies to the map too: it reads through the same
    # reader as the list, so the saved retention decides what it sees.
    monkeypatch.setenv("DICTATE_HISTORY_RETENTION", "7d")
    from type_as_you_speak import history

    history.append("old words", now=1000.0)  # long past any retention
    history.append("fresh words", now=time.time())
    page = history_env.page("history")
    page.refresh()
    page.map_button.click()
    assert page.map_window.view.current_map().total == 1


def test_page_refresh_updates_an_open_map_window(history_env):
    from type_as_you_speak import history

    history.append("first dictation", now=1000.0)
    page = history_env.page("history")
    page.refresh()
    page.map_button.click()
    assert page.map_window.view.current_map().total == 1
    history.append("second dictation", now=2000.0)
    page.refresh()  # the page's own refresh keeps an open map honest
    assert page.map_window.view.current_map().total == 2


def test_map_window_paints_offscreen(history_env):
    from type_as_you_speak import history

    history.append("paint me", now=1000.0)
    page = history_env.page("history")
    page.refresh()
    page.map_button.click()
    win = page.map_window
    win.resize(640, 480)
    pix = win.view.grab()  # runs paintEvent; a crash fails here
    assert pix.width() > 0 and pix.height() > 0
