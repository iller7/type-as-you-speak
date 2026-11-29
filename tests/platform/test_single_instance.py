import os
import sys
from types import SimpleNamespace

import pytest

from type_as_you_speak import cli
import type_as_you_speak


def _install_fake_gui(monkeypatch, calls: list) -> None:
    """Stand in for the real PySide6 module so cmd_gui can run in tests.

    Both the sys.modules entry and the package attribute must point at the
    fake: `from . import gui` resolves the package attribute first, and the
    real module may already be imported (and set as that attribute) by
    other tests in the same session."""
    fake = SimpleNamespace(main=lambda: calls.append("gui.main") or 0)
    monkeypatch.setitem(sys.modules, "type_as_you_speak.gui", fake)
    monkeypatch.setattr(type_as_you_speak, "gui", fake, raising=False)


@pytest.mark.skipif(os.name == "nt", reason="flock is POSIX-only")
def test_second_acquire_is_denied_while_held(tmp_path, monkeypatch):
    monkeypatch.setattr(cli.system, "_state_dir", lambda: tmp_path)
    holder = cli._acquire_lock("live.pid", 1111)
    try:
        assert holder is not None
        assert cli._acquire_lock("live.pid", 2222) is None
        # the holder's pid is what status / refusal messages read back
        assert cli._read_pid_file(tmp_path / "live.pid") == 1111
    finally:
        cli._release_lock(holder)


@pytest.mark.skipif(os.name == "nt", reason="flock is POSIX-only")
def test_lock_is_released_when_the_holder_closes(tmp_path, monkeypatch):
    monkeypatch.setattr(cli.system, "_state_dir", lambda: tmp_path)
    holder = cli._acquire_lock("live.pid", 1111)
    assert cli._acquire_lock("live.pid", 2222) is None
    cli._release_lock(holder)  # what the kernel does when the process dies
    again = cli._acquire_lock("live.pid", 2222)
    assert again is not None
    cli._release_lock(again)


@pytest.mark.skipif(os.name == "nt", reason="flock is POSIX-only")
def test_cmd_start_refuses_a_live_holder(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cli.system, "_state_dir", lambda: tmp_path)
    holder = cli._acquire_lock("live.pid", 12345)
    try:
        monkeypatch.setattr(
            cli._config, "load_config", lambda: {"strict_offline": False}
        )
        monkeypatch.setattr(cli.system, "_prepare_env", lambda: None)
        assert cli.cmd_start(SimpleNamespace()) == 0
    finally:
        cli._release_lock(holder)
    out = capsys.readouterr().out
    assert "already running" in out
    assert "12345" in out
    assert "tays stop" in out


@pytest.mark.skipif(os.name == "nt", reason="flock is POSIX-only")
def test_cmd_gui_refuses_without_calling_gui_main(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cli.system, "_state_dir", lambda: tmp_path)
    holder = cli._acquire_lock("gui.pid", 999)
    try:
        calls = []
        _install_fake_gui(monkeypatch, calls)
        monkeypatch.setattr(
            cli.system, "_notify", lambda summary, body: calls.append("notify")
        )
        assert cli.cmd_gui(SimpleNamespace()) == 0
    finally:
        cli._release_lock(holder)
    assert calls == ["notify"]
    assert "settings already open" in capsys.readouterr().out


@pytest.mark.skipif(os.name == "nt", reason="flock is POSIX-only")
def test_cmd_gui_holds_the_lock_for_gui_mains_lifetime(tmp_path, monkeypatch):
    monkeypatch.setattr(cli.system, "_state_dir", lambda: tmp_path)
    observed = {}

    def fake_main():
        # while the window is open, a second launch must be denied
        observed["second_acquire"] = cli._acquire_lock("gui.pid", 4242)
        return 0

    fake = SimpleNamespace(main=fake_main)
    monkeypatch.setitem(sys.modules, "type_as_you_speak.gui", fake)
    monkeypatch.setattr(type_as_you_speak, "gui", fake, raising=False)

    assert cli.cmd_gui(SimpleNamespace()) == 0
    assert observed["second_acquire"] is None, "a second window slipped through"
    # once the window has closed, the lock is free for the next launch
    after = cli._acquire_lock("gui.pid", 4242)
    assert after is not None
    cli._release_lock(after)
