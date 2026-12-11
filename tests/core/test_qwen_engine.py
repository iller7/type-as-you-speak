# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""The Qwen3-ASR engine module: config surface, package import contract,
device ladder, and the transcribe seam (one text blob per call)."""

import argparse
import errno
import os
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


# ---- cache + explicit download (the qwen twins of model_cache) ---------------
def _qwen_snapshot(tmp_path):
    model = tmp_path / "qwen-snapshot"
    model.mkdir()
    (model / "config.json").write_text("{}", encoding="utf-8")
    (model / "model-00001-of-00002.safetensors").write_bytes(b"synthetic weights")
    return model


def _write_config(tmp_path, text):
    d = tmp_path / "type-as-you-speak"
    d.mkdir(parents=True, exist_ok=True)
    (d / "config.toml").write_text(text, encoding="utf-8")
    return tmp_path


def test_repo_for_maps_sizes_case_insensitively_and_passes_through():
    assert qwen_asr.repo_for("0.6b") == "Qwen/Qwen3-ASR-0.6B"
    assert qwen_asr.repo_for("1.7B") == "Qwen/Qwen3-ASR-1.7B"
    assert qwen_asr.repo_for("  0.6b  ") == "Qwen/Qwen3-ASR-0.6B"
    assert qwen_asr.repo_for("me/my-variant") == "me/my-variant"


def test_cached_qwen_requires_config_and_weights(tmp_path, monkeypatch):
    import huggingface_hub

    good = _qwen_snapshot(tmp_path)
    monkeypatch.setattr(huggingface_hub, "snapshot_download", lambda *a, **k: str(good))
    assert qwen_asr.cached_qwen("0.6b") == good
    (good / "model-00001-of-00002.safetensors").unlink()
    assert qwen_asr.cached_qwen("0.6b") is None


def test_cached_qwen_absent_snapshot_is_none(tmp_path, monkeypatch):
    import huggingface_hub

    def missing(*a, **k):
        raise RuntimeError("local entry not found")

    monkeypatch.setattr(huggingface_hub, "snapshot_download", missing)
    assert qwen_asr.cached_qwen("0.6b") is None


def test_download_qwen_success_file_check_only_without_extra(
    tmp_path, monkeypatch, capsys
):
    import huggingface_hub

    snapshot = _qwen_snapshot(tmp_path)
    calls = {}

    def sd(repo, **kw):
        calls.update({"repo": repo, **kw})
        return str(snapshot)

    monkeypatch.setattr(huggingface_hub, "snapshot_download", sd)
    monkeypatch.setitem(sys.modules, "qwen_asr", None)  # no [qwen] extra
    assert qwen_asr.download_qwen("0.6b") == 0
    assert calls["repo"] == "Qwen/Qwen3-ASR-0.6B"
    assert calls.get("force_download") is False
    out = capsys.readouterr().out
    assert "validated for offline use" in out
    assert "file check only" in out


def test_download_qwen_runs_full_validation_when_extra_present(monkeypatch, tmp_path):
    import huggingface_hub

    snapshot = _qwen_snapshot(tmp_path)
    monkeypatch.setattr(
        huggingface_hub, "snapshot_download", lambda *a, **k: str(snapshot)
    )
    record = {}
    fake_qwen(monkeypatch, record)
    fake_torch(monkeypatch, cuda_available=False)
    assert qwen_asr.download_qwen("1.7b") == 0
    repo, kwargs = record["from_pretrained"]
    assert repo == str(snapshot)  # the downloaded files, validated offline
    assert kwargs["local_files_only"] is True
    assert kwargs["device_map"] == "cpu"


def test_download_qwen_corrupt_weights_is_validation_error(monkeypatch, tmp_path):
    import huggingface_hub

    snapshot = _qwen_snapshot(tmp_path)
    monkeypatch.setattr(
        huggingface_hub, "snapshot_download", lambda *a, **k: str(snapshot)
    )

    class Model:
        @staticmethod
        def from_pretrained(repo, **kwargs):
            raise RuntimeError("corrupt weights")

    fake = types.ModuleType("qwen_asr")
    fake.Qwen3ASRModel = Model
    monkeypatch.setitem(sys.modules, "qwen_asr", fake)
    fake_torch(monkeypatch, cuda_available=False)
    assert qwen_asr.download_qwen("0.6b") == 4


def test_download_qwen_missing_weights_is_validation_error(monkeypatch, tmp_path):
    import huggingface_hub

    snapshot = tmp_path / "partial"
    snapshot.mkdir()
    (snapshot / "config.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(
        huggingface_hub, "snapshot_download", lambda *a, **k: str(snapshot)
    )
    assert qwen_asr.download_qwen("0.6b") == 4


def test_download_qwen_disk_full_maps_to_code_2(tmp_path, monkeypatch, capsys):
    import huggingface_hub

    def full(*a, **k):
        raise OSError(errno.ENOSPC, "no space left")

    monkeypatch.setattr(huggingface_hub, "snapshot_download", full)
    assert qwen_asr.download_qwen("0.6b") == 2
    assert "disk space" in capsys.readouterr().err


def test_download_qwen_unavailable_maps_to_code_3(monkeypatch, tmp_path):
    import huggingface_hub

    def gone(*a, **k):
        error = RuntimeError("404")
        error.response = SimpleNamespace(status_code=404)
        raise error

    monkeypatch.setattr(huggingface_hub, "snapshot_download", gone)
    assert qwen_asr.download_qwen("0.6b") == 3


def test_cmd_download_dispatches_by_engine(tmp_path, monkeypatch):
    _clear_env(monkeypatch, tmp_path)
    _write_config(tmp_path, 'engine = "qwen"\nqwen_model = "1.7b"\n')
    from type_as_you_speak import setup

    calls = {}
    monkeypatch.setattr(
        qwen_asr,
        "download_qwen",
        lambda name, force=False: calls.update(name=name, force=force) or 0,
    )
    assert (
        setup.cmd_download(argparse.Namespace(model=None, engine=None, force=False))
        == 0
    )
    assert calls == {"name": "1.7b", "force": False}
    setup.cmd_download(argparse.Namespace(model="0.6b", engine="qwen", force=True))
    assert calls == {"name": "0.6b", "force": True}

    # whisper (the default) still goes through the faster-whisper path
    import type_as_you_speak.model_cache as mc

    _write_config(tmp_path, 'engine = "whisper"\nmodel_name = "small.en"\n')
    monkeypatch.setattr(
        mc,
        "download_command",
        lambda model, force=False: calls.update(model=model) or 0,
    )
    assert (
        setup.cmd_download(argparse.Namespace(model=None, engine=None, force=False))
        == 0
    )
    assert calls["model"] == "small.en"


def test_cmd_models_lists_both_engines_with_the_active_one_first(
    tmp_path, monkeypatch, capsys
):
    _clear_env(monkeypatch, tmp_path)
    _write_config(tmp_path, 'engine = "qwen"\nqwen_model = "1.7b"\n')
    from type_as_you_speak import setup

    setup.cmd_models(None)
    out = capsys.readouterr().out
    assert "Current engine: qwen (model: 1.7b)" in out
    assert "0.6b" in out and "1.7b" in out
    assert out.count("* (current)") == 1  # only the active engine's model
    assert "small.en" in out  # the other engine is listed too
    assert "other engine (Whisper" in out

    _write_config(tmp_path, 'engine = "whisper"\nmodel_name = "small.en"\n')
    capsys.readouterr()
    setup.cmd_models(None)
    out = capsys.readouterr().out
    assert "Current engine: whisper (model: small.en)" in out
    assert "other engine (Qwen3-ASR" in out


def test_start_model_override_maps_to_qwen_env_when_engine_is_qwen(
    tmp_path, monkeypatch
):
    _clear_env(monkeypatch, tmp_path)
    _write_config(tmp_path, 'engine = "qwen"\nqwen_model = "0.6b"\n')
    from type_as_you_speak import lifecycle, offline

    seen = {}

    def fake_main():
        seen["env"] = {
            k: os.environ.get(k) for k in ("DICTATE_MODEL", "DICTATE_QWEN_MODEL")
        }
        return 0

    fake = SimpleNamespace(main=fake_main, CFG={"strict_offline": True})
    import type_as_you_speak

    monkeypatch.setitem(sys.modules, "type_as_you_speak.engine", fake)
    # The package attribute wins for `from . import engine` once the real
    # module has been imported (as in the full suite) — patch both.
    monkeypatch.setattr(type_as_you_speak, "engine", fake, raising=False)
    monkeypatch.setattr(offline, "enforce", lambda: None)
    monkeypatch.setattr(lifecycle.system, "_prepare_env", lambda: None)
    monkeypatch.setattr(lifecycle.system, "_bounded_log", lambda *a, **k: None)
    monkeypatch.setattr(lifecycle.system, "_log_line", lambda *a, **k: None)
    monkeypatch.setattr(lifecycle.system, "_duck_restore_stale", lambda: None)
    monkeypatch.setattr(lifecycle.system, "_duck_on", lambda pid: None)
    monkeypatch.setattr(lifecycle.system, "_remove_pid", lambda pid: True)
    monkeypatch.setattr(lifecycle.system, "_duck_off", lambda: None)
    monkeypatch.setattr(lifecycle.system, "_state_dir", lambda: tmp_path)
    # cmd_start writes the override into the REAL process env. Restore the
    # pre-test state directly: monkeypatch.delenv would capture these values
    # and put them BACK on undo(), leaking into every later test.
    saved = {
        k: os.environ.pop(k, None) for k in ("DICTATE_MODEL", "DICTATE_QWEN_MODEL")
    }

    def run(model):
        try:
            return lifecycle.cmd_start(SimpleNamespace(model=model, json=False))
        finally:
            for k, v in saved.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v

    assert run("1.7b") == 0
    assert seen["env"]["DICTATE_QWEN_MODEL"] == "1.7b"
    assert seen["env"]["DICTATE_MODEL"] is None

    # whisper keeps the old mapping
    _write_config(tmp_path, 'engine = "whisper"\nmodel_name = "small.en"\n')
    seen.clear()
    assert run("medium.en") == 0
    assert seen["env"]["DICTATE_MODEL"] == "medium.en"
    assert seen["env"]["DICTATE_QWEN_MODEL"] is None


def test_status_dict_reports_engine_and_qwen_model(tmp_path, monkeypatch):
    _clear_env(monkeypatch, tmp_path)
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    from type_as_you_speak import status

    st = status._status_dict()
    assert st["engine"] == "whisper"
    assert st["model"] == "small.en"

    _write_config(tmp_path, 'engine = "qwen"\nqwen_model = "1.7b"\n')
    # In a fresh `tays status` process, runtime.CFG == load_config() — mirror that.
    monkeypatch.setattr(qwen_asr.runtime, "CFG", {"qwen_model": "1.7b"})
    st = status._status_dict()
    assert st["engine"] == "qwen"
    assert st["model"] == "qwen3-asr-1.7b"
