"""Desktop-entry safety branches (#583): the newline guard, icon
best-effort, and the icon-cache refresh that must never raise."""

import subprocess
from pathlib import Path

import pytest

from type_as_you_speak import autostart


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
