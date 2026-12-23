import sys
from types import SimpleNamespace

import pytest

from type_as_you_speak import engine, models


@pytest.fixture
def model_factory(monkeypatch):
    monkeypatch.setattr(
        engine.runtime,
        "CFG",
        {"device": "auto", "model_name": "large-v3", "cpu_threads": 2},
    )
    monkeypatch.setattr(engine.runtime, "RUNTIME", {})
    monkeypatch.setattr(engine.runtime, "_detect_gpu_name", lambda: "Test GPU")
    calls = []

    def install(fail=lambda name, device: False):
        def factory(name, **kwargs):
            calls.append((name, kwargs))
            if fail(name, kwargs["device"]):
                raise RuntimeError("unavailable")
            return SimpleNamespace(name=name, device=kwargs["device"])

        monkeypatch.setitem(
            sys.modules, "faster_whisper", SimpleNamespace(WhisperModel=factory)
        )

    return SimpleNamespace(install=install, calls=calls)


def test_forced_cpu_never_probes_or_loads_a_gpu(model_factory, monkeypatch):
    engine.runtime.CFG["device"] = "cpu"
    model_factory.install()
    monkeypatch.setattr(
        engine.runtime,
        "_detect_gpu_name",
        lambda: pytest.fail("CPU mode must not probe GPU"),
    )
    model = engine.build_model()
    assert model.device == "cpu"
    assert model_factory.calls == [
        (
            "large-v3",
            {"device": "cpu", "compute_type": "int8", "local_files_only": True},
        )
    ]
    assert engine.runtime.RUNTIME == {"model": "large-v3", "device": "cpu"}


def test_primary_gpu_model_is_used_when_available(model_factory, monkeypatch, capsys):
    monkeypatch.setattr(engine.runtime, "_detect_gpu_name", lambda: "private-sentinel")
    model_factory.install()
    assert engine.build_model().name == "large-v3"
    assert "private-sentinel" not in capsys.readouterr().err
    assert len(model_factory.calls) == 1
    assert engine.runtime.RUNTIME == {"model": "large-v3", "device": "cuda"}


def test_gpu_memory_failure_uses_the_next_model_and_reports_it(model_factory):
    model_factory.install(fail=lambda name, device: name == "large-v3")
    assert engine.build_model().name == "medium.en"
    assert engine.runtime.RUNTIME == {"model": "medium.en", "device": "cuda"}


def test_auto_device_falls_back_to_requested_model_on_cpu(model_factory):
    model_factory.install(fail=lambda name, device: device == "cuda")
    result = engine.build_model()
    assert (result.name, result.device) == ("large-v3", "cpu")
    assert engine.runtime.RUNTIME == {"model": "large-v3", "device": "cpu"}


def test_gpu_ladder_logs_only_a_fixed_category(model_factory, monkeypatch):
    from type_as_you_speak import system

    model_factory.install(fail=lambda name, device: device == "cuda")
    term = []
    monkeypatch.setattr(engine.runtime, "_log", term.append)
    lines = []
    monkeypatch.setattr(system, "_log_line", lines.append)
    engine.build_model()
    assert any("unavailable (RuntimeError)" in line for line in term)
    assert lines and all("model failure: backend failure" in line for line in lines)


@pytest.mark.parametrize("device", ["cuda", "rocm"])
def test_forced_gpu_failure_does_not_silently_choose_cpu(model_factory, device):
    engine.runtime.CFG["device"] = device
    model_factory.install(fail=lambda *_: True)
    with pytest.raises(RuntimeError, match=f"device={device}"):
        engine.build_model()
    assert all(options["device"] == "cuda" for _, options in model_factory.calls)
    assert engine.runtime.RUNTIME == {}


def test_cpu_load_failure_propagates_without_a_misleading_runtime(model_factory):
    engine.runtime.CFG["device"] = "cpu"
    model_factory.install(fail=lambda *_: True)
    with pytest.raises(RuntimeError, match="unavailable"):
        engine.build_model()
    assert engine.runtime.RUNTIME == {}


@pytest.mark.parametrize("strict", [True, False])
def test_every_gpu_ladder_and_cpu_load_respects_offline_policy(model_factory, strict):
    engine.runtime.CFG["strict_offline"] = strict
    model_factory.install(fail=lambda name, device: device == "cuda")
    engine.build_model()
    assert all(
        options["local_files_only"] is strict for _, options in model_factory.calls
    )


# ---- the cache-miss hint ------------------------------------------------------


def test_an_uncached_model_raises_the_setup_hint(monkeypatch):
    # A strict-offline load of a model that was never downloaded surfaces
    # the one fixed cache-miss hint — not the raw hub error.
    from huggingface_hub.errors import LocalEntryNotFoundError

    monkeypatch.setattr(
        engine.runtime,
        "CFG",
        {"device": "cpu", "model_name": "large-v3", "cpu_threads": 2},
    )
    monkeypatch.setattr(engine.runtime, "RUNTIME", {})

    def not_cached(name, **kwargs):
        raise LocalEntryNotFoundError("no local copy of the model")

    monkeypatch.setitem(
        sys.modules, "faster_whisper", SimpleNamespace(WhisperModel=not_cached)
    )
    with pytest.raises(models.ModelSetupError) as excinfo:
        engine.build_model()
    assert str(excinfo.value) == models.NOT_CACHED_HINT
    assert isinstance(excinfo.value.__cause__, LocalEntryNotFoundError)
    assert engine.runtime.RUNTIME == {}  # no misleading runtime state


# ---- the NVIDIA preload (best effort, never fatal) ------------------------------


def test_preload_gives_up_when_site_packages_cannot_be_listed(monkeypatch):
    def boom():
        raise RuntimeError("no site packages here")

    monkeypatch.setattr(models.site, "getsitepackages", boom)
    # A listing failure must not escape: preloading is best effort.
    assert models._preload_nvidia() is None


def test_preload_loads_a_present_nvidia_library(monkeypatch, tmp_path):
    site_packages = tmp_path / "site-packages"
    lib = site_packages / "nvidia" / "cublas" / "lib"
    lib.mkdir(parents=True)
    (lib / "libcublas.so.12").write_bytes(b"stub")
    monkeypatch.setattr(models.site, "getsitepackages", lambda: [str(site_packages)])
    loaded = []
    monkeypatch.setattr(models.ctypes, "CDLL", lambda path, mode: loaded.append(path))
    models._preload_nvidia()
    # The one present library is preloaded; the absent ones are skipped.
    assert loaded == [str(lib / "libcublas.so.12")]


def test_preload_tolerates_a_library_that_will_not_load(monkeypatch, tmp_path):
    site_packages = tmp_path / "site-packages"
    lib = site_packages / "nvidia" / "cuda_nvrtc" / "lib"
    lib.mkdir(parents=True)
    (lib / "libnvrtc.so.12").write_bytes(b"stub")
    monkeypatch.setattr(models.site, "getsitepackages", lambda: [str(site_packages)])

    def unloadable(path, mode):
        raise OSError("dlopen failed")

    monkeypatch.setattr(models.ctypes, "CDLL", unloadable)
    # A library that is present but unloadable must never be fatal.
    models._preload_nvidia()
