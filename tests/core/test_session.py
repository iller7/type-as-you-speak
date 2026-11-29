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
    monkeypatch.setattr(engine, "time", SimpleNamespace(time=lambda: clock.now))
    monkeypatch.setattr(engine, "CHUNK_S", 1.0)
    monkeypatch.setattr(engine, "TRANSCRIBE_EVERY_S", 100000.0)
    monkeypatch.setattr(engine, "MIN_PENDING_S", 0.7)
    monkeypatch.setattr(engine, "MAX_PENDING_S", 8.0)
    monkeypatch.setattr(engine, "MAX_SESSION_S", 600.0)
    monkeypatch.setattr(engine, "VAD_THRESHOLD", 0.5)
    monkeypatch.setattr(engine, "LANG", "en")
    monkeypatch.setattr(engine, "HOTWORDS", "")
    monkeypatch.setattr(engine, "HOTWORD_ENTRIES", [])
    monkeypatch.setattr(engine, "_stop", {"flag": False})
    monkeypatch.setattr(engine, "RUNTIME", {"model": "base.en", "device": "cuda"})
    monkeypatch.setattr(engine, "_preload_nvidia", lambda: None)
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    monkeypatch.setattr(engine, "WHISPER_HALLUCINATION_TAILS", ["thanks for watching"])
    monkeypatch.setattr(engine, "PROVISIONAL_TYPED", True)
    notified, typed, decoded, ready, phases = [], [], [], [], []
    monkeypatch.setattr(
        engine,
        "notify_ready",
        lambda: ready.append(engine.RUNTIME["state"]),
        raising=False,
    )
    monkeypatch.setattr(engine, "notify_done", lambda: notified.append(True))
    # (type_text, type_space, rewrite(backspaces, text)) — rewrite captures
    # the provisional path; type_text the append-only path.
    monkeypatch.setattr(
        engine,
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

    monkeypatch.setattr(engine, "get_vad", lambda: vad)

    def run(chunks=None, decode=None, stop=False):
        chunks = iter(
            chunks if chunks is not None else [np.ones(16000, dtype=np.float32)]
        )

        def read_chunk(**kwargs):
            phases.append(engine.RUNTIME.get("state"))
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
            engine, "build_model", lambda: SimpleNamespace(transcribe=transcribe)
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
        engine,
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
    monkeypatch.setattr(engine, "TRANSCRIBE_EVERY_S", 0.5)
    monkeypatch.setattr(engine, "COMMIT_LAG_S", 0.1)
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
    assert engine.RUNTIME["device"] == "cpu"
    assert engine.RUNTIME["model"] == "small.en"
    state = json.loads(engine._live_state_file().read_text())
    assert (state["model"], state["device"]) == ("small.en", "cpu")


@pytest.mark.parametrize(
    "failure", [RuntimeError("model failed"), ValueError("bad audio")]
)
def test_engine_failure_closes_reader_restores_audio_and_clears_state(
    monkeypatch, failure
):
    cleaned = []
    monkeypatch.setattr(engine, "CFG", {**engine.CFG, "strict_offline": False})
    monkeypatch.setattr(engine.signal, "signal", lambda *a: None)
    monkeypatch.setattr(
        engine,
        "AudioReader",
        lambda: SimpleNamespace(close=lambda: cleaned.append("reader")),
    )

    def fail(*args, **kwargs):
        raise failure

    monkeypatch.setattr(engine, "run_session", fail)
    monkeypatch.setattr(engine, "unmute_out", lambda: cleaned.append("audio"))
    monkeypatch.setattr(engine, "_clear_live_state", lambda: cleaned.append("state"))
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
    assert engine.RUNTIME["state"] == "preparing"


def test_stop_during_capture_does_not_announce_listening(session):
    session.run(stop=True)
    assert session.ready == []


def test_stop_during_model_preparation_does_not_open_capture(monkeypatch):
    monkeypatch.setattr(engine, "CFG", {**engine.CFG, "strict_offline": True})
    monkeypatch.setattr(engine, "_stop", {"flag": False})
    monkeypatch.setattr(engine._offline, "enforce", lambda: None)
    monkeypatch.setattr(engine.signal, "signal", lambda *a: None)
    monkeypatch.setattr(engine, "_preload_nvidia", lambda: None)
    monkeypatch.setattr(engine, "_clear_live_state", lambda: None)
    monkeypatch.setattr(engine, "_write_live_state", lambda: None)
    monkeypatch.setattr(engine, "build_model", lambda: engine._on_signal(None, None))
    monkeypatch.setattr(engine, "get_vad", lambda: None)
    monkeypatch.setattr(
        engine, "AudioReader", lambda: pytest.fail("capture after stop")
    )
    assert engine.main() == 3


def test_empty_audio_chunks_do_not_announce_listening(session):
    assert session.run(chunks=[np.array([], dtype=np.float32)]) == 3
    assert session.ready == []


def test_stop_during_typing_setup_never_announces_listening(session, monkeypatch):
    def stop_before_capture():
        engine._on_signal(None, None)
        return lambda _: True, lambda: None, lambda bs, text: True

    monkeypatch.setattr(engine, "make_type", stop_before_capture)
    assert session.run() == 3
    assert session.ready == []
    assert session.phases == []


def test_provisional_tail_is_rewritten_in_place_when_revised(session, monkeypatch):
    # The sentence appears live as it is spoken (each round extends the
    # preview), and when the final pass reads the same audio differently
    # ("line and jobs" -> "7 jobs"), only the revised part is erased and
    # retyped in ONE fast burst — the screen ends as one clean sentence,
    # not a duplicated one (issue #113).
    monkeypatch.setattr(engine, "TRANSCRIBE_EVERY_S", 0.5)
    monkeypatch.setattr(engine, "COMMIT_LAG_S", 100.0)  # nothing finalises mid-loop
    calls = []

    def fake_rewrite(bs, text):
        calls.append((bs, text))
        return True

    monkeypatch.setattr(
        engine, "make_type", lambda: (lambda t: True, lambda: None, fake_rewrite)
    )
    readings = ["the", "the line", "the line and", "the line and jobs", "the 7 jobs"]
    ends = [1.0, 2.0, 3.0, 4.0, 3.9]  # words must stay inside the region
    results = iter(segment(r, end=e) for r, e in zip(readings, ends))
    status = session.run(
        chunks=[np.ones(16000, dtype=np.float32)] * 4,
        decode=lambda *_: iter([next(results)]),
    )
    assert status == 0
    # Rounds 1-4 show the growing reading (plain append, zero backspaces);
    # the final pass revises "line and jobs" -> "7 jobs": one burst of 13
    # erases + "7 jobs".
    assert calls == [
        (0, "the"),
        (0, " line"),
        (0, " and"),
        (0, " jobs"),
        (13, "7 jobs"),
    ]


def test_append_only_mode_keeps_the_old_commit_behaviour(session, monkeypatch):
    # provisional_typed = false: nothing is typed until words finalise, and
    # what is typed is never rewritten.
    monkeypatch.setattr(engine, "PROVISIONAL_TYPED", False)
    monkeypatch.setattr(engine, "TRANSCRIBE_EVERY_S", 0.5)
    monkeypatch.setattr(engine, "COMMIT_LAG_S", 100.0)
    readings = ["the", "the line", "the line and", "the line and jobs", "the 7 jobs"]
    ends = [1.0, 2.0, 3.0, 4.0, 3.9]  # words must stay inside the region
    results = iter(segment(r, end=e) for r, e in zip(readings, ends))
    status = session.run(
        chunks=[np.ones(16000, dtype=np.float32)] * 4,
        decode=lambda *_: iter([next(results)]),
    )
    assert status == 0
    assert session.typed == ["the 7 jobs"]


def test_rewrite_failure_falls_back_to_append_only(session, monkeypatch):
    # If the correction burst can't be delivered (ydotool down) the session
    # must not retry it forever: the on-screen text becomes the baseline and
    # commits continue append-only, so the sentence still completes (issue
    # #113 degraded mode).
    monkeypatch.setattr(engine, "TRANSCRIBE_EVERY_S", 0.5)
    monkeypatch.setattr(engine, "COMMIT_LAG_S", 100.0)
    calls = []

    def fake_rewrite(bs, text):
        calls.append((bs, text))
        return bs == 0  # appends land; erasures do not

    monkeypatch.setattr(
        engine, "make_type", lambda: (lambda t: True, lambda: None, fake_rewrite)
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
    # The erasing burst is attempted exactly once, then the session commits
    # the finalised words append-only and finishes.
    assert [c for c in calls if c[0] > 0] == [(13, "7 jobs")]
    assert status == 0


def test_churning_reading_commits_only_confirmed_words(session, monkeypatch):
    # The 2026-11-29 regression, in miniature: the model's reading of the
    # same audio flips between two variants ("I just couldn't..." then
    # "They just couldn't..."). Under the commit gate a word only commits
    # after it survives a re-decode, so the disputed first word is never
    # committed until the reading agrees with itself — and the screen ends
    # as one clean sentence, with no variant duplicated (issue #113).
    monkeypatch.setattr(engine, "TRANSCRIBE_EVERY_S", 0.5)
    monkeypatch.setattr(engine, "COMMIT_LAG_S", 0.1)  # words cross the lag quickly;
    #                                                 # confirmation is the gate
    calls = []

    def fake_rewrite(bs, text):
        calls.append((bs, text))
        return True

    monkeypatch.setattr(
        engine, "make_type", lambda: (lambda t: True, lambda: None, fake_rewrite)
    )
    readings = [
        "I just couldn't",  # 1: displayed only
        "They just couldn't",  # 2: "They" still disputed
        "They just couldn't get going",  # 3: prefix confirmed
        "They just couldn't get going tactically",  # 4: grows, confirmed
        "going tactically",  # 5: final — the tail
    ]
    ends = [0.9, 2.0, 3.0, 4.0, 1.0]
    results = iter(segment(r, end=e) for r, e in zip(readings, ends))
    status = session.run(
        chunks=[np.ones(16000, dtype=np.float32)] * 4,
        decode=lambda *_: iter([next(results)]),
    )
    # Rebuild the screen from the bursts: the disputed "I" is corrected in
    # place (one small erase), everything else appends, and the final tail
    # ("going tactically") is stripped against the committed words — the
    # screen is the clean sentence, with neither "I" nor a repeated "going".
    screen = ""
    for bs, text in calls:
        screen = screen[: len(screen) - bs] + text if bs else screen + text
    assert status == 0
    assert screen == "They just couldn't get going tactically"
    # Exactly one erasing burst, and it is the "I" -> "They" fix (15 chars).
    assert [bs for bs, _ in calls if bs > 0] == [15]
