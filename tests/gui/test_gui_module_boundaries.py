"""#698: GUI modules talk to the owner modules, not the cli re-export hub.

``cli.py`` deliberately re-exports ~80 names for tests and tooling, but the
GUI's production code must reach the module that owns each name (system,
setup, state_files, …) — the CLI entry point is not the GUI's library
interface. ``gui_help`` is the one exception: it asks cli for cli's own
command table (``iter_subcommands`` / ``format_command_help``), which cli
owns and documents; command entry points (``cli.cmd_*``) stay legitimate
for launching a subcommand deliberately.
"""

import re
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[2] / "src" / "type_as_you_speak"

# gui.py is included although the issue's glob is ``gui_*``: it published
# ``cli`` as a shared alias until #698 dropped the dead import.
_GUI_MODULES = sorted(p.name for p in SRC.glob("gui_*.py")) + [
    "gui.py",
    "monitor.py",
    "pill.py",
]

# Modules with no legitimate cli relationship left: gui_help asks cli for
# its own command table; the rest reach the owners directly.
_NO_CLI_IMPORT = {
    "gui.py",
    "gui_data.py",
    "gui_lifecycle.py",
    "gui_settings.py",
    "monitor.py",
    "pill.py",
}


@pytest.mark.parametrize("name", _GUI_MODULES)
def test_gui_sources_never_reach_through_the_cli_hub(name):
    """The issue's verification, verbatim: no ``cli._`` access and no
    ``cli.system`` chains in GUI-module sources."""
    text = (SRC / name).read_text(encoding="utf-8")
    hits = [
        pattern for pattern in (r"cli\._", r"cli\.system") if re.search(pattern, text)
    ]
    assert not hits, f"{name} reaches through the cli hub: {hits}"


@pytest.mark.parametrize("name", sorted(_NO_CLI_IMPORT))
def test_migrated_gui_modules_do_not_import_cli(name):
    """The hub is gone from these modules entirely — including lazy
    function-level imports, so the indented patterns allow leading space."""
    text = (SRC / name).read_text(encoding="utf-8")
    assert not re.search(r"^\s*import cli\b", text, re.M), name
    assert not re.search(r"^\s*from \. import .*\bcli\b", text, re.M), name
    assert not re.search(r"^\s*from \.cli\b", text, re.M), name
