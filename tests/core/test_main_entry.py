"""The `python -m type_as_you_speak` entry point must run the same CLI as the
`tays` console script — the desktop integration and the docs both document it."""

import runpy

import pytest

from type_as_you_speak import cli


def test_module_entry_runs_the_cli(monkeypatch):
    monkeypatch.setattr(cli, "main", lambda: 7)
    with pytest.raises(SystemExit) as excinfo:
        runpy.run_module("type_as_you_speak", run_name="__main__")
    assert excinfo.value.code == 7


def test_command_help_is_plain_even_on_a_terminal(monkeypatch):
    """argparse 3.14 colourizes help when the stream looks like a terminal,
    and a window launched from a terminal inherits that TTY — the #285 walk
    pasted raw escapes out of the help surface. The non-TTY consumers (the
    About reference, the generated page) render with colour off."""
    import sys

    if sys.version_info < (3, 14):
        pytest.skip("argparse colourises help only from 3.14")
    parser = cli.build_parser()
    action = [
        a for a in parser._actions if a.__class__.__name__.endswith("SubParsersAction")
    ][0]
    command = action.choices["toggle"]
    # PYTHON_COLORS=1 is the terminal's stand-in: can_colorize() answers
    # true regardless of the fd, exactly as a TTY-launched window sees it
    monkeypatch.setenv("PYTHON_COLORS", "1")
    assert "\x1b" in command.format_help()  # the terminal really colours here
    assert "\x1b" not in cli.format_command_help(command)


def test_help_leads_with_examples():
    """clig.dev's most-repeated advice is to lead with examples: `tays --help`
    should show a newcomer what to actually run, not only a flag list. The
    examples block names real invocations with the ``tays`` prefix — a prefix
    the subcommand list never uses — so these pin that the block exists and
    carries the two commands a first-time user needs first."""
    help_text = cli.build_parser().format_help()
    assert "examples:" in help_text
    assert "tays toggle" in help_text
    assert "tays setup" in help_text
