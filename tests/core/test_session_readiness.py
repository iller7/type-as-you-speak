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


def _toggle_harness(monkeypatch, tmp_path, notified):
    """cmd_toggle's launch mechanics with the notification captured."""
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


def test_toggle_wording_announces_the_ready_notification(monkeypatch, tmp_path, capsys):
    # #774: the start flow is preparing -> ready. The toggle wording must
    # not promise the dropped Listening prompt (the old body was an
    # unfillable instruction — #771); it tells the user to wait for the
    # ready notification, on both surfaces.
    notified = {}
    _toggle_harness(monkeypatch, tmp_path, notified)
    assert cli.cmd_toggle(SimpleNamespace(json=False)) == 0

    body = notified["body"].lower()
    out = capsys.readouterr().out.lower()
    assert "listening" not in body
    assert "listening" not in out
    assert "notification when the model is ready" in body
    assert "notification when ready" in out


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


def _run_session_harness(monkeypatch):
    """run_session through preparation + the chunk loop with the notification
    surface captured — the _mini_session_harness shape of test_resident.py,
    trimmed to what the #774 notification-flow tests touch."""
    import numpy as np

    from type_as_you_speak import engine

    settings = dict(
        SR=16000,
        CHUNK_S=0.3,
        TRANSCRIBE_EVERY_S=1e12,
        MIN_PENDING_S=0.7,
        MAX_SESSION_S=600,
        VAD_THRESHOLD=0.5,
        PREROLL_S=2.0,
        LANG="en",
        PROMPT_TAIL_WORDS=12,
        HOTWORDS="",
        HOTWORD_ENTRIES=[],
        NO_REPEAT_NGRAM_SIZE=2,
        CONDITION_ON_PREVIOUS_TEXT=False,
        SILENCE_TIMEOUT_S=1.0,
        _stop={"flag": False, "cancel": False},
        RUNTIME={"model": "fake", "device": "cpu"},
    )
    for name, value in settings.items():
        monkeypatch.setattr(engine.runtime, name, value)
    monkeypatch.setattr(
        engine.session, "time", SimpleNamespace(time=lambda: 1e6, sleep=lambda _s: None)
    )
    monkeypatch.setattr(engine.typing, "notify_done", lambda: None)
    # #796: the outcome signal must not reach the desktop either.
    monkeypatch.setattr(engine.typing, "notify_undelivered", lambda: None)
    monkeypatch.setattr(engine.typing, "make_type", lambda: lambda text: True)
    return engine, np


def test_preparation_end_announces_ready(monkeypatch):
    # #774: the go-ahead notification fires when preparation completes (the
    # #649 publishable moment — model up, VAD warm), not on first speech.
    engine, np = _run_session_harness(monkeypatch)
    notified = []
    monkeypatch.setattr(engine.typing, "notify_ready", lambda: notified.append(True))

    def exhausted_reader():
        return SimpleNamespace(
            read_chunk=lambda **kw: None,
            close=lambda: None,
            _src="",
            _buf=b"",
            _thread=SimpleNamespace(is_alive=lambda: False),
        )

    def silence_vad(arr):
        return np.zeros(max(1, len(arr) // 512), dtype=np.float32)

    # The resident marker skips the warmup decode — this test is about the
    # notification, not the model.
    model = SimpleNamespace(resident=True)
    engine.run_session(exhausted_reader(), 1e6, prepared=(model, silence_vad))
    assert notified == [True]


def test_first_speech_stays_silent(monkeypatch):
    # #774 over #579's notification gating: the listening transition (first
    # VAD-positive chunk) still publishes state and log, but no longer
    # notifies — the go-ahead notification already fired at preparation end,
    # and a first-speech prompt is noise.
    engine, np = _run_session_harness(monkeypatch)
    notified = []
    monkeypatch.setattr(engine.typing, "notify_ready", lambda: notified.append(True))

    def speech_vad(arr):
        return np.ones(max(1, len(arr) // 512), dtype=np.float32)

    chunks = [np.zeros(4800, dtype=np.float32)]

    def one_chunk_reader():
        def read_chunk(timeout_s=1.0):
            return chunks.pop() if chunks else None

        return SimpleNamespace(
            read_chunk=read_chunk,
            close=lambda: None,
            _src="",
            _buf=b"",
            _thread=SimpleNamespace(is_alive=lambda: False),
        )

    model = SimpleNamespace(resident=True)
    engine.run_session(one_chunk_reader(), 1e6, prepared=(model, speech_vad))
    # Exactly one go-ahead — the preparation end. The speech flip publishes
    # "listening" but adds no announcement.
    assert notified == [True]
    assert engine.runtime.RUNTIME["state"] == "listening"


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
