from types import SimpleNamespace
import json
import sys

import numpy as np
import pytest

from type_as_you_speak import engine


def segment(text="Hello world.", end=0.8):
    parts = text.split()
    width = end / len(parts)
    return SimpleNamespace(
        text=text,
        start=0.0,
        end=end,
        words=[
            SimpleNamespace(word=w, start=i * width, end=(i + 1) * width)
            for i, w in enumerate(parts)
        ],
    )


@pytest.fixture
def session(monkeypatch, tmp_path):
    clock = SimpleNamespace(now=1000.0)
    monkeypatch.setattr(engine.session, "time", SimpleNamespace(time=lambda: clock.now))
    monkeypatch.setattr(engine.runtime, "CHUNK_S", 1.0)
    monkeypatch.setattr(engine.runtime, "TRANSCRIBE_EVERY_S", 100000.0)
    monkeypatch.setattr(engine.runtime, "MIN_PENDING_S", 0.7)
    monkeypatch.setattr(engine.runtime, "MAX_PENDING_S", 8.0)
    monkeypatch.setattr(engine.runtime, "MAX_SESSION_S", 600.0)
    monkeypatch.setattr(engine.runtime, "VAD_THRESHOLD", 0.5)
    monkeypatch.setattr(engine.runtime, "LANG", "en")
    monkeypatch.setattr(engine.runtime, "HOTWORDS", "")
    monkeypatch.setattr(engine.runtime, "HOTWORD_ENTRIES", [])
    monkeypatch.setattr(engine.runtime, "_stop", {"flag": False})
    monkeypatch.setattr(
        engine.runtime, "RUNTIME", {"model": "base.en", "device": "cuda"}
    )
    monkeypatch.setattr(engine.models, "_preload_nvidia", lambda: None)
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    monkeypatch.setattr(
        engine.runtime, "WHISPER_HALLUCINATION_TAILS", ["thanks for watching"]
    )
    monkeypatch.setattr(engine.runtime, "PROVISIONAL_TYPED", True)
    notified, typed, decoded, ready, phases = [], [], [], [], []
    monkeypatch.setattr(
        engine.typing,
        "notify_ready",
        lambda: ready.append(engine.runtime.RUNTIME["state"]),
        raising=False,
    )
    monkeypatch.setattr(engine.typing, "notify_done", lambda: notified.append(True))
    # (type_text, type_space, rewrite(backspaces, text)) — rewrite captures
    # the provisional path; type_text the append-only path.
    monkeypatch.setattr(
        engine.typing,
        "make_type",
        lambda: (
            lambda t: typed.append(t) or True,
            lambda: None,
            lambda bs, text: typed.append(text) or True,
        ),
    )

    def vad(audio):
        blocks = np.asarray(audio).reshape(-1, 512)
        return (np.max(np.abs(blocks), axis=1) > 0).astype(np.float32)

    monkeypatch.setattr(engine.models, "get_vad", lambda: vad)

    def run(chunks=None, decode=None, stop=False):
        chunks = iter(
            chunks if chunks is not None else [np.ones(16000, dtype=np.float32)]
        )

        def read_chunk(**kwargs):
            phases.append(engine.runtime.RUNTIME.get("state"))
            clock.now += 1
            if stop:
                engine._on_signal(None, None)
            return next(chunks, None)

        reader = SimpleNamespace(
            read_chunk=read_chunk,
            close=lambda: None,
            _src="",
            _buf=b"",
            _thread=SimpleNamespace(is_alive=lambda: False),
        )

        def transcribe(audio, **kwargs):
            if not kwargs.get("word_timestamps"):
                return iter(()), None
            decoded.append(kwargs)
            return (decode(audio, kwargs) if decode else iter([segment()])), None

        monkeypatch.setattr(
            engine.models, "build_model", lambda: SimpleNamespace(transcribe=transcribe)
        )
        return engine.run_session(reader, clock.now)

    return SimpleNamespace(
        run=run,
        typed=typed,
        notified=notified,
        decoded=decoded,
        ready=ready,
        phases=phases,
    )


def test_eof_flushes_pending_words(session):
    assert session.run() == 0
    assert session.typed == ["Hello world."]


def test_silence_never_decodes_or_types(session):
    assert session.run(chunks=[np.zeros(16000, dtype=np.float32)]) == 3
    assert session.typed == []
    assert session.decoded == []


def test_stop_signal_flushes_pending_words_without_completion_notification(session):
    assert session.run(stop=True) == 0
    assert session.typed == ["Hello world."]
    assert session.notified == []


def test_failed_input_does_not_report_a_successful_session(session, monkeypatch):
    monkeypatch.setattr(
        engine.typing,
        "make_type",
        lambda: (lambda _: False, lambda: None, lambda bs, text: False),
    )
    assert session.run() == 3
    assert session.typed == []


def test_hallucination_only_decode_is_not_typed(session):
    assert session.run(decode=lambda *_: iter([segment("Thanks for watching!")])) == 3
    assert session.typed == []


def test_missing_word_timestamps_do_not_type_unverified_segment_text(session):
    item = segment()
    item.words = None
    assert session.run(decode=lambda *_: iter([item])) == 3
    assert session.typed == []


def test_streaming_commits_preserve_spaces_and_strip_prompt_echo(session, monkeypatch):
    monkeypatch.setattr(engine.runtime, "TRANSCRIBE_EVERY_S", 0.5)
    monkeypatch.setattr(engine.runtime, "COMMIT_LAG_S", 0.1)
    # Three readings for the three rounds: the mid rounds confirm "Hello"
    # (gate: it was in the previous reading) and preview "world."; the
    # final round re-reads the overlapping tail — covering the whole region
    # so no further tail-recovery decode is needed.
    results = iter(
        [segment("Hello"), segment("Hello world.", end=0.9), segment("world.", end=1.3)]
    )
    assert (
        session.run(
            chunks=[np.ones(16000, dtype=np.float32)] * 2,
            decode=lambda *_: iter([next(results)]),
        )
        == 0
    )
    assert session.typed == ["Hello", " world."]
    assert session.decoded[1]["initial_prompt"] == "Hello"


@pytest.mark.parametrize("lazy", [False, True], ids=["call-error", "iterator-error"])
def test_inference_failure_retries_on_cpu_without_typing_partial_results(
    session, monkeypatch, lazy
):
    def fail(*_):
        if not lazy:
            raise RuntimeError("GPU unavailable")

        def segments():
            yield segment("Partial GPU output")
            raise RuntimeError("GPU unavailable during iteration")

        return segments()

    def cpu_transcribe(audio, **kwargs):
        return iter([segment("Recovered words.")]), None

    cpu = SimpleNamespace(transcribe=cpu_transcribe)
    monkeypatch.setitem(
        sys.modules,
        "faster_whisper",
        SimpleNamespace(WhisperModel=lambda *a, **kw: cpu),
    )
    assert session.run(decode=fail) == 0
    assert session.typed == ["Recovered words."]
    assert engine.runtime.RUNTIME["device"] == "cpu"
    assert engine.runtime.RUNTIME["model"] == "small.en"
    state = json.loads(engine._live_state_file().read_text())
    assert (state["model"], state["device"]) == ("small.en", "cpu")


@pytest.mark.parametrize(
    "failure", [RuntimeError("model failed"), ValueError("bad audio")]
)
def test_engine_failure_closes_reader_restores_audio_and_clears_state(
    monkeypatch, failure
):
    cleaned = []
    monkeypatch.setattr(
        engine.runtime, "CFG", {**engine.runtime.CFG, "strict_offline": False}
    )
    monkeypatch.setattr(engine.signal, "signal", lambda *a: None)
    monkeypatch.setattr(
        engine.audio,
        "AudioReader",
        lambda: SimpleNamespace(close=lambda: cleaned.append("reader")),
    )

    def fail(*args, **kwargs):
        raise failure

    monkeypatch.setattr(engine.session, "run_session", fail)
    monkeypatch.setattr(engine.typing, "unmute_out", lambda: cleaned.append("audio"))
    monkeypatch.setattr(
        engine.runtime, "_clear_live_state", lambda: cleaned.append("state")
    )
    with pytest.raises(type(failure), match=str(failure)):
        engine.main()
    assert cleaned == ["reader", "audio", "state"]


def test_listening_requires_first_audio_and_is_announced_once(session):
    session.run(chunks=[np.ones(16000, dtype=np.float32)] * 2)
    assert session.phases == ["preparing", "listening", "listening"]
    assert session.ready == ["listening"]


def test_capture_eof_never_announces_listening(session):
    assert session.run(chunks=[]) == 3
    assert session.ready == []
    assert engine.runtime.RUNTIME["state"] == "preparing"


def test_stop_during_capture_does_not_announce_listening(session):
    session.run(stop=True)
    assert session.ready == []


def test_stop_during_model_preparation_does_not_open_capture(monkeypatch):
    monkeypatch.setattr(
        engine.runtime, "CFG", {**engine.runtime.CFG, "strict_offline": True}
    )
    monkeypatch.setattr(engine.runtime, "_stop", {"flag": False})
    monkeypatch.setattr(engine._offline, "enforce", lambda: None)
    monkeypatch.setattr(engine.signal, "signal", lambda *a: None)
    monkeypatch.setattr(engine.models, "_preload_nvidia", lambda: None)
    monkeypatch.setattr(engine.runtime, "_clear_live_state", lambda: None)
    monkeypatch.setattr(engine.runtime, "_write_live_state", lambda: None)
    monkeypatch.setattr(
        engine.models, "build_model", lambda: engine._on_signal(None, None)
    )
    monkeypatch.setattr(engine.models, "get_vad", lambda: None)
    monkeypatch.setattr(
        engine.audio, "AudioReader", lambda: pytest.fail("capture after stop")
    )
    assert engine.main() == 3


def test_empty_audio_chunks_do_not_announce_listening(session):
    assert session.run(chunks=[np.array([], dtype=np.float32)]) == 3
    assert session.ready == []


def test_stop_during_typing_setup_never_announces_listening(session, monkeypatch):
    def stop_before_capture():
        engine._on_signal(None, None)
        return lambda _: True, lambda: None, lambda bs, text: True

    monkeypatch.setattr(engine.typing, "make_type", stop_before_capture)
    assert session.run() == 3
    assert session.ready == []
    assert session.phases == []


def test_preview_grows_live_and_settles_on_the_final_pass(session, monkeypatch):
    # The sentence appears live as it is spoken (each round appends new
    # words at typing speed), and when the final pass reads the same audio
    # differently ("line and jobs" -> "7 jobs"), the revision lands as ONE
    # settle burst at the pause — no mid-sentence erasures, and the screen
    # ends as one clean sentence, not a duplicated one (issue #113, v4).
    monkeypatch.setattr(engine.runtime, "TRANSCRIBE_EVERY_S", 0.5)
    monkeypatch.setattr(
        engine.runtime, "COMMIT_LAG_S", 100.0
    )  # nothing finalises mid-loop
    typed = []
    calls = []

    def fake_rewrite(bs, text):
        calls.append((bs, text))
        return True

    monkeypatch.setattr(
        engine.typing,
        "make_type",
        lambda: (lambda t: typed.append(t) or True, lambda: None, fake_rewrite),
    )
    readings = ["the", "the line", "the line and", "the line and jobs", "the 7 jobs"]
    ends = [1.0, 2.0, 3.0, 4.0, 3.9]  # words must stay inside the region
    results = iter(segment(r, end=e) for r, e in zip(readings, ends))
    status = session.run(
        chunks=[np.ones(16000, dtype=np.float32)] * 4,
        decode=lambda *_: iter([next(results)]),
    )
    assert status == 0
    # Rounds 1-4 grow the preview (plain appends); the final pass revises
    # "line and jobs" -> "7 jobs": one settle burst of 13 erases + "7 jobs".
    assert typed == ["the", " line", " and", " jobs"]
    assert calls == [(13, "7 jobs")]


def test_append_only_mode_keeps_the_old_commit_behaviour(session, monkeypatch):
    # provisional_typed = false: nothing is typed until words finalise, and
    # what is typed is never rewritten.
    monkeypatch.setattr(engine.runtime, "PROVISIONAL_TYPED", False)
    monkeypatch.setattr(engine.runtime, "TRANSCRIBE_EVERY_S", 0.5)
    monkeypatch.setattr(engine.runtime, "COMMIT_LAG_S", 100.0)
    readings = ["the", "the line", "the line and", "the line and jobs", "the 7 jobs"]
    ends = [1.0, 2.0, 3.0, 4.0, 3.9]  # words must stay inside the region
    results = iter(segment(r, end=e) for r, e in zip(readings, ends))
    status = session.run(
        chunks=[np.ones(16000, dtype=np.float32)] * 4,
        decode=lambda *_: iter([next(results)]),
    )
    assert status == 0
    assert session.typed == ["the 7 jobs"]


def test_append_only_first_reading_is_held(session, monkeypatch):
    # #120: append-only commits are gated the same way as provisional ones —
    # a word commits only once it has survived a re-decode. The first reading
    # sets the baseline (nothing typed); the confirming second reading commits
    # the whole stable prefix.
    monkeypatch.setattr(engine.runtime, "PROVISIONAL_TYPED", False)
    monkeypatch.setattr(engine.runtime, "TRANSCRIBE_EVERY_S", 0.5)
    monkeypatch.setattr(engine.runtime, "COMMIT_LAG_S", 0.1)
    readings = [
        "the line and jobs",  # 1: baseline — held
        "the line and jobs",  # 2: confirmed — commits
        "jobs",  # 3: final tail (echo of committed — dropped)
    ]
    ends = [1.0, 1.0, 0.8]
    results = iter(segment(r, end=e) for r, e in zip(readings, ends))
    status = session.run(
        chunks=[np.ones(16000, dtype=np.float32)] * 2,
        decode=lambda *_: iter([next(results)]),
    )
    assert status == 0
    assert session.typed == ["the line and jobs"]


def test_append_only_revised_word_holds_until_confirmed(session, monkeypatch):
    # The #120 case in miniature: the model flips "match" -> "mesh" between
    # passes. The stable prefix commits when the second reading confirms it,
    # but the disputed word must never commit alongside its older variant —
    # it waits until it itself has survived a re-decode.
    monkeypatch.setattr(engine.runtime, "PROVISIONAL_TYPED", False)
    monkeypatch.setattr(engine.runtime, "TRANSCRIBE_EVERY_S", 0.5)
    monkeypatch.setattr(engine.runtime, "COMMIT_LAG_S", 0.1)
    readings = [
        "I was thinking about the Newcastle match",  # 1: baseline — held
        "I was thinking about the Newcastle mesh last",  # 2: prefix commits; "mesh" holds
        "mesh last",  # 3: final — "mesh" now confirmed
    ]
    ends = [1.0, 1.0, 0.8]
    results = iter(segment(r, end=e) for r, e in zip(readings, ends))
    status = session.run(
        chunks=[np.ones(16000, dtype=np.float32)] * 2,
        decode=lambda *_: iter([next(results)]),
    )
    assert status == 0
    # No blend: the disputed word did not land with the prefix, and the old
    # variant ("match") never landed either.
    assert session.typed[0] == "I was thinking about the Newcastle"
    assert "mesh" not in session.typed[0]
    assert "match" not in " ".join(session.typed)


def test_append_only_final_round_takes_unconfirmed_words(session, monkeypatch):
    # The final pass (commit_lag = 0) bypasses the confirmation gate: whatever
    # the model reads at the end of the sentence is what lands — progress
    # over purity, even for a word that never survived a re-decode.
    monkeypatch.setattr(engine.runtime, "PROVISIONAL_TYPED", False)
    monkeypatch.setattr(engine.runtime, "TRANSCRIBE_EVERY_S", 0.5)
    monkeypatch.setattr(engine.runtime, "COMMIT_LAG_S", 0.1)
    readings = [
        "the quick brown fox",  # 1: baseline — held
        "the quick brown fox",  # 2: final pass — taken whole
    ]
    ends = [1.0, 1.0]
    results = iter(segment(r, end=e) for r, e in zip(readings, ends))
    status = session.run(
        chunks=[np.ones(16000, dtype=np.float32)],
        decode=lambda *_: iter([next(results)]),
    )
    assert status == 0
    assert session.typed == ["the quick brown fox"]


def test_append_only_force_bypasses_the_gate(session, monkeypatch):
    # A reading that churns forever (no word ever survives a re-decode) would
    # otherwise hold the session up: the max-pending guard force-commits the
    # current best reading whole, so progress is never blocked by the gate.
    monkeypatch.setattr(engine.runtime, "PROVISIONAL_TYPED", False)
    monkeypatch.setattr(engine.runtime, "TRANSCRIBE_EVERY_S", 0.5)
    monkeypatch.setattr(engine.runtime, "COMMIT_LAG_S", 0.1)
    monkeypatch.setattr(engine.runtime, "MAX_PENDING_S", 3.0)  # trip the guard quickly
    readings = [
        "alpha beta",  # 1: baseline — held
        "gamma delta",  # 2: churn — held
        "alpha beta",  # 3: churn — held
        "gamma delta",  # 4: pending exceeds the guard — force commit
        "delta",  # 5: final read (echo of committed — dropped)
        "delta",  # 6: tail-recovery decode of the same (echo — stripped)
    ]
    ends = [1.0] * 6
    results = iter(segment(r, end=e) for r, e in zip(readings, ends))
    status = session.run(
        chunks=[np.ones(16000, dtype=np.float32)] * 4,
        decode=lambda *_: iter([next(results)]),
    )
    assert status == 0
    assert session.typed == ["gamma delta"]


def test_rewrite_failure_falls_back_to_append_only(session, monkeypatch):
    # If the settle burst can't be delivered (ydotool down) the session must
    # not retry it forever and must not strand the sentence: the on-screen
    # text becomes the baseline, the final words commit append-only, and the
    # session completes (issue #113 degraded mode).
    monkeypatch.setattr(engine.runtime, "TRANSCRIBE_EVERY_S", 0.5)
    monkeypatch.setattr(engine.runtime, "COMMIT_LAG_S", 100.0)
    typed = []
    calls = []

    def fake_rewrite(bs, text):
        calls.append((bs, text))
        return False  # the settle burst never lands

    monkeypatch.setattr(
        engine.typing,
        "make_type",
        lambda: (lambda t: typed.append(t) or True, lambda: None, fake_rewrite),
    )
    readings = [
        "the line",
        "the line and jobs",
        "the 7 jobs",
        "the 7 jobs",
        "the 7 jobs",
    ]
    ends = [2.0, 3.0, 3.9, 3.9, 3.9]
    results = iter(segment(r, end=e) for r, e in zip(readings, ends))
    status = session.run(
        chunks=[np.ones(16000, dtype=np.float32)] * 4,
        decode=lambda *_: iter([next(results)]),
    )
    # The preview grows normally; the churning rounds hold the screen; the
    # settle burst is attempted exactly once (at the pause) and fails; the
    # final words then commit append-only and the session completes.
    assert typed == ["the line", " and jobs", " the 7 jobs"]
    assert calls == [(13, "7 jobs")]
    assert status == 0


def test_churning_reading_commits_only_confirmed_words(session, monkeypatch):
    # The 2026-11-29 regression, in miniature: the model's reading of the
    # same audio flips between two variants ("I just couldn't..." then
    # "They just couldn't..."). v4 handles it without any mid-sentence
    # erasure: the disputed first word holds on screen until a round CONFIRMS
    # it (survived a re-decode, per the commit gate), and only then is one
    # settle burst spent correcting it. The screen ends as one clean
    # sentence, with neither variant duplicated (issue #113).
    monkeypatch.setattr(engine.runtime, "TRANSCRIBE_EVERY_S", 0.5)
    monkeypatch.setattr(
        engine.runtime, "COMMIT_LAG_S", 0.1
    )  # words cross the lag quickly;
    #                                                 # confirmation is the gate
    events = []

    def fake_type(t):
        events.append(("type", t))
        return True

    def fake_rewrite(bs, text):
        events.append(("rewrite", bs, text))
        return True

    monkeypatch.setattr(
        engine.typing,
        "make_type",
        lambda: (fake_type, lambda: None, fake_rewrite),
    )
    # Readings model the audio trim: after "They just couldn't" commits,
    # the following rounds decode only the still-pending tail audio. The
    # final round triggers a tail-recovery decode (untranscribed tail),
    # which re-reads the same "tactically" and is stripped as an echo.
    readings = [
        "I just couldn't",  # 1: preview (displayed, unconfirmed)
        "They just couldn't",  # 2: "They" disputed — screen holds
        "They just couldn't get going",  # 3: prefix confirmed -> settle corrects "I"
        "get going tactically",  # 4: tail audio; "get going" confirmed
        "tactically",  # 5: final — the remaining tail
        "tactically",  # 6: tail-recovery decode of the same
    ]
    ends = [0.9, 2.0, 3.0, 1.2, 0.5, 0.8]
    results = iter(segment(r, end=e) for r, e in zip(readings, ends))
    status = session.run(
        chunks=[np.ones(16000, dtype=np.float32)] * 4,
        decode=lambda *_: iter([next(results)]),
    )
    # Rebuild the screen in delivery order: the disputed "I" holds on screen
    # (rounds 1-2), is corrected by exactly one settle burst (15 erases) when
    # round 3 confirms the prefix, and everything else grows as plain
    # appends — no duplicate, no stale variant left.
    screen = ""
    for ev in events:
        if ev[0] == "type":
            screen += ev[1]
        else:
            bs, text = ev[1], ev[2]
            screen = screen[: len(screen) - bs] + text if bs else screen + text
    assert status == 0
    assert screen == "They just couldn't get going tactically"
    # Exactly one settle burst, and it is the "I" -> "They" fix (15 chars).
    assert [ev[1] for ev in events if ev[0] == "rewrite" and ev[1] > 0] == [15]
