import os
import subprocess
import threading
import time
from contextlib import contextmanager
from types import SimpleNamespace

import numpy as np
import pytest

from type_as_you_speak import audio, engine, state_files


def buffered_reader(samples):
    reader = engine.AudioReader.__new__(engine.AudioReader)
    reader._np = np
    reader._ready = threading.Condition()
    reader._eof = True
    reader._closed = False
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


def test_torn_final_frame_drops_the_tail_instead_of_raising():
    # #795: a source can end mid-float32-frame. read_chunk's contract is
    # "None on timeout or EOF" — raising instead let the exception escape
    # the streaming loop (which has no handler for it), crashing the
    # session past its final commit. A sub-sample tail (1-3 bytes) can
    # never become audio: drop it and report EOF.
    reader = buffered_reader([])
    reader._buf.extend(b"\x00\x01")
    assert reader.read_chunk(timeout_s=0) is None
    assert not reader._buf, "the unframable tail must not linger"


def test_complete_frames_still_deliver_before_a_torn_tail():
    # Full frames plus a torn tail: the frames arrive, the tail is
    # dropped, then the reader reports EOF — the session finalises on
    # the audio it has instead of losing the whole ending (#795).
    samples = np.arange(2, dtype=np.float32)
    reader = buffered_reader(samples)
    reader._buf.extend(b"\x00\x01")
    first = reader.read_chunk(timeout_s=0)
    np.testing.assert_array_equal(first, samples)
    assert reader.read_chunk(timeout_s=0) is None


def test_empty_recording_ends_without_audio():
    assert buffered_reader([]).read_chunk(timeout_s=0) is None


def test_drain_buffer_pops_the_whole_remaining_buffer():
    # #1159: a manual stop tears capture down while the trailing utterance
    # is still buffered. drain_buffer pops the entire remainder so the final
    # commit decodes it instead of the loop having read only part of it.
    samples = np.arange(engine.CHUNK_BYTES // 4 + 100, dtype=np.float32)
    reader = buffered_reader(samples)
    reader.read_chunk(timeout_s=0)  # consume one full chunk
    tail = reader.drain_buffer()
    assert tail is not None
    np.testing.assert_array_equal(tail, samples[engine.CHUNK_BYTES // 4 :])
    assert not reader._buf, "the drain must leave the buffer empty"


def test_drain_buffer_on_an_empty_buffer_returns_none():
    assert buffered_reader([]).drain_buffer() is None


def test_drain_buffer_drops_an_unframable_tail():
    # The same frame contract as read_chunk (#795): a 1-3 byte remainder can
    # never become audio and must not linger in the buffer.
    samples = np.arange(4, dtype=np.float32)
    reader = buffered_reader(samples)
    reader._buf.extend(b"\x00\x01")
    np.testing.assert_array_equal(reader.drain_buffer(), samples)
    assert not reader._buf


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
    reader._level_output = lambda level: state_files.write_level(level)
    reader._lvl_acc = bytearray()
    reader._lvl_pub_bytes = pub_bytes
    return reader


def test_publish_level_emits_one_level_per_full_window(monkeypatch):
    reader = _meter_reader(64)  # 16 float32 samples
    levels = []
    monkeypatch.setattr(state_files, "write_level", levels.append)
    reader._publish_level(np.full(16, 0.5, dtype=np.float32).tobytes())
    assert len(levels) == 1
    assert 0.0 < levels[0] < 1.0


def test_publish_level_holds_back_incomplete_windows(monkeypatch):
    reader = _meter_reader(64)
    levels = []
    monkeypatch.setattr(state_files, "write_level", levels.append)
    reader._publish_level(np.zeros(8, dtype=np.float32).tobytes())  # 32 B < 64 B
    assert levels == []
    reader._publish_level(np.zeros(8, dtype=np.float32).tobytes())  # now 64 B
    assert len(levels) == 1


def test_publish_level_never_feeds_a_partial_float32_frame(monkeypatch):
    reader = _meter_reader(65)  # not a multiple of 4 — the guard must bite
    levels = []
    monkeypatch.setattr(state_files, "write_level", levels.append)
    reader._publish_level(np.zeros(128, dtype=np.float32).tobytes())
    assert levels == []


# ---- close(): process teardown ------------------------------------------------


@pytest.mark.parametrize("stubborn", [False, True])
def test_close_waits_for_exit_and_stops_the_drainer(monkeypatch, stubborn):
    actions = []

    def wait(timeout):
        actions.append("wait")
        if stubborn and "kill" not in actions:
            raise subprocess.TimeoutExpired("ffmpeg", timeout)
        os.close(write_fd)
        return 0

    with _pipe_env(monkeypatch) as (reader, write_fd, spawned):
        proc = spawned[0]
        proc.terminate = lambda: actions.append("terminate")
        proc.wait = wait
        proc.kill = lambda: actions.append("kill")
        reader.close()
        reader.close()
        assert actions == ["terminate", "wait"] + (["kill", "wait"] if stubborn else [])
        assert not reader._thread.is_alive()
        assert proc.stdout.closed


def test_close_survives_a_wait_that_times_out_after_the_kill(monkeypatch):
    # #893: the post-kill wait is the last bound on a wedged recorder. If
    # ffmpeg stays uninterruptibly wedged (D-state on a stuck PulseAudio
    # connection, say), TimeoutExpired from the SECOND wait must not escape
    # close(): close() is the first statement of the session finally, and an
    # escape skips resident_model.close() and state_files.clear_live_state().
    # The thread join and the process exit still bound the wedged proc —
    # the session's teardown must not be bounded by it. Teardown continuation
    # is covered here per the issue: with close() no longer raising, the
    # finally's remaining statements run by construction.
    actions = []

    def wait(timeout):
        actions.append("wait")
        # One-shot on the WAIT entries alone: the terminate/kill loggers
        # share this list, so a len() check would be thrown off by
        # terminate landing before the first wait (the close then never
        # fires, the writer stays open, and the drainer blocks for real).
        if actions.count("wait") == 1:
            # EOF unblocks the drainer, as the stubborn case's second wait
            # does — the wedge is in the process, not the pipe.
            os.close(write_fd)
        raise subprocess.TimeoutExpired("ffmpeg", timeout)

    with _pipe_env(monkeypatch) as (reader, write_fd, spawned):
        proc = spawned[0]
        proc.terminate = lambda: actions.append("terminate")
        proc.wait = wait
        proc.kill = lambda: actions.append("kill")
        reader.close()
        assert actions == ["terminate", "wait", "kill", "wait"]
        assert not reader._thread.is_alive()
        assert proc.stdout.closed


# ---- AudioReader.__init__ / _drain: the real capture path -----------------------
#
# The tests above build readers with __new__ to exercise the buffer logic in
# isolation. These wire the whole object to an os.pipe instead of a real
# ffmpeg child, so construction, the drainer thread and read_chunk are all
# exercised without a microphone, a display or the network.


@contextmanager
def _pipe_env(monkeypatch, env=None, poll_rc=None):
    """AudioReader fed from a pipe; yields (reader, write_fd, spawned).

    Write float32 frames to write_fd; close it for EOF. The drainer thread
    reads the other end, exactly as it does with a real ffmpeg child.
    """
    read_fd, write_fd = os.pipe()
    spawned = []

    class FakeProc:
        def __init__(self, argv, **kwargs):
            self.argv = argv
            self.stdout = os.fdopen(read_fd, "rb")
            spawned.append(self)

        def poll(self):
            return poll_rc

        def terminate(self):
            pass

        def wait(self, timeout=None):
            return 0

        def kill(self):
            pass

    monkeypatch.setattr(audio.subprocess, "Popen", FakeProc)
    monkeypatch.delenv("DICTATE_WAV", raising=False)
    for key, value in (env or {}).items():
        monkeypatch.setenv(key, value)
    reader = engine.AudioReader()
    try:
        yield reader, write_fd, spawned
    finally:
        try:
            os.close(write_fd)
        except OSError:
            pass
        reader.close()


def test_wav_source_feeds_frames_and_reaches_eof(monkeypatch):
    from type_as_you_speak import runtime

    samples = np.arange(48000, dtype=np.float32) / 48000.0
    with _pipe_env(monkeypatch, {"DICTATE_WAV": "synthetic.wav"}) as (
        reader,
        write_fd,
        spawned,
    ):
        assert spawned[0].argv == [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            "synthetic.wav",
            "-ar",
            str(runtime.SR),
            "-ac",
            "1",
            "-f",
            "f32le",
            "-",
        ]
        os.write(write_fd, samples.tobytes())
        os.close(write_fd)
        reader._thread.join(timeout=5)
        assert reader._drain_exit == "EOF"
        chunks = []
        while True:
            chunk = reader.read_chunk(timeout_s=1.0)
            if chunk is None:
                break
            chunks.append(chunk)
        # Every sample arrives exactly once, in order, then a clean end.
        np.testing.assert_array_equal(np.concatenate(chunks), samples)


@pytest.mark.parametrize(
    ("env", "device"),
    [({}, "default"), ({"DICTATE_INPUT": "synthetic_source"}, "synthetic_source")],
    ids=["default-device", "configured-device"],
)
def test_mic_source_uses_the_configured_pulse_device(monkeypatch, env, device):
    from type_as_you_speak import runtime

    with _pipe_env(monkeypatch, env) as (reader, write_fd, spawned):
        assert spawned[0].argv == [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-f",
            "pulse",
            "-i",
            device,
            "-ar",
            str(runtime.SR),
            "-ac",
            "1",
            "-f",
            "f32le",
            "-",
        ]


def test_slow_live_consumer_backpressures_instead_of_overrunning(monkeypatch):
    # #635: a consumer that falls behind must not kill the session. The mic
    # path waits at capacity like the file path: the drainer pauses with the
    # buffer full (a real stall drops samples upstream at PulseAudio — the
    # pipe holds them in-process), and every sample is still delivered once
    # the consumer catches up. The old fatal overrun aborted the session and
    # discarded the pending audio.
    from type_as_you_speak import runtime

    monkeypatch.setattr(runtime, "PREBUF_CAP_S", 2 * runtime.CHUNK_S)
    monkeypatch.setattr(state_files, "write_level", lambda *args: None)
    cap = max(runtime.CHUNK_BYTES, int(runtime.PREBUF_CAP_S * runtime.SR) * 4)
    samples = np.arange(cap // 2 + 3, dtype=np.float32)  # 2x cap, plus a tail
    with _pipe_env(monkeypatch) as (reader, fd, _):

        def feed():
            try:
                os.write(fd, samples.tobytes())
            finally:
                os.close(fd)

        producer = threading.Thread(target=feed, daemon=True)
        producer.start()
        # The drainer fills the buffer to capacity and pauses there —
        # alive, not dead, and no overrun to abort the session.
        with reader._ready:
            assert reader._ready.wait_for(lambda: len(reader._buf) == cap, timeout=5)
        assert reader._thread.is_alive()
        # The consumer catches up: every chunk arrives, nothing is lost.
        chunks = []
        while (chunk := reader.read_chunk(timeout_s=5)) is not None:
            chunks.append(chunk)
        producer.join(timeout=5)
        assert not producer.is_alive()
        np.testing.assert_array_equal(np.concatenate(chunks), samples)
        assert reader._drain_exit == "EOF"


def test_file_waits_at_capacity_and_delivers_every_sample(monkeypatch):
    from type_as_you_speak import runtime

    monkeypatch.setattr(runtime, "PREBUF_CAP_S", runtime.CHUNK_S)
    monkeypatch.setattr(state_files, "write_level", lambda *args: None)
    samples = np.arange(20 * runtime.SR + 3, dtype=np.float32)
    with _pipe_env(monkeypatch, {"DICTATE_WAV": "synthetic.wav"}) as (reader, fd, _):

        def feed():
            try:
                os.write(fd, samples.tobytes())
            finally:
                os.close(fd)

        producer = threading.Thread(target=feed, daemon=True)
        producer.start()
        with reader._ready:
            assert reader._ready.wait_for(
                lambda: len(reader._buf) == runtime.CHUNK_BYTES, timeout=5
            )
        chunks = []
        while (chunk := reader.read_chunk(timeout_s=5)) is not None:
            chunks.append(chunk)
            assert len(reader._buf) <= runtime.CHUNK_BYTES
        producer.join(timeout=5)
        assert not producer.is_alive()
        np.testing.assert_array_equal(np.concatenate(chunks), samples)


def test_close_unblocks_a_full_file_buffer(monkeypatch):
    from type_as_you_speak import runtime

    monkeypatch.setattr(runtime, "PREBUF_CAP_S", runtime.CHUNK_S)
    with _pipe_env(monkeypatch, {"DICTATE_WAV": "synthetic.wav"}) as (reader, fd, _):
        os.write(fd, bytes(runtime.CHUNK_BYTES))
        with reader._ready:
            assert reader._ready.wait_for(
                lambda: len(reader._buf) == runtime.CHUNK_BYTES, timeout=5
            )
        reader.close()
        reader._thread.join(timeout=2)
        assert not reader._thread.is_alive()


def test_read_chunk_gives_up_at_the_deadline(monkeypatch):
    # A dead source must not hang the session: no audio ever arrives, so
    # read_chunk returns None once its deadline passes.
    with _pipe_env(monkeypatch) as (reader, write_fd, spawned):
        assert reader.read_chunk(timeout_s=0) is None


def test_drain_records_a_read_error_and_stops(monkeypatch):
    # A failing read (e.g. the descriptor vanished) ends the drain with a
    # recorded reason instead of crashing the drainer thread.
    def fail_read(fd, n):
        raise OSError(9, "synthetic bad fd")

    monkeypatch.setattr(audio.os, "read", fail_read)
    with _pipe_env(monkeypatch) as (reader, write_fd, spawned):
        reader._thread.join(timeout=5)
        assert reader._drain_exit.startswith("read error:")
        assert "synthetic bad fd" not in reader._drain_exit
        assert reader._eof is True


def test_drain_appends_the_ffmpeg_exit_code(monkeypatch):
    # EOF with an already-exited ffmpeg: the exit code belongs in the drain
    # status, so a source that died early is attributable in the session log.
    with _pipe_env(monkeypatch, poll_rc=3) as (reader, write_fd, spawned):
        os.close(write_fd)
        reader._thread.join(timeout=5)
        assert reader._drain_exit == "EOF ffmpeg_exit=3"


def test_level_meter_errors_never_disturb_the_session(monkeypatch):
    # The meter is cosmetic: a failing level write must not stop the drain —
    # the audio still has to reach the transcription buffer.
    def fail(level):
        raise OSError("synthetic")

    monkeypatch.setattr(state_files, "write_level", fail)
    with _pipe_env(monkeypatch) as (reader, write_fd, spawned):
        window = reader._lvl_pub_bytes
        os.write(write_fd, np.full(window // 4, 0.5, dtype=np.float32).tobytes())
        deadline = time.time() + 5
        while len(reader._buf) < window and time.time() < deadline:
            time.sleep(0.01)
        assert len(reader._buf) >= window, (
            "audio must still buffer with the meter failing"
        )


def test_meter_keeps_frame_boundaries_and_scalar_levels(monkeypatch):
    import math

    window = 480
    reader = _meter_reader(window * 4)
    levels = []
    monkeypatch.setattr(state_files, "write_level", levels.append)
    # Cross the silence floor and full scale, splitting even individual floats.
    tone = np.asarray(_sine(1.0, window), dtype=np.float32)
    waves = [tone * gain for gain in (0, 0.001, 0.0015, 0.25, 1, 2)]
    data = np.concatenate(waves).tobytes()
    for fragment in (data[:1], data[1:1919], data[1919:4101], data[4101:]):
        reader._publish_level(fragment)

    def reference(samples):
        rms = math.sqrt(math.fsum(float(v) ** 2 for v in samples) / window)
        return min(1, 1 + math.log10(max(0.001, rms)) / 3)

    assert levels == pytest.approx([reference(w) for w in waves], abs=1e-12)
    assert not reader._lvl_acc


def test_close_wakes_reader_waiting_for_partial_chunk(monkeypatch):
    with _pipe_env(monkeypatch) as (reader, _, _):
        waiting = threading.Event()
        wait = reader._ready.wait

        def signal_wait(timeout):
            waiting.set()
            return wait(timeout)

        monkeypatch.setattr(reader._ready, "wait", signal_wait)
        reader._buf.extend(b"\x00")
        results = []
        worker = threading.Thread(target=lambda: results.append(reader.read_chunk(5)))
        worker.start()
        assert waiting.wait(2)
        reader.close()
        worker.join(2)
        assert results == [None]


def test_chunk_stays_read_only_and_independent_after_refill():
    reader = buffered_reader([0.25, 0.5])
    first = reader.read_chunk()
    reader._buf.extend(np.array([-1, 1], dtype=np.float32).tobytes())
    np.testing.assert_array_equal(reader.read_chunk(), [-1, 1])
    assert not first.flags.writeable
    np.testing.assert_array_equal(first, [0.25, 0.5])


def test_failed_meter_window_does_not_block_following_audio(monkeypatch):
    reader = _meter_reader(64)
    levels = []
    monkeypatch.setattr(state_files, "write_level", levels.append)

    def fail(samples):
        raise ValueError("invalid meter window")

    with monkeypatch.context() as patch:
        patch.setattr(audio, "_rms_to_level", fail)
        reader._publish_level(bytes(64))
    reader._publish_level(np.ones(16, dtype=np.float32).tobytes())
    assert levels == [1.0]


# ---- the configured input device (#431): env > config > default ---------------


def test_mic_source_uses_the_config_input_device(monkeypatch):
    from type_as_you_speak import runtime

    monkeypatch.setattr(
        runtime, "CFG", {**runtime.CFG, "input_device": "alsa_input.webcam"}
    )
    with _pipe_env(monkeypatch) as (_reader, _write_fd, spawned):
        argv = spawned[0].argv
        assert argv[argv.index("-i") + 1] == "alsa_input.webcam"


def test_env_still_wins_over_the_config_input_device(monkeypatch):
    from type_as_you_speak import runtime

    monkeypatch.setattr(
        runtime, "CFG", {**runtime.CFG, "input_device": "alsa_input.webcam"}
    )
    monkeypatch.setenv("DICTATE_INPUT", "env.Mic")
    with _pipe_env(monkeypatch) as (_reader, _write_fd, spawned):
        argv = spawned[0].argv
        assert argv[argv.index("-i") + 1] == "env.Mic"


def test_explicit_device_wins_over_env_and_config(monkeypatch):
    # The session entry point validates and passes the effective device;
    # an explicit argument outranks every indirect source.
    read_fd, write_fd = os.pipe()
    spawned = []

    class FakeProc:
        def __init__(self, argv, **kwargs):
            spawned.append(argv)
            self.stdout = os.fdopen(read_fd, "rb")

        def poll(self):
            return None

        def terminate(self):
            pass

        def wait(self, timeout=None):
            return 0

        def kill(self):
            pass

    monkeypatch.setattr(audio.subprocess, "Popen", FakeProc)
    monkeypatch.setattr(
        audio.runtime, "CFG", {**audio.runtime.CFG, "input_device": "cfg.Mic"}
    )
    monkeypatch.setenv("DICTATE_INPUT", "env.Mic")
    reader = audio.AudioReader(input_device="explicit.Mic")
    try:
        assert spawned[0][spawned[0].index("-i") + 1] == "explicit.Mic"
    finally:
        try:
            os.close(write_fd)
        except OSError:
            pass
        reader.close()


def test_no_reader_private_access_outside_audio():
    # #804: the session loop consumes the reader's interface — describe()
    # and is_realtime — never its internals, and the realtime env hook
    # belongs at the reader's edge. A rename inside audio.py must not
    # degrade the loop's log line or break the loop.
    import re
    from pathlib import Path

    import type_as_you_speak

    pkg = Path(type_as_you_speak.__file__).parent
    offenders = []
    for path in sorted(pkg.glob("*.py")):
        if path.name == "audio.py":
            continue  # the owner's own internals
        src = path.read_text(encoding="utf-8")
        for m in re.finditer(r"\breader\._\w+|DICTATE_REALTIME", src):
            offenders.append(f"{path.name}: {m.group(0)}")
    assert not offenders, (
        "reader privates / the realtime hook outside audio.py: " + ", ".join(offenders)
    )


def test_describe_reports_type_only_source_facts():
    # #804: the source-ended log line's facts leave through the reader's
    # interface — the loop formats nothing from privates. Type-only: no
    # amplitude, no audio content.
    reader = buffered_reader([0.5] * 100)
    assert reader.describe() == "drain=?, buf=400b, thread_alive=False"
    reader._drain_exit = "EOF"
    reader._thread = SimpleNamespace(is_alive=lambda: True)
    assert reader.describe() == "drain=EOF, buf=400b, thread_alive=True"


def test_is_realtime_is_the_file_pacing_hook(monkeypatch):
    # #804: the DICTATE_REALTIME test hook lives at the reader's edge —
    # the session loop just asks whether playback is paced like a mic.
    reader = buffered_reader([])
    reader._src = ""
    monkeypatch.setenv("DICTATE_REALTIME", "1")
    assert reader.is_realtime is False, "a live mic needs no pacing"
    reader._src = "replay.wav"
    assert reader.is_realtime is True, "file + flag paces like a mic"
    monkeypatch.delenv("DICTATE_REALTIME", raising=False)
    assert reader.is_realtime is False
