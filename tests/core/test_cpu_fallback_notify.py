"""#909 deliverable 3: no silent CPU.

A session that lands on CPU because the GPU was unavailable must be visible
outside live.log — the maintainer's whole story: a slow, poor-quality session
watched under the belief it was on the GPU, while the log carried the truth
nobody reads. The contract pinned here: exactly one desktop notification per
session process, naming the classified category (never backend text, #784's
rule) and pointing at `tays doctor`; the session log lines unchanged (privacy:
counts/categories only); a machine with no card (detection certain) is the
documented auto rung and stays silent; an uncertain probe still notifies —
a false alarm beats silence; forced devices never notify (cpu is the choice,
cuda/rocm fail loudly instead of falling back).
"""

from types import SimpleNamespace

import pytest

from type_as_you_speak import engines, gpus, models, session_log, system, torch_backend


@pytest.fixture(autouse=True)
def fresh_flag(monkeypatch):
    """The once-per-session flag is module state — every test starts unset."""
    monkeypatch.setattr(system, "_CPU_FALLBACK_NOTIFIED", False)


@pytest.fixture
def notified(monkeypatch):
    calls = []
    monkeypatch.setattr(
        system, "_notify", lambda summary, body: calls.append((summary, body))
    )
    return calls


@pytest.fixture
def logs(monkeypatch):
    lines = []
    monkeypatch.setattr(session_log, "log", lambda msg: lines.append(msg))
    monkeypatch.setattr(system, "_log_line", lambda msg: None)
    return lines


def _card(monkeypatch, state, name=None, reason=None):
    monkeypatch.setattr(
        gpus, "probe_nvidia", lambda: gpus.GpuProbe(state, name, reason)
    )


def _found(monkeypatch):
    _card(monkeypatch, gpus.ProbeState.FOUND, "NVIDIA RTX 5090")


def _no_card(monkeypatch):
    _card(monkeypatch, gpus.ProbeState.NONE)


# ---- the whisper family -----------------------------------------------------------


@pytest.fixture
def whisper(monkeypatch):
    """The GPU walk raises for every rung; the CPU rung loads the first."""
    monkeypatch.setattr(
        models.runtime,
        "CFG",
        {"device": "auto", "model_name": "large-v3", "cpu_threads": 2},
    )
    monkeypatch.setattr(models.runtime, "RUNTIME", {})
    calls = []

    def install(gpu_error=None):
        def load(name, **kwargs):
            calls.append((name, kwargs.get("device")))
            if kwargs.get("device") == "cuda":
                raise (
                    gpu_error
                    if gpu_error is not None
                    else RuntimeError("cuda unavailable")
                )
            return SimpleNamespace(name=name)

        monkeypatch.setattr(models, "_load_model", load)
        monkeypatch.setattr(models, "_validate_gpu_decode", lambda m: None)

    return SimpleNamespace(install=install, calls=calls)


def test_whisper_cpu_fallback_notifies_with_the_category(
    whisper, notified, logs, monkeypatch
):
    _found(monkeypatch)
    whisper.install(
        gpu_error=RuntimeError("vendor XRT-9000 kernel failed at /home/private")
    )
    model = models.build_model()
    assert model.name == "large-v3"  # the session still works — degraded, not dead
    assert len(notified) == 1
    summary, body = notified[0]
    assert "CPU" in summary
    # The classified category rides the surface — the raw text never does.
    # "vendor XRT-9000 kernel failed at /home/private" classifies as the
    # generic backend category; neither token of it may ride.
    assert "backend failure" in body
    assert "XRT-9000" not in body
    assert "/home/private" not in body
    # The doctor pointer is the actionable half.
    assert "tays doctor" in body
    # The session log line is unchanged (#909's privacy contract).
    assert any("on cpu (int8) [auto: GPU unavailable" in line for line in logs)


def test_the_fallback_notifies_exactly_once_per_session(whisper, notified, monkeypatch):
    _found(monkeypatch)
    whisper.install()
    models.build_model()
    models.build_model()  # a retry path must not double-notify
    assert len(notified) == 1


def test_no_card_with_certain_detection_stays_silent(whisper, notified, monkeypatch):
    # The documented auto rung on a CPU-only machine: expected behaviour,
    # not a failure — doctor explains it, a notification would be noise.
    _no_card(monkeypatch)
    whisper.install()
    models.build_model()
    assert notified == []


def test_an_uncertain_probe_still_notifies(whisper, notified, monkeypatch):
    # #784: a failed detection is never read as "no card" — the user hears
    # the detection failure named, with its reason.
    _card(monkeypatch, gpus.ProbeState.UNKNOWN, reason="sysfs unreadable")
    whisper.install()
    models.build_model()
    assert len(notified) == 1
    assert "sysfs unreadable" in notified[0][1]
    assert "tays doctor" in notified[0][1]


def test_a_forced_cpu_session_never_notifies(whisper, notified, monkeypatch):
    models.runtime.CFG["device"] = "cpu"
    _found(monkeypatch)
    whisper.install()
    models.build_model()
    assert notified == []


def test_a_forced_cuda_failure_fails_loudly_instead_of_notifying(
    whisper, notified, monkeypatch
):
    # The forced path already answers with a clear refusal (#909's evidence
    # section: that half is fine) — a fallback notification would be wrong.
    models.runtime.CFG["device"] = "cuda"
    _found(monkeypatch)
    whisper.install(
        gpu_error=RuntimeError(
            "Library libcublas.so.12 is not found or cannot be loaded"
        )
    )
    with pytest.raises(engines.ModelSetupError):
        models.build_model()
    assert notified == []


# ---- the torch family ---------------------------------------------------------------


class FakeTorchStub:
    def __init__(self, visible=False, raises=False):
        def is_available():
            if raises:
                raise RuntimeError("driver mismatch")
            return visible

        self.cuda = SimpleNamespace(is_available=is_available)
        self.bfloat16 = "bf16"
        self.float32 = "fp32"


class FakeProcessor:
    @classmethod
    def from_pretrained(cls, repo, **kwargs):
        return SimpleNamespace(repo=repo)


class FakeModel:
    @classmethod
    def from_pretrained(cls, repo, **kwargs):
        return cls()

    def eval(self):
        return self


def torch_build(monkeypatch, device="auto", torch_stub=None):
    monkeypatch.setattr(torch_backend.runtime, "CFG", {"device": device})
    torch_stub = torch_stub if torch_stub is not None else FakeTorchStub()
    # _load unpacks (_, model_class, processor_class) — model first.
    packages = [torch_stub, FakeModel, FakeProcessor]
    return torch_backend.build_model(
        name="cohere",
        display_name="Cohere Transcribe",
        repo="owner/repo",
        label="cohere-nano",
        packages=packages,
        bundle=lambda t, p, m: SimpleNamespace(name="cohere"),
        cache_error=engines.ModelSetupError,
        cache_message=lambda: "not cached",
    )


def test_torch_cpu_fallback_notifies_with_the_category(notified, logs, monkeypatch):
    _found(monkeypatch)
    result = torch_build(monkeypatch)
    assert result.name == "cohere"
    assert len(notified) == 1
    summary, body = notified[0]
    assert "CPU" in summary
    # "no CUDA device visible to torch" classifies as the device category.
    assert "device unavailable" in body
    assert "tays doctor" in body
    # The log line is unchanged.
    assert any("GPU unavailable" in line and "cpu" in line for line in logs)


def test_no_card_stays_silent_for_the_torch_family_too(notified, monkeypatch):
    _no_card(monkeypatch)
    torch_build(monkeypatch)
    assert notified == []


def test_a_forced_cpu_torch_session_never_notifies(notified, monkeypatch):
    _found(monkeypatch)
    torch_build(monkeypatch, device="cpu")
    assert notified == []


def test_a_forced_cuda_torch_failure_fails_loudly_instead_of_notifying(
    notified, monkeypatch
):
    _found(monkeypatch)
    with pytest.raises(engines.ModelSetupError, match="device=cuda"):
        torch_build(monkeypatch, device="cuda")
    assert notified == []


def test_a_cache_miss_never_becomes_a_fallback_notification(notified, monkeypatch):
    # The cache_error leg re-raises before any CPU landing — a model that
    # is not cached is a download problem, not a device problem.
    _found(monkeypatch)

    class CacheMissCls:
        @classmethod
        def from_pretrained(cls, repo, **kwargs):
            raise engines.ModelSetupError("not cached")

    monkeypatch.setattr(torch_backend.runtime, "CFG", {"device": "auto"})
    with pytest.raises(engines.ModelSetupError):
        torch_backend.build_model(
            name="cohere",
            display_name="Cohere Transcribe",
            repo="owner/repo",
            label="cohere-nano",
            # CUDA visible, so the load leg runs — that is where the cache
            # miss lives; an invisible CUDA would fail earlier for another
            # reason and prove nothing about the cache_error leg.
            packages=[FakeTorchStub(visible=True), CacheMissCls, CacheMissCls],
            bundle=lambda t, p, m: SimpleNamespace(name="cohere"),
            cache_error=engines.ModelSetupError,
            cache_message=lambda: "not cached",
        )
    assert notified == []
