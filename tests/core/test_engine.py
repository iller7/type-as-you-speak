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
        is_realtime=False,
        describe=lambda: "drain=EOF, buf=0b, thread_alive=False",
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
        STOPS={"flag": False},
        RUNTIME={"model": "fake", "device": "cpu"},
    )
    for name, value in settings.items():
        monkeypatch.setattr(engine.runtime, name, value)
    monkeypatch.setattr(engine.typing, "notify_done", lambda: None)
    monkeypatch.setattr(engine.typing, "notify_ready", lambda: None)
    # #796: the outcome signal must not reach the desktop either.
    monkeypatch.setattr(engine.typing, "notify_undelivered", lambda: None)
    monkeypatch.setattr(
        engine.typing,
        "make_type",
        lambda: lambda text: typed.append(text) or True,
    )
    status = engine.run_session(reader, prepared=(fake_model, fake_vad))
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


# ---- session install identity (#18-B) -----------------------------------------


def test_identity_line_names_the_version_and_the_install(monkeypatch):
    # #18-B (decision recorded on #18): every session attributes itself in
    # the session log — the recorded tray-vs-applet drift (the checkout's
    # session honoured a feature the installed one lacked) must be
    # diagnosable from live.log alone, without shell forensics.
    from type_as_you_speak import wiring

    monkeypatch.setattr(wiring, "installation_path", lambda *a, **k: "/fake/install")
    monkeypatch.setattr(wiring, "read_wiring", lambda: None)
    monkeypatch.setattr(wiring, "build_id", lambda: None)
    line = engine._identity_line()
    assert line.startswith("session: tays Dictation ")
    assert "install /fake/install" in line
    assert "WARNING" not in line


def test_identity_line_names_the_build_of_a_checkout(monkeypatch):
    # #911: a session from a git checkout attributes itself to the commit
    # it runs — two checkouts of the same tag are told apart in live.log.
    from type_as_you_speak import wiring

    monkeypatch.setattr(wiring, "installation_path", lambda *a, **k: "/fake/install")
    monkeypatch.setattr(wiring, "read_wiring", lambda: None)
    monkeypatch.setattr(wiring, "build_id", lambda: "9ce14c9")
    line = engine._identity_line()
    assert "build 9ce14c9" in line
    # The build segment sits between the version and the install path.
    assert line.index("build 9ce14c9") < line.index("install /fake/install")


def test_identity_line_flags_a_wiring_mismatch(monkeypatch):
    from type_as_you_speak import wiring

    monkeypatch.setattr(wiring, "installation_path", lambda *a, **k: "/fake/install")
    monkeypatch.setattr(
        wiring,
        "read_wiring",
        lambda: {"mode": "unmanaged", "checkout": "/other/checkout"},
    )
    monkeypatch.setattr(wiring, "build_id", lambda: None)
    line = engine._identity_line()
    assert "/other/checkout" in line
    assert "WARNING" in line


def test_identity_line_stays_quiet_when_the_wiring_matches(monkeypatch):
    from type_as_you_speak import wiring

    monkeypatch.setattr(wiring, "installation_path", lambda *a, **k: "/fake/install")
    monkeypatch.setattr(
        wiring,
        "read_wiring",
        lambda: {"mode": "unmanaged", "checkout": "/fake/install"},
    )
    monkeypatch.setattr(wiring, "build_id", lambda: None)
    line = engine._identity_line()
    assert "WARNING" not in line
    # No build identity: the line carries no build segment at all —
    # never fabricated (#911).
    assert "build" not in line


def test_main_logs_the_identity_before_anything_else(monkeypatch, capsys):
    # The identity is the session's FIRST log line: even a refused start (the
    # strict-offline enforcement failing) stays attributable to an install.
    from type_as_you_speak import wiring

    monkeypatch.setattr(wiring, "installation_path", lambda *a, **k: "/fake/install")
    monkeypatch.setattr(wiring, "read_wiring", lambda: None)
    monkeypatch.setattr(wiring, "build_id", lambda: None)
    monkeypatch.setattr(engine.runtime, "CFG", {"strict_offline": True})

    def refuse():
        raise RuntimeError("guard unavailable")

    monkeypatch.setattr(engine._offline, "enforce", refuse)
    assert engine.main() == 2
    lines = capsys.readouterr().err.splitlines()
    assert lines[0].startswith("[live] session: tays Dictation ")
    assert "/fake/install" in lines[0]
