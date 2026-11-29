"""Bell (#117): the go/done cue is one-shot, switchable off, and a bell
failure must never break the session or the stop path."""

import os
from types import SimpleNamespace

from type_as_you_speak import bell, cli, config, engine


def test_bundled_chimes_resolve_to_package_files():
    assert bell.bundled("ready").name == "ready.wav"
    assert bell.bundled("done").name == "done.wav"
    assert bell.bundled("ready").is_file()
    assert bell.bundled("done").is_file()


def test_play_starts_paplay_nonblocking(monkeypatch):
    calls = []
    monkeypatch.setattr(
        bell.subprocess,
        "Popen",
        lambda cmd, **kw: calls.append((cmd, kw)) or SimpleNamespace(),
    )
    assert bell.play(bell.bundled("ready"), log=lambda m: None) is True
    cmd, kw = calls[0]
    assert cmd[0] == "paplay"
    assert cmd[1].endswith("ready.wav")
    assert kw["stdout"] is bell.subprocess.DEVNULL


def test_play_missing_file_is_swallowed():
    lines = []
    assert bell.play("/nonexistent/nowhere.wav", log=lines.append) is False
    assert any("not found" in m for m in lines)


def test_play_player_failure_is_swallowed(monkeypatch):
    def boom(*a, **kw):
        raise FileNotFoundError("paplay")

    monkeypatch.setattr(bell.subprocess, "Popen", boom)
    lines = []
    assert bell.play(bell.bundled("ready"), log=lines.append) is False
    assert any("playback failed" in m for m in lines)


def test_notify_ready_rings_the_ready_bell(monkeypatch):
    rings = []
    monkeypatch.setattr(bell, "play", lambda path, log=None: rings.append(path) or True)
    monkeypatch.setattr(engine, "BELL", True)
    monkeypatch.setattr(engine, "BELL_READY_FILE", "/custom/ready.wav")
    monkeypatch.setattr("type_as_you_speak.cli._notify", lambda *a: None)
    engine.notify_ready()
    assert rings == ["/custom/ready.wav"]


def test_notify_ready_is_silent_when_bell_off(monkeypatch):
    rings = []
    monkeypatch.setattr(bell, "play", lambda path, log=None: rings.append(path) or True)
    monkeypatch.setattr(engine, "BELL", False)
    monkeypatch.setattr("type_as_you_speak.cli._notify", lambda *a: None)
    engine.notify_ready()
    assert rings == []


def _ducked_state(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    monkeypatch.setattr(
        cli, "_read_duck_state", lambda: {"volume_pct": 90, "pid": os.getpid()}
    )
    monkeypatch.setattr(cli, "_restore_duck", lambda st: None)
    monkeypatch.setattr(cli, "_log_line", lambda m: None)


def test_duck_off_rings_the_done_bell(tmp_path, monkeypatch):
    rings = []
    monkeypatch.setattr(bell, "play", lambda path, log=None: rings.append(path) or True)
    _ducked_state(tmp_path, monkeypatch)
    monkeypatch.setattr(
        "type_as_you_speak.config.load_config", lambda: {"bell": True, "bell_done": ""}
    )
    cli._duck_off()
    assert rings and str(rings[0]).endswith("done.wav")


def test_duck_off_no_bell_when_disabled(tmp_path, monkeypatch):
    rings = []
    monkeypatch.setattr(bell, "play", lambda path, log=None: rings.append(path) or True)
    _ducked_state(tmp_path, monkeypatch)
    monkeypatch.setattr(
        "type_as_you_speak.config.load_config", lambda: {"bell": False, "bell_done": ""}
    )
    cli._duck_off()
    assert rings == []


def test_duck_off_no_bell_when_nothing_restored(tmp_path, monkeypatch):
    rings = []
    monkeypatch.setattr(bell, "play", lambda path, log=None: rings.append(path) or True)
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    monkeypatch.setattr(cli, "_read_duck_state", lambda: None)
    monkeypatch.setattr(cli, "_log_line", lambda m: None)
    cli._duck_off()
    assert rings == []


def test_bell_defaults_are_sane():
    assert config.DEFAULTS["bell"] is True
    assert config.DEFAULTS["bell_ready"] == ""
    assert config.DEFAULTS["bell_done"] == ""
    assert "DICTATE_BELL" in config._ENV_MAP
