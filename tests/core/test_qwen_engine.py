# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""The Qwen3-ASR engine module: config surface, package import contract,
device ladder, and the transcribe seam (one text blob per call)."""

import sys
import types
from types import SimpleNamespace

import numpy as np
import pytest

from type_as_you_speak import config, qwen_asr


def _clear_env(monkeypatch, tmp_path):
    for name in config._ENV_MAP:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))


def test_default_engine_is_whisper_and_overridable(tmp_path, monkeypatch):
    _clear_env(monkeypatch, tmp_path)
    assert config.load_config()["engine"] == "whisper"
    assert config.load_config()["qwen_model"] == "0.6b"
    monkeypatch.setenv("DICTATE_ENGINE", "qwen")
    monkeypatch.setenv("DICTATE_QWEN_MODEL", "1.7b")
    loaded = config.load_config()
    assert loaded["engine"] == "qwen"
    assert loaded["qwen_model"] == "1.7b"


def test_invalid_engine_falls_back_to_whisper(tmp_path, monkeypatch):
    _clear_env(monkeypatch, tmp_path)
    monkeypatch.setenv("DICTATE_ENGINE", "nope")
    assert config.load_config()["engine"] == "whisper"
    monkeypatch.setenv("DICTATE_ENGINE", "QWEN")
    assert config.load_config()["engine"] == "qwen"


def test_qwen_sizes_are_the_two_official_models():
    assert set(qwen_asr.QWEN_SIZES) == {"0.6b", "1.7b"}
    assert all(v.startswith("Qwen/Qwen3-ASR-") for v in qwen_asr.QWEN_SIZES.values())


def test_repo_id_short_and_full(monkeypatch):
    monkeypatch.setattr(qwen_asr.runtime, "CFG", {"qwen_model": "0.6b"})
    assert qwen_asr.repo_id() == "Qwen/Qwen3-ASR-0.6B"
    monkeypatch.setattr(qwen_asr.runtime, "CFG", {"qwen_model": "1.7B"})
    assert qwen_asr.repo_id() == "Qwen/Qwen3-ASR-1.7B"
    monkeypatch.setattr(qwen_asr.runtime, "CFG", {"qwen_model": "me/my-variant"})
    assert qwen_asr.repo_id() == "me/my-variant"


def test_language_name_maps_whisper_codes(monkeypatch):
    monkeypatch.setattr(qwen_asr.runtime, "CFG", {"language": "en"})
    assert qwen_asr.language_name() == "English"
    monkeypatch.setattr(qwen_asr.runtime, "CFG", {"language": "de"})
    assert qwen_asr.language_name() == "German"
    # unmapped -> None = auto-detect (never an exception)
    monkeypatch.setattr(qwen_asr.runtime, "CFG", {"language": "xx"})
    assert qwen_asr.language_name() is None
    monkeypatch.setattr(qwen_asr.runtime, "CFG", {"language": ""})
    assert qwen_asr.language_name() is None


def fake_qwen(monkeypatch, record):
    """A stand-in qwen_asr package: records from_pretrained kwargs."""
    fake = types.ModuleType("qwen_asr")

    class Model:
        @staticmethod
        def from_pretrained(repo, **kwargs):
            record["from_pretrained"] = (repo, kwargs)
            return SimpleNamespace(
                transcribe=lambda **kw: [SimpleNamespace(language="English", text="ok")]
            )

    fake.Qwen3ASRModel = Model
    monkeypatch.setitem(sys.modules, "qwen_asr", fake)
    return fake


def fake_torch(monkeypatch, cuda_available=True):
    torch = types.ModuleType("torch")
    torch.cuda = SimpleNamespace(is_available=lambda: cuda_available)
    torch.float32 = "float32"
    torch.bfloat16 = "bfloat16"
    monkeypatch.setitem(sys.modules, "torch", torch)
    return torch


def test_missing_extra_gives_install_hint(monkeypatch):
    monkeypatch.setitem(sys.modules, "qwen_asr", None)  # import -> ImportError
    with pytest.raises(RuntimeError, match=r"pip install type-as-you-speak\[qwen\]"):
        qwen_asr.build_qwen_model()


def test_build_auto_uses_gpu_bfloat16(monkeypatch):
    fake_torch(monkeypatch, cuda_available=True)
    record = {}
    fake_qwen(monkeypatch, record)
    monkeypatch.setattr(
        qwen_asr.runtime,
        "CFG",
        {"qwen_model": "0.6b", "device": "auto", "strict_offline": True},
    )
    monkeypatch.setattr(qwen_asr.runtime, "RUNTIME", {})
    m = qwen_asr.build_qwen_model()
    repo, kwargs = record["from_pretrained"]
    assert repo == "Qwen/Qwen3-ASR-0.6B"
    assert kwargs == {
        "device_map": "cuda:0",
        "dtype": "bfloat16",
        "local_files_only": True,
    }
    assert m is not None
    assert qwen_asr.runtime.RUNTIME == {"model": "qwen3-asr-0.6b", "device": "cuda"}


def test_build_auto_falls_back_to_cpu(monkeypatch):
    fake_torch(monkeypatch, cuda_available=False)
    record = {}
    fake_qwen(monkeypatch, record)
    monkeypatch.setattr(
        qwen_asr.runtime,
        "CFG",
        {"qwen_model": "1.7b", "device": "auto", "strict_offline": True},
    )
    monkeypatch.setattr(qwen_asr.runtime, "RUNTIME", {})
    qwen_asr.build_qwen_model()
    repo, kwargs = record["from_pretrained"]
    assert repo == "Qwen/Qwen3-ASR-1.7B"
    assert kwargs["device_map"] == "cpu"
    assert qwen_asr.runtime.RUNTIME["device"] == "cpu"


def test_build_cuda_forced_fails_clearly(monkeypatch):
    fake_torch(monkeypatch, cuda_available=False)
    fake_qwen(monkeypatch, {})
    monkeypatch.setattr(
        qwen_asr.runtime,
        "CFG",
        {"qwen_model": "0.6b", "device": "cuda", "strict_offline": True},
    )
    monkeypatch.setattr(qwen_asr.runtime, "RUNTIME", {})
    with pytest.raises(RuntimeError, match=r"device=cuda was requested"):
        qwen_asr.build_qwen_model()


def test_uncached_model_is_a_clear_error(monkeypatch):
    fake_torch(monkeypatch, cuda_available=False)

    class LocalEntryNotFoundError(Exception):
        pass

    class Model:
        @staticmethod
        def from_pretrained(repo, **kwargs):
            raise LocalEntryNotFoundError("no local file found")

    fake = types.ModuleType("qwen_asr")
    fake.Qwen3ASRModel = Model
    monkeypatch.setitem(sys.modules, "qwen_asr", fake)
    monkeypatch.setattr(
        qwen_asr.runtime,
        "CFG",
        {"qwen_model": "0.6b", "device": "cpu", "strict_offline": True},
    )
    monkeypatch.setattr(qwen_asr.runtime, "RUNTIME", {})
    with pytest.raises(RuntimeError, match=r"not cached"):
        qwen_asr.build_qwen_model()


def test_transcribe_qwen_passes_audio_context_language(monkeypatch):
    monkeypatch.setattr(qwen_asr.runtime, "CFG", {"language": "en"})
    seen = {}

    def transcribe(audio=None, context=None, language=None):
        seen.update(audio=audio, context=context, language=language)
        return [SimpleNamespace(language="English", text="  hello world  ")]

    model = SimpleNamespace(transcribe=transcribe)
    lang, text_ = qwen_asr.transcribe_qwen(
        model, np.zeros(1600, dtype=np.float32), context="some prompt"
    )
    assert lang == "English"
    assert text_ == "hello world"
    arr, sr = seen["audio"]
    assert sr == 16000
    assert arr.dtype == np.float32
    assert seen["context"] == "some prompt"
    assert seen["language"] == "English"


def test_transcribe_qwen_tolerates_missing_fields(monkeypatch):
    monkeypatch.setattr(qwen_asr.runtime, "CFG", {"language": ""})
    model = SimpleNamespace(
        transcribe=lambda **kw: [SimpleNamespace(language=None, text=None)]
    )
    lang, text_ = qwen_asr.transcribe_qwen(model, np.zeros(1600, dtype=np.float32))
    assert lang == ""
    assert text_ == ""
