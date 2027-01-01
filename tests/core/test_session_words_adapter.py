# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""The adapter word round (_round_words, #288): engine adapters with word
timestamps (parakeet) commit through the whisper path's #120 gate and word
timing, with the engine-capability differences — no decode priming (no
prompt API), no hotword-leak guard (only injection can re-emit). The
#812 in-session recovery ladder is pinned in test_session_adapter_recovery.py.
These tests register a fake adapter engine, so they
exercise the session machinery without any model. Whisper's own word tests
stay in test_session.py; the wordless gate's stay in test_session_wordless.py.

Reading-script discipline (the whisper harness's, test_session.py): every
successful commit drops the covered audio, so a real engine's next reading
covers ONLY the remaining tail — timestamps are region-relative and the word
after a drop starts at 0.0 (the +80-sample overlap is too short to carry a
word). The scripted readings below track that: an engine that re-read
dropped audio would double-type words, which is exactly what these scripts
make impossible to miss."""

from types import SimpleNamespace

import numpy as np
import pytest

from type_as_you_speak import engine


def adapter_session(
    monkeypatch,
    tmp_path,
    readings,
    hotwords="",
    injects_hotwords=False,
    max_pending_s=8.0,
):
    """readings: one word list per round — each a list of (word, start, end)
    tuples, seconds relative to the round's region. The last reading repeats
    when the session outlasts the script."""
    clock = SimpleNamespace(now=1000.0)
    step = 0.5  # a speech chunk arrives every half second (continuous talking)
    monkeypatch.setattr(engine.session, "time", SimpleNamespace(time=lambda: clock.now))
    monkeypatch.setattr(engine.runtime, "ENGINE", "test-adapter")
    monkeypatch.setattr(engine.runtime, "CHUNK_S", 1.0)
    monkeypatch.setattr(engine.runtime, "TRANSCRIBE_EVERY_S", 0.5)
    monkeypatch.setattr(engine.runtime, "MIN_PENDING_S", 0.7)
    monkeypatch.setattr(engine.runtime, "MAX_PENDING_S", max_pending_s)
    monkeypatch.setattr(engine.runtime, "COMMIT_LAG_S", 0.1)
    monkeypatch.setattr(
        engine.runtime, "SILENCE_COMMIT_S", 100.0
    )  # continuous speech: never the pause branch
    monkeypatch.setattr(engine.runtime, "SILENCE_TIMEOUT_S", 0.0)  # no auto-stop
    monkeypatch.setattr(engine.runtime, "MAX_SESSION_S", 600.0)
    monkeypatch.setattr(engine.runtime, "VAD_THRESHOLD", 0.5)
    monkeypatch.setattr(engine.runtime, "LANG", "en")
    monkeypatch.setattr(engine.runtime, "PROMPT_TAIL_WORDS", 12)
    monkeypatch.setattr(engine.runtime, "HOTWORDS", hotwords)
    monkeypatch.setattr(
        engine.runtime, "HOTWORD_ENTRIES", [w for w in hotwords.split(",") if w]
    )
    monkeypatch.setattr(engine.runtime, "STOPS", {"flag": False})
    monkeypatch.setattr(
        engine.runtime,
        "RUNTIME",
        {"engine": "test-adapter", "model": "fake-adapter", "device": "cpu"},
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
    # #796: the outcome signal must not reach the desktop either.
    monkeypatch.setattr(engine.typing, "notify_undelivered", lambda: None)
    monkeypatch.setattr(
        engine.typing, "make_type", lambda: lambda t: typed.append(t) or True
    )

    def vad(audio):
        blocks = np.asarray(audio).reshape(-1, 512)
        return (np.max(np.abs(blocks), axis=1) > 0).astype(np.float32)

    state = {"i": 0}

    def transcribe_words(model, audio, prompt=None):
        calls.append({"audio_s": np.asarray(audio).size / 16000, "context": prompt})
        words = readings[min(state["i"], len(readings) - 1)]
        state["i"] += 1
        return [SimpleNamespace(word=w, start=s, end=e) for (w, s, e) in words]

    # An adapter engine: word timestamps through a provider adapter (#288).
    # Registered for the duration of the test only (monkeypatch restores the
    # registry).
    monkeypatch.setitem(
        engine.engines._PROVIDERS,
        "test-adapter",
        engine.engines.EngineProvider(
            name="test-adapter",
            has_word_timestamps=True,
            build=lambda: object(),
            transcribe_words=transcribe_words,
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

    return SimpleNamespace(run=run, typed=typed, calls=calls)


def speech(n):
    return [np.ones(16000, dtype=np.float32) for _ in range(n)]


def transcript(tmp_path):
    import json

    return json.loads((tmp_path / "type-as-you-speak" / "transcript.json").read_text())


def test_words_commit_once_they_survive_a_redecode(monkeypatch, tmp_path):
    # The #120 gate through the adapter round: the first reading only sets
    # the baseline; the confirming second reading commits the whole stable
    # prefix. Round 2 drops the committed audio (covered=1.0s); the final
    # flush re-reads only the 0.995s tail after it — an engine finds nothing
    # there, so nothing double-types. The sentence lands whole, each word
    # exactly once.
    sentence = [
        ("let's", 0.0, 0.25),
        ("ship", 0.25, 0.5),
        ("it", 0.5, 0.75),
        ("now", 0.75, 1.0),
    ]
    s = adapter_session(
        monkeypatch,
        tmp_path,
        [sentence, sentence, []],  # r1 baseline / r2 confirms / tail: silence
    )
    assert s.run(speech(2)) == 0
    assert s.typed == ["let's ship it now"]
    assert transcript(tmp_path)["text"] == "let's ship it now"


def test_a_resident_word_model_bypasses_the_provider_adapter(monkeypatch, tmp_path):
    # Maintainer decision (2026-12-28, recorded on #427): with a resident
    # model the word round consumes the holder's words over the resident
    # seam — the provider adapter is never called.
    sentence = [
        ("let's", 0.0, 0.25),
        ("ship", 0.25, 0.5),
        ("it", 0.5, 0.75),
        ("now", 0.75, 1.0),
    ]
    s = adapter_session(monkeypatch, tmp_path, [sentence, sentence, []])
    provider = engine.engines._PROVIDERS["test-adapter"]

    def fail_adapter(model, audio, prompt=None):
        raise AssertionError("the provider adapter must not run for a resident model")

    monkeypatch.setattr(provider, "transcribe_words", fail_adapter)
    readings = [sentence, sentence, []]
    state = {"i": 0}

    def resident_transcribe(audio, prompt=None):
        words = readings[min(state["i"], len(readings) - 1)]
        state["i"] += 1
        return [SimpleNamespace(word=w, start=s, end=e) for (w, s, e) in words]

    resident_model = SimpleNamespace(
        resident=True, transcribe_words=resident_transcribe
    )
    assert s.run(speech(2), model=resident_model) == 0
    assert s.typed == ["let's ship it now"]
    assert s.calls == []  # the provider adapter was never called


def test_a_flipped_word_never_commits(monkeypatch, tmp_path):
    # The gate's whole reason: the boundary word flips between rounds
    # ("match" -> "mesh"). Round 2 commits only the confirmed prefix
    # ("newcastle") and drops its audio; the final flush takes the tail
    # reading whole (commit_lag=0). The disputed variant never lands with
    # the prefix, and the old variant never lands at all.
    s = adapter_session(
        monkeypatch,
        tmp_path,
        [
            [("newcastle", 0.0, 0.5), ("match", 0.5, 1.0)],  # 1: baseline
            [
                ("newcastle", 0.0, 0.5),
                ("mesh", 0.5, 1.0),
                ("last", 1.0, 1.5),
            ],  # 2: prefix commits
            [("mesh", 0.0, 0.495), ("last", 0.495, 0.995)],  # 3: tail (final)
        ],
    )
    assert s.run(speech(2)) == 0
    assert s.typed == ["newcastle", " mesh last"]
    assert "match" not in "".join(s.typed)


def test_gated_words_case_flip_is_the_same_word():
    """#288 walk: after a commit drops its audio, the next segment starts
    mid-sentence and engines capitalise their first word — "can" in the
    previous reading vs "Can" now is the same word and must not stall the
    prefix scan for a round (every commit boundary cost one, live-verified
    2026-12-15). A genuine revision still stops the scan."""
    s = engine.session

    def wd(word, start, end):
        return SimpleNamespace(word=word, start=start, end=end)

    prev = ["can", "you"]  # the audio for "um" has already been consumed
    words = [wd("Can", 0.0, 0.4), wd("you", 0.4, 0.8), wd("hear", 0.8, 1.2)]
    stable = s._gated_words(words, 1.0, prev, 0.1, False)
    assert [x.word for x in stable] == ["Can", "you"]  # "hear" ends past the limit
    assert stable[0].word == "Can"  # the current reading's casing is kept

    # Before consumption, a revised second word stops the scan at "um".
    prev = ["um", "can", "you"]
    words = [wd("um", 0.0, 0.3), wd("mesh", 0.3, 0.6)]
    stable = s._gated_words(words, 1.0, prev, 0.1, False)
    assert [x.word for x in stable] == ["um"]


def test_no_prompt_is_ever_sent(monkeypatch, tmp_path):
    # The adapter engines document no prompt API: the committed tail is
    # never primed into the decode (unlike whisper's initial_prompt).
    sentence = [("let's", 0.0, 0.4), ("ship", 0.4, 0.8)]
    s = adapter_session(monkeypatch, tmp_path, [sentence, sentence, []])
    s.run(speech(2))
    assert s.calls, "expected at least one round"
    assert all(c["context"] is None for c in s.calls)


def test_empty_words_skip_the_round(monkeypatch, tmp_path):
    # An adapter yielding no words (e.g. the runtime gave no durations) is
    # an empty answer: hold, never crash, never type.
    s = adapter_session(monkeypatch, tmp_path, [[]])
    assert s.run(speech(3)) == 3
    assert s.typed == []


def test_transcribe_error_retries_without_typing(monkeypatch, tmp_path):
    # #812's fail-closed degradation: when the recovery ladder has no holder
    # to reconnect to and the local rebuild finds no cached weights, a
    # mid-session failure logs and retries next round — the rebuild raises,
    # so the failed rounds consume no reading and commit nothing. The first
    # good round sets the baseline; the final flush commits the whole
    # reading. The ladder's recovering legs are pinned in
    # test_session_adapter_recovery.py.
    fail = {"n": 2}
    readings = [
        [("hello", 0.0, 0.4)],
        [("hello", 0.0, 0.4), ("world", 0.4, 0.8)],
    ]
    s = adapter_session(monkeypatch, tmp_path, readings)
    provider = engine.engines._PROVIDERS["test-adapter"]
    state = {"i": 0}

    # Replace the harness adapter with a flaky one sharing its script.
    def wrapped(model, audio, prompt=None):
        if fail["n"] > 0:
            fail["n"] -= 1
            raise RuntimeError("GPU hiccup")
        words = readings[min(state["i"], len(readings) - 1)]
        state["i"] += 1
        return [SimpleNamespace(word=w, start=st, end=e) for (w, st, e) in words]

    monkeypatch.setattr(provider, "transcribe_words", wrapped)
    # Hermetic ladder: no holder feature (nothing to probe), and the local
    # rebuild fails closed on uncached weights.
    monkeypatch.setattr(
        engine.runtime, "CFG", dict(engine.runtime.CFG, resident_engine=False)
    )

    def uncached_build():
        raise FileNotFoundError("weights not cached")

    monkeypatch.setattr(provider, "build", uncached_build)
    assert s.run(speech(3)) == 0
    assert fail["n"] == 0
    assert transcript(tmp_path)["text"] == "hello world"


def test_hotwords_are_typed_faithfully_without_injection(monkeypatch, tmp_path):
    # injects_hotwords=False: the engine has no prompt API, so a
    # hotword-rich reading is genuine dictation — the leak guard must not
    # fire (dropping it would be data loss).
    reading = [
        ("glue", 0.0, 0.3),
        ("productised", 0.3, 0.7),
        ("per-disk", 0.7, 1.0),
    ]
    s = adapter_session(
        monkeypatch,
        tmp_path,
        [reading, reading, []],
        hotwords="glue,productised,per-disk",
        injects_hotwords=False,
    )
    assert s.run(speech(2)) == 0
    assert s.typed == ["glue productised per-disk"]
    assert transcript(tmp_path)["text"] == "glue productised per-disk"


def test_hallucination_only_region_is_dropped(monkeypatch, tmp_path):
    # The stock closing line over a speech-certified region: round 2's
    # reading confirms the whole phrase, the cleaner strips it to nothing,
    # and the covered audio is dropped (not re-transcribed every round).
    # Nothing is typed; the session ends with an empty transcript.
    phrase = [("Thanks", 0.0, 0.3), ("for", 0.3, 0.5), ("watching!", 0.5, 0.9)]
    s = adapter_session(monkeypatch, tmp_path, [phrase, phrase, []])
    assert s.run(speech(2)) == 3
    assert s.typed == []


@pytest.mark.parametrize(
    ("previous", "reading", "expected"),
    [
        ("one two", "two one one", ""),
        ("one two three", "one three two", "one"),
        ("one two", "one one two", "one"),
        ("go go now", "GO go now now", "GO go now"),
        ("hello world", "hello world.", "hello"),
        ("one two three", "one three", "one"),
        ("first last", "first new last", "first"),
    ],
)
def test_word_agreement_is_an_ordered_prefix(previous, reading, expected):
    words = [SimpleNamespace(word=word, end=0.25) for word in reading.split()]
    accepted = engine.session._gated_words(words, 1.0, previous.split(), 0.1, False)
    assert [w.word for w in accepted] == expected.split()


@pytest.mark.parametrize("end", [-0.1, 1.1, float("nan")])
def test_lag_stops_at_first_ineligible_word_even_with_uneven_timestamps(end):
    words = [
        SimpleNamespace(word="wait", end=end),
        SimpleNamespace(word="also", end=0.9),
    ]
    gate = engine.session._gated_words
    assert gate(words, 1, ["wait", "also"], 0.1, False) == []
    assert gate(words, 1, None, 0, False) == words
    assert gate(words, 1, None, 0.1, True) == words


def test_word_tail_keeps_only_the_unconsumed_baseline(monkeypatch, tmp_path):
    initial = [("send", 0, 0.5), ("those", 0.5, 0.9)]
    revision = [("send", 0, 0.5), ("these", 0.5, 1.2)]
    remaining = [("These", 0, 0.7), ("files", 0.7, 1.4)]
    s = adapter_session(
        monkeypatch, tmp_path, [initial, revision, remaining, [("files", 0, 0.7)]]
    )
    assert s.run(speech(3)) == 0
    assert s.typed == ["send", " these", " files"]


def test_a_consumed_word_cannot_confirm_the_same_word_in_new_audio(
    monkeypatch, tmp_path
):
    word = [("send", 0, 0.5)]
    s = adapter_session(monkeypatch, tmp_path, [word, word, word, [("more", 0, 0.5)]])
    assert s.run(speech(3)) == 0
    assert s.typed == ["send", " more"]
