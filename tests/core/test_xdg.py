"""XDG base-directory resolution (issue #571): one helper, absolute-only,
every consumer. Relative and empty values must fall back to the $HOME
default, as the XDG specification requires — a relative value must never
land files under the current working directory."""

from pathlib import Path

import pytest

from type_as_you_speak import autostart, config, history, state_files, xdg


@pytest.fixture
def home(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    return tmp_path


def test_absolute_value_is_honoured(monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", "/srv/config")
    assert xdg.xdg_base("XDG_CONFIG_HOME", ".config") == Path("/srv/config")


def test_relative_value_falls_back_to_the_home_default(monkeypatch, home):
    monkeypatch.setenv("XDG_CONFIG_HOME", "relative/path")
    assert xdg.xdg_base("XDG_CONFIG_HOME", ".config") == home / ".config"


def test_empty_and_whitespace_values_fall_back(monkeypatch, home):
    for bad in ("", "   "):
        monkeypatch.setenv("XDG_STATE_HOME", bad)
        assert xdg.xdg_base("XDG_STATE_HOME", ".local", "state") == (
            home / ".local" / "state"
        )


def test_unset_falls_back(monkeypatch, home):
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    assert xdg.xdg_base("XDG_DATA_HOME", ".local", "share") == home / ".local" / "share"


@pytest.mark.parametrize(
    "name,parts,consumer",
    [
        ("XDG_CONFIG_HOME", (".config",), lambda: autostart.entry_path().parent),
        ("XDG_CONFIG_HOME", (".config",), config.user_config_path),
        ("XDG_STATE_HOME", (".local", "state"), state_files.live_state_file),
        ("XDG_STATE_HOME", (".local", "state"), state_files.level_file),
        ("XDG_STATE_HOME", (".local", "state"), state_files.transcript_file),
        ("XDG_DATA_HOME", (".local", "share"), autostart.app_entry_path),
        ("XDG_DATA_HOME", (".local", "share"), autostart.app_icon_path),
        ("XDG_DATA_HOME", (".local", "share"), history.store_path),
    ],
)
def test_consumers_ignore_relative_values(monkeypatch, home, name, parts, consumer):
    monkeypatch.setenv(name, "relative/path")
    assert consumer().is_relative_to(home.joinpath(*parts))
