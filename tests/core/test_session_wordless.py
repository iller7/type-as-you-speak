# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""The wordless commit gate: a reading commits once it survives a re-decode
(the previous reading is a prefix of this one); words land per round, not per
word. The gate is dispatched on the engine provider's `has_word_timestamps`
capability — these tests register a fake blob engine, so they exercise the
session machinery without any model. Whisper's word-level tests stay in
test_session.py."""

from types import SimpleNamespace

import numpy as np

from type_as_you_speak import engine


def blob_session(
    monkeypatch,
    tmp_path,
    readings,
    hotwords="",
    prompt_tail_words=12,
    max_pending_s=8.0,
    injects_hotwords=False,
):
    clock = SimpleNamespace(now=1000.0)
    step = 0.5  # a speech chunk arrives every half second (continuous talking)
    monkeypatch.setattr(engine.session, "time", SimpleNamespace(time=lambda: clock.now))
    monkeypatch.setattr(engine.runtime, "ENGINE", "test-blob")
    monkeypatch.setattr(engine.runtime, "CHUNK_S", 1.0)
    monkeypatch.setattr(engine.runtime, "TRANSCRIBE_EVERY_S", 0.5)
    monkeypatch.setattr(engine.runtime, "MIN_PENDING_S", 0.7)
    monkeypatch.setattr(engine.runtime, "MAX_PENDING_S", max_pending_s)
    monkeypatch.setattr(engine.runtime, "COMMIT_LAG_S", 1.2)
    monkeypatch.setattr(
        engine.runtime, "SILENCE_COMMIT_S", 100.0
    )  # force the gate branch
    monkeypatch.setattr(engine.runtime, "SILENCE_TIMEOUT_S", 0.0)  # no auto-stop
    monkeypatch.setattr(engine.runtime, "MAX_SESSION_S", 600.0)
    monkeypatch.setattr(engine.runtime, "VAD_THRESHOLD", 0.5)
    monkeypatch.setattr(engine.runtime, "LANG", "en")
    monkeypatch.setattr(engine.runtime, "PROMPT_TAIL_WORDS", prompt_tail_words)
    monkeypatch.setattr(engine.runtime, "HOTWORDS", hotwords)
    monkeypatch.setattr(
        engine.runtime, "HOTWORD_ENTRIES", [w for w in hotwords.split(",") if w]
    )
    monkeypatch.setattr(engine.runtime, "_stop", {"flag": False})
    monkeypatch.setattr(
        engine.runtime,
        "RUNTIME",
        {"engine": "test-blob", "model": "fake-blob", "device": "cpu"},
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

    def transcribe(model, audio, prompt=None):
        audio = np.asarray(audio)
        if audio.size and not np.any(audio):
            return ""  # a silent region — not a scripted round
        calls.append({"audio_s": audio.size / 16000, "context": prompt})
        reading = readings[min(state["i"], len(readings) - 1)]
        state["i"] += 1
        return reading

    # A blob engine: no word timestamps, one text reading per call. Registered
    # for the duration of the test only (monkeypatch restores the registry).
    monkeypatch.setitem(
        engine.engines._PROVIDERS,
        "test-blob",
        engine.engines.EngineProvider(
            name="test-blob",
            has_word_timestamps=False,
            build=lambda: object(),
            transcribe=transcribe,
            injects_hotwords=injects_hotwords,
        ),
    )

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
    s = blob_session(monkeypatch, tmp_path, ["hello world"])
    assert s.run(speech(1)) == 0
    assert s.typed == ["hello world"]


def test_reading_commits_only_after_it_survives_a_redecode(monkeypatch, tmp_path):
    readings = ["let's", "let's ship it", "let's ship it now"] * 3
    s = blob_session(monkeypatch, tmp_path, readings)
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
    s = blob_session(monkeypatch, tmp_path, readings)
    s.run(speech(10))
    contexts = [c["context"] for c in s.calls]
    assert "let's" in contexts
    assert "let's ship it" in contexts


def test_churned_reading_holds_until_it_stabilises(monkeypatch, tmp_path):
    # the boundary word flips between rounds ("match" -> "mesh"): the flip
    # must never be typed; only the stabilised reading commits
    readings = ["newcastle match", "newcastle mesh", "newcastle mesh", "newcastle mesh"]
    s = blob_session(monkeypatch, tmp_path, readings)
    assert s.run(speech(8)) == 0
    assert all("match" not in t for t in s.typed)
    assert s.typed == ["newcastle mesh"]


def test_max_pending_guard_forces_progress_under_churn(monkeypatch, tmp_path):
    # the reading never survives a re-decode and pending keeps growing: the
    # max-pending guard force-commits the current best reading so the session
    # still makes progress
    s = blob_session(
        monkeypatch, tmp_path, ["alpha beta", "alpha gamma"], max_pending_s=0.5
    )
    assert s.run(speech(6)) == 0
    assert s.typed and s.typed[0] == "alpha beta"


def test_whole_commit_drops_the_committed_region(monkeypatch, tmp_path):
    # the walk's triple sentence (2026-12-15): the max-pending guard
    # force-commits the whole reading, and a wall-time retention window
    # kept the committed region too — the next round re-transcribed it,
    # and a drifted re-transcription (a hallucinated tail makes the
    # reading LONGER than the committed text) slips past both echo guards
    # and is typed whole. The region is on screen, so the advance must
    # drop it: the second round sees only audio spoken after the commit.
    s = blob_session(
        monkeypatch,
        tmp_path,
        ["alpha beta gamma delta", "epsilon"],
        max_pending_s=0.5,
    )
    assert s.run(speech(4)) == 0
    assert s.typed[0] == "alpha beta gamma delta"
    # round 1's audio was the 1.0s first chunk; round 2 must get the
    # post-commit tail (≈1.0s of new speech), not the whole buffer again
    assert s.calls[1]["audio_s"] <= 1.1
    assert all("alpha" not in t for t in s.typed[1:])


def test_force_commit_drops_truncation_punctuation(monkeypatch, tmp_path):
    # the walk's "were. Lined" (2026-12-15): the max-pending guard fires
    # while the utterance is still flowing (a real pause takes the
    # commit_lag==0 path, where a sentence-ender is genuine), so one at
    # the reading's end is the model punctuating truncated audio — typing
    # it would split the sentence at an arbitrary timing boundary. The
    # force-commit drops it and the continuation lands lowercase. The
    # script ends mid-utterance, like the walk: the final period belongs
    # to the pause/final commits, which keep it.
    s = blob_session(
        monkeypatch,
        tmp_path,
        ["they were.", "lined up to greet him"],
        max_pending_s=0.5,
    )
    silence = [np.zeros(16000, dtype=np.float32) for _ in range(5)]
    assert s.run(speech(2) + silence) == 0
    assert s.typed == ["they were", " lined up to greet him"]


def test_hallucination_only_reading_is_never_typed(monkeypatch, tmp_path):
    s = blob_session(monkeypatch, tmp_path, ["Thanks for watching!"])
    assert s.run(speech(2)) == 3
    assert s.typed == []


def test_hotword_leak_reading_is_dropped(monkeypatch, tmp_path):
    # an engine that injects the hotwords into the decode can re-emit the
    # prompt as "transcription" — a reading naming 3+ of them is the leak
    s = blob_session(
        monkeypatch,
        tmp_path,
        ["for the glue productised per-disk of all"],
        hotwords="glue, productised, per-disk",
        injects_hotwords=True,
    )
    assert s.run(speech(2)) == 3
    assert s.typed == []


def test_hotword_reading_commits_when_engine_does_not_inject(monkeypatch, tmp_path):
    # an engine without a prompt API never receives the hotwords: a reading
    # naming them is genuine dictation — the leak guard must not drop it
    s = blob_session(
        monkeypatch,
        tmp_path,
        ["for the glue productised per-disk of all"],
        hotwords="glue, productised, per-disk",
    )
    assert s.run(speech(2)) == 0
    assert s.typed == ["for the glue productised per-disk of all"]


def test_empty_reading_holds_and_retries(monkeypatch, tmp_path):
    # an empty reading never becomes the gate baseline (else every later
    # reading would "survive" an empty re-decode and commit as empty)
    s = blob_session(monkeypatch, tmp_path, ["", "", "it worked"])
    assert s.run(speech(6)) == 0
    assert s.typed == ["it worked"]


def test_on_screen_echo_advances_without_retyping(monkeypatch, tmp_path):
    # a later reading re-emits a span an earlier round already committed, and
    # the echo is NOT at the prompt tail (tail capped at 2 words), so
    # strip_echo can't catch it — already_on_screen must: advance, don't type
    s = blob_session(
        monkeypatch,
        tmp_path,
        ["alpha beta", "alpha beta gamma delta", "alpha beta gamma delta"],
        prompt_tail_words=2,
    )
    assert s.run(speech(8)) == 0
    assert s.typed == ["alpha beta", " gamma delta"]


def test_stale_silence_buffer_is_dropped(monkeypatch, tmp_path):
    # a dead buffer (no speech in it) must be dropped, not re-decoded forever
    s = blob_session(monkeypatch, tmp_path, ["hi there"])
    silence = [np.zeros(16000, dtype=np.float32) for _ in range(4)]
    assert s.run(silence) == 3
    assert s.typed == []
    assert s.calls == []
