"""The About page's command reference (issue #285): every listed command can
be inspected for its explanation and its parameters, and the text is the
parser's own — the same surface `tays --help` and the generated reference
print — so the GUI can never drift from the CLI. Hermetic and offscreen, the
pattern of tests/gui/test_gui_settings.py."""

import pytest


@pytest.fixture
def about_env(monkeypatch, tmp_path):
    """An offscreen QApplication. AboutView builds labels and a table only —
    no engine probes, no subprocesses — so nothing else needs patching."""
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def _table(about):
    from PySide6.QtWidgets import QTableWidget

    tables = about.findChildren(QTableWidget)
    assert len(tables) == 1
    return tables[0]


def _count_near(img, rgb, tol=12):
    """Pixels close to `rgb` in an image — the paint tests' count, shared
    so the ink and brand-hue checks cannot drift apart (#930)."""
    return sum(
        1
        for y in range(img.height())
        for x in range(img.width())
        if all(
            abs(a - b) <= tol for a, b in zip(img.pixelColor(x, y).getRgb()[:3], rgb)
        )
    )


def test_rows_and_summaries_come_from_the_parser(about_env):
    from type_as_you_speak import cli, gui_help

    about = gui_help.AboutView()
    commands = list(cli.iter_subcommands())
    table = _table(about)
    assert table.rowCount() == len(commands)
    for row, (name, summary, _command) in enumerate(commands):
        assert table.item(row, 0).text() == f"tays {name}"
        assert table.item(row, 1).text() == summary


def test_selecting_a_command_shows_its_full_reference(about_env):
    from type_as_you_speak import cli, gui_help

    about = gui_help.AboutView()
    table = _table(about)
    for row, (_name, _summary, command) in enumerate(cli.iter_subcommands()):
        # what a click leaves behind: current row + selection, which is what
        # the table's itemSelectionChanged listens to (selectRow on an
        # unrealized offscreen table fires nothing)
        table.setCurrentCell(row, 0)
        assert about._command_detail.text() == cli.format_command_help(command)


def test_the_detail_starts_as_a_hint(about_env):
    from type_as_you_speak import gui_help

    about = gui_help.AboutView()
    assert "Hover or select a command" in about._command_detail.text()


def test_hovering_a_command_previews_its_reference(about_env):
    """The walk's complaint: hovering the rows did nothing while every other
    row in the window reveals help under the cursor. cellEntered is the
    table's hover signal; the detail must follow the cursor like selection
    does (the #285 walk, on top of the issue's own acceptance)."""
    from type_as_you_speak import cli, gui_help

    about = gui_help.AboutView()
    table = _table(about)
    for row, (_name, _summary, command) in enumerate(cli.iter_subcommands()):
        table.cellEntered.emit(row, 0)
        text = about._command_detail.text()
        assert text == cli.format_command_help(command)
        # argparse 3.14 colourizes help on a TTY; a window launched from a
        # terminal must not leak the escapes into the help surface
        assert "\x1b" not in text


def test_command_table_rows_answer_to_hover(about_env):
    """#1048: the row under the cursor shows a highlight — the browse
    affordance the detail box promises ("Hover or select a command …").
    The rule is scoped to the table and fed from the palette's tint step
    (the register's checked/pressed family) — no hard-coded colours."""
    from type_as_you_speak import gui_help, gui_wave

    about = gui_help.AboutView()
    table = _table(about)
    sheet = table.styleSheet()
    assert ":hover" in sheet, "the command table gives no hover feedback"
    assert gui_wave.current_palette()["tint"] in sheet


def test_the_hover_rule_follows_the_appearance(about_env, monkeypatch, tmp_path):
    """#1048: the rule re-wears on an appearance change — the bridge emits
    when the resolved token table swaps or the scheme moves, so a
    same-scheme theme switch gets the new tint too (the style_tab_bar
    precedent, through AboutView's own connection)."""
    from type_as_you_speak import gui_help, gui_wave

    gui_wave.set_appearance(None)
    try:
        about = gui_help.AboutView()
        table = _table(about)
        light_tint = gui_wave.current_palette()["tint"]
        assert light_tint in table.styleSheet()
        gui_wave.set_appearance("dracula")
        dracula_tint = gui_wave.THEMES["dracula"]["tint"]
        assert dracula_tint in table.styleSheet()
        assert light_tint not in table.styleSheet()
    finally:
        gui_wave.set_appearance(None)


def test_the_host_without_a_box_emits_the_reference(about_env):
    """One help surface per host (#230): the monitor's About tab omits the
    in-page box and emits the reference for its Help panel; the standalone
    window — which carries no panel — keeps the box (the tests above)."""
    from type_as_you_speak import cli, gui_help

    about = gui_help.AboutView(detail_box=False)
    assert about._command_detail is None
    seen = []
    # Arity-agnostic recorder: #937 adds the mark field to the stream, and
    # commands carry none of it — the assertion compares the whole tuple.
    about.reference.connect(lambda *args: seen.append(args))
    table = _table(about)
    name, _summary, command = next(iter(cli.iter_subcommands()))
    table.cellEntered.emit(0, 0)
    assert seen == [(f"tays {name}", cli.format_command_help(command), "")]


def test_text_rows_stream_their_explanation_on_hover(about_env):
    """#1025: the cursor reveals help everywhere in this window (#285
    walk) — links since #930/#934, but the text rows (version,
    disclosure, description, section notes, license, maintainer) were
    the leak: hovering them changed nothing. Every registered row now
    streams its explanation to the in-page box and the `reference`
    signal, no badge riding (the mark is the links' own)."""
    from PySide6.QtCore import QEvent
    from PySide6.QtGui import Qt
    from PySide6.QtWidgets import QApplication

    from type_as_you_speak import gui_help

    about = gui_help.AboutView()
    seen = []
    # Arity-agnostic recorder — the stream carries the mark field too.
    about.reference.connect(lambda *args: seen.append(args))
    assert about._row_hover, "no text rows registered — the stream is dead"
    for row, (title, tip) in about._row_hover.items():
        assert row.testAttribute(Qt.WA_Hover), (
            f"row '{title}' does not hover — WA_Hover missing"
        )
        QApplication.sendEvent(row, QEvent(QEvent.Type.Enter))
        assert seen[-1] == (title, tip, ""), f"row '{title}' emitted nothing"
        assert about._command_detail.text() == tip, (
            f"row '{title}' did not fill the in-page box"
        )


def test_the_text_rows_cover_the_whole_page(about_env):
    """The page's fixed text — version header, disclosure, description,
    license, maintainer — must all be registered rows. A text row added
    without registration fails here, the same philosophy as the control
    scan (#1025)."""
    from PySide6.QtWidgets import QLabel

    from type_as_you_speak import gui_help

    about = gui_help.AboutView()
    registered = set(about._row_hover)
    for needle in (
        "tays Dictation",
        "Installed at",
        "privacy-first",
        "License:",
        "Maintained by",
    ):
        hits = [
            lbl
            for lbl in about.findChildren(QLabel)
            if needle in lbl.text() and "href" not in lbl.text()
        ]
        assert hits, f"no row carries {needle!r} — the page changed shape"
        assert any(lbl in registered for lbl in hits), (
            f"the row carrying {needle!r} does not stream help (#1025)"
        )


def test_about_page_carries_no_removal_section(about_env):
    """#1027 (maintainer decision, superseding #632's shape-3 compromise):
    the About tab is reference, not a task surface — the "Remove this
    installation" section (head, note, docs link) is gone. Removal
    guidance stays reachable through the docs (docs/remove.md, en/fr),
    and the command table still lists `tays uninstall` — the table is
    generated from the parser, so the CLI's terminal-only contract keeps
    its row without the page carrying a section for it."""
    from PySide6.QtWidgets import QLabel

    from type_as_you_speak import gui_help

    about = gui_help.AboutView()
    texts = [label.text() for label in about.findChildren(QLabel)]
    joined = " ".join(texts)
    assert "Remove this installation" not in joined
    assert not any("docs/remove.md" in text for text in texts)
    # The CLI parity #632 protected survives the section: the command
    # table (generated from the parser, exactly one on the page) still
    # carries uninstall's own row.
    from PySide6.QtWidgets import QTableWidget

    tables = about.findChildren(QTableWidget)
    assert len(tables) == 1, "the CLI surface is exactly one table"
    commands = {tables[0].item(row, 0).text() for row in range(tables[0].rowCount())}
    assert "tays uninstall" in commands


def test_the_about_page_discloses_the_install_path(about_env, tmp_path):
    """Issue #469: the About page shows where this install lives and which
    checkout a source-first wiring points at — the disclosure every surface
    carries, in the GUI too."""
    from PySide6.QtWidgets import QLabel

    from type_as_you_speak import gui_help

    state = tmp_path / "type-as-you-speak"  # about_env sets XDG_STATE_HOME
    state.mkdir()
    (state / "wiring.json").write_text(
        '{"mode": "unmanaged", "checkout": "/home/x/code/tays"}'
    )
    about = gui_help.AboutView()
    texts = [label.text() for label in about.findChildren(QLabel)]
    assert any("/home/x/code/tays" in text for text in texts)


def test_the_about_disclosure_names_the_build(about_env, monkeypatch):
    """Issue #840: a window must say which build it runs — the short commit
    next to the install path — so a pre-fix window is distinguishable from a
    broken fix in a screenshot alone."""
    from PySide6.QtWidgets import QLabel

    from type_as_you_speak import gui_help, wiring

    monkeypatch.setattr(wiring, "build_id", lambda: "9ce14c9")
    about = gui_help.AboutView()
    texts = [label.text() for label in about.findChildren(QLabel)]
    assert any("build 9ce14c9" in text for text in texts)


def test_a_packaged_about_carries_the_version_only(about_env, monkeypatch):
    """The same line stays truthful when there is no git metadata: no build
    suffix, the header's version is the identity."""
    from PySide6.QtWidgets import QLabel

    from type_as_you_speak import gui_help, wiring

    monkeypatch.setattr(wiring, "build_id", lambda: None)
    about = gui_help.AboutView()
    texts = [label.text() for label in about.findChildren(QLabel)]
    assert not any("build " in text for text in texts)


def test_the_about_page_names_its_maintainer(about_env):
    """#951: the page says who keeps the project — a Maintained-by row
    directly after the License row, in both hosts (one widget)."""
    from PySide6.QtWidgets import QLabel

    from type_as_you_speak import gui_help

    about = gui_help.AboutView()
    layout = about.layout()
    labels = [
        layout.itemAt(i).widget()
        for i in range(layout.count())
        if isinstance(layout.itemAt(i).widget(), QLabel)
    ]
    texts = [label.text() for label in labels]
    assert "Maintained by iller7" in texts
    license_at = texts.index("License: AGPL-3.0-only")
    assert texts[license_at + 1] == "Maintained by iller7"


def test_the_about_links_carry_their_marks(about_env):
    """#910/#947: every project and donation link carries its mark beside
    the words — the mark is a decorative widget-pixmap blit (the radios'
    consumption pattern) and the words the anchor, exactly the removal
    link's shape — and the donation pair shares one row (FUNDING.yml:
    Sponsors primary, Ko-fi secondary)."""
    from type_as_you_speak import gui_help

    about = gui_help.AboutView()
    words, marks = about._link_labels, about._link_marks
    assert len(words) == 4 and len(marks) == 4
    joined = " ".join(label.text() for label in words)
    for url in (
        'href="https://github.com/iller7/type-as-you-speak"',
        'href="https://github.com/iller7/type-as-you-speak/issues"',
        'href="https://github.com/sponsors/iller7"',
        'href="https://ko-fi.com/dictation"',
    ):
        assert url in joined, url
    # The donation pair shares one row.
    donate = next(
        label for label in words if 'href="https://ko-fi.com/dictation"' in label.text()
    )
    sponsor = next(
        label
        for label in words
        if 'href="https://github.com/sponsors/iller7"' in label.text()
    )
    assert donate.parent() is sponsor.parent()
    # The words are the anchor — the removal link's own shape (#934) — and
    # the mark a decorative blit beside them.
    assert all(label.openExternalLinks() for label in words)
    assert all(badge.pixmap() is not None for badge in marks)


def test_the_link_badges_paint(about_env):
    """#910/#930/#947: the marks are not dead markup — the scheme-aware
    rows paint the scheme's ink where their pixmap sits, and the donation
    row paints its two brand hues."""
    from PySide6.QtGui import QColor

    from type_as_you_speak import gui_help, gui_wave

    about = gui_help.AboutView()
    ink = QColor(gui_wave.current_palette()["ink"]).getRgb()[:3]
    rows = about._link_row_widgets
    assert len(rows) == 3  # repo, issues, donation pair
    for row in rows[:2]:
        painted = _count_near(row.grab().toImage(), ink)
        # Floor per the dial: the thinnest mark at 12 px is the issue
        # ring (~12 px at tol 12), so the floor sits below it — a dead
        # mark still fails.
        assert painted >= 10, f"the mark did not paint in the About page ({painted} px)"
    donate = rows[2].grab().toImage()
    # #945: the donation pair ships the brands' own marks, not monochrome
    # hue smears — the Sponsors heart solid in its muted register (#933)
    # and the Ko-fi symbol's orange heart on its white cup, exactly as
    # Ko-fi's brand-asset kit publishes them.
    for hue in ("#C4639D", "#FF5A16", "#FFFFFF"):
        painted = _count_near(donate, QColor(hue).getRgb()[:3])
        # Floors are per the dial's smallest mark: the Ko-fi heart is a
        # ~16 px blob at 12, so the floor sits below it and above zero —
        # a missing mark still fails.
        assert painted >= 10, f"{hue}: the donation badge did not paint ({painted} px)"


def test_the_donation_badges_keep_their_proportions(about_env):
    """#945/#948: the Ko-fi symbol is not square (viewBox 241×194) and the
    row blits each mark at its own proportions — a square slot squeezes
    the cup — while the square marks keep their 12 px slot (the walk's
    dial, #948)."""
    from type_as_you_speak import gui_help

    about = gui_help.AboutView()
    repo, issues, sponsor, kofi = about._link_marks
    assert (repo.pixmap().width(), repo.pixmap().height()) == (12, 12)
    assert (issues.pixmap().width(), issues.pixmap().height()) == (12, 12)
    assert (sponsor.pixmap().width(), sponsor.pixmap().height()) == (12, 12)
    # The Ko-fi symbol keeps its width: 241×194 at a 12 px height.
    assert (kofi.pixmap().width(), kofi.pixmap().height()) == (15, 12)


def test_the_marks_centre_with_their_words(about_env):
    """#930/#947: the mark and its words sit on one line — the layout
    centres each widget in the row at integer positions, so the blit stays
    1:1 and nothing resamples (the maintainer's screenshot: a mark parked
    above the line reads as misaligned)."""
    from type_as_you_speak import gui_help

    about = gui_help.AboutView()
    about.resize(480, 320)
    about.show()
    for badge, words in zip(about._link_marks, about._link_labels):
        row = words.parent()
        mark_y = badge.mapTo(row, badge.rect().center()).y()
        words_y = words.mapTo(row, words.rect().center()).y()
        assert abs(mark_y - words_y) <= 1


def test_hovering_a_link_populates_the_help_surface(about_env):
    """#930/#934/#937: the cursor reveals help everywhere in this window
    (#285 walk), so hovering a link must explain it — the command table's
    own contract, and that covers every anchor on the page, the removal
    link included. linkHovered is the anchors' hover signal; the words
    reach the monitor's panel through `reference` and the standalone
    window's in-page box. Since #937 the stream also carries the link's
    mark, so the panel can lead with it exactly as an engine tip leads
    with its vendor logo."""
    from PySide6.QtWidgets import QLabel

    from type_as_you_speak import gui_help

    about = gui_help.AboutView()
    seen = []
    # Arity-agnostic recorder: the assertion below compares the whole
    # emitted tuple, so today's two-argument emit fails it cleanly and
    # #937's three-argument one passes — never a signature TypeError.
    about.reference.connect(lambda *args: seen.append(args))
    labels = [
        label for label in about.findChildren(QLabel) if "<a href" in label.text()
    ]
    # #937: the stream carries each link's mark so the panel can lead with
    # it, exactly as an engine tip carries the vendor logo. (#1027 took the
    # removal anchor off the page — the badge rows are the whole stream.)
    marks = {
        "https://github.com/iller7/type-as-you-speak": "github",
        "https://github.com/iller7/type-as-you-speak/issues": "issues",
        "https://github.com/sponsors/iller7": "sponsor",
        "https://ko-fi.com/dictation": "kofi",
    }
    assert len(about._link_hover) == len(marks)
    for url, mark in marks.items():
        title, tip = about._link_hover[url][:2]
        owner = next(label for label in labels if f'href="{url}"' in label.text())
        owner.linkHovered.emit(url)
        assert seen[-1] == (title, tip, mark)
        assert about._command_detail.text() == tip
        assert title and tip
    # The mark feeds the same stream on hover (#930): entering one explains
    # its link exactly as the words do. This contract briefly regressed in
    # the #947 convergence (the mark was declared decorative); pinned here
    # so no future refactor can drop it silently.
    from PySide6.QtCore import QEvent
    from PySide6.QtWidgets import QApplication

    url = "https://github.com/iller7/type-as-you-speak"
    title, tip = about._link_hover[url][:2]
    QApplication.sendEvent(about._link_marks[0], QEvent(QEvent.Type.Enter))
    assert seen[-1] == (title, tip, "github")
    # Leaving the anchors keeps the last words — the field-hover contract.
    labels[0].linkHovered.emit("")
    assert seen[-1][:2] == (title, tip)


def test_a_link_tip_leads_with_its_mark_in_the_help_panel(about_env):
    """#937: one surface, one treatment — the panel's link tips lead with
    the link's badge exactly as engine tips lead with the vendor logo,
    through the same device-resolution rich-text path. The whole flow is the
    product's own: AboutView's hover -> `reference` -> panel.show_tip."""
    from PySide6.QtWidgets import QLabel

    from type_as_you_speak import gui_help, gui_wave

    panel = gui_help.HelpPanel()
    about = gui_help.AboutView(detail_box=False)
    about.reference.connect(panel.show_tip)
    url = "https://ko-fi.com/dictation"
    label = next(
        lb for lb in about.findChildren(QLabel) if f'href="{url}"' in lb.text()
    )
    label.linkHovered.emit(url)
    html = panel._body.toHtml()
    assert 'src="link-kofi"' in html
    # The tip's own words still follow the badge.
    assert "one-off tips" in html
    # A scheme change re-shows the last tip with its mark (#750 pattern).
    gui_wave.scheme_changed.emit(None)
    assert 'src="link-kofi"' in panel._body.toHtml()


def test_a_missing_link_mark_degrades_to_words(about_env, monkeypatch, tmp_path):
    """#937 acceptance: a missing badge degrades to the words alone — the
    vendor block's own contract (#750) — it never bricks the tip."""
    from PySide6.QtWidgets import QLabel

    from type_as_you_speak import gui_help, gui_vendors

    monkeypatch.setattr(gui_vendors, "ICONS_DIR", tmp_path)
    panel = gui_help.HelpPanel()
    about = gui_help.AboutView(detail_box=False)
    about.reference.connect(panel.show_tip)
    url = "https://ko-fi.com/dictation"
    label = next(
        lb for lb in about.findChildren(QLabel) if f'href="{url}"' in lb.text()
    )
    label.linkHovered.emit(url)
    assert "<img" not in panel._body.toHtml()
    assert "one-off tips" in panel._body.toPlainText()


def test_the_link_explanations_are_distinct_and_ground_the_facts(about_env):
    """Each link carries its own explanation, and the repository one names
    the licence the page also prints — the copy cannot drift into noise."""
    from type_as_you_speak import gui_help

    about = gui_help.AboutView()
    # The entry shape is part of the hover contract (#937): the words, the
    # explanation and the mark the stream carries to the panel.
    tips = [tip for _title, tip, _mark in about._link_hover.values()]
    assert len(tips) == len(set(tips)) == 4
    repo = about._link_hover["https://github.com/iller7/type-as-you-speak"][1]
    assert "AGPL" in repo


def test_the_links_re_render_on_a_scheme_change(about_env, monkeypatch):
    """#910 acceptance: the badges read at both light and dark themes —
    a theme change re-renders the rows (the vendor marks' pattern, #750).
    The render itself is scheme-driven (gui_vendors); this pins the
    page's wiring to the bridge."""
    from type_as_you_speak import gui_help, gui_wave

    about = gui_help.AboutView()
    calls = []
    monkeypatch.setattr(about, "_render_links", lambda: calls.append(1))
    gui_wave.scheme_changed.emit(None)
    assert calls == [1]


def test_a_missing_badge_leaves_the_words_alone(about_env, monkeypatch, tmp_path):
    """A broken install (badge file gone) degrades to the words — the
    tray's icon pattern — it never drops the link (#910)."""
    from PySide6.QtWidgets import QLabel

    from type_as_you_speak import gui_help, gui_vendors

    monkeypatch.setattr(gui_vendors, "ICONS_DIR", tmp_path)
    about = gui_help.AboutView()
    links = [label for label in about.findChildren(QLabel) if "<a href" in label.text()]
    joined = " ".join(label.text() for label in links)
    assert 'href="https://ko-fi.com/dictation"' in joined
    assert "<img" not in joined


def test_scheme_connections_die_with_their_widgets(about_env):
    """#922: a lambda closure on the module-level scheme bridge holds its
    host widget alive for the app's lifetime; a bound-method connection
    dies with the widget (gui_card's precedent). A HelpPanel with no
    remaining references must be collectable."""
    import gc
    import weakref

    from type_as_you_speak import gui_help

    panel = gui_help.HelpPanel()
    ref = weakref.ref(panel)
    del panel
    gc.collect()
    assert ref() is None, (
        "the HelpPanel outlived its references: the scheme connection leaks"
    )


def test_no_lambda_connections_on_the_scheme_bridge(about_env):
    """#922 acceptance: no `scheme_changed.connect(lambda …)` remains —
    every connection is a tracked callable (bound method or module
    function), so none of them pins a host widget alive."""
    from pathlib import Path

    import type_as_you_speak

    src = Path(type_as_you_speak.__file__).parent
    leaks = [
        p.name
        for p in sorted(src.glob("*.py"))
        if "scheme_changed.connect(lambda" in p.read_text()
    ]
    assert leaks == []


def test_the_link_words_follow_a_live_theme_change(about_env):
    """#1056 review pass 3 (maintainer): "the link colour is not changing
    when I'm changing the thing" — a rich-text label keeps its laid-out
    document, and the anchor colour resolved at layout time stayed the
    old scheme's while the palette moved on. After a live flip the
    rendered words must wear the new scheme's link ink."""
    from PySide6.QtGui import QColor
    from PySide6.QtWidgets import QLabel

    from type_as_you_speak import gui_help, gui_wave

    gui_wave.set_appearance("dark")
    try:
        about = gui_help.AboutView()
        about.show()
        about_env.processEvents()
        label = [
            w
            for w in about.findChildren(QLabel)
            if "github.com/iller7" in w.text() and "<a" in w.text()
        ][0]
        gui_wave.set_appearance("light")
        gui_wave.apply_app_palette()
        about_env.processEvents()
        rgb = QColor(gui_wave.current_palette()["accent"]).getRgb()[:3]
        img = label.grab().toImage()
        assert _count_near(img, rgb) > 20, (
            "the link words still wear the old scheme's ink"
        )
    finally:
        gui_wave.set_appearance(None)
