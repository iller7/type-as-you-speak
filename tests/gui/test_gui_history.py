"""The transcript-history settings page (#409): the opt-in toggle, the
retention choice, the entry list with its delete controls, and the
purge-on-access contract the page exposes.

Synthetic fixtures only — every entry written here is invented, and the
data directory is isolated so the suite never sees the developer's real
store.
"""

import time

# The history_env fixture (offscreen QApplication + isolated data dir)
# lives in tests/gui/conftest.py — shared with the history map tests
# (#678), one isolation contract for both surfaces.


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
    assert page.entry_texts() == ["second dictation", "first dictation"]
    assert len(page.delete_buttons) == 2

    # Per-entry delete removes that entry from the store — and the list
    # shows the store, not a copy of it. Row 1 is the newest (#734),
    # store index 1.
    page.delete_buttons[0].click()
    assert [e["text"] for e in history.entries()] == ["first dictation"]
    assert page.entry_texts() == ["first dictation"]


def test_history_rows_lead_with_the_date(history_env):
    """#1060 (maintainer): the first column is the date, then the
    contents — the row's widget order leads with the fixed-width day
    word, and the content label carries the stretch after it."""
    from type_as_you_speak import history

    history.append("first dictation", now=1000.0)
    page = history_env.page("history")
    page.refresh()
    row = page.delete_buttons[0].parentWidget()
    lay = row.layout()
    assert lay is not None
    widgets = [lay.itemAt(i).widget() for i in range(lay.count())]
    lead = widgets[0]
    assert lead.minimumWidth() == lead.maximumWidth() and lead.minimumWidth() > 0, (
        f"the row leads with {type(lead).__name__} (min {lead.minimumWidth()}, "
        f"max {lead.maximumWidth()}), not the fixed-width date column — #1060"
    )
    assert widgets[1].text() == "first dictation", (
        "the contents no longer follow the date column — #1060"
    )


def test_history_filter_and_copy(history_env):
    from PySide6.QtGui import QGuiApplication

    from type_as_you_speak import history

    history.append("alpha meeting notes", now=1000.0)
    history.append("beta shopping list", now=2000.0)
    history.append("alpha follow-up", now=3000.0)
    page = history_env.page("history")
    page.refresh()
    page.filter_edit.setText("ALPHA")
    assert page.entry_texts() == ["alpha follow-up", "alpha meeting notes"]
    assert "2 of 3" in page.count_label.text()
    page.copy_buttons[1].click()
    assert QGuiApplication.clipboard().text() == "alpha meeting notes"
    # Clearing the filter restores the full view — newest first (#734).
    page.filter_edit.setText("")
    assert page.entry_texts() == [
        "alpha follow-up",
        "beta shopping list",
        "alpha meeting notes",
    ]
    assert page.count_label.text() == "3 saved, newest first."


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
    assert page.entry_texts() == ["after", "before"]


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
    # #742: no page controls on an empty list.
    assert page.page_label.text() == ""
    assert page.prev_page_btn.isHidden() is True


# ---- pagination (#742) -----------------------------------------------------------


def _add_entries(count):
    """count synthetic entries with increasing timestamps (#742 fixtures)."""
    from type_as_you_speak import history

    for i in range(count):
        history.append(f"entry {i:03d}", now=1000.0 + i)


def test_history_pages_large_stores(history_env):
    _add_entries(60)
    page = history_env.page("history")
    page.refresh()
    # Page 1 holds the newest PAGE_SIZE entries; the controls appear
    # because there is more than one page.
    assert len(page.entry_texts()) == page.PAGE_SIZE
    assert page.entry_texts()[0] == "entry 059"
    assert page.page_label.text() == "Page 1 of 2"
    assert page.prev_page_btn.isHidden() is False
    assert page.prev_page_btn.isEnabled() is False
    assert page.next_page_btn.isEnabled() is True
    page.next_page_btn.click()
    # Page 2 holds the rest — newest first within the page too.
    assert len(page.entry_texts()) == 10
    assert page.entry_texts()[0] == "entry 009"
    assert page.page_label.text() == "Page 2 of 2"
    assert page.prev_page_btn.isEnabled() is True
    assert page.next_page_btn.isEnabled() is False
    page.prev_page_btn.click()
    assert len(page.entry_texts()) == page.PAGE_SIZE
    assert page.page_label.text() == "Page 1 of 2"


def test_history_controls_stay_hidden_on_a_single_page(history_env):
    _add_entries(10)
    page = history_env.page("history")
    page.refresh()
    # One page: no ‹ 1 of 1 › — the controls stay out of the way.
    assert page.page_label.text() == ""
    assert page.prev_page_btn.isHidden() is True
    assert page.next_page_btn.isHidden() is True


def test_history_search_restarts_paging(history_env):
    _add_entries(60)
    page = history_env.page("history")
    page.refresh()
    page.next_page_btn.click()
    assert page.page_label.text() == "Page 2 of 2"
    # A new search scans the whole store (#742) and restarts at page 1.
    page.filter_edit.setText("entry 00")
    assert page.entry_texts() == [
        "entry 009",
        "entry 008",
        "entry 007",
        "entry 006",
        "entry 005",
        "entry 004",
        "entry 003",
        "entry 002",
        "entry 001",
        "entry 000",
    ]
    assert page.page_label.text() == ""  # one page: controls hidden
    # Clearing the filter restarts paging too — page 1, not the old page 2.
    page.filter_edit.setText("")
    assert len(page.entry_texts()) == page.PAGE_SIZE
    assert page.page_label.text() == "Page 1 of 2"


def test_history_delete_clamps_the_page_back(history_env):
    _add_entries(60)
    page = history_env.page("history")
    page.refresh()
    page.next_page_btn.click()
    assert len(page.entry_texts()) == 10
    # Deleting the whole page empties it: the store shrinks to one page
    # and the view clamps back to it rather than showing nothing.
    for _ in range(10):
        page.delete_buttons[0].click()
    assert len(page.entry_texts()) == 50
    assert page.page_label.text() == ""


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


def test_history_icons_keep_the_text_buttons_rules(history_env, monkeypatch):
    """#677: the row controls are icons — copy ◇, delete ✕ — carrying
    the words the text buttons showed as accessible names and tooltips;
    the bulk control is disabled while the store is empty; the icons
    follow the scheme's colours."""
    from type_as_you_speak import gui_wave, history

    page = history_env.page("history")
    # Empty store: nothing to delete, so the bulk control is disabled.
    page.refresh()
    assert not page.delete_all_btn.isEnabled()

    history.append("a note", now=1000.0)
    page.refresh()
    assert page.delete_all_btn.isEnabled()
    copy_button, delete_button = page.copy_buttons[0], page.delete_buttons[0]
    assert copy_button.text() == "◇"
    assert delete_button.text() == "✕"
    assert copy_button.accessibleName() == "Copy"
    assert delete_button.accessibleName() == "Delete"
    assert copy_button.toolTip() == "Copy"
    assert delete_button.toolTip() == "Delete"

    # Light scheme: the accent diamond, the light danger ✕.
    monkeypatch.setattr(gui_wave, "scheme_is_dark", lambda: False)
    page._style_rows()
    assert "a413ec" in copy_button.styleSheet()
    assert "d23c56" in delete_button.styleSheet()
    # Dark scheme: the dark accent and danger.
    monkeypatch.setattr(gui_wave, "scheme_is_dark", lambda: True)
    page._style_rows()
    assert "dea6f7" in copy_button.styleSheet()
    assert "f0697f" in delete_button.styleSheet()


# ---- the row polish (#683): order, clamp, hover help, separators ------------


def test_history_lists_newest_first_regardless_of_file_order(history_env):
    """#683/#734: the view sorts by stamp explicitly — the store is the
    user's plain-text file, so a file whose lines are not in date order
    still lists the newest recording first, and the delete controls keep
    acting on the store's own rows."""
    from type_as_you_speak import history

    history.append("newer note", now=2000.0)  # file order, not date order
    history.append("older note", now=1000.0)
    page = history_env.page("history")
    page.refresh()
    assert page.entry_texts() == ["newer note", "older note"]
    # Row 1 is "newer note" — store index 0 — so its delete button must
    # remove that entry, not the listed row's neighbour.
    page.delete_buttons[0].click()
    assert [e["text"] for e in history.entries()] == ["older note"]
    assert page.entry_texts() == ["older note"]


def test_history_rows_clamp_to_two_lines(history_env):
    """#683: a long entry clamps to two lines with an ellipsis; a short
    one is untouched. The full entry stays reachable through the label's
    full_text() — the hover help shows it. #702: the rows clamp at the
    width applied at construction — the test window is never shown, and
    the width-driven re-clamp has its own twin below."""
    from type_as_you_speak import history

    long_text = "word " * 80  # far more than two lines at any real width
    history.append(long_text.strip(), now=1000.0)
    history.append("short note", now=2000.0)
    page = history_env.page("history")
    page.refresh()
    # Newest first (#734): the short note (ts 2000) leads, the long one
    # follows.
    short_label, long_label = page.row_labels
    assert long_label.text().endswith("…")
    assert len(long_label.text().splitlines()) <= 2
    assert long_label._clamped_width > 1, "the row clamped at a real width"
    assert long_label.full_text().endswith(long_text.strip())
    assert short_label.text() == short_label.full_text()
    assert "…" not in short_label.text()


def test_resize_burst_clamps_once_at_the_settled_width(history_env, monkeypatch):
    """#702: a resize storm coalesces into ONE clamp at the settled width.
    The synchronous re-clamp turned a single 100-row rebuild into 7324
    resize events and 475k font-metric calls (measured 3.8s): every
    resize changed the label's sizeHint, which relayouts, which resizes.
    A height-only change at an applied width must not re-measure either.
    The probe is a shown top-level label — a resize only reaches widgets
    the platform has shown, and no layout fights the test's widths."""
    from PySide6.QtWidgets import QApplication

    from type_as_you_speak.gui_pages import _EntryLabel

    label = _EntryLabel("word " * 80)
    label.show()
    label.resize(100, 40)
    QApplication.processEvents()  # settle at 100 before spying

    calls: list[int] = []
    real_clamp = label._clamp
    monkeypatch.setattr(
        label,
        "_clamp",
        lambda text, width: (calls.append(width), real_clamp(text, width))[1],
    )
    try:
        for width in (500, 560, 620):
            label.resize(width, 60)
        QApplication.processEvents()
        assert calls == [620], "one clamp at the settled width, not one per resize"
        # Height-only change at the applied width: the text is already right.
        label.resize(620, 120)
        QApplication.processEvents()
        assert calls == [620], "a height-only resize must not re-measure"
    finally:
        label.close()


def test_history_row_hover_streams_the_full_entry(history_env):
    """#683: hovering a row shows that entry's full text — and its stamp —
    in the Help panel, through the window's one help stream (the Monitor
    docks that stream). The clamped row hides nothing."""
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QEnterEvent
    from PySide6.QtWidgets import QApplication

    from type_as_you_speak import history

    history.append("the full shopping list", now=1000.0)
    page = history_env.page("history")
    page.refresh()
    tips: list[tuple[str, str]] = []
    history_env.help_tip.connect(lambda title, tip: tips.append((title, tip)))

    # A real hover delivers a QEnterEvent (a single-point event); the row
    # label's text selection control reads its position, so a bare QEvent
    # would not do.
    QApplication.sendEvent(
        page.row_labels[0], QEnterEvent(QPointF(0, 0), QPointF(0, 0), QPointF(0, 0))
    )

    assert len(tips) == 1, "the row hover must stream exactly one help tip"
    title, tip = tips[0]
    assert title, "the panel needs a heading"
    assert "the full shopping list" in tip
    stamp = time.strftime("%Y-%m-%d %H:%M", time.localtime(1000.0))
    assert stamp in tip


def test_history_rows_are_separated_and_follow_the_scheme(history_env, monkeypatch):
    """#683: a horizontal rule between rows, painted with the scheme's
    stroke token — a scheme flip restyles them like the icon controls."""
    from type_as_you_speak import gui_wave, history

    history.append("first", now=1000.0)
    history.append("second", now=2000.0)
    history.append("third", now=3000.0)
    page = history_env.page("history")
    page.refresh()
    assert len(page._separators) == 2, "one rule between each pair of rows"
    # Light scheme: the light stroke.
    monkeypatch.setattr(gui_wave, "scheme_is_dark", lambda: False)
    page._style_rows()
    assert all("cccdda" in sep.styleSheet() for sep in page._separators)
    # Dark scheme: the dark stroke.
    monkeypatch.setattr(gui_wave, "scheme_is_dark", lambda: True)
    page._style_rows()
    assert all("343144" in sep.styleSheet() for sep in page._separators)


# ---- the three-column row (#702, reordered #734): content · date · actions ---


def _row_widgets(row):
    """The non-stretch widgets of a row's layout, in order."""
    lay = row.layout()
    return [
        lay.itemAt(i).widget() for i in range(lay.count()) if lay.itemAt(i).widget()
    ]


def test_history_rows_have_three_columns(history_env):
    """#702/#734's three columns, #1060's order: the date leads (the
    maintainer reads it as the first column), then the content, then the
    two icon controls (copy, delete)."""
    from type_as_you_speak import history

    history.append("the first note", now=1000.0)
    history.append("the second note", now=2000.0)
    page = history_env.page("history")
    page.refresh()
    assert len(page.date_labels) == 2
    for i, (date_label, content) in enumerate(
        zip(page.date_labels, page.row_labels, strict=True)
    ):
        row = content.parent()
        assert row is date_label.parent(), "date and content share the row"
        widgets = _row_widgets(row)
        assert widgets == [
            date_label,
            content,
            page.copy_buttons[i],
            page.delete_buttons[i],
        ], f"row {i} must read date, content, copy, delete"


def test_history_date_column_shows_relative_days(history_env):
    """#702: the date column reads Today / Yesterday for the current and
    previous day — with the clock time beside the day word — and the ISO
    date otherwise; the content column carries the entry's text alone."""
    import datetime as _dt

    from type_as_you_speak import history

    today = _dt.date.today()

    def noon(day):
        return _dt.datetime(day.year, day.month, day.day, 12, 0, 0).timestamp()

    history.append("older", now=noon(today - _dt.timedelta(days=4)))
    history.append("yesterday's", now=noon(today - _dt.timedelta(days=1)))
    history.append("today's", now=noon(today))
    page = history_env.page("history")
    page.refresh()
    # Newest first (#734): the words follow the rows, day word plus time.
    assert [d.text() for d in page.date_labels] == [
        "Today 12:00",
        "Yesterday 12:00",
        (today - _dt.timedelta(days=4)).isoformat(),
    ]
    # The content column is the text alone — no stamp prefixed any more.
    assert page.row_labels[0].text() == "today's"
    assert page.row_labels[0].full_text() == "today's"


def test_history_hover_keeps_the_full_stamp(history_env):
    """#702: moving the stamp out of the row must not lose it — the hover
    help still streams the entry's full date-and-time stamp and text."""
    import datetime as _dt

    from type_as_you_speak import history

    ts = _dt.datetime(2026, 3, 14, 9, 5, 0).timestamp()
    history.append("the shopping list", now=ts)
    page = history_env.page("history")
    page.refresh()
    tips = []
    history_env.help_tip.connect(lambda title, tip: tips.append((title, tip)))
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QEnterEvent
    from PySide6.QtWidgets import QApplication

    QApplication.sendEvent(
        page.row_labels[0], QEnterEvent(QPointF(0, 0), QPointF(0, 0), QPointF(0, 0))
    )
    assert len(tips) == 1
    _title, tip = tips[0]
    assert "the shopping list" in tip
    # The stamp is the full date AND time, as before the columns.
    assert time.strftime("%Y-%m-%d %H:%M", time.localtime(ts)) in tip
