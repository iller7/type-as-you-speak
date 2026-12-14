"""Failure modes of the session state files (live.json / level.json /
transcript.json) and the GPU-name lookup.

The writers are best-effort by contract: the applet reads them, but a session
must never die over a state-file hiccup — and a failed write must never leave
temp debris in the (owner-only) state dir.
"""

import subprocess
from pathlib import Path
from types import SimpleNamespace

from type_as_you_speak import runtime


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
