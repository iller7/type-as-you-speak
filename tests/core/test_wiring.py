"""Source-first wiring (issue #469): ``tays use-checkout <path>`` makes a
source checkout authoritative for every desktop surface — the tray autostart
entry, the app-menu entry, the applet/GNOME command candidate and the PATH
``tays`` link — and ``tays use-snapshot`` reverts the same wiring.

The tests run against a synthetic HOME with isolated XDG bases, a fake
managed snapshot install (the layout install.sh produces) and a fake
checkout whose ``.venv/bin/python`` stub answers the version check. Nothing
here touches the real desktop.
"""

import json
import os
from pathlib import Path
import shutil
import sys
from types import SimpleNamespace

import pytest

from type_as_you_speak import autostart, cli, wiring


# ---- synthetic environment ----------------------------------------------------


@pytest.fixture
def home(tmp_path, monkeypatch):
    """A synthetic HOME with isolated XDG bases and no TAYS_HOME override."""
    root = tmp_path / "home"
    (root / ".config").mkdir(parents=True)
    (root / ".local/share").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(root))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(root / ".config"))
    monkeypatch.setenv("XDG_DATA_HOME", str(root / ".local/share"))
    monkeypatch.setenv("XDG_STATE_HOME", str(root / ".local/state"))
    monkeypatch.delenv("TAYS_HOME", raising=False)
    # #585: system-side desktop state must never decide a wiring test — an
    # empty system autostart dir and XDG_DATA_DIRS, whatever the machine
    # running the suite carries (a package may or may not be installed).
    system_dir = root / "etc-autostart"
    system_dir.mkdir()
    monkeypatch.setattr(autostart, "_system_autostart_dir", lambda: system_dir)
    data_dir = tmp_path / "xdg-data"
    data_dir.mkdir()
    monkeypatch.setenv("XDG_DATA_DIRS", str(data_dir))
    return root


def _make_checkout(root: Path) -> Path:
    """A fake type-as-you-speak checkout: a pyproject.toml naming the project,
    an executable .venv/bin/python that answers the version check, and the
    .venv/bin/tays console script."""
    (root / ".venv" / "bin").mkdir(parents=True)
    (root / "src" / "type_as_you_speak").mkdir(parents=True)
    (root / "pyproject.toml").write_text(
        f'[project]\nname = "{wiring.DIST_NAME}"\nversion = "0.0.0"\n', encoding="utf-8"
    )
    python = root / ".venv" / "bin" / "python"
    python.write_text("#!/bin/sh\necho 'tays Dictation 0.0.0-test'\n")
    python.chmod(0o755)
    tays = root / ".venv" / "bin" / "tays"
    tays.write_text("#!/bin/sh\nexit 0\n")
    tays.chmod(0o755)
    return root


@pytest.fixture
def repo(tmp_path):
    return _make_checkout(tmp_path / "checkout")


@pytest.fixture
def managed_snapshot(home):
    """A fake managed snapshot install — the layout install.sh produces:
    the <root>/tays launcher and <root>/venv as an environment symlink."""
    root = home / ".local/share/type-as-you-speak"
    env = root / "environments" / "source-fake"
    env.mkdir(parents=True)
    launcher = root / "tays"
    launcher.write_text("#!/bin/sh\nexit 0\n")
    launcher.chmod(0o755)
    (root / "venv").symlink_to(env)
    return root


# ---- the wiring state file: XDG validation --------------------------------------


def test_wiring_path_follows_the_xdg_base_directory_specification(
    home, monkeypatch, tmp_path
):
    default = home / ".local/state/type-as-you-speak/wiring.json"
    assert wiring.wiring_path() == default
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    assert wiring.wiring_path() == tmp_path / "state/type-as-you-speak/wiring.json"
    # The specification ignores empty and relative values — install.sh and
    # the wiring must agree on the fallback, not drift apart.
    for bad in ("", "relative/path"):
        monkeypatch.setenv("XDG_STATE_HOME", bad)
        assert wiring.wiring_path() == default


def test_read_wiring_tolerates_missing_and_corrupt_state(home):
    assert wiring.read_wiring() is None
    path = wiring.wiring_path()
    path.parent.mkdir(parents=True)
    path.write_text("not json", encoding="utf-8")
    assert wiring.read_wiring() is None, (
        "a corrupt state file must not brick the surfaces"
    )


def test_read_wiring_tolerates_a_state_that_is_not_a_wiring(home):
    path = wiring.wiring_path()
    path.parent.mkdir(parents=True)
    # A JSON object without the checkout, and a JSON object that is not an
    # object at all: neither is an active wiring.
    path.write_text('{"mode": "managed"}', encoding="utf-8")
    assert wiring.read_wiring() is None
    path.write_text("[]", encoding="utf-8")
    assert wiring.read_wiring() is None


# ---- use_checkout: validation refusals -------------------------------------------


def test_use_checkout_refuses_a_foreign_directory(home, tmp_path):
    other = tmp_path / "other"
    other.mkdir()
    with pytest.raises(wiring.WiringError, match="pyproject.toml"):
        wiring.use_checkout(other)


def test_use_checkout_refuses_a_different_project(home, tmp_path):
    other = tmp_path / "something-else"
    (other / ".venv" / "bin").mkdir(parents=True)
    (other / "pyproject.toml").write_text('[project]\nname = "not-tays"\n')
    with pytest.raises(wiring.WiringError, match="tays"):
        wiring.use_checkout(other)


def test_use_checkout_refuses_a_corrupt_pyproject(home, tmp_path):
    broken = tmp_path / "broken"
    broken.mkdir()
    (broken / "pyproject.toml").write_text("[project\nname = ", encoding="utf-8")
    with pytest.raises(wiring.WiringError, match="tays"):
        wiring.use_checkout(broken)


def test_use_checkout_refuses_a_checkout_without_a_venv(home, tmp_path):
    bare = tmp_path / "bare"
    bare.mkdir()
    (bare / "pyproject.toml").write_text(f'[project]\nname = "{wiring.DIST_NAME}"\n')
    with pytest.raises(wiring.WiringError, match="uv sync"):
        wiring.use_checkout(bare)


def test_use_checkout_refuses_a_venv_without_a_python(home, tmp_path):
    incomplete = tmp_path / "incomplete"
    (incomplete / ".venv" / "bin").mkdir(parents=True)
    (incomplete / "pyproject.toml").write_text(
        f'[project]\nname = "{wiring.DIST_NAME}"\n'
    )
    with pytest.raises(wiring.WiringError, match="uv sync"):
        wiring.use_checkout(incomplete)


@pytest.mark.parametrize(
    "script,expected",
    [
        ("#!/bin/sh\nexit 3\n", "does not answer"),
        ("#!/bin/sh\necho 'something-else'\n", "does not answer"),
        # An executable file that is not a program: the version check cannot
        # run at all — the same refusal as a venv that cannot import.
        ("", "does not answer"),
    ],
)
def test_use_checkout_refuses_a_broken_version_check(home, repo, script, expected):
    python = repo / ".venv/bin/python"
    python.write_text(script)
    python.chmod(0o755)
    with pytest.raises(wiring.WiringError, match=expected):
        wiring.use_checkout(repo)


def test_use_checkout_refuses_a_venv_without_the_console_script(home, repo):
    (repo / ".venv/bin/tays").unlink()
    with pytest.raises(wiring.WiringError, match="uv sync"):
        wiring.use_checkout(repo)


def test_use_checkout_refuses_a_legacy_venv_directory(home, managed_snapshot, repo):
    root = managed_snapshot
    (root / "venv").unlink()
    (root / "venv").mkdir()
    with pytest.raises(wiring.WiringError, match="legacy"):
        wiring.use_checkout(repo)
    assert wiring.read_wiring() is None, "a refusal must not leave wiring state behind"


def test_use_checkout_refuses_an_incomplete_managed_install(
    home, managed_snapshot, repo
):
    root = managed_snapshot
    (root / "tays").unlink()
    with pytest.raises(wiring.WiringError, match="install.sh"):
        wiring.use_checkout(repo)
    assert wiring.read_wiring() is None


def test_use_checkout_refuses_a_file_at_the_path_link(home, managed_snapshot, repo):
    managed_snapshot
    link = home / ".local/bin/tays"
    link.parent.mkdir(parents=True)
    link.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    link.chmod(0o755)
    with pytest.raises(wiring.WiringError, match="move it aside"):
        wiring.use_checkout(repo)
    assert link.is_file(), "the refusal must not touch a foreign file"


# ---- use_checkout: managed wiring --------------------------------------------------


def test_use_checkout_repoints_the_managed_venv(home, managed_snapshot, repo, capsys):
    root = managed_snapshot
    wiring.use_checkout(repo)
    state = wiring.read_wiring()
    assert state is not None
    assert state["mode"] == "managed"
    assert state["checkout"] == str(repo)
    assert state["managed_root"] == str(root)
    assert (root / "venv").is_symlink()
    assert Path(os.readlink(root / "venv")) == repo / ".venv"
    assert state["venv_original"] == str(root / "environments" / "source-fake")
    # The managed layout already has the launcher the PATH link and the
    # desktop entries use; wiring creates the link when it is missing.
    link = home / ".local/bin/tays"
    assert link.is_symlink()
    assert Path(os.readlink(link)) == root / "tays"
    assert state["path_link_created"] is True
    assert state["path_link_target"] == str(root / "tays")
    out = capsys.readouterr().out
    assert str(repo) in out
    assert "tray" in out and "menu" in out.lower()


def test_rewiring_preserves_the_recorded_original(
    home, managed_snapshot, repo, tmp_path
):
    root = managed_snapshot
    other = _make_checkout(tmp_path / "checkout-two")
    wiring.use_checkout(repo)
    wiring.use_checkout(other)
    state = wiring.read_wiring()
    assert state["checkout"] == str(other)
    assert Path(os.readlink(root / "venv")) == other / ".venv"
    assert state["venv_original"] == str(root / "environments" / "source-fake"), (
        "the rewire must not record the wired venv as the original"
    )


def test_use_checkout_keeps_an_install_sh_owned_link(home, managed_snapshot, repo):
    root = managed_snapshot
    link = home / ".local/bin/tays"
    link.parent.mkdir(parents=True)
    link.symlink_to(root / "tays")
    wiring.use_checkout(repo)
    state = wiring.read_wiring()
    assert state["path_link_created"] is False, "the installer's own link stays"
    assert Path(os.readlink(link)) == root / "tays"
    # The checkout still became authoritative: the link resolves through the
    # re-pointed venv to the checkout's launcher.
    assert Path(os.readlink(root / "venv")) == repo / ".venv"


def test_use_checkout_refuses_a_foreign_path_link(home, managed_snapshot, repo):
    managed_snapshot
    link = home / ".local/bin/tays"
    link.parent.mkdir(parents=True)
    link.symlink_to("/usr/bin/false")
    with pytest.raises(wiring.WiringError, match="move it aside"):
        wiring.use_checkout(repo)
    # The refusal happens before any mutation: link and venv untouched.
    assert os.readlink(link) == "/usr/bin/false"
    assert Path(os.readlink(managed_snapshot / "venv")) == (
        managed_snapshot / "environments" / "source-fake"
    )
    assert wiring.read_wiring() is None


# ---- use_checkout: unmanaged wiring ------------------------------------------------


def test_use_checkout_links_a_fresh_checkout(home, repo):
    wiring.use_checkout(repo)
    state = wiring.read_wiring()
    assert state["mode"] == "unmanaged"
    assert state["managed_root"] is None
    link = home / ".local/bin/tays"
    assert link.is_symlink()
    assert Path(os.readlink(link)) == repo / ".venv" / "bin" / "tays"
    assert state["path_link_created"] is True
    assert state["path_link_target"] == str(repo / ".venv" / "bin" / "tays")


def test_rewiring_repoints_the_wiring_created_link(home, tmp_path):
    first = _make_checkout(tmp_path / "checkout-a")
    second = _make_checkout(tmp_path / "checkout-b")
    wiring.use_checkout(first)
    wiring.use_checkout(second)
    link = home / ".local/bin/tays"
    assert link.is_symlink()
    assert Path(os.readlink(link)) == second / ".venv" / "bin" / "tays"
    assert wiring.read_wiring()["checkout"] == str(second)


# ---- wire_from_setup: `tays setup` writes the stable path (#638) ------------


def _package_file(root: Path) -> str:
    return str(root / "src" / "type_as_you_speak" / "__init__.py")


def test_wire_from_setup_writes_the_stable_launcher(home, repo):
    # The contributor flow must leave the same end state ./install.sh
    # does: a stable ~/.local/bin/tays on PATH pointing at the checkout.
    outcome = wiring.wire_from_setup(package_file=_package_file(repo))
    assert outcome["outcome"] == "wired"
    link = home / ".local/bin/tays"
    assert link.is_symlink()
    assert Path(os.readlink(link)) == repo / ".venv" / "bin" / "tays"
    state = wiring.read_wiring()
    assert state["mode"] == "unmanaged"
    assert state["checkout"] == str(repo)
    assert state["path_link_created"] is True
    assert state["path_link_target"] == str(repo / ".venv" / "bin" / "tays")


def test_wire_from_setup_is_idempotent(home, repo):
    wiring.wire_from_setup(package_file=_package_file(repo))
    again = wiring.wire_from_setup(package_file=_package_file(repo))
    assert again["outcome"] == "already-wired"
    assert wiring.read_wiring()["checkout"] == str(repo)


def test_wire_from_setup_records_a_pre_existing_link(home, repo):
    # A link already pointing at this checkout (made by hand) is not
    # "foreign": setup records it as the wiring state instead.
    link = home / ".local/bin/tays"
    link.parent.mkdir(parents=True)
    link.symlink_to(repo / ".venv" / "bin" / "tays")
    outcome = wiring.wire_from_setup(package_file=_package_file(repo))
    assert outcome["outcome"] == "already-wired"
    state = wiring.read_wiring()
    assert state["checkout"] == str(repo)
    assert state["path_link_created"] is False, (
        "setup did not create this link; use-snapshot must not remove it"
    )


def test_wire_from_setup_leaves_a_snapshot_install_alone(home, managed_snapshot, repo):
    # A managed install owns the stable launcher; a diagnostics command
    # must not hijack it — switch explicitly with `tays use-checkout`.
    outcome = wiring.wire_from_setup(package_file=_package_file(repo))
    assert outcome["outcome"] == "snapshot-present"
    assert not (home / ".local/bin/tays").exists()
    assert wiring.read_wiring() is None


def test_wire_from_setup_leaves_a_legacy_snapshot_install_alone(home, repo):
    root = home / ".local/share/type-as-you-speak"
    (root / "venv").mkdir(parents=True)
    outcome = wiring.wire_from_setup(package_file=_package_file(repo))
    assert outcome["outcome"] == "snapshot-present"
    assert not (home / ".local/bin/tays").exists()


def test_wire_from_setup_refuses_a_foreign_file(home, repo):
    link = home / ".local/bin/tays"
    link.parent.mkdir(parents=True)
    link.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    link.chmod(0o755)
    outcome = wiring.wire_from_setup(package_file=_package_file(repo))
    assert outcome["outcome"] == "foreign-link"
    assert link.is_file() and not link.is_symlink()
    assert wiring.read_wiring() is None


def test_wire_from_setup_refuses_a_foreign_symlink(home, repo, tmp_path):
    other = tmp_path / "other-tays"
    other.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    link = home / ".local/bin/tays"
    link.parent.mkdir(parents=True)
    link.symlink_to(other)
    outcome = wiring.wire_from_setup(package_file=_package_file(repo))
    assert outcome["outcome"] == "foreign-link"
    assert Path(os.readlink(link)) == other


def test_wire_from_setup_refuses_an_unrunnable_checkout(home, repo):
    (repo / ".venv" / "bin" / "tays").unlink()
    outcome = wiring.wire_from_setup(package_file=_package_file(repo))
    assert outcome["outcome"] == "venv-unrunnable"
    assert not (home / ".local/bin/tays").exists()


def test_wire_from_setup_is_a_no_op_for_an_installed_product(home, tmp_path):
    # No pyproject.toml above the package file: a wheel/pipx install.
    pkg = tmp_path / "site-packages" / "type_as_you_speak" / "__init__.py"
    pkg.parent.mkdir(parents=True)
    pkg.write_text("", encoding="utf-8")
    assert wiring.wire_from_setup(package_file=str(pkg))["outcome"] == "not-a-checkout"
    # A pyproject.toml naming something else ends the search too.
    other = tmp_path / "other-project"
    (other / "src" / "type_as_you_speak").mkdir(parents=True)
    (other / "pyproject.toml").write_text(
        '[project]\nname = "not-this-project"\n', encoding="utf-8"
    )
    assert (
        wiring.wire_from_setup(
            package_file=str(other / "src" / "type_as_you_speak" / "__init__.py")
        )["outcome"]
        == "not-a-checkout"
    )
    assert not (home / ".local/bin/tays").exists()


def test_current_checkout_finds_the_checkout_root(repo):
    assert wiring.current_checkout(package_file=_package_file(repo)) == repo


# ---- the desktop entries: stable launcher, tray opt-out ----------------------------


def test_wiring_writes_the_entries_against_the_stable_launcher(
    home, managed_snapshot, repo
):
    wiring.use_checkout(repo)
    launcher = home / ".local/bin/tays"
    tray = autostart.entry_path().read_text(encoding="utf-8")
    menu = autostart.app_entry_path().read_text(encoding="utf-8")
    assert f'Exec="{launcher}" tray --detach' in tray
    assert f'Exec="{launcher}" monitor' in menu
    assert "Hidden" not in tray, "the default config shows the tray"


def test_wiring_respects_the_tray_opt_out(home, managed_snapshot, repo):
    config = home / ".config/type-as-you-speak"
    config.mkdir(parents=True)
    (config / "config.toml").write_text("tray_visible = false\n", encoding="utf-8")
    wiring.use_checkout(repo)
    tray = autostart.entry_path().read_text(encoding="utf-8")
    assert "Hidden=true" in tray, "the Settings opt-out must survive the wiring"


def test_legacy_writers_resolve_through_the_stable_launcher(home):
    """Issue #565: setup and the login toggle hand the running interpreter to
    the entry writers only as a fallback hint — with the stable link present
    the entries must name it, wherever the interpreter lives (checkout venv,
    pipx venv, snapshot environment)."""
    launcher = home / ".local/bin/tays"
    launcher.parent.mkdir(parents=True)
    launcher.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    launcher.chmod(0o755)
    elsewhere = "/example/venv/bin/python3"

    tray = autostart.enable(elsewhere).read_text(encoding="utf-8")
    assert f'Exec="{launcher}" tray --detach' in tray

    hidden = autostart.disable(elsewhere).read_text(encoding="utf-8")
    assert f'Exec="{launcher}" tray --detach' in hidden
    assert "Hidden=true" in hidden

    menu, _icon = autostart.install_app_entry(elsewhere)
    assert f'Exec="{launcher}" monitor' in menu.read_text(encoding="utf-8")


def test_legacy_writers_ignore_a_stable_launcher_that_is_not_executable(home):
    """The stable link only supersedes the interpreter-adjacent resolution
    when it is an executable file; a non-executable one falls through to
    today's behaviour (issue #565)."""
    launcher = home / ".local/bin/tays"
    launcher.parent.mkdir(parents=True)
    launcher.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")

    entry = autostart.enable("/example/venv/bin/python3").read_text(encoding="utf-8")
    assert (
        'Exec="/example/venv/bin/python3" -m type_as_you_speak tray --detach' in entry
    )


def test_use_checkout_notes_when_the_icon_could_not_be_installed(
    home, repo, monkeypatch, capsys
):
    def no_icon():
        return autostart.entry_path(), autostart.app_entry_path(), None, False

    monkeypatch.setattr(autostart, "write_login_entries", no_icon)
    wiring.use_checkout(repo)
    assert "icon" in capsys.readouterr().out.lower()


# ---- use_snapshot: the same wiring reverted ----------------------------------------


def test_use_snapshot_restores_the_managed_wiring(home, managed_snapshot, repo):
    root = managed_snapshot
    wiring.use_checkout(repo)
    wiring.use_snapshot()
    assert not wiring.wiring_path().exists()
    assert wiring.read_wiring() is None
    assert Path(os.readlink(root / "venv")) == root / "environments" / "source-fake"
    # The link wiring created is removed again.
    assert not (home / ".local/bin/tays").exists()


def test_use_snapshot_keeps_a_pre_existing_path_link(home, managed_snapshot, repo):
    root = managed_snapshot
    link = home / ".local/bin/tays"
    link.parent.mkdir(parents=True)
    link.symlink_to(root / "tays")
    wiring.use_checkout(repo)
    wiring.use_snapshot()
    assert link.is_symlink(), "the installer's own link must survive the revert"
    assert Path(os.readlink(link)) == root / "tays"
    assert Path(os.readlink(root / "venv")) == root / "environments" / "source-fake"


def test_use_snapshot_unmanaged_removes_the_created_link(home, repo, capsys):
    wiring.use_checkout(repo)
    wiring.use_snapshot()
    assert not (home / ".local/bin/tays").exists()
    assert not wiring.wiring_path().exists()
    out = capsys.readouterr().out
    assert "no longer exists" in out, (
        "the desktop entries point at the removed launcher — say so instead "
        "of leaving an entry that silently does nothing"
    )


def test_use_snapshot_drops_a_dangling_original(home, managed_snapshot, repo):
    root = managed_snapshot
    wiring.use_checkout(repo)
    shutil.rmtree(root / "environments", ignore_errors=True)
    wiring.use_snapshot()
    assert not (root / "venv").exists(), (
        "a removed original must not leave a dangling link"
    )


def test_use_snapshot_recreates_a_removed_venv_link(home, managed_snapshot, repo):
    root = managed_snapshot
    wiring.use_checkout(repo)
    (root / "venv").unlink()
    wiring.use_snapshot()
    assert (root / "venv").is_symlink(), "the revert re-creates the recorded link"
    assert Path(os.readlink(root / "venv")) == root / "environments" / "source-fake"


def test_use_snapshot_removes_a_link_with_no_recorded_original(
    home, managed_snapshot, repo
):
    """A state file missing the recorded original must not leave the
    snapshot's venv pointing at a checkout — remove the link instead."""
    root = managed_snapshot
    wiring.use_checkout(repo)
    path = wiring.wiring_path()
    state = json.loads(path.read_text(encoding="utf-8"))
    state["venv_original"] = None
    path.write_text(json.dumps(state), encoding="utf-8")
    wiring.use_snapshot()
    assert not (root / "venv").is_symlink()
    # No original recorded and no link left to remove: the venv part of the
    # revert is a clean no-op.
    path.write_text(json.dumps(state), encoding="utf-8")
    wiring.use_snapshot()
    assert not (root / "venv").exists()


def test_use_snapshot_tolerates_a_vanishing_state_file(home, repo, monkeypatch, capsys):
    """The state file going away mid-revert must not crash the command —
    the revert is best effort."""
    wiring.use_checkout(repo)
    state = wiring.read_wiring()
    monkeypatch.setattr(wiring, "read_wiring", lambda: state)
    wiring.wiring_path().unlink()
    wiring.use_snapshot()  # the state file is already gone — no raise
    assert "reverted" in capsys.readouterr().out


def test_use_snapshot_is_idempotent_without_wiring(home, capsys):
    wiring.use_snapshot()
    assert "no source-first wiring" in capsys.readouterr().out


# ---- disclosure: report() and installation_path ------------------------------------


def test_report_without_wiring(home):
    rep = wiring.report()
    assert rep["wired_checkout"] is None
    assert rep["wiring_mismatch"] is False
    assert Path(rep["install_path"]).is_absolute()


def test_report_flags_a_wiring_pointing_elsewhere(home, repo):
    wiring.use_checkout(repo)
    rep = wiring.report()
    assert rep["wired_checkout"] == str(repo)
    # This test process runs from the repository's own source tree, not the
    # fake checkout — the disagreement is exactly the drift the surfaces
    # must show before a session misbehaves.
    assert rep["wiring_mismatch"] is True
    assert rep["install_path"] != str(repo)


def test_report_matches_when_running_from_the_wired_checkout(home, repo, monkeypatch):
    wiring.use_checkout(repo)
    monkeypatch.setattr(
        wiring, "installation_path", lambda package_file=None: str(repo)
    )
    rep = wiring.report()
    assert rep["wired_checkout"] == str(repo)
    assert rep["wiring_mismatch"] is False


def test_report_carries_the_build_identity(tmp_path, monkeypatch):
    """#911: the disclosure every surface reads carries the build identity —
    one owner (build_id), one string: the short commit a checkout runs."""
    root = _fake_checkout(tmp_path)
    (root / ".git" / "HEAD").write_text("ref: refs/heads/main\n")
    (root / ".git" / "refs" / "heads" / "main").write_text(
        "9ce14c9abcdef0123456789abcdef01234567\n"
    )
    monkeypatch.setattr(wiring, "current_checkout", lambda *a: root)
    assert wiring.report()["build"] == "9ce14c9"


def test_report_carries_no_build_for_a_packaged_install(monkeypatch):
    # Never fabricated: no git metadata, no hash — the version is the
    # identity and the line stays as today.
    monkeypatch.setattr(wiring, "current_checkout", lambda *a: None)
    assert wiring.report()["build"] is None


def test_installation_path_from_a_checkout_source_tree():
    # This process runs from a checkout: the package file sits under
    # src/type_as_you_speak, and the pyproject.toml above it names the
    # project — that root is the install path to disclose.
    path = wiring.installation_path()
    assert Path(path, "pyproject.toml").is_file()
    assert Path(path, "src/type_as_you_speak").is_dir()


def test_installation_path_from_a_managed_snapshot(tmp_path, monkeypatch):
    root = tmp_path / "install-root"
    (root / "environments" / "source-x").mkdir(parents=True)
    launcher = root / "tays"
    launcher.write_text("#!/bin/sh\n")
    launcher.chmod(0o755)
    (root / "venv").symlink_to(root / "environments" / "source-x")
    package = (
        root
        / "venv"
        / "lib"
        / "python3.14"
        / "site-packages"
        / "type_as_you_speak"
        / "wiring.py"
    )
    package.parent.mkdir(parents=True)
    package.write_text("")
    monkeypatch.setattr(wiring, "__file__", str(package))
    assert wiring.installation_path() == str(root)


def test_installation_path_falls_back_to_tays_home(tmp_path, monkeypatch):
    somewhere = tmp_path / "somewhere"
    somewhere.mkdir()
    monkeypatch.setattr(wiring, "__file__", str(somewhere / "wiring.py"))
    monkeypatch.setenv("TAYS_HOME", str(tmp_path / "custom-root"))
    assert wiring.installation_path() == str(tmp_path / "custom-root")


def test_installation_path_falls_back_to_the_prefix(tmp_path, monkeypatch):
    somewhere = tmp_path / "elsewhere"
    somewhere.mkdir()
    monkeypatch.setattr(wiring, "__file__", str(somewhere / "wiring.py"))
    monkeypatch.delenv("TAYS_HOME", raising=False)
    assert wiring.installation_path() == sys.prefix


def test_installation_path_stops_at_a_foreign_pyproject(tmp_path, monkeypatch):
    foreign = tmp_path / "foreign"
    (foreign / "pkg").mkdir(parents=True)
    (foreign / "pyproject.toml").write_text(
        '[project]\nname = "something-else"\n', encoding="utf-8"
    )
    monkeypatch.setenv("TAYS_HOME", str(tmp_path / "root"))
    monkeypatch.setattr(wiring, "__file__", str(foreign / "pkg" / "wiring.py"))
    # A pyproject.toml naming another project ends the checkout search —
    # the disclosure falls through to the install root, never the foreign
    # tree.
    assert wiring.installation_path() == str(tmp_path / "root")


def test_installation_path_tolerates_an_unreadable_pyproject(tmp_path, monkeypatch):
    broken = tmp_path / "broken-checkout"
    (broken / "pkg").mkdir(parents=True)
    (broken / "pyproject.toml").write_text("[project\nname = ", encoding="utf-8")
    monkeypatch.setenv("TAYS_HOME", str(tmp_path / "root"))
    monkeypatch.setattr(wiring, "__file__", str(broken / "pkg" / "wiring.py"))
    # An unparseable pyproject.toml is not a checkout — fall through rather
    # than disclose the wrong root.
    assert wiring.installation_path() == str(tmp_path / "root")


# ---- the CLI surface ------------------------------------------------------------------


def test_cli_use_checkout_and_snapshot_roundtrip(home, repo, capsys):
    assert cli.cmd_use_checkout(SimpleNamespace(path=str(repo))) == 0
    assert wiring.read_wiring() is not None
    assert cli.cmd_use_snapshot(SimpleNamespace()) == 0
    assert wiring.read_wiring() is None


def test_cli_refuses_with_a_clear_message(home, tmp_path, capsys):
    assert cli.cmd_use_checkout(SimpleNamespace(path=str(tmp_path))) == 1
    err = capsys.readouterr().err
    assert "tays:" in err
    assert wiring.read_wiring() is None


# ---- build identity: build_id() (issue #840) ------------------------------------


def test_build_id_is_none_without_a_checkout(monkeypatch):
    """A packaged install carries no git metadata: the disclosure then falls
    back to the version the header already shows."""
    monkeypatch.setattr(wiring, "current_checkout", lambda: None)
    assert wiring.build_id() is None


def _fake_checkout(tmp_path):
    root = tmp_path / "checkout"
    (root / ".git" / "refs" / "heads").mkdir(parents=True)
    return root


def test_build_id_reads_a_loose_branch_ref(tmp_path, monkeypatch):
    root = _fake_checkout(tmp_path)
    (root / ".git" / "HEAD").write_text("ref: refs/heads/main\n")
    (root / ".git" / "refs" / "heads" / "main").write_text(
        "9ce14c9abcdef0123456789abcdef01234567\n"
    )
    monkeypatch.setattr(wiring, "current_checkout", lambda: root)
    assert wiring.build_id() == "9ce14c9"


def test_build_id_reads_a_detached_head(tmp_path, monkeypatch):
    root = _fake_checkout(tmp_path)
    (root / ".git" / "HEAD").write_text("07b414a9e0f1d2c3b4a596877869504132233445\n")
    monkeypatch.setattr(wiring, "current_checkout", lambda: root)
    assert wiring.build_id() == "07b414a"


def test_build_id_reads_packed_refs(tmp_path, monkeypatch):
    root = _fake_checkout(tmp_path)
    (root / ".git" / "HEAD").write_text("ref: refs/heads/master\n")
    (root / ".git" / "packed-refs").write_text(
        "# pack-refs with: peeled fully-peeled sorted \n"
        "abc1234567890def1234567890abcdef1234567 refs/heads/master\n"
    )
    monkeypatch.setattr(wiring, "current_checkout", lambda: root)
    assert wiring.build_id() == "abc1234"


def test_build_id_is_none_when_git_metadata_is_missing(tmp_path, monkeypatch):
    root = _fake_checkout(tmp_path)
    import shutil as _sh

    _sh.rmtree(root / ".git")
    monkeypatch.setattr(wiring, "current_checkout", lambda: root)
    assert wiring.build_id() is None


def test_build_id_reads_a_linked_worktrees_ref(tmp_path, monkeypatch):
    """#849: a linked worktree's git dir holds HEAD, but the branch ref
    lives in the common dir — build_id follows the commondir pointer so
    the disclosure names the running HEAD there too."""
    common = tmp_path / "main" / ".git"
    (common / "refs" / "heads" / "fix").mkdir(parents=True)
    (common / "refs" / "heads" / "fix" / "x").write_text(
        "9ce14c9abcdef0123456789abcdef01234567\n"
    )
    wt_git = common / "worktrees" / "wt"
    wt_git.mkdir(parents=True)
    (wt_git / "HEAD").write_text("ref: refs/heads/fix/x\n")
    (wt_git / "commondir").write_text("../..\n")
    root = tmp_path / "wt"
    root.mkdir()
    (root / ".git").write_text(f"gitdir: {wt_git}\n")
    monkeypatch.setattr(wiring, "current_checkout", lambda: root)
    assert wiring.build_id() == "9ce14c9"


def test_build_id_reads_a_packed_ref_from_the_common_dir(tmp_path, monkeypatch):
    """#849: same for a ref that exists only in the common dir's
    packed-refs — the lookup must not stop at the worktree git dir."""
    common = tmp_path / "main" / ".git"
    common.mkdir(parents=True)
    (common / "packed-refs").write_text(
        "# pack-refs with: peeled fully-pealed sorted \n"
        "9ce14c9abcdef0123456789abcdef01234567 refs/heads/main\n"
    )
    wt_git = common / "worktrees" / "wt"
    wt_git.mkdir(parents=True)
    (wt_git / "HEAD").write_text("ref: refs/heads/main\n")
    (wt_git / "commondir").write_text("../..\n")
    root = tmp_path / "wt"
    root.mkdir()
    (root / ".git").write_text(f"gitdir: {wt_git}\n")
    monkeypatch.setattr(wiring, "current_checkout", lambda: root)
    assert wiring.build_id() == "9ce14c9"


def test_build_id_matches_the_real_checkout():
    """Running from this repository, the disclosure names the running HEAD."""
    import subprocess

    full = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    assert wiring.build_id() == full[:7]
