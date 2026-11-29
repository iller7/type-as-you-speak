from types import SimpleNamespace

import numpy as np
import pytest

from type_as_you_speak import engine

CHUNK_SAMPLES = 4800  # 0.3 s at 16 kHz


def _sine_chunk():
    """A 'speech' chunk: distinguishable from silence for the fake VAD."""
    return (np.sin(np.arange(CHUNK_SAMPLES) * 0.01) * 0.5).astype(np.float32)


def _fake_session(chunks, timeout_s, monkeypatch, tmp_path):
    """Run the real session loop with a fake model, a content-based fake VAD,
    and a fake clock that advances one CHUNK_S per chunk — so the silence
    timeout is deterministic and no model download is needed.

    Returns (status, chunks_consumed, typed_text)."""
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    clock = [1_000_000.0]
    monkeypatch.setattr(engine.time, "time", lambda: clock[0])

    consumed = [0]

    def read_chunk(**kwargs):
        if consumed[0] >= len(chunks):
            return None
        out = chunks[consumed[0]]
        consumed[0] += 1
        clock[0] += engine.runtime.CHUNK_S
        return out

    reader = SimpleNamespace(
        read_chunk=read_chunk,
        close=lambda: None,
        _src="",
        _buf=b"",
        _thread=SimpleNamespace(is_alive=lambda: False),
    )

    def fake_vad(arr):
        p = 0.9 if float(np.max(np.abs(arr))) > 0.1 else 0.0
        return np.full(max(1, len(arr) // 512), p, dtype=np.float32)

    typed = []
    audios = []
    fake_model = SimpleNamespace(
        transcribe=lambda audio, **kw: (
            audios.append(audio) or (iter(()), SimpleNamespace())
        )
    )
    settings = dict(
        SR=16000,
        CHUNK_S=0.3,
        TRANSCRIBE_EVERY_S=1e12,  # no re-transcribe rounds mid-loop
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
        SILENCE_TIMEOUT_S=timeout_s,
        _stop={"flag": False},
        RUNTIME={"model": "fake", "device": "cpu"},
    )
    for name, value in settings.items():
        monkeypatch.setattr(engine.runtime, name, value)
    monkeypatch.setattr(engine.typing, "notify_done", lambda: None)
    monkeypatch.setattr(engine.typing, "notify_ready", lambda: None)
    monkeypatch.setattr(
        engine.typing,
        "make_type",
        lambda: (
            lambda text: typed.append(text) or True,
            lambda: None,
            lambda bs, text: typed.append(text) or True,
        ),
    )
    status = engine.run_session(reader, clock[0], prepared=(fake_model, fake_vad))
    return status, consumed[0], "".join(typed), audios


def test_session_auto_stops_after_silence_without_any_speech(monkeypatch, tmp_path):
    # 30 s of silence is offered; with a 1 s timeout the loop must break on
    # its own long before the audio runs out (chunk 4, at t=1.2 s).
    chunks = [np.zeros(CHUNK_SAMPLES, dtype=np.float32) for _ in range(100)]
    status, consumed, typed, _ = _fake_session(chunks, 1.0, monkeypatch, tmp_path)
    assert status == 3  # session ended, nothing typed
    assert typed == ""
    assert consumed == 4


def test_session_auto_stop_resets_on_speech(monkeypatch, tmp_path):
    # 8 speech chunks, then long silence: the timeout counts from the LAST
    # speech chunk, so the break lands 4 silence chunks later (t=+1.2 s),
    # not after 1 s from session start.
    chunks = [_sine_chunk() for _ in range(8)]
    chunks += [np.zeros(CHUNK_SAMPLES, dtype=np.float32) for _ in range(100)]
    status, consumed, typed, _ = _fake_session(chunks, 1.0, monkeypatch, tmp_path)
    assert status == 3
    assert typed == ""
    assert consumed == 12  # 8 speech + 3 tolerated silence chunks


def test_silence_timeout_zero_keeps_the_old_behaviour(monkeypatch, tmp_path):
    # 0 = off: the loop runs until the audio source ends (all 6 chunks).
    chunks = [np.zeros(CHUNK_SAMPLES, dtype=np.float32) for _ in range(6)]
    status, consumed, typed, _ = _fake_session(chunks, 0.0, monkeypatch, tmp_path)
    assert status == 3
    assert typed == ""
    assert consumed == 6


def test_preroll_ring_keeps_the_newest_within_the_cap():
    ring = engine.Preroll(cap_samples=CHUNK_SAMPLES * 2)
    a = np.zeros(CHUNK_SAMPLES, dtype=np.float32)
    b = np.ones(CHUNK_SAMPLES, dtype=np.float32)
    ring.feed(a)
    ring.feed(b)
    chunks, dur = ring.pop()
    assert chunks == [a, b]  # oldest first
    assert dur == pytest.approx(2 * CHUNK_SAMPLES / engine.SR)
    assert ring.pop() == ([], 0.0)  # emptied


def test_preroll_ring_drops_the_oldest_beyond_the_cap():
    ring = engine.Preroll(cap_samples=CHUNK_SAMPLES * 2)
    for i in range(3):  # 3 chunks over a 2-chunk cap
        ring.feed(np.full(CHUNK_SAMPLES, i + 1, dtype=np.float32))
    chunks, dur = ring.pop()
    assert len(chunks) == 2
    assert chunks[0][0] == 2.0  # the 1.0 chunk was dropped
    assert dur == pytest.approx(2 * CHUNK_SAMPLES / engine.SR)


def test_first_round_seeds_the_preroll_onset(monkeypatch, tmp_path):
    # A soft sentence onset: the first chunk scores below the VAD threshold,
    # so the old code discarded it and clipped the word start (#116). The
    # pre-roll ring must keep it, so the first decode starts with that audio.
    chunks = [np.zeros(CHUNK_SAMPLES, dtype=np.float32)]  # pre-speech
    chunks += [_sine_chunk() for _ in range(4)]  # speech
    status, consumed, typed, audios = _fake_session(chunks, 0.0, monkeypatch, tmp_path)
    assert status == 3
    # exactly one real decode (the other transcribe call is the warmup)
    decodes = [a for a in audios if float(np.max(np.abs(a))) > 0.1]
    assert len(decodes) == 1
    seg = decodes[0]
    # The decode carries the pre-roll: one chunk longer than the 4 speech
    # chunks, and the leading silence is intact (the onset margin).
    assert seg.size == 5 * CHUNK_SAMPLES
    assert float(np.max(np.abs(seg[:CHUNK_SAMPLES]))) < 0.1


def test_hallucination_filter_preserves_real_words():
    assert (
        engine.clean_hallucinations("The meeting starts now. Thanks for watching!")
        == "The meeting starts now."
    )


def test_repetition_detection_distinguishes_a_loop_from_normal_speech():
    assert engine.has_repetition_loop(["hello", "hello", "hello", "hello"])
    assert not engine.has_repetition_loop(["the", "meeting", "starts", "now"])


def test_render_delta_keeps_the_shared_prefix_and_rewrites_the_rest():
    # Growth: no backspaces, just the new suffix.
    assert engine.render_delta("", "Hello") == (0, "Hello")
    assert engine.render_delta("He", "Hello") == (0, "llo")
    # Mid-word correction: erase only the divergent tail.
    assert engine.render_delta("Helto", "Hello") == (2, "lo")
    assert engine.render_delta("Hullo", "Hello") == (4, "ello")
    # The #113 case: a revised word costs a handful of keys, not a re-type.
    assert engine.render_delta("the line and jobs", "the line 7 jobs") == (8, "7 jobs")
    # No change: nothing to do.
    assert engine.render_delta("the line 7 jobs", "the line 7 jobs") == (0, "")
    # Full rewrite.
    assert engine.render_delta("a long sentence here", "short") == (20, "short")
    assert engine.render_delta("", "") == (0, "")
