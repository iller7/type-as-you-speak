"""Failure modes of the session state files (live.json / level.json /
transcript.json) and the transcript reader's expiry contract (#697).

The writers are best-effort by contract: the applet reads them, but a session
must never die over a state-file hiccup — and a failed write must never leave
temp debris in the (owner-only) state dir.
"""

import json
import os
import time
from pathlib import Path
from types import SimpleNamespace

from type_as_you_speak import runtime, state_files, system


def _directory(tmp_path):
    return tmp_path / "type-as-you-speak"


def test_write_live_state_survives_every_failure_mode(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    directory = _directory(tmp_path)

    # The atomic replace failing publishes nothing and cleans up its temp.
    with monkeypatch.context() as mp:

        def fail_replace(*a, **kw):
            raise OSError("synthetic")

        mp.setattr(state_files.os, "replace", fail_replace)
        state_files.write_live_state()
    assert not (directory / "live.json").exists()
    assert list(directory.glob(".live-*")) == []

    # An unserialisable payload is swallowed the same way.
    with monkeypatch.context() as mp:
        mp.setattr(runtime, "RUNTIME", {"model": object()})
        state_files.write_live_state()
    assert not (directory / "live.json").exists()
    assert list(directory.glob(".live-*")) == []

    # A failing temp cleanup after a successful replace is swallowed too —
    # the published file is what matters.
    with monkeypatch.context() as mp:

        def flaky_unlink(self, *args, **kwargs):
            raise PermissionError("synthetic")

        mp.setattr(Path, "unlink", flaky_unlink)
        state_files.write_live_state()
    assert (directory / "live.json").exists()


def test_write_level_survives_write_failures(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    directory = _directory(tmp_path)

    with monkeypatch.context() as mp:

        def fail_replace(*a, **kw):
            raise OSError("synthetic")

        mp.setattr(state_files.os, "replace", fail_replace)
        state_files.write_level(0.5)
    assert not (directory / "level.json").exists()
    assert list(directory.glob(".level-*")) == []

    # A non-numeric level raises inside the payload build — swallowed.
    state_files.write_level(object())
    assert list(directory.glob(".level-*")) == []


def test_write_transcript_survives_write_failures(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    directory = _directory(tmp_path)

    with monkeypatch.context() as mp:

        def fail_replace(*a, **kw):
            raise OSError("synthetic")

        mp.setattr(state_files.os, "replace", fail_replace)
        state_files.write_transcript("synthetic text")
    assert not (directory / "transcript.json").exists()
    assert list(directory.glob(".transcript-*")) == []

    with monkeypatch.context() as mp:

        def flaky_unlink(self, *args, **kwargs):
            raise PermissionError("synthetic")

        mp.setattr(Path, "unlink", flaky_unlink)
        state_files.write_transcript("synthetic text")
    assert (directory / "transcript.json").exists()


def test_clear_state_helpers_are_idempotent(monkeypatch, tmp_path):
    # Clearing state that was never written must not raise: a session that
    # never got as far as publishing still clears on the way out.
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    state_files.clear_live_state()
    state_files.clear_level()
    state_files.clear_transcript()

    state_files.write_live_state()
    state_files.write_level(0.5)
    state_files.write_transcript("synthetic")
    assert state_files.live_state_file().exists()
    assert state_files.level_file().exists()
    assert state_files.transcript_file().exists()
    state_files.clear_live_state()
    state_files.clear_level()
    state_files.clear_transcript()
    assert not state_files.live_state_file().exists()
    assert not state_files.level_file().exists()
    assert not state_files.transcript_file().exists()


def test_clear_state_helpers_swallows_unlink_failures(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    state_files.write_live_state()
    state_files.write_level(0.5)
    state_files.write_transcript("synthetic")
    with monkeypatch.context() as mp:

        def flaky_unlink(self, *args, **kwargs):
            raise PermissionError("synthetic")

        mp.setattr(Path, "unlink", flaky_unlink)
        state_files.clear_live_state()
        state_files.clear_level()
        state_files.clear_transcript()
    # The unlink never completed: the files are still there, but no exception
    # escaped — session teardown must not fail over this.
    assert state_files.live_state_file().exists()
    assert state_files.level_file().exists()
    assert state_files.transcript_file().exists()


def test_read_transcript_returns_recent_text(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    state_files.write_transcript("hello world")
    assert state_files.read_transcript() == "hello world"


def test_read_transcript_expires_old_snapshots(monkeypatch, tmp_path):
    # Bounded display retention: an hour-old snapshot reads empty and the
    # guarded reader removes it under the live lock.
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    state_files.write_transcript("old session")
    path = state_files.transcript_file()
    payload = json.loads(path.read_text())
    payload["ts"] = time.time() - state_files.TRANSCRIPT_MAX_AGE_S - 1
    path.write_text(json.dumps(payload))
    assert state_files.read_transcript() == ""
    assert not path.exists()


def test_read_transcript_is_empty_for_garbage(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    path = state_files.transcript_file()
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    path.write_text("not json")
    assert state_files.read_transcript() == ""


def test_runtime_no_longer_owns_the_state_protocol():
    # #697: the protocol has one owner (state_files) and one log home
    # (session_log). A private name creeping back into runtime would split
    # the owner in two again — the drift this issue removed.
    for name in (
        "_log",
        "_live_state_file",
        "_write_live_state",
        "_clear_live_state",
        "_level_file",
        "_write_level",
        "_clear_level",
        "_transcript_file",
        "_write_transcript",
        "_clear_transcript",
        "LevelPublisher",
        "TRANSCRIPT_MAX_AGE_S",
    ):
        assert not hasattr(runtime, name), name


def test_meter_demand_expires_and_only_drives_the_requested_view(monkeypatch, tmp_path):
    output = state_files.LevelPublisher()
    output.directory.mkdir(parents=True)
    marker = output.directory / "plasma.meter"
    system.request_meter(marker)
    assert marker.read_bytes() == b""
    assert marker.stat().st_mode & 0o777 == 0o600
    clock = 0.0
    start = marker.stat().st_mtime
    monkeypatch.setattr(
        state_files,
        "time",
        SimpleNamespace(monotonic=lambda: clock, time=lambda: start + clock),
    )
    writes = []
    monkeypatch.setattr(
        state_files,
        "write_level",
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
