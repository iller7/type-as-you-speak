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
