"""Desktop add-on installation (#633): DE detection and the KDE/GNOME
installers. Everything lands under a temporary XDG data home; the
``gnome-extensions`` subprocess is a fake."""

from types import SimpleNamespace

import pytest

from type_as_you_speak import addons


def _which(*present):
    return lambda name: ("/usr/bin/" + name) if name in present else None


# ---- detection ------------------------------------------------------------


@pytest.mark.parametrize(
    "env,want",
    [
        ({"XDG_CURRENT_DESKTOP": "KDE"}, "kde"),
        ({"XDG_CURRENT_DESKTOP": "ubuntu:GNOME"}, "gnome"),
        ({"XDG_CURRENT_DESKTOP": "GNOME:GNOME on Xorg"}, "gnome"),
        ({"XDG_SESSION_DESKTOP": "plasma"}, "kde"),
        ({"XDG_CURRENT_DESKTOP": "XFCE"}, None),
        ({}, None),
    ],
)
def test_detect_desktop_from_environment(env, want):
    assert addons.detect_desktop(env=env, which=_which()) == want


def test_detect_desktop_falls_back_to_binaries():
    assert addons.detect_desktop(env={}, which=_which("plasmashell")) == "kde"
    assert addons.detect_desktop(env={}, which=_which("kpackagetool")) == "kde"
    assert addons.detect_desktop(env={}, which=_which("gnome-extensions")) == "gnome"


def test_detect_desktop_environment_beats_binaries():
    env = {"XDG_CURRENT_DESKTOP": "GNOME"}
    assert addons.detect_desktop(env=env, which=_which("plasmashell")) == "gnome"


# ---- the active panel surface (#1207) ---------------------------------------


def test_active_panel_addon_gnome_when_the_shell_has_it_enabled(tmp_path, monkeypatch):
    (tmp_path / "gnome-shell" / "extensions" / "tays@iller7-github").mkdir(parents=True)
    monkeypatch.setattr(
        addons.subprocess,
        "run",
        lambda argv, **kw: SimpleNamespace(
            returncode=0, stdout="tays@iller7-github\nother.ext\n", stderr=""
        ),
    )
    assert (
        addons.active_panel_addon(which=_which("gnome-extensions"), data_home=tmp_path)
        == "gnome"
    )


def test_active_panel_addon_gnome_not_enabled_is_none(tmp_path, monkeypatch):
    (tmp_path / "gnome-shell" / "extensions" / "tays@iller7-github").mkdir(parents=True)
    monkeypatch.setattr(
        addons.subprocess,
        "run",
        lambda argv, **kw: SimpleNamespace(
            returncode=0, stdout="other.ext\n", stderr=""
        ),
    )
    assert (
        addons.active_panel_addon(which=_which("gnome-extensions"), data_home=tmp_path)
        is None
    )


def test_active_panel_addon_gnome_dir_without_tooling_is_the_surface(tmp_path):
    (tmp_path / "gnome-shell" / "extensions" / "tays@iller7-github").mkdir(parents=True)
    assert addons.active_panel_addon(which=_which(), data_home=tmp_path) == "gnome"


def test_active_panel_addon_kde_when_the_panel_references_it(tmp_path, monkeypatch):
    data = tmp_path / "data"
    cfg = tmp_path / "config"
    (data / "plasma" / "plasmoids" / "org.iller7.tays").mkdir(parents=True)
    cfg.mkdir()
    (cfg / "plasma-org.kde.plasma.desktop-appletsrc").write_text(
        "[Containment][1]\nplugin=org.iller7.tays\n"
    )
    monkeypatch.setenv("XDG_CONFIG_HOME", str(cfg))
    assert addons.active_panel_addon(which=_which(), data_home=data) == "kde"


def test_active_panel_addon_none_when_nothing_is_placed(tmp_path):
    assert addons.active_panel_addon(which=_which(), data_home=tmp_path) is None


# ---- KDE install ----------------------------------------------------------


def test_install_kde_copies_the_applet_and_its_icons(tmp_path):
    result = addons.install_kde(tmp_path)
    dest = tmp_path / "plasma" / "plasmoids" / "org.iller7.tays"
    assert result.desktop == "kde"
    assert (dest / "metadata.json").is_file()
    assert (dest / "contents" / "ui" / "main.qml").is_file()
    for name in ("type-as-you-speak-idle.svg", "type-as-you-speak-active.svg"):
        assert (tmp_path / "icons" / "hicolor" / "scalable" / "apps" / name).is_file()
    assert result.enabled is None
    assert "Add Widgets" in result.note


def test_install_kde_refuses_a_foreign_destination(tmp_path):
    dest = tmp_path / "plasma" / "plasmoids" / "org.iller7.tays"
    dest.mkdir(parents=True)
    (dest / "README").write_text("not ours")
    with pytest.raises(ValueError, match="unexpected existing path"):
        addons.install_kde(tmp_path)


# ---- GNOME install --------------------------------------------------------


def _fake_run(calls, returncode=0, stdout="", stderr=""):
    def run(argv, **_kwargs):
        calls.append(argv)
        return SimpleNamespace(returncode=returncode, stdout=stdout, stderr=stderr)

    return run


def test_install_gnome_copies_and_enables(tmp_path):
    calls = []
    result = addons.install_gnome(
        tmp_path, run=_fake_run(calls), which=_which("gnome-extensions")
    )
    dest = tmp_path / "gnome-shell" / "extensions" / "tays@iller7-github"
    assert (dest / "metadata.json").is_file()
    assert (dest / "extension.js").is_file()
    assert result.enabled is True
    assert calls == [["gnome-extensions", "enable", "tays@iller7-github"]]
    assert result.note is None


def test_install_gnome_without_the_shell_tooling_copies_only(tmp_path):
    calls = []
    result = addons.install_gnome(tmp_path, run=_fake_run(calls), which=_which())
    assert (tmp_path / "gnome-shell" / "extensions" / "tays@iller7-github").is_dir()
    assert result.enabled is None
    assert calls == []
    assert "gnome-extensions enable" in result.note


def test_install_gnome_failed_enable_says_so(tmp_path):
    result = addons.install_gnome(
        tmp_path,
        run=_fake_run([], returncode=1),
        which=_which("gnome-extensions"),
    )
    assert result.enabled is False
    assert "not enabled" in result.note


def test_install_gnome_enable_failure_that_needs_a_relogin_says_so(tmp_path):
    """#1152: the shell scans extension directories only at login, so a
    directory placed mid-session is unknown to it and the enable fails
    with "does not exist". The note must say the extension takes effect
    at the next login — not hand a command that cannot succeed now."""
    result = addons.install_gnome(
        tmp_path,
        run=_fake_run([], returncode=1, stderr="Extension does not exist"),
        which=_which("gnome-extensions"),
    )
    assert result.enabled is False
    assert "takes effect at your next login" in result.note
    assert "gnome-extensions enable tays@iller7-github" in result.note


# ---- dispatch and main ----------------------------------------------------


def test_install_for_dispatches_and_rejects_unknown(tmp_path):
    assert addons.install_for("kde", tmp_path).desktop == "kde"
    with pytest.raises(ValueError, match="unknown desktop"):
        addons.install_for("sway", tmp_path)


def test_main_forces_a_desktop(monkeypatch):
    installed = []

    def fake_install(desktop, *args):
        installed.append(desktop)
        return addons.AddonResult(desktop)

    monkeypatch.setattr(addons, "install_for", fake_install)
    assert addons.main(["--kde"]) == 0
    assert installed == ["kde"]


def test_main_auto_detects(monkeypatch):
    seen = []
    monkeypatch.setattr(addons, "detect_desktop", lambda *a, **k: "gnome")

    def fake_install(desktop, *args):
        seen.append(desktop)
        return addons.AddonResult(desktop)

    monkeypatch.setattr(addons, "install_for", fake_install)
    assert addons.main([]) == 0
    assert seen == ["gnome"]


def test_main_no_desktop_is_a_skip(monkeypatch, capsys):
    monkeypatch.setattr(addons, "detect_desktop", lambda *a, **k: None)
    monkeypatch.setattr(
        addons, "install_for", lambda *a, **k: pytest.fail("must not install")
    )
    assert addons.main([]) == 0
    assert "skipping" in capsys.readouterr().out


def test_module_entry_point_installs(tmp_path):
    # `python -m type_as_you_speak.addons` is the install.sh delegation
    # path — it must actually run main(), not just define it.
    import os
    import subprocess
    import sys

    env = {
        **os.environ,
        "HOME": str(tmp_path),
        "XDG_DATA_HOME": str(tmp_path / "data"),
    }
    result = subprocess.run(
        [sys.executable, "-m", "type_as_you_speak.addons", "--gnome"],
        capture_output=True,
        text=True,
        env=env,
        timeout=30,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert (
        tmp_path
        / "data"
        / "gnome-shell"
        / "extensions"
        / "tays@iller7-github"
        / "metadata.json"
    ).is_file()
