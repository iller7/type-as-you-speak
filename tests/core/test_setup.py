"""The ``setup`` requirement check, model table, download, and sample-config
helpers — previously the least-covered module. Exercises the real functions
with the external dependencies (PATH lookups, subprocess probes, the config
module) stubbed, so no real daemon, GPU, or user config is touched."""

import ctypes.util
from pathlib import Path
from types import SimpleNamespace

import pytest

from type_as_you_speak import setup

ROOT = Path(__file__).resolve().parents[2]


def _env(monkeypatch, tmp_path, session, present, daemon_running=True, in_input=True):
    monkeypatch.setattr(setup, "_session", lambda: session)
    monkeypatch.setattr(
        setup.shutil,
        "which",
        lambda name: ("/bin/" + name) if name in present else None,
    )
    monkeypatch.setattr(
        ctypes.util,
        "find_library",
        lambda name: "/lib/libseccomp.so" if name == "seccomp" else None,
    )

    def _run(cmd, **kw):
        if cmd and cmd[0] == "pgrep":
            return SimpleNamespace(returncode=0 if daemon_running else 1, stdout="")
        if cmd and cmd[0] == "id":
            group = "input" if in_input else "users"
            return SimpleNamespace(returncode=0, stdout=f"alice {group}")
        return SimpleNamespace(returncode=0, stdout="")

    monkeypatch.setattr(setup.subprocess, "run", _run)
    monkeypatch.setattr(
        setup.system,
        "_config",
        SimpleNamespace(
            load_config=lambda: {"model_name": "small.en"},
            user_config_path=lambda: tmp_path / "config.toml",
            DEFAULTS={"model_name": "small.en"},
        ),
    )
    monkeypatch.setenv("HF_HOME", str(tmp_path))
    # cmd_setup writes the tray autostart entry (issue #207) and the desktop
    # menu entry + its icon (issue #269): keep them in the temp dir, never
    # the real ~/.config/autostart or ~/.local/share.
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))


def _satisfied_tools():
    return {"ffmpeg", "pactl", "ydotool", "wl-copy", "notify-send"}


# ---- _session: which display server ------------------------------------------


@pytest.mark.parametrize(
    "env,expected",
    [
        ({"WAYLAND_DISPLAY": "wayland-0"}, "wayland"),
        ({"XDG_SESSION_TYPE": "wayland"}, "wayland"),
        ({"DISPLAY": ":0"}, "x11"),
        ({"XDG_SESSION_TYPE": "x11"}, "x11"),
        ({}, "none"),
    ],
)
def test_session_detection(monkeypatch, env, expected):
    for var in ("WAYLAND_DISPLAY", "XDG_SESSION_TYPE", "DISPLAY", "XDG_RUNTIME_DIR"):
        monkeypatch.delenv(var, raising=False)
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    assert setup._session() == expected


def test_session_detects_a_live_wayland_socket(monkeypatch, tmp_path):
    import socket as _socket

    rt = tmp_path / "rt"
    rt.mkdir()
    sock = _socket.socket(_socket.AF_UNIX)
    sock.bind(str(rt / "wayland-0"))
    sock.close()
    for var in ("WAYLAND_DISPLAY", "XDG_SESSION_TYPE", "DISPLAY"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(rt))
    assert setup._session() == "wayland"


# ---- cmd_setup: the requirement check ---------------------------------------


def test_setup_reports_all_satisfied(monkeypatch, tmp_path, capsys):
    _env(monkeypatch, tmp_path, "wayland", _satisfied_tools())
    rc = setup.cmd_setup(SimpleNamespace(download_model=False))
    out = capsys.readouterr().out
    assert rc == 0
    assert "setup check" in out
    assert "MISS" not in out, out
    assert (tmp_path / "config.toml").is_file(), (
        "a sample config should be dropped when the user has none yet"
    )


def test_setup_flags_missing_tools(monkeypatch, tmp_path, capsys):
    _env(monkeypatch, tmp_path, "none", set())
    rc = setup.cmd_setup(SimpleNamespace(download_model=False))
    out = capsys.readouterr().out
    assert rc == 0
    assert "MISS" in out
    assert "ffmpeg" in out and "ydotool" in out


def test_setup_reports_when_the_daemon_is_not_running(monkeypatch, tmp_path, capsys):
    _env(monkeypatch, tmp_path, "wayland", _satisfied_tools(), daemon_running=False)
    setup.cmd_setup(SimpleNamespace(download_model=False))
    assert "is not running" in capsys.readouterr().out


def test_setup_reports_when_not_in_the_input_group(monkeypatch, tmp_path, capsys):
    _env(monkeypatch, tmp_path, "wayland", _satisfied_tools(), in_input=False)
    setup.cmd_setup(SimpleNamespace(download_model=False))
    out = capsys.readouterr().out
    assert "uinput" in out  # only printed on the not-in-group path
    assert "in the 'input' group" not in out


def test_setup_keeps_an_existing_config_and_hotwords(monkeypatch, tmp_path, capsys):
    _env(monkeypatch, tmp_path, "wayland", _satisfied_tools())
    (tmp_path / "config.toml").write_text("model_name = 'large-v3'\n")
    (tmp_path / "hotwords.txt").write_text("alpha\n")
    setup.cmd_setup(SimpleNamespace(download_model=False))
    out = capsys.readouterr().out
    assert "config present" in out
    assert "hotwords file present" in out
    assert (tmp_path / "config.toml").read_text() == "model_name = 'large-v3'\n"


def test_setup_writes_the_tray_autostart_entry_by_default(
    monkeypatch, tmp_path, capsys
):
    """The tray icon is on by default, so first install (pip/pipx route)
    writes the per-user autostart entry into the temp XDG_CONFIG_HOME."""
    _env(monkeypatch, tmp_path, "wayland", _satisfied_tools())
    setup.cmd_setup(SimpleNamespace(download_model=False))
    out = capsys.readouterr().out
    entry = tmp_path / "autostart" / "type-as-you-speak-tray.desktop"
    assert entry.is_file(), "the default-on tray icon needs its autostart entry"
    assert "Hidden" not in entry.read_text(encoding="utf-8")
    assert "tray icon autostart" in out


def test_setup_hides_the_tray_autostart_when_disabled(monkeypatch, tmp_path, capsys):
    """tray_visible = false must be respected: the entry is hidden
    (Hidden=true), which also shadows any system-wide one a package shipped."""
    _env(monkeypatch, tmp_path, "wayland", _satisfied_tools())
    monkeypatch.setattr(
        setup.system,
        "_config",
        SimpleNamespace(
            load_config=lambda: {"model_name": "small.en", "tray_visible": False},
            user_config_path=lambda: tmp_path / "config.toml",
            DEFAULTS={"model_name": "small.en"},
        ),
    )
    setup.cmd_setup(SimpleNamespace(download_model=False))
    out = capsys.readouterr().out
    entry = tmp_path / "autostart" / "type-as-you-speak-tray.desktop"
    assert "Hidden=true" in entry.read_text(encoding="utf-8")
    assert "tray icon disabled" in out


def test_setup_writes_the_desktop_menu_entry(monkeypatch, tmp_path, capsys):
    """The app menu entry (issue #269) opens the Monitor window and ships
    with its icon under its own theme name — the KDE panel applet installs
    its state icons under the bare app name, and the two must not collide."""
    _env(monkeypatch, tmp_path, "wayland", _satisfied_tools())
    setup.cmd_setup(SimpleNamespace(download_model=False))
    out = capsys.readouterr().out
    entry = tmp_path / "applications" / "type-as-you-speak.desktop"
    assert entry.is_file(), "the menu entry is the way in without the tray icon"
    text = entry.read_text(encoding="utf-8")
    exec_line = next(line for line in text.splitlines() if line.startswith("Exec="))
    assert exec_line.endswith(" monitor"), "the menu opens the Monitor, never dictation"
    assert "Icon=type-as-you-speak-app" in text
    assert "desktop menu entry" in out
    icon = (
        tmp_path
        / "icons"
        / "hicolor"
        / "scalable"
        / "apps"
        / "type-as-you-speak-app.svg"
    )
    assert icon.read_bytes() == (ROOT / "data/icons/type-as-you-speak.svg").read_bytes()


def test_setup_writes_the_desktop_menu_entry_even_with_the_tray_off(
    monkeypatch, tmp_path, capsys
):
    """tray_visible = false hides the tray icon; the menu entry is the way
    in then, so it is written regardless (issue #269)."""
    _env(monkeypatch, tmp_path, "wayland", _satisfied_tools())
    monkeypatch.setattr(
        setup.system,
        "_config",
        SimpleNamespace(
            load_config=lambda: {"model_name": "small.en", "tray_visible": False},
            user_config_path=lambda: tmp_path / "config.toml",
            DEFAULTS={"model_name": "small.en"},
        ),
    )
    setup.cmd_setup(SimpleNamespace(download_model=False))
    out = capsys.readouterr().out
    assert "tray icon disabled" in out
    assert (tmp_path / "applications" / "type-as-you-speak.desktop").is_file()


def test_setup_can_trigger_the_model_download(monkeypatch, tmp_path, capsys):
    _env(monkeypatch, tmp_path, "wayland", _satisfied_tools())
    import type_as_you_speak.model_cache as mc

    called = []
    monkeypatch.setattr(
        mc, "download_command", lambda model, force=False: called.append(model) or 0
    )
    rc = setup.cmd_setup(SimpleNamespace(download_model=True))
    assert rc == 0
    assert called, "download_model=True must request a model download"


# ---- model table, download, sample config -----------------------------------


def test_models_lists_the_table_and_marks_current(monkeypatch, capsys):
    monkeypatch.setattr(
        setup.system,
        "_config",
        SimpleNamespace(load_config=lambda: {"model_name": "small.en"}),
    )
    rc = setup.cmd_models(SimpleNamespace())
    out = capsys.readouterr().out
    assert rc == 0
    assert "small.en" in out and "tiny.en" in out and "large-v3" in out
    assert "(current)" in out


def test_cmd_download_forwards_model_and_force(monkeypatch):
    import type_as_you_speak.model_cache as mc

    calls = []
    monkeypatch.setattr(
        mc,
        "download_command",
        lambda model, force=False: calls.append((model, force)) or 0,
    )
    monkeypatch.setattr(
        setup.system,
        "_config",
        SimpleNamespace(load_config=lambda: {"model_name": "small.en"}),
    )
    rc = setup.cmd_download(SimpleNamespace(model="large-v3", force=True))
    assert rc == 0
    assert calls == [("large-v3", True)]


def test_cmd_download_defaults_to_the_configured_model(monkeypatch):
    import type_as_you_speak.model_cache as mc

    calls = []
    monkeypatch.setattr(
        mc,
        "download_command",
        lambda model, force=False: calls.append((model, force)) or 0,
    )
    monkeypatch.setattr(
        setup.system,
        "_config",
        SimpleNamespace(load_config=lambda: {"model_name": "small.en"}),
    )
    setup.cmd_download(SimpleNamespace(model=None, force=False))
    assert calls == [("small.en", False)]


def test_sample_config_text_serializes_the_defaults(monkeypatch):
    monkeypatch.setattr(
        setup.system,
        "_config",
        SimpleNamespace(
            DEFAULTS={
                "model_name": "small.en",
                "strict_offline": False,
                "hallucination_tails": ["blah", "noise"],
            }
        ),
    )
    text = setup._sample_config_text()
    assert "model_name = 'small.en'" in text
    assert "strict_offline = false" in text
    assert "hallucination_tails = [" in text
    assert "'blah'" in text and "'noise'" in text
