"""Replay a public fixture through the real session lifecycle (#726).

A measurement/verification vehicle, not product code: it runs the
product's own `run_session` + `AudioReader` against a fixture from the
public manifest, pacing `DICTATE_WAV` real-time (a pacer thread feeds a
FIFO at native rate, so the session's wall-clock gates see arrival
timing the way a live microphone would), and captures committed text
instead of typing it. WER/CER are reported against the manifest
reference; the CLI compares them with the fixture's recognition limits
(`max_wer`, `max_cer`) as a reference point — the session-path budget
the pins enforce lives in tests/recognition/test_session_replay.py.

Opt-in: needs the engine model cached (strict offline — nothing here
downloads). The harness never touches the live desktop: dry-run suppresses
injection/ducking/notifications, XDG bases are isolated to scratch, and
typed text is captured for WER instead of injected. Used by
tests/recognition/test_session_replay.py and for the numbers recorded on
issue #726.

Usage:
    .venv/bin/python scripts/session_replay.py pause-composite.wav \
        --engine granite --runs 3
"""

import argparse
import hashlib
import os
import sys
import tempfile
import threading
import time
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

os.environ.setdefault("DICTATE_STRICT_OFFLINE", "1")

# The harness must never touch the live desktop (measured the hard way,
# 2026-12-28: eight replays fired eight "dictation finished" popups and
# wrote one transcript into the user's real history). Dry-run keeps the
# whole measurement pipeline — VAD, transcribe, the commit gates, the
# hallucination filter — but suppresses keystroke injection, ducking,
# notifications and replace-at-end (typing.make_type, system._notify);
# isolated XDG bases keep transcripts, live state and the level meter
# out of the user's real stores.
os.environ["DICTATE_DRY_RUN"] = "1"
_state_scratch = tempfile.mkdtemp(prefix="tays-replay-state-")
os.environ["XDG_STATE_HOME"] = str(Path(_state_scratch) / "state")
os.environ["XDG_DATA_HOME"] = str(Path(_state_scratch) / "data")

import recognition  # noqa: E402  (scripts/recognition.py: manifest + rates)


def fixture_entry(path_name: str) -> dict:
    for entry in recognition.manifest()["recordings"]:
        if entry["path"] == path_name:
            return entry
    raise KeyError(f"no manifest recording for {path_name!r}")


def verify_fixture(entry: dict, wav: Path) -> None:
    digest = hashlib.sha256(wav.read_bytes()).hexdigest()
    if digest != entry["sha256"]:
        raise ValueError(f"{wav.name}: sha256 does not match the manifest pin")


def _await_first_audio(reader, timeout_s: float = 10.0) -> None:
    """Wait until the reader has buffered audio before the session starts.

    Measured 2026-12-28: ffmpeg needs ~3 s from feed start to first
    output byte on a paced FIFO (input accumulation), while the session's
    read_chunk timeout is 1 s and a timeout ends the session (read_chunk
    returns None on timeout or EOF). The product's live-mic path does not
    accumulate the same way; the replay harness must absorb the latency
    before run_session's first read, or every run dies at ~1.4 s with an
    empty transcript. The session's own start diagnostics read _buf too.
    """
    deadline = time.monotonic() + timeout_s
    while not reader._buf:
        if time.monotonic() > deadline:
            raise RuntimeError(
                f"no audio from the reader within {timeout_s}s "
                "(ffmpeg first-audio latency?)"
            )
        time.sleep(0.05)
    time.sleep(0.5)  # a little more buffered for the first rounds


def _wave_data_offset(raw: bytes) -> int:
    """Byte offset of the sample data in a RIFF/WAVE file (chunk walk —
    the header is not always 44 bytes once metadata chunks appear)."""
    if raw[:4] != b"RIFF" or raw[8:12] != b"WAVE":
        raise ValueError("not a RIFF/WAVE file")
    pos = 12
    while pos + 8 <= len(raw):
        size = int.from_bytes(raw[pos + 4 : pos + 8], "little")
        if raw[pos : pos + 4] == b"data":
            return pos + 8
        pos += 8 + size + (size % 2)
    raise ValueError("RIFF/WAVE file has no data chunk")


def pace(wav: Path, fifo: str, chunk_s: float = 0.25) -> None:
    """Feed the fixture into the FIFO at native rate so the product's
    reader sees real-time arrival.

    The whole file is streamed, header included: the product's reader
    hands the source to ffmpeg, which probes the container from the
    header — raw PCM frames alone make ffmpeg exit before the session
    hears anything (measured 2026-12-28: empty replay, WER 1.0).
    Unbuffered too: a buffered writer would batch the chunk writes into
    bursts and the session's wall-clock gates would see the wrong
    arrival timing.
    """
    with wave.open(str(wav), "rb") as source:
        rate = source.getframerate()
        frame_bytes = source.getnchannels() * source.getsampwidth()
        total = source.getnframes() * frame_bytes
    raw = wav.read_bytes()
    offset = _wave_data_offset(raw)
    chunk = max(1, int(rate * chunk_s)) * frame_bytes
    deadline = time.monotonic()
    with open(fifo, "wb", buffering=0) as sink:
        sink.write(raw[:offset])  # the header arrives at once
        sent = 0
        while sent < total:
            size = min(chunk, total - sent)
            sink.write(raw[offset + sent : offset + sent + size])
            sent += size
            deadline += chunk_s
            delay = deadline - time.monotonic()
            if delay > 0:
                time.sleep(delay)


def replay(
    fixture: str, engine: str, runs: int = 1, prepared=None, verbose: bool = True
) -> list:
    """One real-session replay per run; returns typed text + rates.

    ``prepared`` is the optional ``(model, vad)`` pair ``run_session``
    accepts: pass it to reuse one loaded model across replays.
    """
    from type_as_you_speak import (
        audio,
        runtime,
        session,
        typing as typing_module,
    )

    wav = ROOT / "tests" / "fixtures" / "audio" / fixture
    entry = fixture_entry(fixture)
    verify_fixture(entry, wav)

    results = []
    original_make_type = typing_module.make_type
    original_engine = runtime.ENGINE
    runtime.ENGINE = engine
    try:
        for run in range(runs):
            typed = []
            typing_module.make_type = lambda collected=typed: (
                lambda text: collected.append(text) or True
            )
            directory = tempfile.mkdtemp(prefix="tays-replay-")
            fifo = os.path.join(directory, "capture.fifo")
            os.mkfifo(fifo)
            pacer = threading.Thread(target=pace, args=(wav, fifo), daemon=True)
            pacer.start()
            os.environ["DICTATE_WAV"] = fifo
            reader = None
            try:
                reader = audio.AudioReader()
                _await_first_audio(reader)
                session.run_session(reader, time.time(), prepared=prepared)
            finally:
                os.environ.pop("DICTATE_WAV", None)
                if reader is not None:
                    reader.close()  # idempotent; covers the raise paths
                pacer.join(timeout=10)
            joined = " ".join(typed)
            wer, cer = recognition.error_rates(entry["reference"], joined)
            results.append({"run": run, "typed": joined, "wer": wer, "cer": cer})
            if verbose:
                print(
                    f"run {run}: WER {wer:.3f} CER {cer:.3f} "
                    f"(budget {entry['max_wer']}/{entry['max_cer']})"
                )
                print(f"  typed: {joined}")
    finally:
        typing_module.make_type = original_make_type
        runtime.ENGINE = original_engine
    return results


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fixture", help="fixture file name under tests/fixtures/audio")
    parser.add_argument("--engine", default="granite")
    parser.add_argument("--runs", type=int, default=1)
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args()
    entry = fixture_entry(args.fixture)
    # Build once, replay many: the prepared (model, vad) pair is the
    # session's own injection point (the resident-model path uses it
    # too), so --runs N pays the model load once instead of N times.
    from type_as_you_speak import engines, models

    try:
        prepared = (engines.get(args.engine).build(), models.get_vad())
    except engines.ModelSetupError as error:
        print(f"model/toolchain not cached: {error}", file=sys.stderr)
        return 2
    results = replay(
        args.fixture, args.engine, args.runs, prepared=prepared, verbose=not args.quiet
    )
    worst_wer = max(result["wer"] for result in results)
    worst_cer = max(result["cer"] for result in results)
    within = worst_wer <= entry["max_wer"] and worst_cer <= entry["max_cer"]
    print(
        f"budget WER <= {entry['max_wer']}, CER <= {entry['max_cer']}: "
        + ("WITHIN" if within else "EXCEEDED")
    )
    return 0 if within else 1


if __name__ == "__main__":
    sys.exit(main())
