# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""About and contextual help shared between standalone Settings and Monitor."""

import html

from PySide6.QtCore import QEvent, QUrl, Signal
from PySide6.QtGui import QColor, QPalette, Qt, QTextDocument
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHeaderView,
    QHBoxLayout,
    QLabel,
    QTableWidget,
    QTableWidgetItem,
    QTextBrowser,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from . import __version__, cli, gui_spacing, gui_vendors, gui_wave, wiring


def _bold_label(label: QLabel, size_pt: float | None = None) -> None:
    """Make one label a heading: bold via the widget's own font, not a
    per-widget stylesheet (#836: the token table owns the panels' looks,
    and a stylesheet on a plain label is chrome-less drift waiting to
    happen). The optional point size scales the heading above the app
    default. One helper for every heading in this module, so the two
    views cannot drift."""
    f = label.font()
    f.setBold(True)
    if size_pt is not None:
        f.setPointSizeF(size_pt)
    label.setFont(f)


class _MarkLabel(QLabel):
    """One link row's mark: the radios' consumption pattern — a widget
    pixmap blit at device resolution, integer positions (#947) — that
    still feeds the cursor's help stream: hovering any part of a link
    explains it (#930, the #285 walk), the mark included. Plain Qt
    enter/leave, and the one destination the words' anchors use (#930)."""

    hovered = Signal(str)

    def __init__(self, url: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._url = url

    def enterEvent(self, event: QEvent) -> None:
        self.hovered.emit(self._url)
        super().enterEvent(event)

    def leaveEvent(self, event: QEvent) -> None:
        self.hovered.emit("")
        super().leaveEvent(event)


class AboutView(QWidget):
    """The About content (name, version, license, links) as a standalone widget,
    so the standalone settings window (where it is a sub-tab) and the combined
    main window (where it is a top-level tab) show the exact same thing."""

    # The inspected command's or link's reference, for the host's help
    # surface: the monitor feeds its Help panel with it (one help surface
    # per host, issue #230). The standalone window carries no panel and
    # shows the in-page box instead, so nothing is lost in either host.
    # Since #937 the third field carries the link's mark ("" for commands
    # — the removal anchor that also carried none left the page in #1027):
    # the panel leads a link tip with its badge
    # exactly as an engine tip leads with its vendor logo.
    reference = Signal(str, str, str)

    def __init__(self, parent: QWidget | None = None, detail_box: bool = True) -> None:
        super().__init__(parent)
        v = QVBoxLayout(self)
        # The page has no section of its own (#1056 review): it wears
        # the page-root margins, so its content starts where the other
        # tabs' first section starts and its sides align with the group
        # boxes. The row rhythm rides the scale too — the platform
        # default read cramped, the same complaint the form surfaces
        # carried.
        gui_spacing.space_margins(v)
        v.setSpacing(gui_spacing.SPACE_ROW)
        # The header is the window title's string, version included: the
        # version does not get a line of its own (issue #224 follow-up).
        name = QLabel(self.tr("tays Dictation ({v})").format(v=__version__))
        _bold_label(name, 14)
        v.addWidget(name)
        # Source-first disclosure (issue #469): where this install lives, and
        # which checkout a wiring points at — the same facts the status JSON,
        # the tray, the applet and the GNOME extension report. Static at
        # construction: the About page is a snapshot of this very build.
        disclosure = wiring.report()
        location = self.tr("Installed at: {path}").format(
            path=disclosure["install_path"]
        )
        if disclosure["wired_checkout"]:
            if disclosure["wiring_mismatch"]:
                location += self.tr(
                    " — WARNING: source-first wiring points at {checkout}"
                ).format(checkout=disclosure["wired_checkout"])
            else:
                location += self.tr(" (source-first: {checkout})").format(
                    checkout=disclosure["wired_checkout"]
                )
        # Issue #840: name the build so a pre-fix window is distinguishable
        # from a broken fix in a screenshot alone; packaged installs keep the
        # header's version as their identity. #911: the same disclosure
        # field every other surface reads — one owner, one string.
        build = disclosure["build"]
        if build:
            location += self.tr(" — build {build}").format(build=build)
        loc = QLabel(location)
        loc.setWordWrap(True)
        v.addWidget(loc)
        desc = QLabel(
            self.tr(
                "Local, privacy-first dictation: your voice types into "
                "whatever is focused, entirely on this machine."
            )
        )
        desc.setWordWrap(True)
        v.addWidget(desc)
        # Populate the tab with the command-line surface too (issue #224) so it
        # reads as complete rather than sparse: the same engine this window
        # mirrors is driven by the `tays` command, one table row per command.
        cli_head = QLabel(self.tr("Command line"))
        _bold_label(cli_head)
        v.addWidget(cli_head)
        intro = QLabel(
            self.tr("Dictation also runs from a terminal as the `tays` command:")
        )
        intro.setWordWrap(True)
        v.addWidget(intro)
        self._commands = list(cli.iter_subcommands())
        self._command_table_widget = self._command_table()
        v.addWidget(self._command_table_widget)
        # #1048: the rows answer to the cursor — the bridge re-wears the
        # rule on every appearance change (token-table swap or scheme
        # move), like style_tab_bar's hosts do.
        gui_wave.scheme_changed.connect(self._apply_table_hover_style)
        self._apply_table_hover_style()
        # The in-page reference box is the standalone window's help surface:
        # that host carries no Help panel. The monitor's About tab omits the
        # box and feeds the panel through `reference` — one help surface per
        # host (issue #230), and the #285 walk found the reference in the
        # wrong place when the panel was the expected surface.
        self._command_detail: QLabel | None = None
        if detail_box:
            self._command_detail = QLabel(
                self.tr(
                    "Hover or select a command — or hover a link below — "
                    "for its reference."
                )
            )
            self._command_detail.setWordWrap(True)
            self._command_detail.setTextInteractionFlags(
                Qt.TextInteractionFlag.TextSelectableByMouse
            )
            v.addWidget(self._command_detail)
        # Uninstall is deliberately terminal-only (issue #632) — and the
        # About tab carries no section for it (#1027, maintainer
        # decision): the page is reference, not a task surface. Removal
        # guidance lives in the docs (docs/remove.md); the command table
        # below still lists `tays uninstall` from the parser.
        # #1056 review (maintainer): the command table's frame ends and
        # the License line follows — a block edge, not another row of
        # text, and the plain row gap read tight against it. The gap to
        # the License row totals the group step: the layout's row
        # spacing plus this insertion.
        v.insertSpacing(v.count(), gui_spacing.SPACE_GROUP - gui_spacing.SPACE_ROW)
        license_lbl = QLabel(self.tr("License: AGPL-3.0-only"))
        v.addWidget(license_lbl)
        # The maintainer's walk asked for the page to name who keeps the
        # project (#951): one plain row after the License, in both hosts.
        maintained_lbl = QLabel(self.tr("Maintained by iller7"))
        v.addWidget(maintained_lbl)
        # #1025: the text rows stream too — the cursor reveals help
        # everywhere in this window (#285 walk): links since #930/#934,
        # the page's own words were the leak. A row's hover fills the
        # in-page box (standalone) and feeds `reference` (the monitor's
        # panel) exactly as a link's hover does — no badge riding, the
        # mark is the links' own. The scan test's sibling
        # (tests/gui/test_about_view.py) pins every fixed row.
        self._row_hover: dict[QLabel, tuple[str, str]] = {}
        for row, title, tip in (
            (
                name,
                self.tr("Version"),
                self.tr(
                    "The version of tays Dictation you are running — name "
                    "it when reporting a problem, so the report says "
                    "exactly which code ran."
                ),
            ),
            (
                loc,
                self.tr("Installed at"),
                self.tr(
                    'Where this install lives on disk. "Source-first" '
                    "means the window runs from a source checkout rather "
                    "than a packaged install; the build field names this "
                    "very build, so a screenshot can tell which code a "
                    "window ran."
                ),
            ),
            (
                desc,
                self.tr("What this is"),
                self.tr(
                    "Local, privacy-first dictation: a model on this "
                    "machine turns your voice into text typed into "
                    "whatever window has focus. Nothing is sent to a "
                    "server; strict offline mode refuses "
                    "network-dependent features outright."
                ),
            ),
            (
                cli_head,
                self.tr("Command line"),
                self.tr(
                    "The same engine this window mirrors also runs from a "
                    "terminal — the table below lists every tays "
                    "subcommand; hover or select a row for its full "
                    "reference."
                ),
            ),
            (
                intro,
                self.tr("Command line"),
                self.tr(
                    "tays is the command-line face of this window: start, "
                    "stop, cancel and inspect dictation without opening "
                    "it. The table is generated from the parser, so it "
                    "never drifts from tays --help."
                ),
            ),
            (
                license_lbl,
                self.tr("License"),
                self.tr(
                    "AGPL-3.0-only: free software — you may use, study, "
                    "modify and share it, and anything derived from it "
                    "carries the same licence."
                ),
            ),
            (
                maintained_lbl,
                self.tr("Maintained by"),
                self.tr(
                    "The project is maintained by iller7. The issue "
                    "tracker is the supported way to report problems; the "
                    "donation links fund the work."
                ),
            ),
        ):
            row.setAttribute(Qt.WA_Hover, True)
            row.installEventFilter(self)
            self._row_hover[row] = (title, tip)
        v.addStretch(1)

        # The project and donation links (#910): each carries its mark
        # beside the words — the mark is a decorative widget-pixmap blit
        # at device resolution (#947), the words the anchor, exactly the
        # removal link's shape — and the donation pair shares one row:
        # GitHub Sponsors is the primary channel, Ko-fi the optional
        # secondary (FUNDING.yml, issue #831). The scheme-aware marks bake
        # the scheme's ink and the donation pair the brands' hues
        # (#930/#945), so a theme change re-renders them (the vendor
        # marks' pattern, #750).
        self._link_rows: list[list[tuple[str, str, str]]] = [
            [
                (
                    "github",
                    self.tr("GitHub repository"),
                    "https://github.com/iller7/type-as-you-speak",
                )
            ],
            [
                (
                    "issues",
                    self.tr("Issue tracker"),
                    "https://github.com/iller7/type-as-you-speak/issues",
                )
            ],
            [
                (
                    "sponsor",
                    self.tr("Sponsor (donate)"),
                    "https://github.com/sponsors/iller7",
                ),
                (
                    "kofi",
                    self.tr("Ko-fi (donate)"),
                    "https://ko-fi.com/dictation",
                ),
            ],
        ]
        # What each link is, for the help surface (#930): the cursor reveals
        # help everywhere in this window (#285 walk), so hovering a link
        # explains it — the command table's own contract. The donation copy
        # follows FUNDING.yml's shape: Sponsors the primary channel, Ko-fi
        # the optional secondary.
        self._link_help: dict[str, str] = {
            "github": self.tr(
                "Source code and releases on GitHub. The code is "
                "AGPL-3.0-only: open to read, audit and fork."
            ),
            "issues": self.tr(
                "The issue tracker: bugs and feature requests are filed "
                "and tracked here — the supported way to report a problem."
            ),
            "sponsor": self.tr(
                "GitHub Sponsors — the primary donation channel: one-off "
                "or recurring support that funds development time."
            ),
            "kofi": self.tr(
                "Ko-fi — the optional secondary donation channel: one-off tips."
            ),
        }
        # url → (the link's words, its explanation, its mark): what a hover
        # looks up. The mark rides the stream (#937) so the panel can lead
        # with it, exactly as an engine tip leads with its vendor logo.
        self._link_hover: dict[str, tuple[str, str, str]] = {}
        for _segments in self._link_rows:
            for _mark, _text, _url in _segments:
                self._link_hover[_url] = (_text, self._link_help[_mark], _mark)
        self._link_row_widgets: list[QWidget] = []
        self._link_labels: list[QLabel] = []
        self._link_marks: list[_MarkLabel] = []
        for _segments in self._link_rows:
            row = QWidget()
            flow = QHBoxLayout(row)
            flow.setContentsMargins(0, 0, 0, 0)
            flow.setSpacing(6)
            for _index, (mark, text, url) in enumerate(_segments):
                if _index:
                    flow.addWidget(QLabel("·"))
                # The mark is a pixmap blit — the radios' consumption
                # pattern (#750/#947): integer-positioned, 1:1, never a
                # document image, so nothing resamples it — and it feeds
                # the help stream on hover like the words do (#930). The
                # words are the anchor, exactly as the removal link above.
                badge = _MarkLabel(url)
                badge.hovered.connect(self._on_link_hovered)
                words = QLabel(f'<a href="{url}">{html.escape(text)}</a>')
                words.setOpenExternalLinks(True)
                words.setWordWrap(True)
                words.linkHovered.connect(self._on_link_hovered)
                flow.addWidget(badge)
                flow.addWidget(words)
                self._link_marks.append(badge)
                self._link_labels.append(words)
            flow.addStretch(1)
            v.addWidget(row)
            self._link_row_widgets.append(row)
        self._render_links()
        # A bound method, not a lambda: the bridge is module-level, and a
        # lambda closure would hold every AboutView alive for the app's
        # lifetime (gui_card's connection is the precedent — it dies with
        # the widget).
        gui_wave.scheme_changed.connect(self._on_scheme_changed)

    def _on_scheme_changed(self, _scheme: object) -> None:
        """The bridge carries the new scheme; the badges read the palette
        at render time, so all this row needs is the repaint. The words
        are re-set too: a rich-text label keeps its laid-out document, and
        the anchor colour resolved at layout time would otherwise stay
        the old scheme's while the palette moves on — the "the link
        colour is not changing when I'm changing the thing" of #1056's
        review pass. Re-setting re-lays the row out against the new
        palette."""
        self._render_links()
        for label in self._link_labels:
            # clear-then-set: a rich-text label re-lays its document out
            # against the new palette only when the text changes — the
            # anchor colour re-resolves at layout.
            words = label.text()
            label.setText("")
            label.setText(words)

    def _on_link_hovered(self, url: str) -> None:
        """The cursor crossed a link (#930): its explanation joins the help
        stream — the command table's own contract, the cursor browses
        (#285). Since #937 the mark rides along, so the panel can lead the
        words with the badge. The in-page box takes the words where the
        host has no panel, `reference` where it has one. An empty url means
        the cursor left the anchors; the last words stay, exactly as a
        field hover's do."""
        entry = self._link_hover.get(url)
        if entry is None:
            return
        title, tip, mark = entry
        if self._command_detail is not None:
            self._command_detail.setText(tip)
        self.reference.emit(title, tip, mark)

    def eventFilter(self, obj, ev) -> bool:
        """#1025: hovering a registered text row streams its explanation —
        the in-page box (standalone) and `reference` (the monitor's
        panel), the links' own contract extended to the page's words.
        The last words stay until replaced, exactly as a link hover's
        do and a field hover's."""
        if ev.type() == QEvent.Type.Enter:
            hit = self._row_hover.get(obj)
            if hit is not None:
                title, tip = hit
                if self._command_detail is not None:
                    self._command_detail.setText(tip)
                self.reference.emit(title, tip, "")
        return super().eventFilter(obj, ev)

    def _render_links(self) -> None:
        """(Re)paint the link rows' marks: the scheme-aware ones bake the
        active scheme's ink and the donation pair the brands' own marks
        (#945), so a theme change re-renders them (the vendor marks'
        pattern, #750/#910). The words are static anchors — their colour
        follows the palette on its own — so only the pixmaps re-render,
        each blitted 1:1 at its own proportions (#945/#947). A missing
        mark degrades to the words alone — the tray's icon pattern — it
        never drops the link."""
        segments = (seg for row in self._link_rows for seg in row)
        for badge, (mark, _text, _url) in zip(self._link_marks, segments):
            pixmap = gui_vendors.mark_pixmap(mark, gui_vendors.LINK_HEIGHT)
            if pixmap is None:
                badge.setVisible(False)
                continue
            badge.setVisible(True)
            badge.setPixmap(pixmap)

    def _command_table(self) -> QTableWidget:
        """The `tays` commands as a table: one row per command, the command
        in bold, the summary column taking the slack. Rows and summaries come
        from the parser (issue #285) — the same surface `tays --help` and the
        generated reference print — and selecting a row shows that command's
        verbatim full help below, so no copy here can drift from the CLI."""
        table = QTableWidget(len(self._commands), 2)
        table.setHorizontalHeaderLabels([self.tr("Command"), self.tr("What it does")])
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        table.verticalHeader().setVisible(False)
        head = table.horizontalHeader()
        head.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        head.setStretchLastSection(True)
        for row, (name, summary, _command) in enumerate(self._commands):
            item = QTableWidgetItem(f"tays {name}")
            f = item.font()
            f.setBold(True)
            item.setFont(f)
            table.setItem(row, 0, item)
            table.setItem(row, 1, QTableWidgetItem(summary))
        table.itemSelectionChanged.connect(self._show_selected_command)
        # Hover previews the reference like every other row in this window
        # (the cursor reveals help, issue #285 walk): selection pins, the
        # cursor browses. #1048: the row under the cursor also lights up —
        # the browse affordance made visible.
        table.cellEntered.connect(lambda row, _col: self._show_command(row))
        # The table shows every row at its natural height: it sits on a page
        # that scrolls as a whole, and a second scrollbar nested inside the
        # page's would be noise. The metrics come from the style, not a
        # literal, so any font or desktop keeps every row visible - the
        # frame's own border is part of the widget height, not the viewport.
        rows = sum(table.rowHeight(i) for i in range(table.rowCount()))
        table.setMinimumHeight(
            table.horizontalHeader().height() + rows + 2 * table.frameWidth()
        )
        return table

    def _apply_table_hover_style(self, _scheme: object = None) -> None:
        """#1048: the row under the cursor answers with the register's hover
        step — the browse affordance the detail box already promises. The
        rule is scoped to ``::item:hover`` and fed from the palette's tint
        (the checked/pressed family gui_card wears), so both schemes get
        their own step and no hard-coded colour appears. The rule matches
        only the hovered cell, so non-hovered rows keep palette-driven
        painting — the #677/#830 lesson is about widget-level rules
        stopping propagation below them, and table items are not widgets.
        Re-worn on every appearance change through the bridge, like
        ``style_tab_bar``'s hosts do."""
        t = gui_wave.current_palette()
        self._command_table_widget.setStyleSheet(
            f"QTableWidget::item:hover {{ background: {t['tint']}; }}"
        )

    def _show_selected_command(self) -> None:
        self._show_command(self.sender().currentRow())

    def _show_command(self, row: int) -> None:
        """The command's full reference, verbatim from the parser: the same
        text `tays <command> --help` and the man page print. Fed by the
        cursor (cellEntered) and by selection, so hovering browses the
        reference while a click pins the row; the in-page box takes it where
        the host has no panel, the `reference` signal where it has one."""
        if row < 0:
            return
        name, _summary, command = self._commands[row]
        text = cli.format_command_help(command)
        if self._command_detail is not None:
            self._command_detail.setText(text)
        # Commands carry no mark (#937): the panel stays plain words.
        self.reference.emit(f"tays {name}", text, "")


class HelpPanel(QWidget):
    """The context-help surface (issue #230, replacing the cropped
    status-bar line of #223): one word-wrapped, never-cropped view of the
    help text for the setting under the cursor.

    The monitor splits one of these in beside the tab strip (below the
    shared status line, above the action row) and feeds it from
    ``SettingsWindow.help_tip`` (hover OR keyboard focus) plus the Monitor
    tab's own views. The panel keeps updating while it is shut, so opening
    it always shows the field the cursor is on. The standalone window does
    not carry a panel — the monitor is the only host with one.
    """

    MIN_WIDTH = 220

    closeRequested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumWidth(self.MIN_WIDTH)
        self.setAccessibleName(self.tr("Help"))
        v = QVBoxLayout(self)
        v.setContentsMargins(10, 10, 10, 10)
        self._heading = QLabel(self.tr("Help"))
        _bold_label(self._heading)
        self._heading.setWordWrap(True)
        # The panel's own close (✕), in the heading's corner — the job the
        # dock's title-bar button did before the panel moved out of the
        # dock area. A tool button, not a push button: a push button reserves
        # the style's ~80px minimum width, which would leave the glyph
        # floating well inside the right edge at every window width.
        self._close_btn = QToolButton()
        self._close_btn.setText(self.tr("✕"))
        self._close_btn.setAutoRaise(True)
        # NoFocus: the same reason as the bar's Start/Stop button - a
        # focusable ✕ is closed by the dictated space/enter the monitor
        # mirrors (issue #243). F1 is the keyboard path to the panel.
        self._close_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._close_btn.setAccessibleName(self.tr("Close help"))
        self._close_btn.setToolTip(self.tr("Close the help panel"))
        self._close_btn.clicked.connect(self.closeRequested.emit)
        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.addWidget(self._heading, 1)
        header.addWidget(self._close_btn, 0, Qt.AlignTop)
        self._body = QTextBrowser()
        self._body.setReadOnly(True)
        # The padding rides the scale INSIDE the panel (#1056 review,
        # maintainer: inside, not outside — the panel's own margins
        # stay where they were): the document margin is the text's
        # distance from the body's edge, and the Qt default (4) read
        # cramped against the panel's words.
        self._body.document().setDocumentMargin(gui_spacing.SPACE_ROW)
        self._restyle_body()
        v.addLayout(header)
        v.addWidget(self._body, 1)
        # The last tip shown, for the scheme-change re-render (#750): the
        # vendor logo takes the palette's ink, so a scheme switch repaints
        # the current tip instead of leaving the old scheme's mark on show.
        # The mark rides the tuple since #937, so the re-show keeps it.
        self._last: tuple[str, str, str] = ("", "", "")
        gui_wave.scheme_changed.connect(self._on_scheme_changed)
        self.show_hint()

    def _restyle_body(self) -> None:
        """#1208: the body is a QTextBrowser — its document renders with the
        WIDGET's palette (the viewport only drives the background), and that
        palette resolves at construction and never re-resolves, so a panel
        built before the dark palette landed kept the default black document
        text on a dark face. Wear the active palette's document colours on
        both the widget and its viewport — the token table, so it is correct
        whatever the application-palette state — and re-wear on every scheme
        change."""
        t = gui_wave.current_palette()
        for pal_owner in (self._body, self._body.viewport()):
            pal = pal_owner.palette()
            pal.setColor(QPalette.ColorRole.Base, QColor(t["panel"]))
            pal.setColor(QPalette.ColorRole.Text, QColor(t["ink"]))
            pal_owner.setPalette(pal)
        self._body.viewport().setAutoFillBackground(True)

    def _on_scheme_changed(self, _scheme: object) -> None:
        """The bridge carries the new scheme: re-wear the body's document
        colours and repaint the tip the panel baked (#750/#937). A bound
        method, not a lambda — the closure would hold every HelpPanel alive
        for the app's lifetime (#922)."""
        self._restyle_body()
        self._reshow_last()

    def show_hint(self) -> None:
        """The neutral first state: what the panel is for."""
        self._last = ("", "", "")
        self._heading.setText(self.tr("Help"))
        self._body.setPlainText(
            self.tr("Hover over a setting - or Tab to it - to read what it does.")
        )

    def show_tip(self, title: str, tip: str, mark: str = "") -> None:
        """Show one field's help; an empty tip leaves the panel unchanged.

        An engine's tip leads with its vendor block (#750): the logo, a
        "by ⟨vendor⟩" line and the model-weights licence, each on its own
        line, then the tip's own words. The block comes from gui_vendors —
        the same table the chooser's radio logos read — so the two surfaces
        cannot disagree about who made an engine or under what licence.

        A link's tip (#937) leads with the link's badge instead — ``mark``
        names it in gui_vendors.LINK_MARKS — at the same device-resolution
        quality, the words on the same line; a missing badge degrades to
        the words alone, the vendor block's own contract. Commands carry
        no mark and stay plain words."""
        if not tip:
            return
        self._last = (title, tip, mark)
        self._heading.setText(title or self.tr("Help"))
        if mark:
            pixmap = gui_vendors.mark_pixmap(mark, gui_vendors.LINK_HEIGHT)
            if pixmap is None:
                # A missing badge degrades to the words alone (#937).
                self._body.setPlainText(tip)
                return
            self._body.setHtml(
                f"<p>{self._embed_mark(pixmap, f'link-{mark}')} "
                f'valign="middle" alt=""> {html.escape(tip)}</p>'
            )
            return
        vendor = gui_vendors.for_tip(tip)
        if vendor is None:
            self._body.setPlainText(tip)
            return
        pixmap = gui_vendors.mark_pixmap(vendor.engine, gui_vendors.LOGO_HEIGHT)
        if pixmap is None:
            # A missing mark degrades to the tip's words alone (#750).
            self._body.setPlainText(tip)
            return
        self._body.setHtml(
            f'<p>{self._embed_mark(pixmap, f"vendor-{vendor.engine}")} alt="">'
            f" <b>by {html.escape(vendor.name)}</b><br>"
            f"{html.escape(vendor.licence)}</p>"
            f"<p>{html.escape(tip)}</p>"
        )

    def _embed_mark(self, pixmap, key: str) -> str:
        """The <img> opening for a device-resolution mark: the raster enters
        the document as a resource at logical x device_scale
        (gui_vendors), so QTextDocument blits it 1:1 instead of
        point-sampling it into speckle (#947); the geometry stays logical —
        the radios' pattern (#750). The vendor and link paths share it so
        they cannot drift apart (#937)."""
        scale = gui_vendors.device_scale()
        document = self._body.document()
        document.addResource(
            QTextDocument.ResourceType.ImageResource, QUrl(key), pixmap
        )
        return (
            f'<img src="{key}" width="{round(pixmap.width() / scale)}" '
            f'height="{round(pixmap.height() / scale)}"'
        )

    def _reshow_last(self) -> None:
        """Repaint the current tip after a colour-scheme change (#750); the
        neutral hint carries no mark, so an empty last tip is a no-op."""
        if self._last[1]:
            self.show_tip(*self._last)
