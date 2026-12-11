import threading
from types import SimpleNamespace

import numpy as np
import pytest

from type_as_you_speak import engine


def buffered_reader(samples):
    reader = engine.AudioReader.__new__(engine.AudioReader)
    reader._np = np
    reader._lock = threading.Lock()
    reader._buf = bytearray(np.asarray(samples, dtype=np.float32).tobytes())
    reader._thread = SimpleNamespace(is_alive=lambda: False)
    return reader


def test_eof_delivers_the_last_short_chunk_exactly_once():
    reader = buffered_reader([0.25, -0.5, 0.75])
    result = reader.read_chunk(timeout_s=0)
    assert result is not None, "A recording's final samples must reach the session"
    np.testing.assert_array_equal(result, [0.25, -0.5, 0.75])
    assert reader.read_chunk(timeout_s=0) is None


def test_eof_keeps_a_short_tail_after_a_full_chunk():
    samples = np.arange(engine.CHUNK_BYTES // 4 + 2, dtype=np.float32)
    reader = buffered_reader(samples)
    first = reader.read_chunk(timeout_s=0)
    last = reader.read_chunk(timeout_s=0)
    assert last is not None
    np.testing.assert_array_equal(np.concatenate([first, last]), samples)
    assert reader.read_chunk(timeout_s=0) is None


def test_truncated_float_frame_fails_instead_of_silently_dropping_audio():
    reader = buffered_reader([])
    reader._buf.extend(b"\x00\x01")
    with pytest.raises(ValueError, match="float32"):
        reader.read_chunk(timeout_s=0)


def test_empty_recording_ends_without_audio():
    assert buffered_reader([]).read_chunk(timeout_s=0) is None


def _sine(amplitude: float, n: int = 256) -> list:
    import math

    return [amplitude * math.sin(2 * math.pi * i / 128) for i in range(n)]


def test_rms_to_level_silence_is_zero():
    assert engine._rms_to_level([0.0, 0.0, 0.0]) == 0.0
    assert engine._rms_to_level([]) == 0.0


def test_rms_to_level_full_scale_is_near_one():
    assert engine._rms_to_level(_sine(1.0)) >= 0.9
    assert engine._rms_to_level([0.5] * 64) > 0.0


def test_rms_to_level_is_monotonic_in_amplitude():
    levels = [engine._rms_to_level(_sine(a)) for a in (0.05, 0.1, 0.25, 0.5, 1.0)]
    assert all(a <= b for a, b in zip(levels, levels[1:]))
    assert levels[0] > 0.0
    assert levels[-1] > levels[0]


def test_rms_to_level_clamps_full_scale_to_exactly_one():
    # DC at ±1.0 is 0 dBFS — the meter must saturate at 1.0, never above.
    assert engine._rms_to_level([1.0] * 64) == 1.0


def test_rms_to_level_below_the_floor_reads_silence():
    assert engine._rms_to_level([0.0001] * 64) == 0.0


# ---- _publish_level: the applet visualizer's meter stream --------------------


def _meter_reader(pub_bytes: int):
    reader = engine.AudioReader.__new__(engine.AudioReader)
    reader._np = np
    reader._lvl_acc = bytearray()
    reader._lvl_pub_bytes = pub_bytes
    return reader


def test_publish_level_emits_one_level_per_full_window(monkeypatch):
    from type_as_you_speak import runtime

    reader = _meter_reader(64)  # 16 float32 samples
    levels = []
    monkeypatch.setattr(runtime, "_write_level", levels.append)
    reader._publish_level(np.full(16, 0.5, dtype=np.float32).tobytes())
    assert len(levels) == 1
    assert 0.0 < levels[0] < 1.0


def test_publish_level_holds_back_incomplete_windows(monkeypatch):
    from type_as_you_speak import runtime

    reader = _meter_reader(64)
    levels = []
    monkeypatch.setattr(runtime, "_write_level", levels.append)
    reader._publish_level(np.zeros(8, dtype=np.float32).tobytes())  # 32 B < 64 B
    assert levels == []
    reader._publish_level(np.zeros(8, dtype=np.float32).tobytes())  # now 64 B
    assert len(levels) == 1


def test_publish_level_never_feeds_a_partial_float32_frame(monkeypatch):
    from type_as_you_speak import runtime

    reader = _meter_reader(65)  # not a multiple of 4 — the guard must bite
    levels = []
    monkeypatch.setattr(runtime, "_write_level", levels.append)
    reader._publish_level(np.zeros(128, dtype=np.float32).tobytes())
    assert levels == []


# ---- close(): process teardown ------------------------------------------------


def test_close_terminates_the_source_process():
    from types import SimpleNamespace

    actions = []
    reader = engine.AudioReader.__new__(engine.AudioReader)
    reader._closed = False
    reader._proc = SimpleNamespace(
        terminate=lambda: actions.append("terminate"),
        wait=lambda timeout=2: actions.append("wait"),
        kill=lambda: actions.append("kill"),
    )
    reader.close()
    assert actions == ["terminate", "wait"]


def test_close_kills_when_the_process_ignores_terminate():
    from types import SimpleNamespace

    actions = []

    def _wait(timeout=2):
        raise TimeoutError("still running")

    reader = engine.AudioReader.__new__(engine.AudioReader)
    reader._closed = False
    reader._proc = SimpleNamespace(
        terminate=lambda: None, wait=_wait, kill=lambda: actions.append("kill")
    )
    reader.close()
    assert actions == ["kill"]
