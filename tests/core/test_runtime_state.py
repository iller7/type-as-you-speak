"""Failure modes of the session state files (live.json / level.json /
transcript.json) and the GPU-name lookup.

The writers are best-effort by contract: the applet reads them, but a session
must never die over a state-file hiccup — and a failed write must never leave
temp debris in the (owner-only) state dir.
"""

import os
import subprocess
from pathlib import Path
from types import SimpleNamespace

from type_as_you_speak import runtime, system


def _directory(tmp_path):
    return tmp_path / "type-as-you-speak"


def test_write_live_state_survives_every_failure_mode(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    directory = _directory(tmp_path)

    # The atomic replace failing publishes nothing and cleans up its temp.
    with monkeypatch.context() as mp:

        def fail_replace(*a, **kw):
            raise OSError("synthetic")

        mp.setattr(runtime.os, "replace", fail_replace)
        runtime._write_live_state()
    assert not (directory / "live.json").exists()
    assert list(directory.glob(".live-*")) == []

    # An unserialisable payload is swallowed the same way.
    with monkeypatch.context() as mp:
        mp.setattr(runtime, "RUNTIME", {"model": object()})
        runtime._write_live_state()
    assert not (directory / "live.json").exists()
    assert list(directory.glob(".live-*")) == []

    # A failing temp cleanup after a successful replace is swallowed too —
    # the published file is what matters.
    with monkeypatch.context() as mp:

        def flaky_unlink(self, *args, **kwargs):
            raise PermissionError("synthetic")

        mp.setattr(Path, "unlink", flaky_unlink)
        runtime._write_live_state()
    assert (directory / "live.json").exists()


def test_write_level_survives_write_failures(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    directory = _directory(tmp_path)

    with monkeypatch.context() as mp:

        def fail_replace(*a, **kw):
            raise OSError("synthetic")

        mp.setattr(runtime.os, "replace", fail_replace)
        runtime._write_level(0.5)
    assert not (directory / "level.json").exists()
    assert list(directory.glob(".level-*")) == []

    # A non-numeric level raises inside the payload build — swallowed.
    runtime._write_level(object())
    assert list(directory.glob(".level-*")) == []


def test_write_transcript_survives_write_failures(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    directory = _directory(tmp_path)

    with monkeypatch.context() as mp:

        def fail_replace(*a, **kw):
            raise OSError("synthetic")

        mp.setattr(runtime.os, "replace", fail_replace)
        runtime._write_transcript("synthetic text")
    assert not (directory / "transcript.json").exists()
    assert list(directory.glob(".transcript-*")) == []

    with monkeypatch.context() as mp:

        def flaky_unlink(self, *args, **kwargs):
            raise PermissionError("synthetic")

        mp.setattr(Path, "unlink", flaky_unlink)
        runtime._write_transcript("synthetic text")
    assert (directory / "transcript.json").exists()


def test_clear_state_helpers_are_idempotent(monkeypatch, tmp_path):
    # Clearing state that was never written must not raise: a session that
    # never got as far as publishing still clears on the way out.
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    runtime._clear_live_state()
    runtime._clear_level()
    runtime._clear_transcript()

    runtime._write_live_state()
    runtime._write_level(0.5)
    runtime._write_transcript("synthetic")
    assert runtime._live_state_file().exists()
    assert runtime._level_file().exists()
    assert runtime._transcript_file().exists()
    runtime._clear_live_state()
    runtime._clear_level()
    runtime._clear_transcript()
    assert not runtime._live_state_file().exists()
    assert not runtime._level_file().exists()
    assert not runtime._transcript_file().exists()


def test_clear_state_helpers_swallows_unlink_failures(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    runtime._write_live_state()
    runtime._write_level(0.5)
    runtime._write_transcript("synthetic")
    with monkeypatch.context() as mp:

        def flaky_unlink(self, *args, **kwargs):
            raise PermissionError("synthetic")

        mp.setattr(Path, "unlink", flaky_unlink)
        runtime._clear_live_state()
        runtime._clear_level()
        runtime._clear_transcript()
    # The unlink never completed: the files are still there, but no exception
    # escaped — session teardown must not fail over this.
    assert runtime._live_state_file().exists()
    assert runtime._level_file().exists()
    assert runtime._transcript_file().exists()


def test_detect_gpu_name_reads_the_driver(monkeypatch):
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *a, **kw: SimpleNamespace(stdout="NVIDIA GeForce X\n"),
    )
    assert runtime._detect_gpu_name() == "NVIDIA GeForce X"


def test_detect_gpu_name_is_none_without_a_driver(monkeypatch):
    monkeypatch.setattr(
        subprocess, "run", lambda *a, **kw: SimpleNamespace(stdout="\n")
    )
    assert runtime._detect_gpu_name() is None


def test_detect_gpu_name_is_none_when_the_driver_is_absent(monkeypatch):
    def fail(*a, **kw):
        raise FileNotFoundError

    monkeypatch.setattr(subprocess, "run", fail)
    assert runtime._detect_gpu_name() is None


def test_meter_demand_expires_and_only_drives_the_requested_view(monkeypatch):
    output = runtime.LevelPublisher()
    output.directory.mkdir(parents=True)
    marker = output.directory / "plasma.meter"
    system.request_meter(marker)
    assert marker.read_bytes() == b""
    assert marker.stat().st_mode & 0o777 == 0o600
    clock = 0.0
    start = marker.stat().st_mtime
    monkeypatch.setattr(
        runtime,
        "time",
        SimpleNamespace(monotonic=lambda: clock, time=lambda: start + clock),
    )
    writes = []
    monkeypatch.setattr(
        runtime,
        "_write_level",
        lambda value, plasma=False: writes.append((value, plasma)),
    )
    for i in range(100):
        clock = i * 0.03
        output(i)
    assert sum(plasma for _, plasma in writes) == 50
    assert sum(not plasma for _, plasma in writes) == 12
    # The viewer can disappear without closing cleanly.
    writes.clear()
    for i in range(200, 300):
        clock = i * 0.03
        output(i)
    assert len(writes) == 12 and not any(plasma for _, plasma in writes)

    monitor = output.directory / "monitor.meter"
    system.request_meter(monitor)
    os.utime(monitor, (start + 10, start + 10))
    writes.clear()
    for i in range(100):
        clock = 10 + i * 0.03
        output(i)
    assert writes == [(i, False) for i in range(100)]

    # #651: the pill's waveform renews its own lease and keeps the engine
    # publishing levels — independently of the Monitor's, which may lapse.
    os.utime(monitor, (start + 4, start + 4))  # age past the 5 s window
    pill_marker = output.directory / "pill.meter"
    system.request_meter(pill_marker)
    os.utime(pill_marker, (start + 10, start + 10))
    output.next_check = 0.0  # force both leases to be re-evaluated
    writes.clear()
    for i in range(100):
        clock = 10 + i * 0.03
        output(i)
    assert writes == [(i, False) for i in range(100)]


def test_meter_request_does_not_follow_a_link(tmp_path):
    target = tmp_path / "other"
    target.write_bytes(b"leave alone")
    before = target.stat().st_mtime_ns
    marker = tmp_path / "monitor.meter"
    marker.symlink_to(target)
    system.request_meter(marker)
    assert target.stat().st_mtime_ns == before
