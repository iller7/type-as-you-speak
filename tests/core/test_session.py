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
    notified, typed, decoded, ready, phases = [], [], [], [], []
    monkeypatch.setattr(
        engine.typing,
        "notify_ready",
        lambda: ready.append(engine.runtime.RUNTIME["state"]),
        raising=False,
    )
    monkeypatch.setattr(engine.typing, "notify_done", lambda: notified.append(True))
    monkeypatch.setattr(
        engine.typing,
        "make_type",
        lambda: lambda t: typed.append(t) or True,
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
    monkeypatch.setattr(engine.typing, "make_type", lambda: lambda _: False)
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
    # Three readings for the three rounds: round 1 sets the baseline; the
    # mid round confirms "Hello" (gate: it was in the previous reading) and
    # commits it, holding "world."; the final round re-reads the overlapping
    # tail — covering the whole region so no further tail-recovery decode is
    # needed — primed with the committed "Hello".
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
    assert session.decoded[2]["initial_prompt"] == "Hello"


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
        return lambda _: True

    monkeypatch.setattr(engine.typing, "make_type", stop_before_capture)
    assert session.run() == 3
    assert session.ready == []
    assert session.phases == []


def test_nothing_types_until_words_finalise(session, monkeypatch):
    # Nothing is typed until words finalise (cross the commit lag), and what
    # is typed is never rewritten — words land once, append-only.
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
    # #120: a word commits only once it has survived a re-decode. The first
    # reading sets the baseline (nothing typed); the confirming second reading
    # commits the whole stable prefix.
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
