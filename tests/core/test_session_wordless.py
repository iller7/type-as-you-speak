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
    overlap_s=1.5,
    silence_commit_s=100.0,
    chunk_s=1.0,
):
    clock = SimpleNamespace(now=1000.0)
    step = 0.5  # a speech chunk arrives every half second (continuous talking)
    monkeypatch.setattr(engine.session, "time", SimpleNamespace(time=lambda: clock.now))
    monkeypatch.setattr(engine.runtime, "ENGINE", "test-blob")
    monkeypatch.setattr(engine.runtime, "CHUNK_S", chunk_s)
    monkeypatch.setattr(engine.runtime, "TRANSCRIBE_EVERY_S", 0.5)
    monkeypatch.setattr(engine.runtime, "MIN_PENDING_S", 0.7)
    monkeypatch.setattr(engine.runtime, "MAX_PENDING_S", max_pending_s)
    monkeypatch.setattr(engine.runtime, "COMMIT_LAG_S", 1.2)
    monkeypatch.setattr(
        engine.runtime, "SILENCE_COMMIT_S", silence_commit_s
    )  # default: force the gate branch
    monkeypatch.setattr(engine.runtime, "OVERLAP_S", overlap_s)
    monkeypatch.setattr(engine.runtime, "SILENCE_TIMEOUT_S", 0.0)  # no auto-stop
    monkeypatch.setattr(engine.runtime, "MAX_SESSION_S", 600.0)
    monkeypatch.setattr(engine.runtime, "VAD_THRESHOLD", 0.5)
    monkeypatch.setattr(engine.runtime, "LANG", "en")
    monkeypatch.setattr(engine.runtime, "PROMPT_TAIL_WORDS", prompt_tail_words)
    monkeypatch.setattr(engine.runtime, "HOTWORDS", hotwords)
    monkeypatch.setattr(
        engine.runtime, "HOTWORD_ENTRIES", [w for w in hotwords.split(",") if w]
    )
    monkeypatch.setattr(engine.runtime, "STOPS", {"flag": False})
    monkeypatch.setattr(
        engine.runtime,
        "RUNTIME",
        {"engine": "test-blob", "model": "fake-blob", "device": "cpu"},
    )
    monkeypatch.setattr(
        engine.runtime, "WHISPER_HALLUCINATION_TAILS", ["thanks for watching"]
    )
    # Replace-at-end (#468) talks to the desktop a11y bus: keep it out of the
    # suite by default — dedicated tests opt in.
    monkeypatch.setattr(engine.runtime, "REPLACE_AT_END", False)
    # Voice commands (#430) are always-on in production; pin them off so no
    # test depends on the built-in vocabulary or the developer's commands
    # file (the same hermeticity contract as the other session fixtures).
    monkeypatch.setattr(engine.runtime, "VOICE_COMMANDS", False)
    monkeypatch.setattr(engine.runtime, "VOICE_COMMAND_TABLE", {})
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

    def run(chunks, model=None):
        it = iter(chunks)

        def read_chunk(**kwargs):
            clock.now += step
            return next(it, None)

        reader = SimpleNamespace(
            read_chunk=read_chunk,
            close=lambda: None,
            is_realtime=False,
            describe=lambda: "drain=EOF, buf=0b, thread_alive=False",
        )
        return engine.run_session(
            reader, prepared=(model if model is not None else object(), vad)
        )

    return SimpleNamespace(run=run, typed=typed, calls=calls, vad=vad)


def speech(n, samples=16000):
    # The default is 1.0 s at runtime.SR — the harness's default CHUNK_S.
    # A test that pins a different chunk_s must pass its chunk's own sample
    # count: the loop books pending duration by the chunk's true length
    # (#871), so chunks match the pinned cadence the way production
    # delivers them (full CHUNK_S chunks, a partial only at EOF).
    return [np.ones(samples, dtype=np.float32) for _ in range(n)]


def test_whole_reading_flushes_at_session_end(monkeypatch, tmp_path):
    s = blob_session(monkeypatch, tmp_path, ["hello world"])
    assert s.run(speech(1)) == 0
    assert s.typed == ["hello world"]


def test_a_resident_blob_model_bypasses_the_provider(monkeypatch, tmp_path):
    # Maintainer decision (2026-12-28, recorded on #427): with a resident
    # model the blob round consumes the holder's text over the resident
    # seam — the provider's transcribe is never called.
    s = blob_session(monkeypatch, tmp_path, ["hello world"])
    provider = engine.engines._PROVIDERS["test-blob"]

    def fail_provider(model, audio, prompt=None):
        raise AssertionError(
            "the provider transcribe must not run for a resident model"
        )

    monkeypatch.setattr(provider, "transcribe", fail_provider)
    resident_model = SimpleNamespace(
        resident=True, transcribe_blob=lambda audio, prompt=None: "hello world"
    )
    assert s.run(speech(1), model=resident_model) == 0
    assert s.typed == ["hello world"]
    assert s.calls == []  # the provider transcribe was never called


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


def test_whole_commit_retains_the_boundary_tail(monkeypatch, tmp_path):
    # #448: a whole commit consumes the region EXCEPT its tail (overlap_s),
    # so the next round re-hears the boundary in full — a word truncated at
    # the region edge is recovered there. The retention is bounded: the
    # walk's triple sentence (2026-12-15) was an unbounded wall-time window
    # re-transcribing the whole committed region; a faithful re-hearing of
    # the retained tail strips to nothing and is never re-typed.
    s = blob_session(
        monkeypatch,
        tmp_path,
        ["alpha beta gamma delta", "epsilon"],
        max_pending_s=0.5,
        overlap_s=0.5,
    )
    assert s.run(speech(4)) == 0
    assert s.typed[0] == "alpha beta gamma delta"
    # round 2 decodes the retained 0.5s tail + the 1.0s new chunk (the old
    # consume-everything advance would have decoded just the new chunk)
    assert s.calls[1]["audio_s"] == 1.5
    assert all("alpha" not in t for t in s.typed[1:])


def test_boundary_word_dropped_by_whole_commit_is_recovered(monkeypatch, tmp_path):
    # #448 recovery: the force commit's reading truncates the region edge and
    # drops the word there ("delta"); the retained tail is re-heard in full
    # by the next round, and the extension commits once it survives a
    # re-decode. The word is typed exactly once, after the boundary.
    # Pacing: chunks are 0.3 s — the pinned CHUNK_S — so each books 0.3 s of
    # pending (the first round needs pending_dur >= MIN_PENDING_S, so it
    # fires on chunk 3); the force guard fires on round 3 (2.0 + 0.3 > 1.4)
    # and rounds 4-5 stay gated (0.5 + 0.3, +0.3 <= 1.4) — the re-decode
    # rounds the recovery needs.
    s = blob_session(
        monkeypatch,
        tmp_path,
        [
            "alpha beta",  # 1: hold (first reading)
            "alpha beta gamma",  # 2: survived -> "alpha beta" typed
            "alpha beta gamma",  # 3: FORCE — edge truncated, "delta" dropped
            "alpha beta gamma delta",  # 4: re-decode — boundary in full
            "alpha beta gamma delta epsilon",  # 5: extension survived
            "alpha beta gamma delta epsilon zeta",  # 6: final commit
        ],
        max_pending_s=1.4,
        overlap_s=0.5,
        chunk_s=0.3,
    )
    assert s.run(speech(7, 4800)) == 0  # 4800 samples = 0.3 s at runtime.SR
    joined = " ".join(s.typed)
    # "delta" was in the audio and in round 3's window, dropped by the force
    # reading, and recovered by the gated re-decode — typed exactly once
    assert joined.count("delta") == 1
    assert s.typed[1] == " gamma"  # the force commit itself typed no "delta"
    assert s.typed[2] == " delta"  # the survival-gated extension, verbatim
    assert " epsilon" in joined  # the growth rode along after surviving


def test_drifted_boundary_retranscription_is_held_not_typed(monkeypatch, tmp_path):
    # the walk's triple sentence (2026-12-15), bounded form: the retained
    # tail is re-heard, but the re-hearing DRIFTS ("delta" -> "vet") — the
    # drifted extension churns against the gate baseline and is never typed;
    # only the stabilised extension commits. (The pre-#448 fix consumed the
    # region entirely; retention re-opens the re-hearing, the survival gate
    # is what keeps it from re-typing drift.)
    # Pacing: chunks are 0.3 s — the pinned CHUNK_S — so each books 0.3 s of
    # pending; the force guard fires on round 3 (2.0 + 0.3 > 2.0) and rounds
    # 4-6 stay gated (0.5 + 0.3 per round: 0.8, 1.1, 1.4 <= 2.0) — the drift
    # needs two held rounds before the extension can survive one.
    s = blob_session(
        monkeypatch,
        tmp_path,
        [
            "alpha beta",  # 1: hold
            "alpha beta gamma",  # 2: survived -> "alpha beta"
            "alpha beta gamma",  # 3: FORCE — "delta" dropped at the edge
            "alpha beta gamma vet",  # 4: re-decode DRIFTS ("vet")
            "alpha beta gamma delta",  # 5: churns against "vet" — held
            "alpha beta gamma delta epsilon",  # 6: "delta" survived — typed
            "alpha beta gamma delta epsilon zeta",  # 7: final commit
        ],
        max_pending_s=2.0,
        overlap_s=0.5,
        chunk_s=0.3,
    )
    assert s.run(speech(8, 4800)) == 0  # 4800 samples = 0.3 s at runtime.SR
    joined = " ".join(s.typed)
    assert "vet" not in joined  # the drifted re-hearing never reaches screen
    assert s.typed[2] == " delta"  # the stabilised extension typed once
    assert joined.count("delta") == 1
    assert " epsilon" in joined


def test_pure_echo_of_retained_tail_advances_without_typing(monkeypatch, tmp_path):
    # the retained tail re-hears as exactly the committed text: nothing new —
    # the span is consumed (advance, don't loop on the same audio) and the
    # next round decodes only the audio after it.
    # Pacing: chunks are 0.3 s — the pinned CHUNK_S — so each books 0.3 s of
    # pending; the force guard fires on round 3, and the 10-chunk script
    # leaves the post-consumption rounds the MIN_PENDING_S bookkeeping the
    # growth needs.
    s = blob_session(
        monkeypatch,
        tmp_path,
        [
            "alpha beta",  # 1: hold
            "alpha beta gamma",  # 2: survived -> "alpha beta"
            "alpha beta gamma",  # 3: FORCE round — the growth " gamma" lands
            "alpha beta gamma",  # 4: pure echo — consumed, nothing typed
            "alpha beta gamma delta",  # 5: growth churns the baseline — held
            "alpha beta gamma delta",  # 6: survived -> " delta" typed
        ],
        max_pending_s=1.4,
        overlap_s=0.5,
        chunk_s=0.3,
    )
    assert s.run(speech(10, 4800)) == 0  # 4800 samples = 0.3 s at runtime.SR
    assert s.typed == ["alpha beta", " gamma", " delta"]
    # the echo round consumed its span (advance, not loop): round 5 decodes
    # only what is left after it — a 0.9 s buffer, not the 1.5 s the force
    # round saw — and the re-emitted head is never typed twice
    assert s.calls[4]["audio_s"] <= 2.0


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


def test_force_commit_strips_the_reemitted_committed_head(monkeypatch, tmp_path):
    # #726: the retention window starts at the clock's zero and holds grow
    # it, so the decoded region can cover the utterance from its head; the
    # max-pending guard then commits the whole reading. Once the commitment
    # outgrows the prompt window, the prompt tail cannot align with a
    # re-emission starting at the committed head, and _already_on_screen
    # cannot catch prefix-plus-growth — the on-screen-prefix strip (#474
    # tooling) is what keeps the re-emission from typing twice (the
    # granite long-clip run re-typed the whole phrase at the force round).
    # Pacing as test_boundary_word_dropped_by_whole_commit_is_recovered:
    # the first round needs pending_dur >= MIN_PENDING_S (chunk 3), and the
    # force guard fires on round 3 (2.0 + 0.3 > 1.4).
    s = blob_session(
        monkeypatch,
        tmp_path,
        [
            "alpha beta gamma delta",  # 1: hold (first reading)
            "alpha beta gamma delta epsilon",  # 2: survived -> gated commit
            "alpha beta gamma delta epsilon zeta",  # 3: FORCE — whole re-emission
        ],
        prompt_tail_words=2,
        max_pending_s=1.4,
        overlap_s=0.5,
        chunk_s=0.3,
    )
    assert s.run(speech(6, 4800)) == 0  # 4800 samples = 0.3 s at runtime.SR
    # the re-emitted head stays on screen once; only the growth lands
    assert s.typed == ["alpha beta gamma delta", " epsilon zeta"]


def test_gated_commit_strips_the_reemitted_committed_head(monkeypatch, tmp_path):
    # #726, gated form: the survived prefix carries the same committed
    # head — the same guards are its only net — and a stable-reading
    # regime hits the duplication mid-utterance once the commitment
    # outgrows the prompt window. Every round here is gated (no force).
    s = blob_session(
        monkeypatch,
        tmp_path,
        [
            "alpha beta gamma",  # 1: hold
            "alpha beta gamma delta",  # 2: survived -> "alpha beta gamma" commits
            "alpha beta gamma delta epsilon",  # 3: survived -> "delta" lands
            "alpha beta gamma delta epsilon zeta",  # 4: survived -> "epsilon"
        ],
        prompt_tail_words=2,
        chunk_s=0.3,
    )
    assert s.run(speech(6, 4800)) == 0  # 4800 samples = 0.3 s at runtime.SR
    # the final commit re-emits the whole commitment: the head strips to
    # nothing new but the growth past it ("zeta") still lands
    assert s.typed == ["alpha beta gamma", " delta", " epsilon", " zeta"]


def test_stale_silence_buffer_is_dropped(monkeypatch, tmp_path):
    # a dead buffer (no speech in it) must be dropped, not re-decoded forever
    s = blob_session(monkeypatch, tmp_path, ["hi there"])
    silence = [np.zeros(16000, dtype=np.float32) for _ in range(4)]
    assert s.run(silence) == 3
    assert s.typed == []
    assert s.calls == []


def test_stale_silence_drop_clears_the_boundary_state():
    # #806/#800: a drop discards the pending audio, so every baseline tied
    # to that audio goes with it — the wordless gate's baseline and the
    # #448 boundary state. A retained overlap span that outlives its audio
    # misindexes the next round's pure-echo slice (audio[overlap_span:]
    # against the fresh buffer): clearing the state on the drop is what
    # makes that misindexed slice unreachable by construction. The
    # whisper/words drops already reset prev_reading — one clear policy.
    from type_as_you_speak import session

    def vad(audio):
        blocks = np.asarray(audio).reshape(-1, 512)
        return (np.max(np.abs(blocks), axis=1) > 0).astype(np.float32)

    stream = session._Stream()
    stream.pending = [np.zeros(16000, dtype=np.float32)]
    stream.pending_dur = 1.0
    stream.last_speech = 995.0  # stale: outside the hold window at now=1005.0
    # State a previous whole commit (#448) and the gate left behind:
    stream.overlap_span = 8000
    stream.overlap_ext = ["alpha"]
    stream.prev_blob_reading = "alpha beta"
    prepared = session._Prepared(object(), vad, None, None)
    session._round_blob(stream, prepared, commit_lag=0.5, now=1005.0)
    assert stream.pending == []
    assert stream.pending_dur == 0.0
    assert stream.overlap_span == 0
    assert stream.overlap_ext == []
    assert stream.prev_blob_reading is None
