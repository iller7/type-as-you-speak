"""Provenance disclosure (#581): when the stable launcher resolves into a
different environment than the invoking interpreter, writers must say so
instead of silently wiring entries for the other install."""

from pathlib import Path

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
