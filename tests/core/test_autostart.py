"""Provenance disclosure (#581): when the stable launcher resolves into a
different environment than the invoking interpreter, writers must say so
instead of silently wiring entries for the other install.

Also: desktop-entry safety branches (#583) — the newline guard, icon
best-effort, and the icon-cache refresh that must never raise.

And the #585 deference: a distro package's system entries own the desktop
presence; the per-user writers skip instead of shadowing them."""

import subprocess
import sys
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


def test_no_notice_when_a_venv_python_symlinks_to_its_base(monkeypatch, tmp_path):
    # #1000: uv/pipx/venv interpreters are symlinks to the base interpreter,
    # so realpath(sys.executable) escapes the venv to the base. The launcher
    # and the invoking interpreter are the SAME install here (both inside the
    # venv), so no disclosure — comparing realpath'd bin dirs misreads the
    # escape as a cross-install mismatch.
    _home(monkeypatch, tmp_path)
    base_bin = tmp_path / "uv-python" / "bin"
    base_bin.mkdir(parents=True)
    base_python = base_bin / "python3.14"
    base_python.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    base_python.chmod(0o755)
    venv_bin = tmp_path / "checkout" / ".venv" / "bin"
    _link(tmp_path, venv_bin / "tays")
    venv_python = venv_bin / "python"
    venv_python.symlink_to(base_python)
    assert autostart.provenance_notice(str(venv_python)) is None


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


def test_install_status_icons_copies_the_pair_into_the_theme(monkeypatch, tmp_path):
    # #1146: the tray's themed icons resolve through the same theme location
    # the app icon and the KDE applet's pair use — one home, one pair.
    _home(monkeypatch, tmp_path)
    icons = tmp_path / "icons"
    icons.mkdir()
    for name in autostart.STATUS_ICON_NAMES:
        (icons / name).write_bytes(b"<svg/>")
    monkeypatch.setattr(autostart, "__file__", str(tmp_path / "autostart.py"))
    monkeypatch.setattr(autostart, "_refresh_icon_cache", lambda theme: None)
    installed = autostart.install_status_icons()
    theme = autostart.status_icon_path(autostart.STATUS_ICON_NAMES[0]).parent
    assert [p.name for p in installed] == list(autostart.STATUS_ICON_NAMES)
    for path in installed:
        assert path.parent == theme
        assert path.read_bytes() == b"<svg/>"


def test_install_status_icons_installs_what_exists(monkeypatch, tmp_path):
    _home(monkeypatch, tmp_path)
    icons = tmp_path / "icons"
    icons.mkdir()
    (icons / "type-as-you-speak-idle.svg").write_bytes(b"<svg/>")
    # The active SVG is missing: only the idle copy lands, no exception.
    monkeypatch.setattr(autostart, "__file__", str(tmp_path / "autostart.py"))
    monkeypatch.setattr(autostart, "_refresh_icon_cache", lambda theme: None)
    installed = autostart.install_status_icons()
    assert [p.name for p in installed] == ["type-as-you-speak-idle.svg"]


def test_install_status_icons_swallows_a_publish_failure(monkeypatch, tmp_path):
    _home(monkeypatch, tmp_path)
    icons = tmp_path / "icons"
    icons.mkdir()
    for name in autostart.STATUS_ICON_NAMES:
        (icons / name).write_bytes(b"<svg/>")
    monkeypatch.setattr(autostart, "__file__", str(tmp_path / "autostart.py"))

    def boom(path, data):
        raise OSError("read-only theme dir")

    monkeypatch.setattr(autostart, "_publish", boom)
    assert autostart.install_status_icons() == []


def test_write_login_entries_installs_the_status_pair(monkeypatch, tmp_path):
    # The tray's own writer lands the pair on every route, even when a
    # system entry owns the menu — the tray still runs and resolves its
    # icon through the theme.
    _home(monkeypatch, tmp_path)
    icons = tmp_path / "icons"
    icons.mkdir()
    for name in autostart.STATUS_ICON_NAMES:
        (icons / name).write_bytes(b"<svg/>")
    monkeypatch.setattr(autostart, "__file__", str(tmp_path / "autostart.py"))
    monkeypatch.setattr(autostart, "_refresh_icon_cache", lambda theme: None)
    autostart.write_login_entries()
    theme = autostart.status_icon_path(autostart.STATUS_ICON_NAMES[0]).parent
    assert (theme / "type-as-you-speak-idle.svg").is_file()
    assert (theme / "type-as-you-speak-active.svg").is_file()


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


# ---- #585: deference to a distro package's system entries -------------------


def _system_dirs(monkeypatch, tmp_path):
    """Hermetic system-side desktop state: an empty system autostart dir and
    an empty XDG_DATA_DIRS, so no test ever depends on the machine it runs
    on (a package may or may not be installed there)."""
    autostart_dir = tmp_path / "etc" / "xdg" / "autostart"
    autostart_dir.mkdir(parents=True)
    monkeypatch.setattr(autostart, "_system_autostart_dir", lambda: autostart_dir)
    data_dir = tmp_path / "xdg-data"
    data_dir.mkdir()
    monkeypatch.setenv("XDG_DATA_DIRS", str(data_dir))
    return autostart_dir, data_dir


def test_enable_defers_to_a_system_entry(monkeypatch, tmp_path):
    _home(monkeypatch, tmp_path)
    autostart_dir, _ = _system_dirs(monkeypatch, tmp_path)
    (autostart_dir / f"{autostart.APP_ID}.desktop").write_text("[Desktop Entry]\n")
    assert autostart.enable(sys.executable) is None
    assert not autostart.entry_path().exists()


def test_enable_writes_when_no_system_entry_exists(monkeypatch, tmp_path):
    _home(monkeypatch, tmp_path)
    _system_dirs(monkeypatch, tmp_path)
    entry = autostart.enable(sys.executable)
    assert entry is not None and entry.is_file()


def test_disable_still_writes_the_opt_out_over_a_system_entry(monkeypatch, tmp_path):
    """The user-side ``Hidden=true`` entry is the freedesktop opt-out over a
    package's system entry: #585 skips the entries setup would create, not
    the user's explicit off switch."""
    _home(monkeypatch, tmp_path)
    autostart_dir, _ = _system_dirs(monkeypatch, tmp_path)
    (autostart_dir / f"{autostart.APP_ID}.desktop").write_text("[Desktop Entry]\n")
    entry = autostart.disable(sys.executable)
    assert entry == autostart.entry_path()
    assert "Hidden=true" in entry.read_text(encoding="utf-8")


def test_app_entry_defers_to_a_system_menu_entry(monkeypatch, tmp_path):
    _home(monkeypatch, tmp_path)
    _, data_dir = _system_dirs(monkeypatch, tmp_path)
    applications = data_dir / "applications"
    applications.mkdir()
    (applications / f"{autostart.APP_ENTRY_ID}.desktop").write_text("[Desktop Entry]\n")
    assert autostart.install_app_entry() == (None, None)
    assert not autostart.app_entry_path().exists()
    assert not autostart.app_icon_path().exists()


def test_app_entry_writes_when_no_system_entry_exists(monkeypatch, tmp_path):
    _home(monkeypatch, tmp_path)
    _system_dirs(monkeypatch, tmp_path)
    entry, icon = autostart.install_app_entry()
    assert entry is not None and entry.is_file()


def test_write_login_entries_defers_both_surfaces(monkeypatch, tmp_path):
    _home(monkeypatch, tmp_path)
    autostart_dir, data_dir = _system_dirs(monkeypatch, tmp_path)
    (autostart_dir / f"{autostart.APP_ID}.desktop").write_text("[Desktop Entry]\n")
    applications = data_dir / "applications"
    applications.mkdir()
    (applications / f"{autostart.APP_ENTRY_ID}.desktop").write_text("[Desktop Entry]\n")
    tray, menu, icon, hidden = autostart.write_login_entries()
    assert (tray, menu, icon) == (None, None, None)


def test_write_login_entries_resolves_the_launcher(monkeypatch, tmp_path):
    """#898: the module docstring promises every writer resolves through the
    stable ``~/.local/bin/tays`` link when one exists and is executable, and
    otherwise preserves the native import path — write_login_entries
    hardcoded the stable path, so on a machine without the link it wrote a
    dead autostart entry. The in-product paths were safe (install.sh
    creates and verifies the link first); the exposed caller was
    ``python -m type_as_you_speak.autostart``."""
    _home(monkeypatch, tmp_path)
    _system_dirs(monkeypatch, tmp_path)
    # A fake interpreter with no launcher beside it: resolution has nowhere
    # to go but the native import path.
    fake_python = tmp_path / "venv" / "bin" / "python"
    fake_python.parent.mkdir(parents=True)
    fake_python.write_text("", encoding="utf-8")
    monkeypatch.setattr(autostart.sys, "executable", str(fake_python))

    stable = tmp_path / ".local" / "bin" / "tays"
    tray, menu, _icon, _hidden = autostart.write_login_entries()
    tray_text = tray.read_text(encoding="utf-8")
    menu_text = menu.read_text(encoding="utf-8")
    # Without the link: the native import path, never the dead stable path.
    assert str(stable) not in tray_text
    assert f'"{fake_python}" -m type_as_you_speak tray --detach' in tray_text
    assert f'"{fake_python}" -m type_as_you_speak monitor' in menu_text

    # With the link: the stable path, as every other writer resolves it.
    stable_path = _link(tmp_path, tmp_path / "real-tays")
    tray2, menu2, _icon2, _hidden2 = autostart.write_login_entries()
    tray_text2 = tray2.read_text(encoding="utf-8")
    assert f'"{stable_path}" tray --detach' in tray_text2
    assert f'"{stable_path}" monitor' in menu2.read_text(encoding="utf-8")
