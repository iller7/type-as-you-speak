"""The history topic map (#736, refining #678): the History tab's Map button
and the read-only window it opens — a projection of the store, never a second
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


def test_map_window_projects_topics(history_env):
    from type_as_you_speak import history

    history.append("the python keyboard", now=1000.0)
    history.append("a python idea", now=2000.0)
    history.append("the keyboard layout", now=3000.0)
    page = history_env.page("history")
    page.refresh()
    page.map_button.click()
    m = page.map_window.view.current_map()
    # python and keyboard recur across entries; the one-offs do not become
    # topics, and the stop words never do.
    assert {n.label for n in m.nodes} == {"python", "keyboard"}
    assert m.total == 3


def test_map_window_caption_describes_the_topics(history_env):
    from type_as_you_speak import history

    for i in range(3):
        history.append(f"the python keyboard {i}", now=1000.0 + i * 60.0)
    page = history_env.page("history")
    page.refresh()
    page.map_button.click()
    win = page.map_window
    assert len(win.view.current_map().nodes) == 2  # python, keyboard
    text = win.caption_label.text()
    assert "2 topics" in text
    assert "3 saved" in text


def test_map_window_no_recurring_topics_state(history_env):
    from type_as_you_speak import history

    history.append("alpha beta", now=1000.0)
    history.append("gamma delta", now=2000.0)
    page = history_env.page("history")
    page.refresh()
    page.map_button.click()
    win = page.map_window
    m = win.view.current_map()
    assert m.total == 2
    assert m.nodes == ()  # no word recurs across entries
    assert "No recurring topics" in win.caption_label.text()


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

    # Recurring topics so the paint path actually draws nodes and a chord.
    history.append("the python keyboard", now=1000.0)
    history.append("the python keyboard again", now=2000.0)
    page = history_env.page("history")
    page.refresh()
    page.map_button.click()
    win = page.map_window
    win.resize(640, 480)
    pix = win.view.grab()  # runs paintEvent; a crash fails here
    assert pix.width() > 0 and pix.height() > 0
