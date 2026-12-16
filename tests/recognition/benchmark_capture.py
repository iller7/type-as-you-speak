# SPDX-License-Identifier: AGPL-3.0-only
"""Isolated CPU comparisons for the capture reader. No device or model access."""

import math
from statistics import median
import threading
import time
from timeit import repeat

import numpy as np

from type_as_you_speak import audio, runtime


def scalar_level(samples):
    """Reference meter before vectorisation, including its Python loop."""
    total = 0.0
    count = 0
    for value in samples:
        total += float(value) * float(value)
        count += 1
    rms = math.sqrt(total / count)
    return min(1.0, max(0.0, 1 + math.log10(max(0.001, rms)) / 3))


def wake_ms(poll):
    """From a complete chunk becoming available to read_chunk returning."""
    reader = audio.AudioReader.__new__(audio.AudioReader)
    reader._np = np
    reader._ready = threading.Condition()
    reader._buf = bytearray()
    reader._closed = reader._eof = reader.overrun = False
    payload = bytes(runtime.CHUNK_BYTES)
    written = 0.0

    def deliver():
        nonlocal written
        with reader._ready:
            reader._buf.extend(payload)
            written = time.perf_counter()
            reader._ready.notify_all()

    delays = []
    for ms in range(2, 10):
        producer = threading.Timer(ms / 1000, deliver)
        producer.start()
        deadline = time.perf_counter() + 2
        while (chunk := reader.read_chunk(0 if poll else 2)) is None:
            if not poll or time.perf_counter() >= deadline:
                raise TimeoutError("Missing capture chunk")
            time.sleep(0.010)
        delays.append(1000 * (time.perf_counter() - written))
        producer.join()
        if chunk.nbytes != len(payload):
            raise ValueError("Incomplete capture chunk")
    return median(delays)


def measure():
    window = np.linspace(-0.5, 0.5, 480, dtype=np.float32)
    chunks = [np.full(4800, i / 26, dtype=np.float32) for i in range(26)]
    target = np.empty(26 * 4800, dtype=np.float32)
    if not math.isclose(
        audio._rms_to_level(window), scalar_level(window), rel_tol=0, abs_tol=1e-12
    ):
        raise ValueError("Meter level changed")
    np.concatenate(chunks, out=target)
    if not np.array_equal(np.concatenate(chunks), target):
        raise ValueError("Joined audio changed")

    def us(operation):
        return median(repeat(operation, number=1000, repeat=3)) * 1000

    return {
        "poll_ms": wake_ms(True),
        "signal_ms": wake_ms(False),
        "scalar_us": us(lambda: scalar_level(window)),
        "meter_us": us(lambda: audio._rms_to_level(window)),
        "join_us": us(lambda: np.concatenate(chunks)),
        "reuse_us": us(lambda: np.concatenate(chunks, out=target)),
    }
