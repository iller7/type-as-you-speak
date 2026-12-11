# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""The Qwen (wordless) commit gate: a reading commits once it survives a
re-decode (previous reading is a prefix of this one); words land per round,
not per word. Whisper's word-level tests stay in test_session.py."""

from types import SimpleNamespace

import numpy as np

from type_as_you_speak import engine


def qwen_session(monkeypatch, tmp_path, readings, hotwords=""):
    clock = SimpleNamespace(now=1000.0)
    step = 0.5  # a speech chunk arrives every half second (continuous talking)
    monkeypatch.setattr(engine.session, "time", SimpleNamespace(time=lambda: clock.now))
    monkeypatch.setattr(engine.runtime, "ENGINE", "qwen")
    monkeypatch.setattr(engine.runtime, "CHUNK_S", 1.0)
    monkeypatch.setattr(engine.runtime, "TRANSCRIBE_EVERY_S", 0.5)
    monkeypatch.setattr(engine.runtime, "MIN_PENDING_S", 0.7)
    monkeypatch.setattr(engine.runtime, "MAX_PENDING_S", 8.0)
    monkeypatch.setattr(engine.runtime, "COMMIT_LAG_S", 1.2)
    monkeypatch.setattr(
        engine.runtime, "SILENCE_COMMIT_S", 100.0
    )  # force the gate branch
    monkeypatch.setattr(engine.runtime, "SILENCE_TIMEOUT_S", 0.0)  # no auto-stop
    monkeypatch.setattr(engine.runtime, "MAX_SESSION_S", 600.0)
    monkeypatch.setattr(engine.runtime, "VAD_THRESHOLD", 0.5)
    monkeypatch.setattr(engine.runtime, "LANG", "en")
    monkeypatch.setattr(engine.runtime, "PROMPT_TAIL_WORDS", 12)
    monkeypatch.setattr(engine.runtime, "HOTWORDS", hotwords)
    monkeypatch.setattr(
        engine.runtime, "HOTWORD_ENTRIES", [w for w in hotwords.split(",") if w]
    )
    monkeypatch.setattr(engine.runtime, "_stop", {"flag": False})
    monkeypatch.setattr(
        engine.runtime,
        "RUNTIME",
        {"engine": "qwen", "model": "qwen3-asr-0.6b", "device": "cuda"},
    )
    monkeypatch.setattr(
        engine.runtime, "WHISPER_HALLUCINATION_TAILS", ["thanks for watching"]
    )
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))

    typed, calls = [], []
    monkeypatch.setattr(engine.typing, "notify_ready", lambda: None, raising=False)
    monkeypatch.setattr(engine.typing, "notify_done", lambda: None)
    monkeypatch.setattr(
        engine.typing, "make_type", lambda: lambda t: typed.append(t) or True
    )

    def vad(audio):
        blocks = np.asarray(audio).reshape(-1, 512)
        return (np.max(np.abs(blocks), axis=1) > 0).astype(np.float32)

    state = {"i": 0}

    def transcribe_qwen(model, audio, context=None):
        audio = np.asarray(audio)
        if audio.size and not np.any(audio):
            return "English", ""  # warmup (silence) — not a scripted round
        calls.append({"audio_s": audio.size / 16000, "context": context})
        reading = readings[min(state["i"], len(readings) - 1)]
        state["i"] += 1
        return "English", reading

    monkeypatch.setattr(engine.qwen_asr, "transcribe_qwen", transcribe_qwen)

    def run(chunks):
        it = iter(chunks)

        def read_chunk(**kwargs):
            clock.now += step
            return next(it, None)

        reader = SimpleNamespace(
            read_chunk=read_chunk,
            close=lambda: None,
            _src="",
            _buf=b"",
            _thread=SimpleNamespace(is_alive=lambda: False),
        )
        return engine.run_session(reader, clock.now, prepared=(object(), vad))

    return SimpleNamespace(run=run, typed=typed, calls=calls, vad=vad)


def speech(n):
    return [np.ones(16000, dtype=np.float32) for _ in range(n)]


def test_whole_reading_flushes_at_session_end(monkeypatch, tmp_path):
    s = qwen_session(monkeypatch, tmp_path, ["hello world"])
    assert s.run(speech(1)) == 0
    assert s.typed == ["hello world"]


def test_reading_commits_only_after_it_survives_a_redecode(monkeypatch, tmp_path):
    readings = ["let's", "let's ship it", "let's ship it now"] * 3
    s = qwen_session(monkeypatch, tmp_path, readings)
    assert s.run(speech(10)) == 0
    # per-round landing: the survived part each round; the fresh tail rides
    # along only once it has survived itself (commit() leads with a space
    # after the first chunk)
    assert s.typed == ["let's", " ship it", " now"]
    # committed text as one sentence (the capture panel shows exactly this)
    import json

    payload = json.loads(
        (tmp_path / "type-as-you-speak" / "transcript.json").read_text()
    )
    assert payload["text"] == "let's ship it now"


def test_committed_tail_feeds_back_as_context(monkeypatch, tmp_path):
    readings = ["let's", "let's ship it", "let's ship it now"] * 3
    s = qwen_session(monkeypatch, tmp_path, readings)
    s.run(speech(10))
    contexts = [c["context"] for c in s.calls]
    assert "let's" in contexts
    assert "let's ship it" in contexts


def test_churned_reading_holds_until_it_stabilises(monkeypatch, tmp_path):
    # the boundary word flips between rounds ("match" -> "mesh"): the flip
    # must never be typed; only the stabilised reading commits
    readings = ["newcastle match", "newcastle mesh", "newcastle mesh", "newcastle mesh"]
    s = qwen_session(monkeypatch, tmp_path, readings)
    assert s.run(speech(8)) == 0
    assert all("match" not in t for t in s.typed)
    assert s.typed == ["newcastle mesh"]


def test_hallucination_only_reading_is_never_typed(monkeypatch, tmp_path):
    s = qwen_session(monkeypatch, tmp_path, ["Thanks for watching!"])
    assert s.run(speech(2)) == 3
    assert s.typed == []


def test_hotword_leak_reading_is_dropped(monkeypatch, tmp_path):
    s = qwen_session(
        monkeypatch,
        tmp_path,
        ["for the glue productised per-disk of all"],
        hotwords="glue, productised, per-disk",
    )
    assert s.run(speech(2)) == 3
    assert s.typed == []


def test_empty_reading_holds_and_retries(monkeypatch, tmp_path):
    s = qwen_session(monkeypatch, tmp_path, ["", "", "it worked"])
    assert s.run(speech(6)) == 0
    assert s.typed == ["it worked"]


def test_stale_silence_buffer_is_dropped(monkeypatch, tmp_path):
    # a dead buffer (no speech in it) must be dropped, not re-decoded forever
    s = qwen_session(monkeypatch, tmp_path, ["hi there"])
    silence = [np.zeros(16000, dtype=np.float32) for _ in range(4)]
    assert s.run(silence) == 3
    assert s.typed == []
    assert s.calls == []
