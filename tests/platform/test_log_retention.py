"""Bounded retention for the append-only logs (#26).

The logs are plain files under XDG_STATE_HOME. Detached sessions and GUI
children inherit the open descriptor, so the retention contract is: cap the
size only at the moments when we are about to become — or launch — the
writer, and never break a startup. Truncation (not deletion) keeps the inode
and the 0600 mode, so a writer holding an O_APPEND descriptor cannot be left
with an invisible, growing orphan file."""

import os
from types import SimpleNamespace

import pytest

from type_as_you_speak import cli

MB = 1024 * 1024


def _state(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    return cli._state_dir()


def test_oversized_log_is_truncated(tmp_path, monkeypatch):
    log = _state(tmp_path, monkeypatch) / "live.log"
    log.write_bytes(b"x" * (cli.MAX_LOG_BYTES + 1))
    log.chmod(0o600)
    cli._bounded_log(log)
    assert log.stat().st_size == 0
    if os.name != "nt":
        # chmod is a no-op on Windows (only the read-only bit applies), so the
        # mode is only guaranteed on POSIX (see test_privacy.py's skip).
        assert log.stat().st_mode & 0o777 == 0o600, "truncation must preserve the mode"


def test_small_log_is_untouched(tmp_path, monkeypatch):
    log = _state(tmp_path, monkeypatch) / "live.log"
    body = b"2026-11-28T00:00:00 START (detached) child_pid=1234\n"
    log.write_bytes(body)
    cli._bounded_log(log)
    assert log.read_bytes() == body


def test_missing_log_is_a_noop(tmp_path, monkeypatch):
    state = _state(tmp_path, monkeypatch)
    cli._bounded_log(state / "never-written.log")  # must not raise


@pytest.mark.skipif(
    os.name == "nt",
    reason="cmd_toggle is Linux-only (main() gates it; see test_daemon.py)",
)
def test_toggle_caps_the_previous_sessions_log_before_launching(tmp_path, monkeypatch):
    log = _state(tmp_path, monkeypatch) / "live.log"
    log.write_bytes(b"x" * (cli.MAX_LOG_BYTES + 1))
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path / "runtime"))
    monkeypatch.setattr(cli.time, "sleep", lambda _: None)
    monkeypatch.setattr(cli.system, "_notify", lambda *a, **kw: None)
    monkeypatch.setattr(cli.system, "_duck_off", lambda *a, **kw: None)
    monkeypatch.setattr(cli, "_privacy", SimpleNamespace(python_environment=lambda: {}))
    launched = []

    def popen(command, **kwargs):
        launched.append(command)
        return SimpleNamespace(poll=lambda: None, pid=4242)

    monkeypatch.setattr(cli.subprocess, "Popen", popen)
    # Log retention only — the start preflight has its own tests
    # (test_single_instance.py, #288 first-load walk).
    monkeypatch.setattr(cli.lifecycle, "_allow_start", lambda strict: True)
    monkeypatch.setattr(cli.lifecycle, "_start_blocked_hint", lambda engine, model: "")

    rc = cli.cmd_toggle(SimpleNamespace(model=None, json=False))

    assert rc == 0
    session = next((c for c in launched if c[-1] == "start"), None)
    assert session is not None, "the detached session must be launched"
    assert session[1:3] == ["-m", "type_as_you_speak"]
    body = log.read_bytes()
    assert b"x" * 100 not in body, "the oversized log must have been capped"
    assert len(body) < MB, "the log must stay bounded after the relaunch"
    assert b"START (detached)" in body, "the new session line must still be recorded"
