# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""The Granite Speech engine module: config surface, the package import
contract, device ladder, the transcribe seam (one text blob per call), the
cache/download twins, the registry seam, the engine-aware status label, and
the startup failure path — all hermetic (fake torch/transformers/hub via
sys.modules; no real model, no network)."""

import errno
import os
import subprocess
import sys
import types
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from type_as_you_speak import config, engines, granite_asr, session_log

REPO = "ibm-granite/granite-speech-5.0-470m-turboctc"


def _clear_env(monkeypatch, tmp_path):
    for name in config._ENV_MAP:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))


@pytest.fixture(autouse=True)
def fake_torchaudio(monkeypatch):
    """The engine's package contract imports torchaudio (transformers'
    granite feature extractor requires it); the heavy packages are faked
    per-test via sys.modules, so this one gets a standing stub."""
    monkeypatch.setitem(sys.modules, "torchaudio", types.ModuleType("torchaudio"))


# ---- fakes --------------------------------------------------------------------


class LocalEntryNotFoundError(Exception):
    """Stands in for the hub error name the strict-offline check matches."""


def fake_torch(monkeypatch, cuda_available=True):
    torch = types.ModuleType("torch")
    torch.cuda = SimpleNamespace(is_available=lambda: cuda_available)
    torch.float32 = "float32"
    torch.bfloat16 = "bfloat16"

    class _NoGrad:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    torch.no_grad = _NoGrad
    monkeypatch.setitem(sys.modules, "torch", torch)
    return torch


def fake_transformers(monkeypatch, record, load_error=None):
    """A stand-in transformers package: records every call the engine makes
    (from_pretrained kwargs, the processor call, inputs.to, generate,
    batch_decode) so the transcribe seam is checked as a call chain."""
    fake = types.ModuleType("transformers")

    class _Inputs:
        """Stands in for a BatchFeature: .to() records, and ** unpacking feeds
        model.generate(**inputs) like the real mapping does."""

        def __init__(self):
            self._data = {"input_features": "feature-sentinel"}

        def to(self, device, dtype=None):
            record["inputs_to"] = (device, dtype)
            return self

        def keys(self):
            return self._data.keys()

        def __getitem__(self, key):
            return self._data[key]

    class _Processor:
        def __call__(self, audio_list, sampling_rate, device):
            record["processor_call"] = (audio_list, sampling_rate, device)
            return _Inputs()

        def batch_decode(self, outputs, skip_special_tokens=True):
            record["batch_decode"] = (outputs, skip_special_tokens)
            return ["  hello world  "]

    class AutoProcessor:
        @staticmethod
        def from_pretrained(repo, **kwargs):
            record["processor"] = (repo, kwargs)
            return _Processor()

    class _Model:
        device = "cuda:0"
        dtype = "bfloat16"

        def eval(self):
            record["eval"] = True

        def generate(self, **kwargs):
            record["generated"] = kwargs
            return "outputs-sentinel"

    class AutoModelForCTC:
        @staticmethod
        def from_pretrained(repo, **kwargs):
            record["model"] = (repo, kwargs)
            if load_error is not None:
                raise load_error
            return _Model()

    fake.AutoProcessor = AutoProcessor
    fake.AutoModelForCTC = AutoModelForCTC
    monkeypatch.setitem(sys.modules, "transformers", fake)
    return fake


def fake_hub(monkeypatch, tmp_path, download=None):
    """A stand-in huggingface_hub: snapshot_download is the test's callable;
    constants.HF_HUB_CACHE points at tmp so model_cache.cache_root() works."""
    hub = types.ModuleType("huggingface_hub")
    hub.constants = SimpleNamespace(HF_HUB_CACHE=str(tmp_path))
    hub.snapshot_download = download or (lambda *a, **kw: tmp_path)
    monkeypatch.setitem(sys.modules, "huggingface_hub", hub)
    return hub


def _granite_files(directory: Path) -> None:
    (directory / "config.json").write_text("{}")
    (directory / "model.safetensors").write_bytes(b"\x00" * 8)


def _cfg(monkeypatch, **overrides):
    cfg = {"granite_model": "470m", "device": "auto", "strict_offline": True}
    cfg.update(overrides)
    monkeypatch.setattr(granite_asr.runtime, "CFG", cfg)
    monkeypatch.setattr(granite_asr.runtime, "RUNTIME", {})
    monkeypatch.setattr(session_log, "log", lambda msg: None)


# ---- config surface -----------------------------------------------------------


def test_default_engine_is_whisper_with_the_granite_model(tmp_path, monkeypatch):
    _clear_env(monkeypatch, tmp_path)
    cfg = config.load_config()
    assert cfg["engine"] == "whisper"
    assert cfg["granite_model"] == "470m"


def test_granite_env_overrides(tmp_path, monkeypatch):
    _clear_env(monkeypatch, tmp_path)
    monkeypatch.setenv("DICTATE_ENGINE", "granite")
    monkeypatch.setenv("DICTATE_GRANITE_MODEL", "me/my-variant")
    cfg = config.load_config()
    assert cfg["engine"] == "granite"
    assert cfg["granite_model"] == "me/my-variant"


def test_granite_validates_without_the_extra(tmp_path, monkeypatch):
    # engine = "granite" must never fall back to whisper just because the
    # [granite] extra — or even the engine module — is absent.
    _clear_env(monkeypatch, tmp_path)
    monkeypatch.setenv("DICTATE_ENGINE", "GRANITE")
    assert config.load_config()["engine"] == "granite"


def test_invalid_engine_still_falls_back_to_whisper(tmp_path, monkeypatch):
    _clear_env(monkeypatch, tmp_path)
    monkeypatch.setenv("DICTATE_ENGINE", "nope")
    assert config.load_config()["engine"] == "whisper"


# ---- repo mapping + labels ------------------------------------------------------


def test_granite_sizes_is_the_one_official_model():
    assert granite_asr.GRANITE_SIZES == {"470m": REPO}


def test_repo_id_short_case_and_full(monkeypatch):
    monkeypatch.setattr(granite_asr.runtime, "CFG", {"granite_model": "470m"})
    assert granite_asr.repo_id() == REPO
    monkeypatch.setattr(granite_asr.runtime, "CFG", {"granite_model": "470M"})
    assert granite_asr.repo_id() == REPO
    monkeypatch.setattr(granite_asr.runtime, "CFG", {"granite_model": "me/x"})
    assert granite_asr.repo_id() == "me/x"


def test_model_label():
    assert granite_asr.model_label({"granite_model": "470m"}) == "granite-speech-470m"
    assert granite_asr.model_label({"granite_model": "me/x"}) == "granite-speech"


# ---- package import contract ----------------------------------------------------


def test_missing_extra_gives_install_hint(monkeypatch):
    monkeypatch.setitem(sys.modules, "torch", None)  # import -> ImportError
    with pytest.raises(RuntimeError, match=r"pip install tays\[granite\]"):
        granite_asr.build_granite_model()


def test_missing_transformers_gives_install_hint(monkeypatch):
    fake_torch(monkeypatch)
    monkeypatch.setitem(sys.modules, "transformers", None)
    with pytest.raises(RuntimeError, match=r"pip install tays\[granite\]"):
        granite_asr.build_granite_model()


def test_missing_deps_reports_without_importing(monkeypatch):
    """The settings window calls this on every engine switch (the
    Install-tools button, issue #274 step 5): it must never raise, never
    import the heavy packages (find_spec only), and only ever name the
    extra's own deps."""
    import importlib.util

    seen = []

    def fake_find_spec(name, package=None):
        seen.append(name)
        return None if name == "torch" else object()

    monkeypatch.setattr(importlib.util, "find_spec", fake_find_spec)
    assert granite_asr.missing_deps() == ["torch"]
    assert seen == ["torch", "transformers", "torchaudio"]

    def raising_find_spec(name, package=None):
        raise ValueError("no finder")

    monkeypatch.setattr(importlib.util, "find_spec", raising_find_spec)
    assert granite_asr.missing_deps() == ["torch", "transformers", "torchaudio"]


def test_cpu_torch_build_reads_the_metadata_label(monkeypatch):
    """The +cpu local label is the build signal — dist-info metadata
    only, never an import (the no-torch discipline of missing_deps).
    Absent or unreadable metadata reads False: the GPU-capable
    assumption is the safe direction."""
    import importlib.metadata

    monkeypatch.setattr(importlib.metadata, "version", lambda name: "2.15.0+cpu")
    assert granite_asr.cpu_torch_build() is True
    monkeypatch.setattr(importlib.metadata, "version", lambda name: "2.15.0")
    assert granite_asr.cpu_torch_build() is False

    def missing(name):
        raise importlib.metadata.PackageNotFoundError(name)

    monkeypatch.setattr(importlib.metadata, "version", missing)
    assert granite_asr.cpu_torch_build() is False


# ---- device ladder + strict-offline cache check ---------------------------------


def test_build_auto_uses_gpu_bfloat16(monkeypatch):
    fake_torch(monkeypatch, cuda_available=True)
    record = {}
    fake_transformers(monkeypatch, record)
    _cfg(monkeypatch)
    bundle = granite_asr.build_granite_model()
    assert record["processor"] == (REPO, {"local_files_only": True})
    assert record["model"] == (
        REPO,
        {"device_map": "cuda:0", "dtype": "bfloat16", "local_files_only": True},
    )
    assert record["eval"] is True
    assert isinstance(bundle, granite_asr.GraniteModel)
    assert bundle.model is not None
    assert granite_asr.runtime.RUNTIME == {
        "model": "granite-speech-470m",
        "device": "cuda",
    }


def test_build_auto_falls_back_to_cpu(monkeypatch):
    fake_torch(monkeypatch, cuda_available=False)
    record = {}
    fake_transformers(monkeypatch, record)
    _cfg(monkeypatch)
    from type_as_you_speak import system

    term = []
    monkeypatch.setattr(session_log, "log", term.append)
    lines = []
    monkeypatch.setattr(system, "_log_line", lines.append)
    granite_asr.build_granite_model()
    assert record["model"][1]["device_map"] == "cpu"
    assert record["model"][1]["dtype"] == "float32"
    assert granite_asr.runtime.RUNTIME["device"] == "cpu"
    assert any("GPU unavailable (RuntimeError @" in line for line in term)
    assert any("GPU failure: device unavailable" in line for line in lines)


def test_build_cpu_forces_cpu(monkeypatch):
    fake_torch(monkeypatch, cuda_available=True)
    record = {}
    fake_transformers(monkeypatch, record)
    _cfg(monkeypatch, device="cpu")
    granite_asr.build_granite_model()
    assert record["model"][1]["device_map"] == "cpu"
    assert record["model"][1]["dtype"] == "float32"
    assert granite_asr.runtime.RUNTIME == {
        "model": "granite-speech-470m",
        "device": "cpu",
    }


def test_build_forced_cuda_fails_clearly(monkeypatch):
    fake_torch(monkeypatch, cuda_available=False)
    record = {}
    fake_transformers(monkeypatch, record)
    _cfg(monkeypatch, device="cuda")
    with pytest.raises(RuntimeError) as excinfo:
        granite_asr.build_granite_model()
    assert "(RuntimeError)" in str(excinfo.value)


def test_forced_cuda_failure_reports_only_the_category(monkeypatch):
    fake_torch(monkeypatch, cuda_available=True)
    record = {}
    boom = RuntimeError("CUDA out of memory. private-sentinel")
    fake_transformers(monkeypatch, record, load_error=boom)
    _cfg(monkeypatch, device="cuda")
    from type_as_you_speak import system

    term = []
    monkeypatch.setattr(session_log, "log", term.append)
    lines = []
    monkeypatch.setattr(system, "_log_line", lines.append)
    with pytest.raises(RuntimeError) as excinfo:
        granite_asr.build_granite_model()
    text = str(excinfo.value)
    assert "(RuntimeError)" in text  # the bar stays type-only
    assert "CUDA out of memory" not in text  # ...and carries no payload
    assert any("GPU failure: insufficient memory" in line for line in lines)
    assert "private-sentinel" not in str(lines + term + [text])


def test_granite_load_forces_hub_kernels_off(monkeypatch):
    """The hub-kernels integration resolves fused kernels from the Hub at
    load time (local_files_only does not cover the trust check) — a
    network call strict-offline sessions seccomp-block, surfacing as the
    ValueError the ladder misread (root-caused 2026-12-15). Both load
    paths force the official opt-out regardless of the parent
    environment; granite runs eager."""
    import os

    monkeypatch.setenv("USE_HUB_KERNELS", "YES")
    fake_torch(monkeypatch, cuda_available=True)
    fake_transformers(monkeypatch, {})
    _cfg(monkeypatch)
    granite_asr.build_granite_model()
    assert os.environ["USE_HUB_KERNELS"] == "NO"


def test_validation_load_forces_hub_kernels_off(monkeypatch, tmp_path):
    import os

    monkeypatch.setenv("USE_HUB_KERNELS", "YES")
    fake_hub(monkeypatch, tmp_path)
    _granite_files(tmp_path)
    fake_transformers(monkeypatch, {})
    fake_torch(monkeypatch, cuda_available=False)
    assert granite_asr.download_granite("470m") == 0
    assert os.environ["USE_HUB_KERNELS"] == "NO"


def test_build_strict_offline_not_cached(monkeypatch):
    fake_torch(monkeypatch, cuda_available=True)
    record = {}
    fake_transformers(monkeypatch, record, load_error=LocalEntryNotFoundError("nope"))
    _cfg(monkeypatch)
    # The cuda ladder must not mask the missing-cache error… and the hint
    # must point at the engine-aware pre-fetch (issue #274 step 5).
    with pytest.raises(granite_asr.GraniteNotCachedError, match="tays download"):
        granite_asr.build_granite_model()


def test_wrapped_cache_miss_is_not_misreported_as_gpu_failure(monkeypatch):
    fake_torch(monkeypatch, cuda_available=True)
    error = OSError("PRIVATE")
    error.__cause__ = LocalEntryNotFoundError("PRIVATE")
    fake_transformers(monkeypatch, {}, load_error=error)
    _cfg(monkeypatch, device="cuda")
    with pytest.raises(granite_asr.GraniteNotCachedError, match="tays download") as exc:
        granite_asr.build_granite_model()
    assert "PRIVATE" not in str(exc.value)


def test_build_cache_miss_is_wrapped_even_when_strict_offline_off(monkeypatch):
    fake_torch(monkeypatch, cuda_available=True)
    record = {}
    fake_transformers(monkeypatch, record, load_error=LocalEntryNotFoundError("nope"))
    _cfg(monkeypatch, device="cpu", strict_offline=False)
    # Inference loads are cache-only regardless of strict_offline: unchecking
    # it disables the process guard, not the Hub. A cache miss must still
    # surface as the not-cached error, not a fetch attempt.
    with pytest.raises(granite_asr.GraniteNotCachedError, match="tays download"):
        granite_asr.build_granite_model()
    assert record["processor"][1]["local_files_only"] is True
    assert record["model"][1]["local_files_only"] is True


def test_build_non_cache_error_not_wrapped(monkeypatch):
    fake_torch(monkeypatch, cuda_available=True)
    fake_transformers(monkeypatch, {}, load_error=ValueError("real failure"))
    _cfg(monkeypatch, device="cpu", strict_offline=False)
    with pytest.raises(ValueError):
        granite_asr.build_granite_model()


# ---- transcribe seam ------------------------------------------------------------


def test_transcribe_is_one_blob_and_ignores_the_prompt(monkeypatch):
    record = {}
    fake_transformers(monkeypatch, record)
    fake_torch(monkeypatch)
    _cfg(monkeypatch)
    bundle = granite_asr.build_granite_model()
    audio = np.zeros(1600, dtype=np.float32)
    text = granite_asr.transcribe_granite(bundle, audio, "a committed tail")
    assert text == "hello world"  # decoded, stripped
    audio_list, sr, device = record["processor_call"]
    assert sr == 16000
    assert device == "cuda:0"  # the model's device
    np.testing.assert_array_equal(audio_list[0], audio)
    assert record["inputs_to"] == ("cuda:0", "bfloat16")
    assert record["generated"] == {"input_features": "feature-sentinel"}
    assert record["batch_decode"] == ("outputs-sentinel", True)
    # The prompt must never reach the decode chain (no prompt API exists).
    assert "a committed tail" not in repr(record)


def test_warmup_is_one_zero_decode(monkeypatch):
    record = {}
    fake_transformers(monkeypatch, record)
    fake_torch(monkeypatch)
    _cfg(monkeypatch)
    bundle = granite_asr.build_granite_model()
    granite_asr.warmup_granite(bundle)
    audio_list, sr, _device = record["processor_call"]
    assert sr == 16000
    assert len(audio_list[0]) == 16000
    assert not audio_list[0].any()


# ---- cache + download twins ------------------------------------------------------


def test_has_granite_files(tmp_path):
    assert not granite_asr._has_granite_files(tmp_path)
    _granite_files(tmp_path)
    assert granite_asr._has_granite_files(tmp_path)
    (tmp_path / "model.safetensors").write_bytes(b"")
    assert not granite_asr._has_granite_files(tmp_path)


def test_cached_granite_reports_the_snapshot(monkeypatch, tmp_path):
    fake_hub(monkeypatch, tmp_path)
    _granite_files(tmp_path)
    assert granite_asr.cached_granite("470m") == tmp_path


def test_cached_granite_none_without_files(monkeypatch, tmp_path):
    fake_hub(monkeypatch, tmp_path)
    assert granite_asr.cached_granite("470m") is None


def test_cached_granite_none_on_error(monkeypatch, tmp_path):
    def boom(*a, **kw):
        raise RuntimeError("no network")

    fake_hub(monkeypatch, tmp_path, download=boom)
    assert granite_asr.cached_granite("470m") is None


def test_download_success_validates(monkeypatch, tmp_path, capsys):
    fake_hub(monkeypatch, tmp_path)
    _granite_files(tmp_path)
    record = {}
    fake_transformers(monkeypatch, record)
    fake_torch(monkeypatch, cuda_available=True)
    assert granite_asr.download_granite("470m") == 0
    assert "validated" in capsys.readouterr().out
    assert record["model"][1]["device_map"] == "cpu"
    # The validation load reads the snapshot dir, strictly offline.
    assert record["processor"][0] == str(tmp_path)
    assert record["model"][1]["local_files_only"] is True


def test_download_disk_full(monkeypatch, tmp_path, capsys):
    def enospc(*a, **kw):
        raise OSError(errno.ENOSPC, "No space left on device")

    fake_hub(monkeypatch, tmp_path, download=enospc)
    assert granite_asr.download_granite("470m") == 2
    assert "disk space" in capsys.readouterr().err.lower()


def test_download_unavailable(monkeypatch, tmp_path, capsys):
    class _Resp:
        status_code = 403

    def denied(*a, **kw):
        error = RuntimeError("denied")
        error.response = _Resp()
        raise error

    fake_hub(monkeypatch, tmp_path, download=denied)
    assert granite_asr.download_granite("470m") == 3


def test_download_files_missing_is_validation(monkeypatch, tmp_path, capsys):
    fake_hub(monkeypatch, tmp_path)  # snapshot dir has no model files
    assert granite_asr.download_granite("470m") == 4
    assert "validation" in capsys.readouterr().err.lower()


def test_download_validation_failure_names_its_cause(monkeypatch, tmp_path, capsys):
    """The walk's failure shape (2026-12-15): the load dies on a missing
    backend library — the cause line names the library, never the message
    (the privacy contract: failure output never echoes payloads)."""
    fake_hub(monkeypatch, tmp_path)
    _granite_files(tmp_path)
    fake_transformers(
        monkeypatch,
        {},
        load_error=ImportError(
            "PRIVATE_PATH GraniteSpeech5FeatureExtractor requires the "
            "torchaudio library but it was not found in your environment"
        ),
    )
    fake_torch(monkeypatch, cuda_available=False)
    assert granite_asr.download_granite("470m") == 4
    err = capsys.readouterr().err
    assert "Missing dependency: torchaudio" in err
    assert "PRIVATE" not in err


def test_download_without_extra_is_file_check_only(monkeypatch, tmp_path, capsys):
    fake_hub(monkeypatch, tmp_path)
    _granite_files(tmp_path)
    monkeypatch.setitem(sys.modules, "torch", None)  # no [granite] extra
    assert granite_asr.download_granite("470m") == 5
    out = capsys.readouterr().out
    assert "file check only" in out
    assert "validated" not in out
    assert "tays download" in out


@pytest.mark.parametrize("data", [b"{", b"[]", b"null", b"\xff"])
def test_corrupt_config_is_never_ready(monkeypatch, tmp_path, data):
    fake_hub(monkeypatch, tmp_path)
    _granite_files(tmp_path)
    (tmp_path / "config.json").write_bytes(data)
    monkeypatch.setitem(sys.modules, "torch", None)
    assert granite_asr.cached_granite("470m") is None
    assert granite_asr.download_granite("470m") == 4


def test_broken_runtime_cannot_claim_a_successful_prefetch(
    monkeypatch, tmp_path, capsys
):
    fake_hub(monkeypatch, tmp_path)
    _granite_files(tmp_path)

    def broken():
        raise RuntimeError("PRIVATE")

    monkeypatch.setattr(granite_asr, "_packages", broken)
    assert granite_asr.download_granite("470m") == 6
    output = capsys.readouterr()
    assert "[granite]" in output.err
    assert "PRIVATE" not in output.err + output.out
    assert "validated" not in output.out


# ---- registry seam ---------------------------------------------------------------


def test_registry_declares_granite_without_importing_it():
    # A fresh interpreter: the name is valid for config validation without
    # importing the engine module (which would pull the extra's hints).
    src = Path(__file__).resolve().parents[2] / "src"
    code = (
        "import sys"
        "; from type_as_you_speak import engines"
        "; assert 'granite' in engines.names()"
        "; assert 'type_as_you_speak.granite_asr' not in sys.modules"
    )
    env = {**os.environ, "PYTHONPATH": str(src)}
    subprocess.run(
        [sys.executable, "-c", code], check=True, capture_output=True, env=env
    )


def test_registry_get_resolves_a_lazy_engine_in_a_fresh_interpreter():
    # The sibling test above pins names() in a fresh interpreter, but the
    # lazy path only fires in get(): a process that never imported the
    # engine module (the GUI download child, `tays start --engine granite`,
    # the setup cache check) must still resolve it. The in-process get()
    # test below cannot see this — a sibling test module already imported
    # granite_asr, so the provider was registered before get() ran.
    src = Path(__file__).resolve().parents[2] / "src"
    code = (
        "from type_as_you_speak import engines"
        "; provider = engines.get('granite')"
        "; assert provider.label() == 'Granite Speech'"
        "; assert callable(provider.download)"
        "; assert provider.has_word_timestamps is False"
    )
    env = {**os.environ, "PYTHONPATH": str(src)}
    subprocess.run(
        [sys.executable, "-c", code], check=True, capture_output=True, env=env
    )


def test_registry_get_returns_the_granite_provider():
    provider = engines.get("granite")
    assert provider.name == "granite"
    assert provider.has_word_timestamps is False
    assert provider.label() == "Granite Speech"
    assert provider.build is granite_asr.build_granite_model
    assert provider.transcribe is granite_asr.transcribe_granite
    assert provider.warmup is granite_asr.warmup_granite
    assert callable(provider.download)


def test_registry_download_slot_uses_the_configured_model(monkeypatch, tmp_path):
    fake_hub(monkeypatch, tmp_path)
    _granite_files(tmp_path)
    monkeypatch.setitem(sys.modules, "torch", None)  # file-check-only path
    monkeypatch.setattr(granite_asr.runtime, "CFG", {"granite_model": "470m"})
    assert engines.get("granite").download() == 5


def test_registry_download_slot_prefers_the_explicit_model(monkeypatch):
    # `tays download MODEL` carries an explicit name across the registry
    # seam; it must win over the configured default — and None must fall
    # back to it.
    calls = []
    monkeypatch.setattr(
        granite_asr,
        "download_granite",
        lambda name, force=False: calls.append(name) or 0,
    )
    monkeypatch.setattr(granite_asr.runtime, "CFG", {"granite_model": "470m"})
    assert engines.get("granite").download("custom-size") == 0
    assert engines.get("granite").download() == 0
    assert calls == ["custom-size", "470m"]


def test_registry_unknown_engine_still_raises():
    with pytest.raises(KeyError, match="not-an-engine"):
        engines.get("not-an-engine")


# ---- status + startup failure path ------------------------------------------------


def test_status_model_label_is_engine_aware(monkeypatch, tmp_path):
    from type_as_you_speak import cli

    monkeypatch.setattr(cli.system, "_is_running", lambda: (False, None))
    monkeypatch.setattr(cli.system, "_state_dir", lambda: tmp_path)
    monkeypatch.setattr(cli.status, "_cpu_name", lambda: None)
    monkeypatch.setattr(
        cli.system,
        "_config",
        SimpleNamespace(
            load_config=lambda: {
                "model_name": "small.en",
                "granite_model": "470m",
                "engine": "granite",
                "device": "auto",
                "strict_offline": True,
            },
            config_warnings=lambda: [],
            corrections_warnings=lambda: [],
        ),
    )
    st = cli._status_dict()
    assert st["engine"] == "granite"
    assert st["model"] == "granite-speech-470m"


def test_main_reports_missing_extra_and_exits_2(monkeypatch, capsys):
    from type_as_you_speak import engine

    monkeypatch.setattr(
        engine.runtime,
        "CFG",
        {**engine.runtime.CFG, "strict_offline": False, "engine": "granite"},
    )
    # runtime.ENGINE is resolved at import (like the app does); patch it too.
    monkeypatch.setattr(engine.runtime, "ENGINE", "granite")
    monkeypatch.setattr(engine.runtime, "RUNTIME", {})
    monkeypatch.setattr(engine.signal, "signal", lambda *a: None)
    monkeypatch.setattr(engine.state_files, "write_live_state", lambda: None)
    monkeypatch.setattr(engine.state_files, "clear_live_state", lambda: None)
    monkeypatch.setitem(sys.modules, "torch", None)  # no [granite] extra
    monkeypatch.setattr(
        engine.audio, "AudioReader", lambda: pytest.fail("microphone opened")
    )
    assert engine.main() == 2
    assert "pip install tays[granite]" in capsys.readouterr().err


def test_native_tools_are_discovered_without_importing_or_changing_whisper(
    monkeypatch, tmp_path
):
    import importlib
    import importlib.metadata
    import sys
    from type_as_you_speak import granite_asr

    monkeypatch.setattr(sys, "prefix", sys.base_prefix)
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    target = granite_asr.native_tools_dir()
    before = sys.path.copy()
    monkeypatch.setattr(importlib.util, "find_spec", lambda name: None)
    assert granite_asr.missing_deps() == ["torch", "transformers", "torchaudio"]
    target.mkdir(parents=True)
    for name in ("torch", "torchaudio", "transformers"):
        (target / f"{name}.py").write_text(
            "raise AssertionError('unexpected import')\n"
        )
    metadata = target / "torch-2.15.0+cpu.dist-info"
    metadata.mkdir()
    (metadata / "METADATA").write_text("Name: torch\nVersion: 2.15.0+cpu\n")

    monkeypatch.setattr(importlib.metadata, "version", lambda name: "2.15.0")
    importlib.invalidate_caches()
    assert not granite_asr.missing_deps()
    assert granite_asr.cpu_torch_build()
    assert sys.path == before
    assert "pip install" not in granite_asr.tools_hint()

    monkeypatch.setattr(sys, "prefix", "/example/venv")
    assert granite_asr.native_tools_dir() is None
    assert granite_asr.missing_deps() == ["torch", "transformers", "torchaudio"]


def test_tools_hint_native_route_points_at_the_button(monkeypatch, tmp_path):
    """#994: the native route no longer asks the user to install uv first —
    Install system tools provides what it needs, so the hint is the button."""
    monkeypatch.setattr(sys, "prefix", sys.base_prefix)
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    assert granite_asr.tools_hint() == "Choose Install system tools in Settings."


def test_native_worker_finds_private_tools_without_running_site_hooks(
    monkeypatch, tmp_path
):
    import sys
    from type_as_you_speak import granite_asr

    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("XDG_DATA_HOME", "relative")
    monkeypatch.setattr(sys, "prefix", sys.base_prefix)
    ambient = tmp_path / "site-packages"
    ambient.mkdir()
    (ambient / "torch.py").write_text("raise AssertionError('ambient torch')\n")
    monkeypatch.setattr(sys, "path", [str(tmp_path / "pydeps"), str(ambient)])
    target = granite_asr.native_tools_dir()
    assert target.is_relative_to(tmp_path / ".local" / "share")
    target.mkdir(parents=True)
    (target / "unsafe.pth").write_text("import sys; sys.path.clear()\n")
    for name in ("torch", "torchaudio", "transformers"):
        (target / f"{name}.py").write_text("AutoModelForCTC = AutoProcessor = None\n")
        # Evict from the real sys.modules (and every submodule): assigning
        # sys.modules a copy does not redirect the import system, which
        # reads the interpreter's internal dict. Without this, a real
        # torch/transformers imported earlier in the session (e.g. via
        # ctranslate2.converters) shadows the private fakes. monkeypatch
        # restores each entry at teardown.
        for key in [k for k in sys.modules if k == name or k.startswith(name + ".")]:
            monkeypatch.delitem(sys.modules, key, raising=False)
    torch, _, _ = granite_asr._packages()
    granite_asr._packages()
    assert sys.path == [str(tmp_path / "pydeps"), str(target), str(ambient)]
    assert sys.path.count(str(target)) == 1
    assert Path(torch.__file__).parent == target
