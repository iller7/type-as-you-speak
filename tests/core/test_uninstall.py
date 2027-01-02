"""``tays uninstall``: route detection, the consent flow, decline = no
change and the live-session guard (issue #555).

Every test runs inside a synthetic HOME with isolated XDG bases — the
command may only ever see the fake tree it built itself, never the real
user directory. The consent pattern is input_setup's: the plan is printed
before it runs, declining leaves the system exactly as it was, and the
steps the app does not own are printed as commands and never executed.
"""

from pathlib import Path
from types import SimpleNamespace

import pytest

from type_as_you_speak import cli, uninstall


@pytest.fixture
def home(monkeypatch, tmp_path):
    """A synthetic HOME the command sees exclusively: no TAYS_HOME, no XDG
    overrides (the defaults all land under the fake home), no live session,
    and an interactive stdin the tests drive with queued answers."""
    fake_home = tmp_path / "home"
    (fake_home / ".local" / "share").mkdir(parents=True)
    (fake_home / ".config").mkdir()
    monkeypatch.setenv("HOME", str(fake_home))
    for var in ("TAYS_HOME", "XDG_DATA_HOME", "XDG_CONFIG_HOME", "XDG_STATE_HOME"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setattr(uninstall.sys, "stdin", SimpleNamespace(isatty=lambda: True))
    monkeypatch.setattr(uninstall.system, "_is_running", lambda: (False, None))
    # The running code's own install path: a fake checkout, so detection
    # never discloses the real repository the tests run from.
    checkout = tmp_path / "checkout"
    checkout.mkdir()
    (checkout / "pyproject.toml").write_text('[project]\nname = "tays"\n')
    monkeypatch.setattr(
        uninstall.wiring, "installation_path", lambda *args: str(checkout)
    )
    return fake_home


def _install_tree(home: Path) -> Path:
    """The snapshot install tree install.sh would have built."""
    root = home / ".local" / "share" / "type-as-you-speak"
    (root / "environments" / "source-x" / "bin").mkdir(parents=True, exist_ok=True)
    (root / "tays").write_text("#!/bin/sh\n")
    (root / "environments" / "source-x" / "bin" / "python").write_text("")
    return root


def _path_link(home: Path) -> Path:
    link = home / ".local" / "bin" / "tays"
    link.parent.mkdir(parents=True, exist_ok=True)
    link.symlink_to(_install_tree(home) / "tays")
    return link


def _desktop_footprint(home: Path) -> dict:
    """The entries, icons and staged docs the installer places outside the
    tree — every one of them app-owned."""
    data = home / ".local" / "share"
    paths = {
        "autostart": home / ".config" / "autostart" / "type-as-you-speak-tray.desktop",
        "app_entry": data / "applications" / "type-as-you-speak.desktop",
        "icon": data
        / "icons"
        / "hicolor"
        / "scalable"
        / "apps"
        / "type-as-you-speak.svg",
        "man": data / "man" / "man1" / "tays.1",
    }
    for path in paths.values():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("x\n")
    return paths


def _wiring(home: Path) -> Path:
    state_file = home / ".local" / "state" / "type-as-you-speak" / "wiring.json"
    state_file.parent.mkdir(parents=True, exist_ok=True)
    state_file.write_text('{"checkout": "/some/checkout"}')
    return state_file


def _answers(monkeypatch, *words):
    """Queue the interactive answers; a stray extra prompt fails the test."""
    queued = iter(words)
    monkeypatch.setattr("builtins.input", lambda prompt="": next(queued))


# ---- the command surface ------------------------------------------------------


def test_uninstall_is_listed_in_the_command_surface():
    names = [name for name, _summary, _command in cli.iter_subcommands()]
    assert "uninstall" in names


def test_the_parser_registers_uninstall_with_its_command():
    args = cli.build_parser().parse_args(["uninstall"])
    assert args.cmd == "uninstall"
    assert args.func is cli.cmd_uninstall


# ---- route detection ----------------------------------------------------------


def test_detects_the_snapshot_tree_and_its_footprint(home):
    tree = _install_tree(home)
    link = _path_link(home)
    footprint = _desktop_footprint(home)
    state = uninstall.detect()
    assert state.managed_root == tree
    assert state.path_link == link
    assert state.autostart_entry == footprint["autostart"]
    assert state.app_entry == footprint["app_entry"]
    assert state.icons == [footprint["icon"]]
    assert state.man_page == footprint["man"]
    assert state.wiring is None
    assert state.session_pid is None


def test_detects_and_removes_the_qt_caches_under_both_names(home):
    """#1151: the app's Qt caches — the current and the legacy name — are
    app-owned and regenerate on the next launch, so the plan removes them
    rather than leaving them silent. Detection covers whichever exist."""
    cache = home / ".cache"
    current = cache / "type-as-you-speak"
    legacy = cache / "tays"
    (current / "qtshadercache-1").mkdir(parents=True)
    (legacy / "qmlcache").mkdir(parents=True)
    state = uninstall.detect()
    assert state.caches == [current, legacy]
    steps, _guidance = uninstall.build_plan(state, keep_history=None)
    cache_step = next(
        step for step in steps if step.what == "remove the app's Qt caches"
    )
    assert cache_step.target == f"{current}, {legacy}"
    cache_step.apply()
    assert not current.exists()
    assert not legacy.exists()


def test_the_cache_detection_takes_whichever_names_exist(home):
    """#1151: only the cache directories that exist are detected — a box
    that never ran under the legacy name has no legacy cache to remove."""
    legacy = home / ".cache" / "tays"
    (legacy / "qmlcache").mkdir(parents=True)
    state = uninstall.detect()
    assert state.caches == [legacy]


def test_detects_source_first_wiring(home):
    state_file = _wiring(home)
    state = uninstall.detect()
    assert state.wiring == {"checkout": "/some/checkout"}
    steps, _guidance = uninstall.build_plan(state, keep_history=None)
    assert any(step.target == str(state_file) for step in steps)


def test_removing_the_path_link_discloses_the_dictation_key_binding(home):
    # Issue #566: a binding made from the command `tays keybind` printed
    # names the launcher the plan removes — the guidance must say so, or
    # the dictation key dies silently after the uninstall.
    _install_tree(home)
    _path_link(home)
    state = uninstall.detect()
    _steps, guidance = uninstall.build_plan(state, keep_history=None)
    assert any("dictation-key binding" in item.what for item in guidance)


def test_pipx_owns_the_link_so_no_binding_disclosure_is_owed(home):
    # The pipx route leaves the link to pipx itself: the uninstall never
    # removes it, so it owes no orphan-binding warning.
    venv = home / ".local" / "share" / "pipx" / "venvs" / "type-as-you-speak"
    venv.mkdir(parents=True)
    link = home / ".local" / "bin" / "tays"
    link.parent.mkdir(parents=True)
    link.symlink_to(venv / "bin" / "tays")
    state = uninstall.detect()
    assert state.path_link_pipx is True
    _steps, guidance = uninstall.build_plan(state, keep_history=None)
    assert not any("dictation-key binding" in item.what for item in guidance)


def test_detects_pipx_and_leaves_the_link_to_it(home):
    venv = home / ".local" / "share" / "pipx" / "venvs" / "type-as-you-speak"
    venv.mkdir(parents=True)
    link = home / ".local" / "bin" / "tays"
    link.parent.mkdir(parents=True)
    link.symlink_to(venv / "bin" / "tays")
    state = uninstall.detect()
    assert state.pipx_venv == venv
    assert state.path_link_pipx is True
    steps, guidance = uninstall.build_plan(state, keep_history=None)
    # The app does not remove pipx's link — pipx owns it.
    assert not any(step.target == str(link) for step in steps)
    assert any("pipx uninstall tays" in item.commands for item in guidance)


def test_detects_a_distro_package_install(home, monkeypatch):
    monkeypatch.setattr(uninstall.sys, "prefix", "/usr")
    monkeypatch.setattr(
        uninstall.shutil,
        "which",
        lambda name: "/usr/bin/dnf" if name == "dnf" else None,
    )
    state = uninstall.detect()
    assert state.native_package is True
    _steps, guidance = uninstall.build_plan(state, keep_history=None)
    assert any(
        item.commands == ["sudo dnf remove type-as-you-speak"] for item in guidance
    )


def test_a_pure_checkout_owns_nothing(home, capsys):
    # No tree, no wiring, no link, no entries: the command must say so
    # honestly instead of pretending there is something to remove.
    result = uninstall.uninstall()
    out = capsys.readouterr().out
    assert result == 0
    assert "nothing installed that this command owns" in out
    assert "your own code" in out


# ---- the running tray icon (#1205) -------------------------------------------


def _tray_pid_file(home: Path, pid: int) -> Path:
    path = home / ".local" / "state" / "type-as-you-speak" / "tray.pid"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"{pid}\n")
    return path


def test_a_running_tray_is_detected_and_stopped_by_the_plan(home, monkeypatch):
    """#1205: the uninstaller removed the tray's autostart entry and theme
    icons but never stopped the process — its icon and its tray
    registration outlived the removal. Detection now reports the running
    tray and the plan stops it before the icons go."""
    import os

    _install_tree(home)
    _desktop_footprint(home)
    _tray_pid_file(home, os.getpid())
    state = uninstall.detect()
    assert state.tray_pid == os.getpid()
    stopped = []
    monkeypatch.setattr(uninstall.lifecycle, "stop_tray", lambda: stopped.append(True))
    steps, _guidance = uninstall.build_plan(state, keep_history=None)
    tray_step = next(
        step for step in steps if step.what == "stop the running tray icon"
    )
    icon_step = next(
        step for step in steps if step.what == "remove the installed icons"
    )
    assert steps.index(tray_step) < steps.index(icon_step)
    tray_step.apply()
    assert stopped == [True]


def test_a_stopped_tray_owes_no_stop_step(home):
    """No tray.pid: the plan owes no stop step — the tray is already gone."""
    _install_tree(home)
    _desktop_footprint(home)
    state = uninstall.detect()
    assert state.tray_pid is None
    steps, _guidance = uninstall.build_plan(state, keep_history=None)
    assert not any(step.what == "stop the running tray icon" for step in steps)


# ---- the consent flow ---------------------------------------------------------


def test_decline_leaves_everything_untouched(home, monkeypatch, capsys):
    tree = _install_tree(home)
    link = _path_link(home)
    footprint = _desktop_footprint(home)
    _answers(monkeypatch, "n")
    result = uninstall.uninstall()
    out = capsys.readouterr().out
    assert result == 1
    assert "Left unchanged" in out
    # Every step the plan listed is still on disk.
    assert tree.is_dir()
    assert link.is_symlink()
    for path in footprint.values():
        assert path.is_file()


def test_the_default_answer_is_no(home, monkeypatch, capsys):
    tree = _install_tree(home)
    _path_link(home)
    _answers(monkeypatch, "")
    assert uninstall.uninstall() == 1
    assert "Left unchanged" in capsys.readouterr().out
    assert tree.is_dir()


def test_noninteractive_run_prints_the_plan_and_changes_nothing(
    home, monkeypatch, capsys
):
    tree = _install_tree(home)
    _path_link(home)
    monkeypatch.setattr(uninstall.sys, "stdin", SimpleNamespace(isatty=lambda: False))
    result = uninstall.uninstall()
    out = capsys.readouterr().out
    assert result == 1
    assert "Non-interactive run" in out
    assert tree.is_dir()


def test_approved_removal_applies_the_plan_and_keeps_the_history(
    home, monkeypatch, capsys
):
    tree = _install_tree(home)
    history = tree / "history.db"
    history.write_text('{"session": 1}\n')
    link = _path_link(home)
    footprint = _desktop_footprint(home)
    _wiring(home)
    _answers(monkeypatch, "y", "y")  # copy the history, then proceed
    result = uninstall.uninstall()
    out = capsys.readouterr().out
    assert result == 0
    assert "Removing:" in out
    # The install tree and every owned surface are gone.
    assert not tree.exists()
    assert not link.exists()
    for path in footprint.values():
        assert not path.exists()
    assert not (
        home / ".local" / "state" / "type-as-you-speak" / "wiring.json"
    ).exists()
    # The session history was offered and copied, never silently lost.
    copied = home / ".local" / "share" / "type-as-you-speak-history.db"
    assert copied.is_file()
    assert copied.read_text() == '{"session": 1}\n'


def test_declining_the_history_copy_lets_it_go_with_the_tree(home, monkeypatch, capsys):
    tree = _install_tree(home)
    (tree / "history.db").write_text('{"session": 1}\n')
    _answers(monkeypatch, "n", "y")  # decline the copy, approve the removal
    result = uninstall.uninstall()
    out = capsys.readouterr().out
    assert result == 0
    assert not tree.exists()
    copied = home / ".local" / "share" / "type-as-you-speak-history.db"
    assert not copied.exists()
    # The loss was stated, not silent.
    assert "goes with the tree" in out


def test_an_existing_history_copy_needs_no_offer(home, monkeypatch, capsys):
    tree = _install_tree(home)
    (tree / "history.db").write_text('{"session": 1}\n')
    copy = home / ".local" / "share" / "type-as-you-speak-history.db"
    copy.write_text('{"session": 0}\n')
    # Only one prompt: the removal consent. The copy needs no offer.
    _answers(monkeypatch, "y")
    result = uninstall.uninstall()
    out = capsys.readouterr().out
    assert result == 0
    assert not tree.exists()
    assert copy.read_text() == '{"session": 0}\n'
    assert "a copy already exists" in out


# ---- the guards ---------------------------------------------------------------


def test_a_running_session_blocks_removal(home, monkeypatch, capsys):
    monkeypatch.setattr(uninstall.system, "_is_running", lambda: (True, 4242))
    tree = _install_tree(home)
    _path_link(home)
    result = uninstall.uninstall()
    out = capsys.readouterr().out
    assert result == 1
    assert "dictation session is running" in out
    assert "tays stop" in out
    # Nothing was touched: the guard fires before the plan is even printed.
    assert tree.is_dir()


def test_the_tree_guard_refuses_a_root_covering_the_home(home, monkeypatch, capsys):
    monkeypatch.setenv("TAYS_HOME", str(home))
    result = uninstall.uninstall()
    out = capsys.readouterr().out
    assert result == 1
    assert "covers your home directory" in out
    assert home.is_dir()


# ---- what the app does not own -------------------------------------------------


def test_addon_and_package_steps_are_printed_but_never_run(home, monkeypatch, capsys):
    _install_tree(home)
    plasmoid = home / ".local" / "share" / "plasma" / "plasmoids" / "org.iller7.tays"
    extension = (
        home / ".local" / "share" / "gnome-shell" / "extensions" / "tays@iller7-github"
    )
    plasmoid.mkdir(parents=True)
    extension.mkdir(parents=True)
    monkeypatch.setattr(
        uninstall.shutil,
        "which",
        lambda name: "/usr/bin/dnf" if name == "dnf" else None,
    )
    monkeypatch.setattr(uninstall.sys, "prefix", "/usr")
    _answers(monkeypatch, "n", "y")  # keep the add-ons, approve the rest
    result = uninstall.uninstall()
    out = capsys.readouterr().out
    assert result == 0
    # The exact commands are printed ...
    assert "pipx uninstall" not in out  # no pipx here: nothing invented
    assert f"rm -rf {plasmoid}" in out
    assert "gnome-extensions disable tays@iller7-github" in out
    assert f"rm -rf {extension}" in out
    assert "sudo dnf remove type-as-you-speak" in out
    # ... and the app never ran them: the add-ons are still on disk.
    assert plasmoid.is_dir()
    assert extension.is_dir()


# ---- the add-on offer (#999): consent-gated, unmissable, ordered -------


def _addon_footprint(home: Path) -> tuple[Path, Path]:
    """The add-on directories the installer and tays setup place."""
    data = home / ".local" / "share"
    plasmoid = data / "plasma" / "plasmoids" / "org.iller7.tays"
    extension = data / "gnome-shell" / "extensions" / "tays@iller7-github"
    plasmoid.mkdir(parents=True)
    extension.mkdir(parents=True)
    return plasmoid, extension


def test_the_uninstaller_offers_to_remove_the_addons_it_placed(
    home, monkeypatch, capsys
):
    """#999: add-ons the app placed get a consent-gated removal offered by
    the uninstaller — not a footnote-style printed command that is easy to
    miss. Consenting removes the files; the extension is disabled first."""
    _install_tree(home)
    plasmoid, extension = _addon_footprint(home)
    calls = []
    monkeypatch.setattr(
        uninstall.shutil,
        "which",
        lambda name: (
            "/usr/bin/gnome-extensions" if name == "gnome-extensions" else None
        ),
    )

    def fake_run(argv, **_kw):
        calls.append(argv)
        import subprocess as _sp

        return _sp.CompletedProcess(argv, 0, stdout="tays@iller7-github\n", stderr="")

    monkeypatch.setattr(uninstall.subprocess, "run", fake_run)
    _answers(monkeypatch, "y", "y")  # remove the add-ons, then proceed
    result = uninstall.uninstall()
    out = capsys.readouterr().out
    assert result == 0
    assert not plasmoid.exists()
    assert not extension.exists()
    # The enabled check ran, then the disable before the files went — the
    # ordering the guidance owes.
    assert calls == [
        ["/usr/bin/gnome-extensions", "list", "--enabled"],
        ["/usr/bin/gnome-extensions", "disable", "tays@iller7-github"],
    ]
    assert "Desktop add-on" in out  # the unmissable offer section


def test_an_extension_the_shell_never_enabled_is_disclosed_not_halted(
    home, monkeypatch, capsys
):
    """#1150: the shell never scanned the extension (installed mid-session);
    the disable would answer "does not exist" — the plan must disclose and
    continue, not halt over a disable the shell never owed."""
    _install_tree(home)
    _addon_footprint(home)
    calls = []

    def fake_run(argv, **_kw):
        calls.append(argv)
        import subprocess as _sp

        return _sp.CompletedProcess(argv, 0, stdout="", stderr="")

    monkeypatch.setattr(
        uninstall.shutil,
        "which",
        lambda name: (
            "/usr/bin/gnome-extensions" if name == "gnome-extensions" else None
        ),
    )
    monkeypatch.setattr(uninstall.subprocess, "run", fake_run)
    _answers(monkeypatch, "y", "y")  # remove the add-ons, then proceed
    result = uninstall.uninstall()
    out = capsys.readouterr().out
    assert result == 0
    assert "nothing to disable" in out
    assert calls == [["/usr/bin/gnome-extensions", "list", "--enabled"]]


def test_declining_the_addon_offer_keeps_the_printed_commands(
    home, monkeypatch, capsys
):
    """#999: declining keeps the conservative boundary — the add-ons stay
    and the exact removal commands are still printed."""
    tree = _install_tree(home)
    plasmoid, extension = _addon_footprint(home)
    _answers(monkeypatch, "n", "y")  # keep the add-ons, remove the rest
    result = uninstall.uninstall()
    out = capsys.readouterr().out
    assert result == 0
    assert plasmoid.is_dir()
    assert extension.is_dir()
    assert f"rm -rf {plasmoid}" in out
    assert "gnome-extensions disable tays@iller7-github" in out
    assert f"rm -rf {extension}" in out
    assert not tree.exists()  # the rest of the plan still went


def test_noninteractive_run_keeps_addons_as_printed_commands(home, monkeypatch, capsys):
    """#999: no terminal, no offer — the add-ons stay and the commands are
    printed, nothing is changed."""
    tree = _install_tree(home)
    plasmoid, extension = _addon_footprint(home)
    monkeypatch.setattr(uninstall.sys, "stdin", SimpleNamespace(isatty=lambda: False))
    result = uninstall.uninstall()
    out = capsys.readouterr().out
    assert result == 1
    assert plasmoid.is_dir()
    assert extension.is_dir()
    assert f"rm -rf {plasmoid}" in out
    assert tree.is_dir()


def test_the_panel_reference_guides_widget_removal_first(home, monkeypatch, capsys):
    """#999: when the panel layout references the applet, the offer carries
    the ordering guidance — remove the widget from the panel first; the app
    cannot do the shell UI operation for the user."""
    _install_tree(home)
    plasmoid, _extension = _addon_footprint(home)
    layout = home / ".config" / "plasma-org.kde.plasma.desktop-appletsrc"
    layout.write_text("[Containment][1]\nplugin=org.iller7.tays\n")
    _answers(monkeypatch, "y", "y")
    result = uninstall.uninstall()
    out = capsys.readouterr().out
    assert result == 0
    assert "remove the widget from the panel first" in out
    assert not plasmoid.exists()


def test_no_panel_reference_needs_no_widget_guidance(home, monkeypatch, capsys):
    """#999: an applet that was placed but never added to a panel needs no
    widget-removal guidance — the files can simply go."""
    _install_tree(home)
    _addon_footprint(home)
    _answers(monkeypatch, "y", "y")
    result = uninstall.uninstall()
    out = capsys.readouterr().out
    assert result == 0
    assert "remove the widget from the panel first" not in out


# ---- the remaining branches: disclosure variants, failures, EOF, colour ----


def test_history_outside_the_tree_is_kept_without_an_offer(home, monkeypatch, capsys):
    # A custom TAYS_HOME moves the install tree away from the default data
    # directory, so history.db sits outside it: kept, and no copy offer.
    tree = home / "my-tays-tree"
    tree.mkdir()
    monkeypatch.setenv("TAYS_HOME", str(tree))
    history = home / ".local" / "share" / "type-as-you-speak" / "history.db"
    history.parent.mkdir(parents=True)
    history.write_text("{}\n")
    _answers(monkeypatch, "y")  # the removal consent is the only prompt
    result = uninstall.uninstall()
    out = capsys.readouterr().out
    assert result == 0
    assert not tree.exists()
    assert history.is_file()  # user data survived the tree's removal
    assert "outside the install tree" in out


def test_noninteractive_run_discloses_the_history_offer_it_skips(
    home, monkeypatch, capsys
):
    tree = _install_tree(home)
    (tree / "history.db").write_text("{}\n")
    monkeypatch.setattr(uninstall.sys, "stdin", SimpleNamespace(isatty=lambda: False))
    result = uninstall.uninstall()
    out = capsys.readouterr().out
    assert result == 1
    # The offer is disclosed as skipped, not silently applied or dropped.
    assert "re-run on a terminal to be offered a copy" in out
    assert tree.is_dir()


def test_a_failed_step_stops_the_plan(home, monkeypatch, capsys):
    tree = _install_tree(home)
    link = _path_link(home)
    _answers(monkeypatch, "y")

    def _denied(_path, **_kwargs):
        raise OSError("denied")

    monkeypatch.setattr(uninstall.shutil, "rmtree", _denied)
    result = uninstall.uninstall()
    out = capsys.readouterr().out
    assert result == 1
    assert "removal stopped here" in out
    # The tree step failed first, so the steps after it never ran.
    assert tree.is_dir()
    assert link.is_symlink()


def test_the_package_manager_command_follows_the_machine(home, monkeypatch):
    # The printed removal command matches the package manager present; with
    # none, the guidance names the manager generically instead of inventing.
    monkeypatch.setattr(uninstall.sys, "prefix", "/usr")
    cases = [
        ({"apt-get": "/usr/bin/apt-get"}, "sudo apt remove type-as-you-speak"),
        ({"pacman": "/usr/bin/pacman"}, "sudo pacman -R type-as-you-speak"),
        ({}, "distribution's package manager"),
    ]
    for tools, expected in cases:
        monkeypatch.setattr(
            uninstall.shutil,
            "which",
            lambda name, tools=tools: tools.get(name),
        )
        state = uninstall.detect()
        assert state.native_package is True
        _steps, guidance = uninstall.build_plan(state, keep_history=None)
        text = " ".join(command for item in guidance for command in item.commands)
        if expected.startswith("sudo"):
            assert expected in text
        else:
            assert expected in " ".join(item.what for item in guidance)


def test_eof_on_a_prompt_declines_rather_than_crashing(home, monkeypatch, capsys):
    tree = _install_tree(home)
    (tree / "history.db").write_text("{}\n")

    def _eof(prompt=""):
        raise EOFError

    monkeypatch.setattr("builtins.input", _eof)
    result = uninstall.uninstall()
    out = capsys.readouterr().out
    # Both prompts (the history copy and the consent) survived the EOF and
    # the run declined: nothing was removed and no copy was made.
    assert result == 1
    assert "Left unchanged" in out
    assert tree.is_dir()
    assert not (home / ".local" / "share" / "type-as-you-speak-history.db").exists()


def test_colour_mode_prints_the_same_plan(home, monkeypatch, capsys):
    tree = _install_tree(home)
    _path_link(home)
    monkeypatch.setenv("FORCE_COLOR", "1")
    _answers(monkeypatch, "n")
    result = uninstall.uninstall()
    out = capsys.readouterr().out
    assert result == 1
    # The colour branches print the same content, wrapped in ANSI codes.
    assert "\x1b[" in out
    assert "remove the install tree" in out
    assert str(tree) in out


def test_pipx_route_is_disclosed_without_a_checkout(home, monkeypatch, capsys):
    # No checkout behind this process and a pipx venv present: the route
    # line names pipx, and the checkout disclosure stays silent.
    venv = home / ".local" / "share" / "pipx" / "venvs" / "type-as-you-speak"
    venv.mkdir(parents=True)
    bare = home / "bare-dir"
    bare.mkdir()
    monkeypatch.setattr(uninstall.wiring, "installation_path", lambda *args: str(bare))
    monkeypatch.setattr(uninstall.sys, "stdin", SimpleNamespace(isatty=lambda: False))
    result = uninstall.uninstall()
    out = capsys.readouterr().out
    # Guidance alone needs no consent: the plan prints, nothing applies,
    # and the exit is 0 — the pipx command is for the user to run.
    assert result == 0
    assert "a pipx install" in out
    assert "your own code" not in out
