# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""Audio capture: the pre-speech ring buffer (onset margin, #116) and the
16 kHz mono float32 reader (mic via ffmpeg, or a DICTATE_WAV file). A bounded buffer connects capture to recognition."""

import math
import os
import subprocess
import threading
from typing import IO, TYPE_CHECKING, cast

from . import devices, runtime, state_files

if TYPE_CHECKING:
    import numpy as np


def _rms_to_level(samples: "np.ndarray", floor_db: float = -60.0) -> float:
    """Map a chunk of [-1, 1] float samples to a 0–1 level for the applet meter.

    Perceptual (decibel) scale — the classic VU-meter shape: silence maps to
    0, full scale (0 dBFS) to ~1, and the result is monotonic in RMS. Samples
    whose RMS is at or below ``floor_db`` read as silence. This is amplitude
    only; no audio content is derived or stored.
    """
    import numpy as np

    # Keep the scalar calculation's double precision for float32 meter windows.
    values = np.asarray(samples, dtype=np.float64)
    if not values.size:
        return 0.0
    rms = math.sqrt(float(values @ values) / values.size)
    if rms <= 0.0:
        return 0.0
    db = 20.0 * math.log10(rms)
    if db <= floor_db:
        return 0.0
    if db >= 0.0:
        return 1.0
    return (db - floor_db) / (0.0 - floor_db)


class Preroll:
    """A ring of the most recent pre-speech audio, capped at cap_samples.

    Before the first VAD-positive chunk the old code dropped every chunk,
    so a soft sentence onset could be lost (#116). The ring keeps the last
    cap_samples of pre-speech audio; the first speech chunk seeds the
    pending buffer with it, and silence_bounds trims the leading silence
    before decode, so the retained margin costs nothing at decode time."""

    def __init__(self, cap_samples: int):
        self.cap = cap_samples
        self._buf: list = []
        self._size = 0

    def feed(self, chunk: "np.ndarray") -> None:
        self._buf.append(chunk)
        self._size += chunk.size
        while self._size > self.cap and self._buf:
            self._size -= self._buf.pop(0).size

    def pop(self) -> tuple[list, float]:
        """Return (chunks, oldest first; total seconds) and empty the ring."""
        out, total = self._buf, self._size
        self._buf = []
        self._size = 0
        return out, total / runtime.SR


class AudioReader:
    """Read float32 chunks from a microphone or a replayable file.

    ``input_device`` names the capture source explicitly (the session
    entry point validates it first); without it the reader resolves
    DICTATE_INPUT, then the config's ``input_device``, then "default"
    (#431). DICTATE_WAV still replaces the microphone entirely.
    """

    def __init__(self, input_device: str | None = None):
        import numpy as np

        self._np = np
        self._buf = bytearray()
        self._ready = threading.Condition()
        self._eof = False
        self._closed = False
        # Real-time level for the applet visualizer (amplitude only — never
        # audio content). We accumulate audio and publish a level every ~30 ms
        # from the drainer thread, DECOUPLED from the 300 ms transcription
        # chunks: a live waveform needs a ~30 Hz level stream, not one scalar
        # per chunk. Touches only this thread's own state (no lock needed).
        self._level_output = state_files.LevelPublisher()
        self._lvl_acc = bytearray()
        # The meter consumes whole float32 frames (4 bytes per sample). At the
        # fixed 16 kHz capture rate this is 1920 — a multiple of 4 — so the
        # frame guard in _publish_level is a safety net for other rates only.
        self._lvl_pub_bytes = max(64, int(runtime.SR * 0.030 * 4))
        self._src = os.environ.get("DICTATE_WAV", "")
        if input_device is not None:
            input_dev = input_device
        else:
            input_dev = devices.resolve_input(runtime.CFG)
        if self._src:
            self._proc = subprocess.Popen(
                [
                    "ffmpeg",
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-i",
                    self._src,
                    "-ar",
                    str(runtime.SR),
                    "-ac",
                    "1",
                    "-f",
                    "f32le",
                    "-",
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
            )
            # stdout=PIPE guarantees the pipe; typeshed still types
            # Popen.stdout as IO[bytes] | None (it cannot narrow on the
            # PIPE argument). The reader thread owns the descriptor.
            self._fh = cast(IO[bytes], self._proc.stdout)
        else:
            self._proc = subprocess.Popen(
                [
                    "ffmpeg",
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-f",
                    "pulse",
                    "-i",
                    input_dev,
                    "-ar",
                    str(runtime.SR),
                    "-ac",
                    "1",
                    "-f",
                    "f32le",
                    "-",
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
            )
            # IMPORTANT: _drain() reads the raw fd (os.read), bypassing the
            # BufferedReader — that blocks read(n) until n full bytes arrive,
            # delivering audio in 1 s quanta and starving the session.
            self._fh = cast(IO[bytes], self._proc.stdout)  # stdout=PIPE above
        self._thread = threading.Thread(target=self._drain, daemon=True)
        self._thread.start()

    def _drain(self) -> None:
        # The reader owns the descriptor, even if close() times out waiting for it.
        with self._fh:
            self._read_pipe()

    def _read_pipe(self) -> None:
        cap = max(runtime.CHUNK_BYTES, int(runtime.PREBUF_CAP_S * runtime.SR) * 4)
        self._drain_exit = "running"
        fd = self._fh.fileno()
        while not self._closed:
            size = 65536
            # Backpressure at capacity, both sources (#635): wait while the
            # buffer is full, then read only what fits. A full pipe pauses
            # file decoding without losing samples; on the microphone it
            # pauses capture instead — during a long stall PulseAudio drops
            # samples upstream, but the pending audio survives rather than
            # the session aborting on a fatal overrun.
            with self._ready:
                self._ready.wait_for(lambda: self._closed or len(self._buf) < cap)
                if self._closed:
                    break
                size = min(size, cap - len(self._buf))
            try:
                # os.read() on a pipe returns as soon as >=1 byte is
                # available. BufferedReader.read(n) would block until n full
                # bytes arrive, delivering audio in 1 s quanta.
                data = os.read(fd, size)
            except (OSError, ValueError) as e:
                self._drain_exit = f"read error: {type(e).__name__}"
                break
            if not data:
                self._drain_exit = "EOF"
                break
            with self._ready:
                if self._closed:
                    # Closing (stop/cancel): stop draining quietly.
                    break
                self._buf.extend(data)
                if len(self._buf) >= runtime.CHUNK_BYTES:
                    self._ready.notify_all()
            # Measure every window. The publisher limits writes to the cadence each visible viewer needs.
            self._publish_level(data)
        if self._proc is not None:
            rc = self._proc.poll()
            if rc is not None:
                self._drain_exit += f" ffmpeg_exit={rc}"
        with self._ready:
            self._eof = True
            self._ready.notify_all()

    def _publish_level(self, data: bytes) -> None:
        """Accumulate audio and measure a 0–1 level every ~30 ms of it.

        Drives the applet's live visualizer. Amplitude only (``_rms_to_level``
        derives a single number from RMS) — never audio content, matching the
        existing level.json privacy contract. Runs on the drainer thread, only
        while a session's AudioReader is alive. Errors are swallowed: the meter
        is cosmetic and must never disturb transcription.
        """
        try:
            self._lvl_acc.extend(data)
            while len(self._lvl_acc) >= self._lvl_pub_bytes:
                if self._lvl_pub_bytes % 4:
                    self._lvl_acc.clear()
                    return  # never feed a partial float32 frame to the meter
                # Convert directly into an independent window so a meter failure cannot stall capture or replay old samples.
                samples = self._np.frombuffer(
                    self._lvl_acc,
                    dtype=self._np.float32,
                    count=self._lvl_pub_bytes // 4,
                ).astype(self._np.float64)
                del self._lvl_acc[: self._lvl_pub_bytes]
                self._level_output(_rms_to_level(samples))
        except (OSError, ValueError):
            pass

    @property
    def is_realtime(self) -> bool:
        """True when file playback is paced like a live mic: a DICTATE_WAV
        source plus DICTATE_REALTIME=1 (the manual replay test mode). The
        session loop paces on this — the env hook belongs at the reader's
        edge, not in the loop (#804)."""
        return bool(self._src) and bool(os.environ.get("DICTATE_REALTIME"))

    def describe(self) -> str:
        """Type-only diagnostic facts for the source-ended log line
        (#804): how the drainer exited, how many bytes sit buffered and
        whether the drainer thread is still alive. No amplitude, no audio
        content — the facts leave through here, so a rename inside
        audio.py cannot degrade the loop's log line."""
        return (
            f"drain={getattr(self, '_drain_exit', '?')}, "
            f"buf={len(self._buf)}b, "
            f"thread_alive={self._thread.is_alive()}"
        )

    def read_chunk(self, timeout_s: float = 1.0) -> "np.ndarray | None":
        """Return the next float32 chunk, None on timeout or EOF."""
        with self._ready:
            available = self._ready.wait_for(
                lambda: (
                    self._closed or self._eof or len(self._buf) >= runtime.CHUNK_BYTES
                ),
                timeout=timeout_s,
            )
            if self._closed or not available or not self._buf:
                return None
            count = min(len(self._buf), runtime.CHUNK_BYTES)
            torn = count % 4
            if torn:
                # The source ended mid-frame (#795): deliver the complete
                # float32 frames and drop the unframable tail — 1-3 bytes,
                # under one sample, so nothing audible is lost. Raising
                # instead let the exception escape the streaming loop
                # (no handler for it) and crash the session past its
                # final commit; None below is the EOF contract.
                del self._buf[count - torn :]
                count -= torn
            if not count:
                return None
            # Give the caller an immutable snapshot without a second chunk-sized copy.
            with memoryview(self._buf) as buf:
                data = bytes(buf[:count])
            del self._buf[:count]
            self._ready.notify_all()
        return self._np.frombuffer(data, dtype=self._np.float32)

    def drain_buffer(self) -> "np.ndarray | None":
        """Pop the buffered audio the loop has not read yet (#1159).

        A manual stop tears capture down while the trailing utterance is
        still in flight: the loop exits on the stop flag, but the drainer
        had already buffered the tail, and close() freezes the reader
        without draining it. Without this flush the final commit round
        decodes only what the loop read and the tail is silently lost.
        Returns the remaining frame-aligned audio as one array, or None
        when the buffer holds nothing framable. Thread-safe against the
        drainer: the pop happens under the same condition the drainer
        extends the buffer with."""
        with self._ready:
            if not self._buf:
                return None
            count = len(self._buf)
            torn = count % 4
            if torn:
                count -= torn
                del self._buf[count:]
            if not count:
                return None
            with memoryview(self._buf) as buf:
                data = bytes(buf[:count])
            del self._buf[:count]
            self._ready.notify_all()
        return self._np.frombuffer(data, dtype=self._np.float32)

    def close(self) -> None:
        with self._ready:
            if self._closed:
                return
            self._closed = True
            self._ready.notify_all()
        if self._proc is not None:
            try:
                self._proc.terminate()
                self._proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self._proc.kill()
                try:
                    self._proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    # The last bound on a wedged proc (#893): SIGKILL is not
                    # honoured in D-state, so the wait can time out again.
                    # The thread join below and the process exit still bound
                    # it — close() must not raise: it is the first statement
                    # of the session finally, and an escape skips
                    # resident_model.close() and state_files.clear_live_state().
                    pass
            finally:
                self._thread.join(timeout=1)
