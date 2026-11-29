import os
import socket as _socket
import sys

import pytest

from type_as_you_speak import cli


@pytest.fixture
def no_daemon(monkeypatch):
    """_prepare_env must not spawn a real ydotoold in tests."""
    monkeypatch.setattr(cli, "_ensure_ydotool_daemon", lambda: None)


# ---- _detect_wayland_display ---------------------------------------------------

def test_detect_wayland_display_finds_live_socket(tmp_path):
    listener = _socket.socket(_socket.AF_UNIX)
    listener.bind(str(tmp_path / "wayland-0"))
    listener.close()
    (tmp_path / "wayland-1").write_text("a regular file, not a socket")
    assert cli._detect_wayland_display(str(tmp_path)) == "wayland-0"


def test_detect_wayland_display_none_when_absent(tmp_path):
    assert cli._detect_wayland_display(str(tmp_path)) is None
    assert cli._detect_wayland_display("/nonexistent/runtime/dir") is None


# ---- _prepare_env (stripped-launcher hardening) --------------------------------

def test_prepare_env_detects_wayland_when_unset(no_daemon, monkeypatch, tmp_path):
    listener = _socket.socket(_socket.AF_UNIX)
    listener.bind(str(tmp_path / "wayland-0"))
    listener.close()
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    cli._prepare_env()
    assert os.environ["WAYLAND_DISPLAY"] == "wayland-0"


def test_prepare_env_keeps_existing_wayland_display(no_daemon, monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    monkeypatch.setenv("WAYLAND_DISPLAY", "wayland-9")
    cli._prepare_env()
    assert os.environ["WAYLAND_DISPLAY"] == "wayland-9"


def test_prepare_env_adds_missing_standard_dirs(no_daemon, monkeypatch):
    monkeypatch.setenv("PATH", "/opt/project/bin")
    cli._prepare_env()
    parts = os.environ["PATH"].split(os.pathsep)
    assert "/opt/project/bin" in parts          # existing entries preserved
    assert "/usr/bin" in parts and "/usr/sbin" in parts


def test_prepare_env_recovers_absent_path(no_daemon, monkeypatch):
    monkeypatch.delenv("PATH", raising=False)
    cli._prepare_env()
    assert "/usr/bin" in os.environ["PATH"].split(os.pathsep)


# ---- _toggle_command (keybind text) ---------------------------------------------

def test_toggle_command_uses_tays_override(monkeypatch):
    monkeypatch.setenv("TAYS", "/opt/custom/tays")
    assert cli._toggle_command() == "/opt/custom/tays toggle"


def test_toggle_command_prefers_path_lookup(monkeypatch):
    monkeypatch.delenv("TAYS", raising=False)
    monkeypatch.setattr(cli.shutil, "which", lambda name: "/usr/local/bin/tays")
    assert cli._toggle_command() == "/usr/local/bin/tays toggle"


def test_toggle_command_falls_back_to_install_default(monkeypatch):
    monkeypatch.delenv("TAYS", raising=False)
    monkeypatch.setattr(cli.shutil, "which", lambda name: None)
    monkeypatch.setenv("HOME", "/home/tester")
    assert cli._toggle_command() == "/home/tester/.local/bin/tays toggle"


def test_toggle_command_never_returns_retired_wrappers(monkeypatch, tmp_path):
    wrapper = tmp_path / "dictate.sh"
    wrapper.write_text("#!/bin/sh\n")
    wrapper.chmod(0o755)
    monkeypatch.delenv("TAYS", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(cli.shutil, "which", lambda name: None)
    result = cli._toggle_command()
    assert "dictate.sh" not in result
    assert "tays-toggle.sh" not in result


# ---- platform gate ---------------------------------------------------------------

@pytest.mark.parametrize("platform", ["darwin", "win32"])
def test_linux_commands_fail_clearly_on_other_platforms(monkeypatch, capsys, platform):
    monkeypatch.setattr(
        cli,
        "_prepare_env",
        lambda: pytest.fail("Unsupported platforms must not prepare a Linux session"),
    )
    monkeypatch.setattr(sys, "platform", platform)
    assert cli.main(["start"]) == 2
    assert "Linux" in capsys.readouterr().err
