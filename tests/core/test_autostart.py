"""Provenance disclosure (#581): when the stable launcher resolves into a
different environment than the invoking interpreter, writers must say so
instead of silently wiring entries for the other install.

Also: desktop-entry safety branches (#583) — the newline guard, icon
best-effort, and the icon-cache refresh that must never raise."""

import subprocess
from pathlib import Path

import pytest

from type_as_you_speak import autostart


def _home(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    return tmp_path


def _link(tmp_path: Path, target: Path) -> Path:
    stable = tmp_path / ".local" / "bin" / "tays"
    stable.parent.mkdir(parents=True)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    target.chmod(0o755)
    stable.symlink_to(target)
    return stable


def test_launcher_state_reports_missing_and_present(monkeypatch, tmp_path):
    # #619: setup and doctor both read this one state.
    _home(monkeypatch, tmp_path)
    monkeypatch.setattr(autostart.shutil, "which", lambda exe: None)
    assert autostart.launcher_state() == {"stable": None, "on_path": False}
    target = tmp_path / "snapshot" / "bin" / "tays"
    _link(tmp_path, target)
    monkeypatch.setattr(autostart.shutil, "which", lambda exe: "/usr/bin/tays")
    state = autostart.launcher_state()
    assert state["stable"] == str(tmp_path / ".local" / "bin" / "tays")
    assert state["on_path"] is True


def test_no_notice_without_a_stable_launcher(monkeypatch, tmp_path):
    _home(monkeypatch, tmp_path)
    assert autostart.provenance_notice("/opt/venv/bin/python") is None


def test_no_notice_when_the_stable_launcher_is_the_invoking_environment(
    monkeypatch, tmp_path
):
    _home(monkeypatch, tmp_path)
    target = tmp_path / "checkout" / ".venv" / "bin" / "tays"
    _link(tmp_path, target)
    assert (
        autostart.provenance_notice(
            str(tmp_path / "checkout" / ".venv" / "bin" / "python")
        )
        is None
    )


def test_notice_names_both_installs_when_they_differ(monkeypatch, tmp_path):
    _home(monkeypatch, tmp_path)
    target = tmp_path / "snapshot" / "bin" / "tays"
    _link(tmp_path, target)
    invoking = tmp_path / "checkout" / ".venv" / "bin" / "python"
    notice = autostart.provenance_notice(str(invoking))
    assert notice is not None
    assert str(target) in notice
    assert str(invoking) in notice


def test_notice_for_a_plain_file_stable_launcher(monkeypatch, tmp_path):
    # A copied (non-symlink) launcher never resolves into the invoking
    # environment, so the disclosure still fires.
    _home(monkeypatch, tmp_path)
    stable = tmp_path / ".local" / "bin" / "tays"
    stable.parent.mkdir(parents=True)
    stable.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    stable.chmod(0o755)
    assert autostart.provenance_notice("/opt/venv/bin/python") is not None


def test_notice_ignores_a_missing_executable(monkeypatch, tmp_path):
    _home(monkeypatch, tmp_path)
    target = tmp_path / "snapshot" / "bin" / "tays"
    _link(tmp_path, target)
    # A non-existent invoking path must not crash the disclosure.
    assert autostart.provenance_notice("/no/such/python") is not None


def test_exec_arg_refuses_a_line_break():
    with pytest.raises(ValueError, match="line break"):
        autostart._exec_arg("/opt/tays\nrm -rf ~")


def test_install_app_icon_returns_none_when_the_source_is_missing(
    monkeypatch, tmp_path
):
    monkeypatch.setattr(autostart, "__file__", str(tmp_path / "autostart.py"))
    assert autostart._install_app_icon() is None


def test_install_app_icon_returns_none_when_the_publish_fails(monkeypatch, tmp_path):
    icons = tmp_path / "icons"
    icons.mkdir()
    (icons / "type-as-you-speak.svg").write_bytes(b"<svg/>")
    monkeypatch.setattr(autostart, "__file__", str(tmp_path / "autostart.py"))
    monkeypatch.setattr(autostart, "app_icon_path", lambda: tmp_path / "icon.svg")

    def boom(path, data):
        raise OSError("read-only theme dir")

    monkeypatch.setattr(autostart, "_publish", boom)
    assert autostart._install_app_icon() is None


def test_refresh_icon_cache_swallows_launch_errors(monkeypatch):
    monkeypatch.setattr(
        autostart.shutil, "which", lambda name: "/usr/bin/gtk-update-icon-cache"
    )

    def boom(argv, **kwargs):
        raise OSError("no updater")

    monkeypatch.setattr(subprocess, "run", boom)
    autostart._refresh_icon_cache(Path("/tmp/theme"))  # must not raise


def test_refresh_icon_cache_swallows_timeouts(monkeypatch):
    monkeypatch.setattr(
        autostart.shutil, "which", lambda name: "/usr/bin/gtk-update-icon-cache"
    )

    def boom(argv, **kwargs):
        raise subprocess.TimeoutExpired("gtk-update-icon-cache", 30)

    monkeypatch.setattr(subprocess, "run", boom)
    autostart._refresh_icon_cache(Path("/tmp/theme"))  # must not raise


def test_refresh_icon_cache_does_nothing_without_an_updater(monkeypatch):
    monkeypatch.setattr(autostart.shutil, "which", lambda name: None)
    autostart._refresh_icon_cache(Path("/tmp/theme"))  # no subprocess at all
