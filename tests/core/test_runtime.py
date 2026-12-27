"""The runtime module's own helpers: the GPU-name lookup (#697 moved the
state-file protocol and the log helper out to ``state_files`` /
``session_log`` — their tests live in test_state_files.py)."""

import subprocess
from types import SimpleNamespace

from type_as_you_speak import runtime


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
