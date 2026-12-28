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


def test_cloud_layout_packs_every_topic_without_overlap(history_env):
    # #745: the view packs the topics into a dense word cloud — every topic
    # gets a spot inside the window, no two words overlap, and the topic
    # mentioned most often wears the biggest font.
    from type_as_you_speak import history

    words = [
        "python",
        "keyboard",
        "garden",
        "coffee",
        "train",
        "winter",
        "summer",
        "violin",
        "books",
        "guitar",
    ]
    for i, w in enumerate(words):
        # One-off fillers never become topics; only the words recur.
        history.append(f"{w} {w}x{i}", now=1000.0 + i)
        history.append(f"{w} {w}y{i}", now=2000.0 + i)
    history.append("python pz", now=2500.0)
    history.append("python pw", now=2600.0)
    page = history_env.page("history")
    page.refresh()
    page.map_button.click()
    view = page.map_window.view
    m = view.current_map()
    assert len(m.nodes) == len(words)
    placed = view.cloud_layout(800, 600)
    assert [p.label for p in placed] == [n.label for n in m.nodes]
    for i, a in enumerate(placed):
        assert 0 <= a.x and a.x + a.width <= 800
        assert 0 <= a.y and a.y + a.height <= 600
        for b in placed[i + 1 :]:
            assert (
                a.x + a.width <= b.x
                or b.x + b.width <= a.x
                or a.y + a.height <= b.y
                or b.y + b.height <= a.y
            ), f"{a.label} overlaps {b.label}"
    by_label = {p.label: p for p in placed}
    assert by_label["python"].font_px > by_label["garden"].font_px


def test_cloud_layout_of_an_empty_map_is_empty(history_env):
    page = history_env.page("history")
    page.map_button.click()
    assert page.map_window.view.cloud_layout(800, 600) == []


def test_cloud_layout_drops_words_that_cannot_fit(history_env):
    # A window too small for its cloud degrades to fewer words, never a
    # collision (#745): the spiral runs out, the grid finds nothing, and
    # every word is dropped rather than overlapped.
    from type_as_you_speak import history

    history.append("the python keyboard", now=1000.0)
    history.append("the python keyboard again", now=2000.0)
    page = history_env.page("history")
    page.refresh()
    page.map_button.click()
    view = page.map_window.view
    assert view.cloud_layout(30, 30) == []


def test_grid_scan_finds_a_spot_and_gives_up_when_full():
    from type_as_you_speak.gui_history_map import _scan_grid

    assert _scan_grid(50, 20, [], 200, 100) == (10.0, 10.0)
    # Fully covered: nothing to find.
    assert _scan_grid(50, 20, [(0, 0, 200, 100)], 200, 100) is None
    # A full first row still leaves the row below it free.
    assert _scan_grid(50, 20, [(0, 0, 200, 25)], 200, 100) == (10.0, 34.0)


def test_cloud_layout_wears_the_dark_palette(history_env, monkeypatch):
    from type_as_you_speak import history
    from type_as_you_speak import gui_wave
    from type_as_you_speak.gui_history_map import _CLOUD_COLOURS_DARK

    monkeypatch.setattr(gui_wave, "scheme_is_dark", lambda: True)
    history.append("the python keyboard", now=1000.0)
    history.append("the python keyboard again", now=2000.0)
    page = history_env.page("history")
    page.refresh()
    page.map_button.click()
    placed = page.map_window.view.cloud_layout(800, 600)
    assert placed
    assert all(p.colour in _CLOUD_COLOURS_DARK for p in placed)


def test_scheme_change_restyles_both_surfaces(history_env):
    page = history_env.page("history")
    page.map_button.click()
    win = page.map_window
    win.view._scheme_changed(None)
    win._scheme_changed(None)
    assert win.caption_label.styleSheet()  # the caption rides the palette


def test_caption_says_when_the_window_truncates(history_env, monkeypatch):
    from type_as_you_speak import history

    many = [
        {"ts": 1000.0 + i * 10.0, "text": "the python keyboard"} for i in range(250)
    ]
    monkeypatch.setattr(history, "entries", lambda retention="off": many)
    page = history_env.page("history")
    page.map_button.click()
    text = page.map_window.caption_label.text()
    assert "newest 200 of 250" in text


def test_map_window_paints_offscreen(history_env):
    from type_as_you_speak import history

    # Recurring topics so the paint path actually draws the cloud.
    history.append("the python keyboard", now=1000.0)
    history.append("the python keyboard again", now=2000.0)
    page = history_env.page("history")
    page.refresh()
    page.map_button.click()
    win = page.map_window
    win.resize(640, 480)
    pix = win.view.grab()  # runs paintEvent; a crash fails here
    assert pix.width() > 0 and pix.height() > 0
