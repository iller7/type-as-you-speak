"""`tays keybind` and the record it keeps (issue #566): the command the
product instructs the user to bind is recorded in monitor.conf, so
`tays doctor` can detect a dictation-key binding whose launcher is gone
instead of the key dying silently on every press.

The record is desktop chrome with desktop-chrome rules: best-effort (a
failing write never breaks the printed steps), line-wise (every line that
is not the record survives byte-for-byte — the GUI writes the same file
with QSettings), and replacement not duplication on a re-run. The
push-to-talk route records its press leg (`tays start`) so doctor can
flag a dead launcher for hold-to-talk users too.
"""

from types import SimpleNamespace

import pytest

from type_as_you_speak import cli, config, keybind


def _monitor_conf():
    return config.user_config_path().parent / "monitor.conf"


@pytest.fixture
def pinned(monkeypatch):
    """Pin the launcher resolution and desktop detection so the printed and
    recorded command is deterministic, whatever the machine's PATH holds."""
    monkeypatch.setattr(keybind, "_toggle_launcher", lambda: ("/opt/tays", None))
    monkeypatch.setattr(keybind, "_detect_de", lambda: "xfce")


def _run(**kwargs):
    args = SimpleNamespace(de=None, push_to_talk=False)
    for name, value in kwargs.items():
        setattr(args, name, value)
    return cli.cmd_keybind(args)


def test_keybind_records_the_instructed_command(pinned, capsys):
    # The toggle route prints one command and records exactly that command.
    assert _run() == 0
    out = capsys.readouterr().out
    assert "/opt/tays toggle" in out
    conf = _monitor_conf()
    assert conf.is_file()
    text = conf.read_text(encoding="utf-8")
    assert "[dictation]" in text
    assert "instructed=/opt/tays toggle" in text


def test_keybind_record_preserves_the_rest_of_monitor_conf(pinned, capsys):
    # The GUI and hand edits own the surrounding file: the record is written
    # line-wise, so every other section, key and line survives untouched.
    conf = _monitor_conf()
    conf.parent.mkdir(parents=True, exist_ok=True)
    conf.write_text(
        "[help]\nvisible = false\n\n[dictation]\nkey=Ctrl+M\n", encoding="utf-8"
    )
    assert _run() == 0
    text = conf.read_text(encoding="utf-8")
    assert "[help]" in text
    assert "visible = false" in text
    assert "key=Ctrl+M" in text
    assert "instructed=/opt/tays toggle" in text


def test_keybind_record_replaces_rather_than_duplicates(pinned, monkeypatch, capsys):
    # A re-run with a different launcher replaces the record — including
    # when a hand edit spaced the key (QSettings never does, configparser
    # accepts both) or used the colon separator.
    conf = _monitor_conf()
    conf.parent.mkdir(parents=True, exist_ok=True)
    conf.write_text(
        "[dictation]\ninstructed : /old/tays toggle\nkey=Ctrl+M\n", encoding="utf-8"
    )
    assert _run() == 0
    assert _run() == 0  # a second run must not add a second record
    lines = [
        ln
        for ln in conf.read_text(encoding="utf-8").splitlines()
        if ln.lstrip().startswith("instructed")
    ]
    assert lines == ["instructed=/opt/tays toggle"]
    assert "key=Ctrl+M" in conf.read_text(encoding="utf-8")


def test_push_to_talk_records_the_press_leg(pinned, capsys):
    # The hold-to-talk route prints a start/stop pair (issue #432) and
    # records the press leg (issue #576), so doctor can flag a dead
    # launcher for push-to-talk users too.
    assert _run(push_to_talk=True) == 0
    out = capsys.readouterr().out
    assert "/opt/tays start" in out
    assert "/opt/tays stop" in out
    text = _monitor_conf().read_text(encoding="utf-8")
    assert "instructed=/opt/tays start" in text
    # A re-run replaces, never duplicates.
    assert _run(push_to_talk=True) == 0
    lines = [
        ln
        for ln in _monitor_conf().read_text(encoding="utf-8").splitlines()
        if ln.lstrip().startswith("instructed")
    ]
    assert lines == ["instructed=/opt/tays start"]


def test_record_failure_never_breaks_the_printed_steps(pinned, monkeypatch, capsys):
    # Desktop chrome must never break the printed output: the config
    # directory is blocked by a regular file, the write fails, and the
    # command still reaches the user with exit 0.
    parent = config.user_config_path().parent
    parent.parent.mkdir(parents=True, exist_ok=True)  # the XDG base, not the app dir
    parent.write_text("not a directory", encoding="utf-8")  # the blocker
    assert _run() == 0
    out = capsys.readouterr().out
    assert "/opt/tays toggle" in out


# ---- apply failure branches (#583): config written, reload failed ----------


def _completed(returncode=0, stderr=""):
    import subprocess

    return subprocess.CompletedProcess([], returncode, "", stderr)


def test_apply_xfce_reports_a_missing_xfconf_query(monkeypatch):
    def boom(argv):
        raise OSError("no xfconf-query")

    monkeypatch.setattr(keybind, "_run", boom)
    ok, message = keybind._apply_xfce("Ctrl+M", "/opt/tays toggle")
    assert not ok
    assert "Could not run xfconf-query" in message


def test_apply_xfce_reports_a_timed_out_xfconf_query(monkeypatch):
    import subprocess

    def boom(argv):
        raise subprocess.TimeoutExpired("xfconf-query", 15)

    monkeypatch.setattr(keybind, "_run", boom)
    ok, message = keybind._apply_xfce("Ctrl+M", "/opt/tays toggle")
    assert not ok
    assert "Could not run xfconf-query" in message


def test_apply_xfce_reports_a_failed_xfconf_query(monkeypatch):
    monkeypatch.setattr(keybind, "_run", lambda argv: _completed(1, "bad property"))
    ok, message = keybind._apply_xfce("Ctrl+M", "/opt/tays toggle")
    assert not ok
    assert "xfconf-query failed: bad property" in message


def test_apply_sway_keeps_the_binding_when_the_reload_raises(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    config_path = tmp_path / ".config" / "sway" / "config"
    config_path.parent.mkdir(parents=True)
    config_path.write_text("set $mod Mod4\n", encoding="utf-8")

    def boom(argv):
        raise OSError("no swaymsg")

    monkeypatch.setattr(keybind, "_run", boom)
    ok, message = keybind._apply_sway("Ctrl+M", "/opt/tays toggle")
    assert not ok
    assert "Config updated, but reloading Sway failed" in message
    # The config was written before the reload failed: the binding is there
    # for the next login even though this apply reports failure.
    assert "/opt/tays toggle" in config_path.read_text(encoding="utf-8")


def test_apply_sway_reports_a_failed_reload(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    config_path = tmp_path / ".config" / "sway" / "config"
    config_path.parent.mkdir(parents=True)
    config_path.write_text("", encoding="utf-8")
    monkeypatch.setattr(keybind, "_run", lambda argv: _completed(2, "cannot reload"))
    ok, message = keybind._apply_sway("Ctrl+M", "/opt/tays toggle")
    assert not ok
    assert "Config updated, but `swaymsg reload` failed: cannot reload" in message


def test_apply_hyprland_keeps_the_binding_when_the_reload_raises(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    config_path = tmp_path / ".config" / "hypr" / "hyprland.conf"
    config_path.parent.mkdir(parents=True)
    config_path.write_text("", encoding="utf-8")

    def boom(argv):
        raise OSError("no hyprctl")

    monkeypatch.setattr(keybind, "_run", boom)
    ok, message = keybind._apply_hyprland("Ctrl+M", "/opt/tays toggle")
    assert not ok
    assert "Config updated, but reloading Hyprland failed" in message
    assert "/opt/tays toggle" in config_path.read_text(encoding="utf-8")


def test_apply_hyprland_reports_a_failed_reload(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    config_path = tmp_path / ".config" / "hypr" / "hyprland.lua"
    config_path.parent.mkdir(parents=True)
    config_path.write_text("", encoding="utf-8")
    monkeypatch.setattr(keybind, "_run", lambda argv: _completed(1, "parse error"))
    ok, message = keybind._apply_hyprland("Ctrl+M", "/opt/tays toggle")
    assert not ok
    assert "Config updated, but `hyprctl reload` failed: parse error" in message
