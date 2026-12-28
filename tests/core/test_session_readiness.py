import json
import time
from types import SimpleNamespace

import pytest

from type_as_you_speak import cli, state_files


def _stub_status(monkeypatch, tmp_path, running):
    monkeypatch.setattr(cli.system, "_is_running", lambda: (running, 123))
    monkeypatch.setattr(cli.system, "_state_dir", lambda: tmp_path)
    # The state-file protocol resolves its own directory (#697): point the
    # owner at the same tmp dir the system-level patches use.
    monkeypatch.setattr(state_files, "state_dir", lambda: tmp_path)
    monkeypatch.setattr(cli.status, "_cpu_name", lambda: None)


@pytest.mark.parametrize(
    "live",
    [
        None,
        [],
        {"pid": 123},
        {"pid": 123, "state": "unknown"},
        {"pid": 999, "state": "listening"},
    ],
)
def test_running_process_without_confirmed_readiness_is_preparing(
    monkeypatch, tmp_path, live
):
    monkeypatch.setattr(cli.system, "_is_running", lambda: (True, 123))
    monkeypatch.setattr(cli.system, "_state_dir", lambda: tmp_path)
    monkeypatch.setattr(state_files, "state_dir", lambda: tmp_path)
    monkeypatch.setattr(cli.status, "_cpu_name", lambda: None)
    (tmp_path / "live.json").write_text(json.dumps(live))
    status = cli._status_dict()
    assert status["running"] is True
    assert status["state"] == "preparing"


def test_matching_live_session_can_report_listening(monkeypatch, tmp_path):
    monkeypatch.setattr(cli.system, "_is_running", lambda: (True, 123))
    monkeypatch.setattr(cli.system, "_state_dir", lambda: tmp_path)
    monkeypatch.setattr(state_files, "state_dir", lambda: tmp_path)
    monkeypatch.setattr(cli.status, "_cpu_name", lambda: None)
    (tmp_path / "live.json").write_text(json.dumps({"pid": 123, "state": "listening"}))
    assert cli._status_dict()["state"] == "listening"


def test_matching_live_session_can_report_ready(monkeypatch, tmp_path):
    # #649: "ready" (model up, waiting for speech) is a confirmed live
    # state like listening/processing — status forwards it, not "preparing".
    monkeypatch.setattr(cli.system, "_is_running", lambda: (True, 123))
    monkeypatch.setattr(cli.system, "_state_dir", lambda: tmp_path)
    monkeypatch.setattr(state_files, "state_dir", lambda: tmp_path)
    monkeypatch.setattr(cli.status, "_cpu_name", lambda: None)
    (tmp_path / "live.json").write_text(json.dumps({"pid": 123, "state": "ready"}))
    assert cli._status_dict()["state"] == "ready"


def test_detached_launch_does_not_announce_listening(monkeypatch, tmp_path, capsys):
    events = []
    monkeypatch.setattr(cli.system, "_prepare_env", lambda: None)
    monkeypatch.setattr(cli.system, "_is_running", lambda: (False, None))
    monkeypatch.setattr(cli.system, "_logfile", lambda: tmp_path / "session.log")
    monkeypatch.setattr(cli.system, "_log_line", lambda _: None)
    monkeypatch.setattr(cli.time, "sleep", lambda _: None)
    monkeypatch.setattr(
        cli.system, "_notify", lambda summary, body: events.append(summary)
    )

    def launch(*args, **kwargs):
        events.append("launch")
        return SimpleNamespace(poll=lambda: None, pid=123)

    monkeypatch.setattr(cli.subprocess, "Popen", launch)
    # Launch mechanics only — the start preflight has its own tests
    # (test_single_instance.py, #288 first-load walk).
    monkeypatch.setattr(cli.lifecycle, "_allow_start", lambda strict: True)
    monkeypatch.setattr(cli.lifecycle, "_start_blocked_hint", lambda engine, model: "")
    assert cli.cmd_toggle(SimpleNamespace(json=False)) == 0
    assert events == ["Preparing dictation…", "launch"]
    assert "Listening… speak now" not in capsys.readouterr().out


def test_toggle_wording_matches_the_gated_listening_notification(
    monkeypatch, tmp_path, capsys
):
    # #771: the Listening notification fires on the first VAD-positive chunk
    # (#579's gate), so it can never arrive before the user speaks. The old
    # body ("Wait for the Listening notification before speaking") is an
    # unfillable instruction — a user who follows it literally waits for a
    # signal that cannot come and stops a working session. The wording must
    # say when to start speaking (once the model is ready) and cast the
    # Listening notification as the capture confirmation, on both surfaces.
    notified = {}
    monkeypatch.setattr(cli.system, "_prepare_env", lambda: None)
    monkeypatch.setattr(cli.system, "_is_running", lambda: (False, None))
    monkeypatch.setattr(cli.system, "_logfile", lambda: tmp_path / "session.log")
    monkeypatch.setattr(cli.system, "_log_line", lambda _: None)
    monkeypatch.setattr(cli.time, "sleep", lambda _: None)

    def notify(summary, body):
        notified["summary"] = summary
        notified["body"] = body

    monkeypatch.setattr(cli.system, "_notify", notify)
    monkeypatch.setattr(
        cli.subprocess,
        "Popen",
        lambda *a, **kw: SimpleNamespace(poll=lambda: None, pid=123),
    )
    monkeypatch.setattr(cli.lifecycle, "_allow_start", lambda strict: True)
    monkeypatch.setattr(cli.lifecycle, "_start_blocked_hint", lambda engine, model: "")
    assert cli.cmd_toggle(SimpleNamespace(json=False)) == 0

    body = notified["body"].lower()
    out = capsys.readouterr().out.lower()
    assert "wait for the listening" not in body
    assert "wait for the listening" not in out
    assert "once the model is ready" in body
    assert "once the model is ready" in out
    assert "confirms" in body


def test_json_launch_remains_json_only(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(cli.system, "_prepare_env", lambda: None)
    monkeypatch.setattr(cli.system, "_is_running", lambda: (False, None))
    monkeypatch.setattr(cli.system, "_logfile", lambda: tmp_path / "session.log")
    monkeypatch.setattr(cli.system, "_log_line", lambda _: None)
    monkeypatch.setattr(cli.time, "sleep", lambda _: None)
    monkeypatch.setattr(
        cli.system, "_notify", lambda *a: pytest.fail("parent notification")
    )
    monkeypatch.setattr(
        cli.status, "_status_dict", lambda: {"running": True, "state": "preparing"}
    )
    monkeypatch.setattr(
        cli.subprocess,
        "Popen",
        lambda *a, **kw: SimpleNamespace(poll=lambda: None, pid=123),
    )
    # Launch mechanics only — the start preflight has its own tests
    # (test_single_instance.py, #288 first-load walk).
    monkeypatch.setattr(cli.lifecycle, "_allow_start", lambda strict: True)
    monkeypatch.setattr(cli.lifecycle, "_start_blocked_hint", lambda engine, model: "")
    assert cli.cmd_toggle(SimpleNamespace(json=True)) == 0
    assert json.loads(capsys.readouterr().out) == {
        "running": True,
        "state": "preparing",
    }


def test_status_level_is_a_number_when_running_and_fresh(monkeypatch, tmp_path):
    _stub_status(monkeypatch, tmp_path, running=True)
    (tmp_path / "level.json").write_text(json.dumps({"level": 0.42, "ts": time.time()}))
    assert cli._status_dict()["level"] == 0.42


def test_status_level_is_null_when_the_file_is_absent(monkeypatch, tmp_path):
    _stub_status(monkeypatch, tmp_path, running=True)
    assert cli._status_dict()["level"] is None


def test_status_level_is_null_when_the_sample_is_stale(monkeypatch, tmp_path):
    _stub_status(monkeypatch, tmp_path, running=True)
    (tmp_path / "level.json").write_text(
        json.dumps({"level": 0.42, "ts": time.time() - 5.0})
    )
    assert cli._status_dict()["level"] is None


def test_status_level_is_null_when_not_running(monkeypatch, tmp_path):
    # A recent sample must not leak into the status of a stopped session.
    _stub_status(monkeypatch, tmp_path, running=False)
    (tmp_path / "level.json").write_text(json.dumps({"level": 0.42, "ts": time.time()}))
    assert cli._status_dict()["level"] is None


def test_write_level_publishes_and_clears(monkeypatch, tmp_path):
    # The writer resolves its path from XDG_STATE_HOME (like the reader), so
    # point it at a fresh dir and exercise the real atomic write + clear.
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    state_files.write_level(0.3)
    p = state_files.level_file()
    assert p.exists()
    payload = json.loads(p.read_text())
    assert payload["level"] == 0.3
    assert "ts" in payload
    state_files.clear_level()
    assert not p.exists()
