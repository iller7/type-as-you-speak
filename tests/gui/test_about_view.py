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


def test_the_host_without_a_box_emits_the_reference(about_env):
    """One help surface per host (#230): the monitor's About tab omits the
    in-page box and emits the reference for its Help panel; the standalone
    window — which carries no panel — keeps the box (the tests above)."""
    from type_as_you_speak import cli, gui_help

    about = gui_help.AboutView(detail_box=False)
    assert about._command_detail is None
    seen = []
    about.reference.connect(lambda title, tip: seen.append((title, tip)))
    table = _table(about)
    name, _summary, command = next(iter(cli.iter_subcommands()))
    table.cellEntered.emit(0, 0)
    assert seen == [(f"tays {name}", cli.format_command_help(command))]


def test_about_page_explains_uninstall_is_terminal_only(about_env):
    """Issue #632 (shape 3): the command table lists `tays uninstall`, but
    uninstall() is tty-consent-gated and must run after dictation, the
    Monitor and the tray stop — so the About page must say so explicitly
    (terminal, stop first, docs link) rather than imply a GUI action."""
    from PySide6.QtWidgets import QLabel

    from type_as_you_speak import gui_help

    about = gui_help.AboutView()
    texts = [label.text() for label in about.findChildren(QLabel)]
    joined = " ".join(texts)
    assert "tays uninstall" in joined
    assert "terminal" in joined.lower()
    assert "stop" in joined.lower()
    assert any("remove-the-installation" in text for text in texts)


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
