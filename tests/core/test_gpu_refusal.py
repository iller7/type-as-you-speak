"""The #854 pre-start refusal: a forced CUDA device with no runtime the
engine can dlopen kills every session inside the detached child, and the
tray discards toggle's output — the field failure was three days of
"dictation is not working at all" with the cause only in live.log. The
#288 walk extends to the runtime gap: refuse before the duck/spawn, the
reason carrying the fix on every surface."""

from types import SimpleNamespace

import pytest

from type_as_you_speak import config, cuda, gpus, lifecycle, models, system
from type_as_you_speak.gpus import GpuProbe, ProbeState

# The field shape: whisper, device forced to cuda, the runtime missing.
_BASE = {
    "engine": "whisper",
    "device": "cuda",
    "model_name": "small.en",
    "strict_offline": False,
}


def _stub(monkeypatch, cfg_overrides=None, *, nvidia=ProbeState.FOUND, runtime=False):
    """Config + the two probes the refusal reads (#784 card, #785 runtime)."""
    cfg = {**_BASE, **(cfg_overrides or {})}
    monkeypatch.setattr(config, "load_config", lambda: dict(cfg))
    monkeypatch.setattr(
        gpus, "probe_nvidia", lambda: GpuProbe(nvidia, name="synthetic")
    )
    monkeypatch.setattr(models, "cuda_runtime_present", lambda: runtime)


def test_forced_cuda_without_the_runtime_refuses_with_the_fix(monkeypatch):
    # The hint carries the fact (the #785 owner's soname), why a CUDA 13
    # system does not count, and both fix routes.
    _stub(monkeypatch)
    hint = lifecycle._start_blocked_hint("whisper", None)
    assert hint
    assert cuda.CUBLAS_SONAME in hint
    assert "CUDA 13" in hint
    assert "tays setup" in hint
    assert "uv sync --locked --extra gui --extra cuda" in hint


def test_the_refusal_is_not_gated_on_strict_offline(monkeypatch):
    # The runtime is a locked wheel, never a session download: a non-strict
    # session dies the same silent death. (_BASE is non-strict.)
    _stub(monkeypatch)
    assert lifecycle._start_blocked_hint("whisper", None)


def test_auto_device_degrades_instead_of_refusing(monkeypatch):
    # #648: auto keeps working — the ladder drops to CPU and the log names
    # the cause. A refusal here would take away working dictation.
    _stub(monkeypatch, {"device": "auto"})
    assert lifecycle._start_blocked_hint("whisper", None) == ""


def test_forced_cpu_is_not_this_refusal(monkeypatch):
    _stub(monkeypatch, {"device": "cpu"})
    assert lifecycle._start_blocked_hint("whisper", None) == ""


def test_a_healthy_runtime_is_never_refused(monkeypatch):
    _stub(monkeypatch, runtime=True)
    assert lifecycle._start_blocked_hint("whisper", None) == ""


@pytest.mark.parametrize("state", [ProbeState.NONE, ProbeState.UNKNOWN])
def test_an_unconfirmed_card_is_not_this_refusal(monkeypatch, state):
    # No card (or a probe that could not run): the failure belongs to the
    # device ladder, and an unknown probe must never refuse a start.
    _stub(monkeypatch, nvidia=state)
    assert lifecycle._start_blocked_hint("whisper", None) == ""


def test_other_engines_keep_their_own_device_handling(monkeypatch):
    # The CT2 runtime probe is whisper's scope — doctor's state agrees
    # (#785); an unknown engine fails on its own later.
    _stub(monkeypatch, {"engine": "mystery"})
    assert lifecycle._start_blocked_hint("mystery", None) == ""


def test_the_refusal_surfaces_and_spawns_nothing(monkeypatch, tmp_path, capsys):
    # The #288 walk's surfaces, on the tray's own path (cmd_toggle — the
    # command the tray runs with stderr discarded): the reason to the CLI
    # (the Monitor's status bar), a notification, an open window asked to
    # guide — and nothing ducked, nothing spawned.
    _stub(monkeypatch)
    order = []
    monkeypatch.setattr(system, "_is_running", lambda: (False, None))
    monkeypatch.setattr(system, "_prepare_env", lambda: None)
    monkeypatch.setattr(system, "_notify", lambda s, b: order.append((s, b)))
    monkeypatch.setattr(system, "_state_dir", lambda: tmp_path)
    monkeypatch.setattr(system, "_duck_on", lambda pid: order.append("duck"))
    # monitor.pid held (the lock probe gets None) = a window is alive to
    # guide: the request file is written to the state dir.
    monkeypatch.setattr(lifecycle, "_acquire_lock", lambda name, pid: None)
    args = SimpleNamespace(json=False, engine=None, model=None)
    assert lifecycle.cmd_toggle(args) == 2
    assert order and order[0][0] == "Dictation not started"
    assert cuda.CUBLAS_SONAME in order[0][1]
    assert "duck" not in order
    assert (tmp_path / "window.request").exists()
    assert cuda.CUBLAS_SONAME in capsys.readouterr().out
