# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""The Cohere Transcribe engine module: config surface, the package import
contract, device ladder, the word-timestamp adapter (the aligner's chunks
normalised to the session's word shape), the cache/download twins (with the
file-set contract that keeps the repo's test fixtures out of the journey
and the fp8 scales from passing the weight check), the registry seam, the
engine-aware status label, the shared tools directory (#288), and the
startup failure path — all hermetic (fake torch/transformers/hub via
sys.modules; no real model, no network)."""

import os
import subprocess
import sys
import types
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from type_as_you_speak import cohere_asr, config, engines, granite_asr, session_log

NANO_REPO = "CohereLabs/cohere-transcribe-2.0-nano"
TWO_REPO = "CohereLabs/cohere-transcribe-2.0"


def _clear_env(monkeypatch, tmp_path):
    for name in config._ENV_MAP:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))


@pytest.fixture(autouse=True)
def fake_torchaudio(monkeypatch):
    """The shared chain's package contract imports torchaudio (the alignment
    heads' forced_align lives in it; the tools directory serves all three
    torch-chain engines); the heavy packages are faked per-test via
    sys.modules, so this one gets a standing stub."""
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


# The word chunks the processor's aligner actually yields (verified against
# the installed transformers 5.27.1 processor, 2026-12-27): one dict per
# timed word, timestamp a (start, end) pair in seconds. Words without a CTC
# label (punctuation-only pieces) never appear.
SAMPLE_CHUNKS = [
    {"text": "The", "timestamp": (0.0, 0.2)},
    {"text": "weather.", "timestamp": (0.2, 0.5)},
]


def fake_transformers(monkeypatch, record, load_error=None):
    """A stand-in transformers package: records every call the engine makes
    (from_pretrained kwargs, apply_transcription_request, inputs.to,
    generate, decode, align_word_timestamps) so the adapter seam is checked
    as a call chain. generate yields the gate-verified shape (.sequences +
    .alignment_logits from return_alignment_logits=True); the aligner
    yields the processor's list-of-dicts shape."""
    fake = types.ModuleType("transformers")

    class _Inputs:
        """Stands in for a BatchFeature: .to() records, attribute access
        feeds the adapter (audio_chunk_index/attention_mask), and **
        unpacking feeds model.generate(**inputs) like the real mapping
        does."""

        def __init__(self):
            self._data = {"input_features": "feature-sentinel"}
            self.audio_chunk_index = [(0, None)]
            self.attention_mask = "mask-sentinel"

        def to(self, device, dtype=None):
            record["inputs_to"] = (device, dtype)
            return self

        def keys(self):
            return self._data.keys()

        def __getitem__(self, key):
            return self._data[key]

    class _Processor:
        # No device parameter on purpose: the engine must NOT pass device=
        # (feature extraction runs on CPU, inputs.to() moves everything
        # after — the parakeet lesson, #288). A device kwarg fails this
        # fake with a TypeError at the call site.
        def apply_transcription_request(
            self, audio_list, language=None, transcript_mode="verbatim"
        ):
            record["request"] = (audio_list, language, transcript_mode)
            return _Inputs()

        def decode(self, sequences, skip_special_tokens=True, audio_chunk_index=None):
            record["decode"] = (sequences, skip_special_tokens, audio_chunk_index)
            return ["the weather."]

        def align_word_timestamps(
            self,
            transcriptions,
            alignment_logits,
            attention_mask,
            language=None,
            audio_chunk_index=None,
        ):
            record["align"] = (
                transcriptions,
                alignment_logits,
                attention_mask,
                language,
                audio_chunk_index,
            )
            return [
                {
                    "text": "the weather.",
                    "chunks": list(SAMPLE_CHUNKS),
                    "unaligned_words": [],
                    "alignment_error": None,
                }
            ]

    class AutoProcessor:
        @staticmethod
        def from_pretrained(repo, **kwargs):
            record["processor"] = (repo, kwargs)
            return _Processor()

    class AutoTokenizer:
        """The engine's processor wrapper loads the CTC head's own
        vocabulary from the alignment_tokenizer/ subfolder and passes it
        in — transformers 5.27.1's subfolder resolution would otherwise
        fall back to the root tokenizer (wrong vocab, corrupt timestamps)."""

        @staticmethod
        def from_pretrained(path, **kwargs):
            record["align_tokenizer"] = (path, kwargs)
            return "alignment-tokenizer-sentinel"

    class _Output:
        sequences = "outputs-sentinel"
        alignment_logits = "logits-sentinel"

    class _Model:
        device = "cuda:0"
        dtype = "bfloat16"

        def eval(self):
            record["eval"] = True

        def generate(self, **kwargs):
            record["generated"] = kwargs
            return _Output()

    class AutoModelForSpeechSeq2Seq:
        @staticmethod
        def from_pretrained(repo, **kwargs):
            record["model"] = (repo, kwargs)
            if load_error is not None:
                raise load_error
            return _Model()

    fake.AutoProcessor = AutoProcessor
    fake.AutoTokenizer = AutoTokenizer
    fake.AutoModelForSpeechSeq2Seq = AutoModelForSpeechSeq2Seq
    monkeypatch.setitem(sys.modules, "transformers", fake)
    return fake


def fake_hub(monkeypatch, tmp_path, download=None):
    """A stand-in huggingface_hub: snapshot_download is the test's callable
    (recording its kwargs); constants.HF_HUB_CACHE points at tmp so
    model_cache.cache_root() works. The default download lays down just the
    alignment_tokenizer/ subfolder — enough for the engine's explicit
    alignment-tokenizer load, without the weight files the cache twins
    check for."""
    hub = types.ModuleType("huggingface_hub")
    hub.constants = SimpleNamespace(HF_HUB_CACHE=str(tmp_path))

    def default_download(repo, **kwargs):
        _alignment_subdir(tmp_path)
        return tmp_path

    hub.snapshot_download = download or default_download
    monkeypatch.setitem(sys.modules, "huggingface_hub", hub)
    return hub


@pytest.fixture(autouse=True)
def standing_hub(monkeypatch, tmp_path):
    """Every build resolves the alignment_tokenizer/ subfolder through
    snapshot_download; the cache/download tests replace this with a
    recording one."""
    fake_hub(monkeypatch, tmp_path)


def _cohere_files(directory: Path) -> None:
    (directory / "config.json").write_text("{}")
    (directory / "model.safetensors").write_bytes(b"\x00" * 8)
    _alignment_subdir(directory)


def _alignment_subdir(directory: Path) -> None:
    (directory / "alignment_tokenizer").mkdir(exist_ok=True)


def _cfg(monkeypatch, **overrides):
    cfg = {"cohere_model": "2.0-nano", "device": "auto", "strict_offline": True}
    cfg.update(overrides)
    monkeypatch.setattr(cohere_asr.runtime, "CFG", cfg)
    monkeypatch.setattr(cohere_asr.runtime, "RUNTIME", {})
    monkeypatch.setattr(session_log, "log", lambda msg: None)


# ---- config surface -----------------------------------------------------------


def test_default_engine_is_whisper_with_the_cohere_model(tmp_path, monkeypatch):
    _clear_env(monkeypatch, tmp_path)
    cfg = config.load_config()
    assert cfg["engine"] == "whisper"
    assert cfg["cohere_model"] == "2.0-nano"


def test_cohere_env_overrides(tmp_path, monkeypatch):
    _clear_env(monkeypatch, tmp_path)
    monkeypatch.setenv("DICTATE_ENGINE", "cohere")
    monkeypatch.setenv("DICTATE_COHERE_MODEL", "me/my-variant")
    cfg = config.load_config()
    assert cfg["engine"] == "cohere"
    assert cfg["cohere_model"] == "me/my-variant"


def test_cohere_validates_without_the_extra(tmp_path, monkeypatch):
    # engine = "cohere" must never fall back to whisper just because the
    # [cohere] extra — or even the engine module — is absent.
    _clear_env(monkeypatch, tmp_path)
    monkeypatch.setenv("DICTATE_ENGINE", "COHERE")
    assert config.load_config()["engine"] == "cohere"


# ---- repo mapping + labels ------------------------------------------------------


def test_cohere_sizes_are_the_two_official_models():
    assert cohere_asr.COHERE_MODELS == {"2.0-nano": NANO_REPO, "2.0": TWO_REPO}


def test_repo_id_short_case_and_full(monkeypatch):
    monkeypatch.setattr(cohere_asr.runtime, "CFG", {"cohere_model": "2.0-nano"})
    assert cohere_asr.repo_id() == NANO_REPO
    monkeypatch.setattr(cohere_asr.runtime, "CFG", {"cohere_model": "2.0-NANO"})
    assert cohere_asr.repo_id() == NANO_REPO
    monkeypatch.setattr(cohere_asr.runtime, "CFG", {"cohere_model": "2.0"})
    assert cohere_asr.repo_id() == TWO_REPO
    monkeypatch.setattr(cohere_asr.runtime, "CFG", {"cohere_model": "me/x"})
    assert cohere_asr.repo_id() == "me/x"


def test_model_label():
    assert (
        cohere_asr.model_label({"cohere_model": "2.0-nano"})
        == "cohere-transcribe-2.0-nano"
    )
    assert cohere_asr.model_label({"cohere_model": "2.0"}) == "cohere-transcribe-2.0"
    assert cohere_asr.model_label({"cohere_model": "me/x"}) == "cohere"


# ---- package import contract ----------------------------------------------------


def test_missing_extra_gives_install_hint(monkeypatch):
    monkeypatch.setitem(sys.modules, "torch", None)  # import -> ImportError
    with pytest.raises(RuntimeError, match=r"pip install tays\[cohere\]"):
        cohere_asr.build_cohere_model()


def test_missing_transformers_gives_install_hint(monkeypatch):
    fake_torch(monkeypatch)
    monkeypatch.setitem(sys.modules, "transformers", None)
    with pytest.raises(RuntimeError, match=r"pip install tays\[cohere\]"):
        cohere_asr.build_cohere_model()


def test_missing_deps_reports_without_importing(monkeypatch):
    """The settings window calls this on every engine switch (the
    Install-tools button): it must never raise, never import the heavy
    packages (find_spec only), and only ever name the shared chain's
    deps — torchaudio included even though the decode itself needs only
    transformers (the alignment heads' forced_align lives in torchaudio,
    and the tools directory serves the other engines too)."""
    import importlib.util

    seen = []

    def fake_find_spec(name, package=None):
        seen.append(name)
        return None if name == "torch" else object()

    monkeypatch.setattr(importlib.util, "find_spec", fake_find_spec)
    assert cohere_asr.missing_deps() == ["torch"]
    assert seen == ["torch", "transformers", "torchaudio"]

    def raising_find_spec(name, package=None):
        raise ValueError("no finder")

    monkeypatch.setattr(importlib.util, "find_spec", raising_find_spec)
    assert cohere_asr.missing_deps() == ["torch", "transformers", "torchaudio"]


def test_cpu_torch_build_reads_the_metadata_label(monkeypatch):
    import importlib.metadata

    monkeypatch.setattr(importlib.metadata, "version", lambda name: "2.15.0+cpu")
    assert cohere_asr.cpu_torch_build() is True
    monkeypatch.setattr(importlib.metadata, "version", lambda name: "2.15.0")
    assert cohere_asr.cpu_torch_build() is False

    def missing(name):
        raise importlib.metadata.PackageNotFoundError(name)

    monkeypatch.setattr(importlib.metadata, "version", missing)
    assert cohere_asr.cpu_torch_build() is False


# ---- device ladder + strict-offline cache check ---------------------------------


def test_build_auto_uses_gpu_bfloat16(monkeypatch):
    fake_torch(monkeypatch, cuda_available=True)
    record = {}
    fake_transformers(monkeypatch, record)
    _cfg(monkeypatch)
    bundle = cohere_asr.build_cohere_model()
    assert record["processor"][0] == NANO_REPO
    assert record["processor"][1]["local_files_only"] is True
    # The alignment tokenizer is loaded explicitly from the snapshot's
    # subfolder and injected — transformers 5.27.1's subfolder resolution
    # would otherwise fall back to the root tokenizer (spike 2026-12-27).
    assert record["align_tokenizer"][0].endswith("alignment_tokenizer")
    assert record["align_tokenizer"][1] == {"local_files_only": True}
    assert (
        record["processor"][1]["alignment_tokenizer"] == "alignment-tokenizer-sentinel"
    )
    assert record["model"] == (
        NANO_REPO,
        {"device_map": "cuda:0", "dtype": "bfloat16", "local_files_only": True},
    )
    assert record["eval"] is True
    assert isinstance(bundle, cohere_asr.CohereModel)
    assert bundle.model is not None
    assert cohere_asr.runtime.RUNTIME == {
        "model": "cohere-transcribe-2.0-nano",
        "device": "cuda",
    }


def test_build_auto_falls_back_to_cpu(monkeypatch):
    fake_torch(monkeypatch, cuda_available=False)
    record = {}
    fake_transformers(monkeypatch, record)
    _cfg(monkeypatch)
    cohere_asr.build_cohere_model()
    assert record["model"][1]["device_map"] == "cpu"
    assert record["model"][1]["dtype"] == "float32"
    assert cohere_asr.runtime.RUNTIME["device"] == "cpu"


def test_build_cpu_forces_cpu(monkeypatch):
    fake_torch(monkeypatch, cuda_available=True)
    record = {}
    fake_transformers(monkeypatch, record)
    _cfg(monkeypatch, device="cpu")
    cohere_asr.build_cohere_model()
    assert record["model"][1]["device_map"] == "cpu"
    assert record["model"][1]["dtype"] == "float32"
    assert cohere_asr.runtime.RUNTIME == {
        "model": "cohere-transcribe-2.0-nano",
        "device": "cpu",
    }


def test_build_forced_cuda_fails_clearly(monkeypatch):
    fake_torch(monkeypatch, cuda_available=False)
    record = {}
    fake_transformers(monkeypatch, record)
    _cfg(monkeypatch, device="cuda")
    with pytest.raises(RuntimeError) as excinfo:
        cohere_asr.build_cohere_model()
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
        cohere_asr.build_cohere_model()
    text = str(excinfo.value)
    assert "(RuntimeError)" in text  # the bar stays type-only
    assert "CUDA out of memory" not in text  # ...and carries no payload
    assert any("GPU failure: insufficient memory" in line for line in lines)
    assert "private-sentinel" not in str(lines + term + [text])


def test_cohere_load_forces_hub_kernels_off(monkeypatch):
    """The hub-kernels integration resolves fused kernels from the Hub at
    load time (local_files_only does not cover the trust check) — a network
    call strict-offline sessions seccomp-block. Both load paths force the
    official opt-out regardless of the parent environment (granite's
    root-cause, #274 walk)."""
    fake_torch(monkeypatch)
    record = {}
    fake_transformers(monkeypatch, record)
    _cfg(monkeypatch, device="cpu")
    monkeypatch.setenv("USE_HUB_KERNELS", "YES")
    cohere_asr.build_cohere_model()
    assert os.environ["USE_HUB_KERNELS"] == "NO"


def test_build_strict_offline_not_cached(monkeypatch):
    fake_torch(monkeypatch)
    record = {}
    # The wrapped cause is what the strict-offline check matches.
    fake_transformers(
        monkeypatch,
        record,
        load_error=LocalEntryNotFoundError("not in cache"),
    )
    _cfg(monkeypatch, device="cpu")
    with pytest.raises(cohere_asr.CohereNotCachedError) as excinfo:
        cohere_asr.build_cohere_model()
    assert "tays download --engine cohere" in str(excinfo.value)


def test_wrapped_cache_miss_is_not_misreported_as_gpu_failure(monkeypatch):
    fake_torch(monkeypatch, cuda_available=True)
    record = {}

    class _Wrapped(Exception):
        def __init__(self):
            super().__init__("hub miss")
            self.__cause__ = LocalEntryNotFoundError("not in cache")

    fake_transformers(monkeypatch, record, load_error=_Wrapped())
    _cfg(monkeypatch, device="auto")
    with pytest.raises(cohere_asr.CohereNotCachedError):
        cohere_asr.build_cohere_model()
    assert cohere_asr.runtime.RUNTIME.get("device") != "cpu"  # never fell back


def test_build_non_offline_error_not_wrapped(monkeypatch):
    fake_torch(monkeypatch)
    record = {}
    fake_transformers(monkeypatch, record, load_error=ValueError("real failure"))
    _cfg(monkeypatch, device="cpu", strict_offline=False)
    with pytest.raises(ValueError):
        cohere_asr.build_cohere_model()


def test_build_without_alignment_subfolder_fails_clearly(monkeypatch, tmp_path):
    """A repo without the CTC head's vocabulary subfolder must not load:
    transformers 5.27.1's deprecated fallback would silently swap the root
    tokenizer in and corrupt every word timestamp (spike 2026-12-27)."""
    fake_torch(monkeypatch)
    record = {}
    fake_transformers(monkeypatch, record)
    (tmp_path / "config.json").write_text("{}")
    (tmp_path / "model.safetensors").write_bytes(b"\x00" * 8)
    fake_hub(monkeypatch, tmp_path, download=lambda *a, **kw: tmp_path)
    _cfg(monkeypatch, device="cpu")
    with pytest.raises(cohere_asr.ModelValidationError, match="alignment_tokenizer"):
        cohere_asr.build_cohere_model()
    assert "processor" not in record  # failed before any processor load


# ---- the word-timestamp adapter ---------------------------------------------------


def test_transcribe_words_is_one_call_and_ignores_the_prompt(monkeypatch):
    fake_torch(monkeypatch)
    record = {}
    fake_transformers(monkeypatch, record)
    _cfg(monkeypatch)
    model = cohere_asr.build_cohere_model()
    words = cohere_asr.transcribe_words(
        model, np.zeros(1600, dtype=np.float32), prompt="ignored tail"
    )
    # The gate-verified call chain (#690, transformers 5.27.1):
    # apply_transcription_request -> inputs.to ->
    # generate(return_alignment_logits=True) -> decode(audio_chunk_index)
    # -> align_word_timestamps.
    audio_list, language, mode = record["request"]
    assert len(audio_list) == 1
    assert audio_list[0].shape == (1600,)
    assert language is None  # "auto": the model detects (the config default)
    assert mode == "verbatim"  # the engine's committed decision (#690)
    assert record["inputs_to"] == ("cuda:0", "bfloat16")
    assert record["generated"]["return_alignment_logits"] is True
    assert record["decode"] == ("outputs-sentinel", True, [(0, None)])
    assert record["align"][3] is None  # the aligner sees language=None too
    # The aligner's list-of-dicts normalises to the single audio's words;
    # the prompt is ignored (the model documents no prompt API).
    assert [(w.word, w.start, w.end) for w in words] == [
        ("The", 0.0, 0.2),
        ("weather.", 0.2, 0.5),
    ]


def test_transcribe_words_passes_a_supported_language(monkeypatch):
    """A configured cohere_language the model accepts is passed through to
    both the request and the aligner (the settings matrix only offers
    these codes; passing them avoids auto-detect's short-clip caveat)."""
    fake_torch(monkeypatch)
    record = {}
    fake_transformers(monkeypatch, record)
    _cfg(monkeypatch)
    monkeypatch.setattr(cohere_asr.runtime, "COHERE_LANG", "fr")
    model = cohere_asr.build_cohere_model()
    cohere_asr.transcribe_words(model, np.zeros(1600, dtype=np.float32))
    assert record["request"][1] == "fr"
    assert record["align"][3] == "fr"


def test_transcribe_words_unsupported_language_degrades_to_detect(monkeypatch):
    """An off-matrix code in the config degrades to detection with a log
    line — a hint is an optimisation, never a reason to fail a session."""
    fake_torch(monkeypatch)
    record = {}
    fake_transformers(monkeypatch, record)
    _cfg(monkeypatch)
    logged = []
    monkeypatch.setattr(session_log, "log", lambda msg: logged.append(msg))
    monkeypatch.setattr(cohere_asr.runtime, "COHERE_LANG", "xx")
    model = cohere_asr.build_cohere_model()
    cohere_asr.transcribe_words(model, np.zeros(1600, dtype=np.float32))
    assert record["request"][1] is None
    assert record["align"][3] is None
    assert any("xx" in line for line in logged)


def test_transcribe_words_empty_chunks_return_empty(monkeypatch):
    # Silence decodes to no text and no words: the round loop holds an
    # empty answer, never a crash.
    fake_torch(monkeypatch)
    record = {}
    fake_transformers(monkeypatch, record)
    _cfg(monkeypatch)
    model = cohere_asr.build_cohere_model()

    def silent_align(*args, **kwargs):
        return [
            {
                "text": "",
                "chunks": [],
                "unaligned_words": [],
                "alignment_error": None,
            }
        ]

    model.processor.align_word_timestamps = silent_align
    assert cohere_asr.transcribe_words(model, np.zeros(1600, dtype=np.float32)) == []


def test_transcribe_words_tolerates_an_alignment_error(monkeypatch):
    # The aligner keeps the CTC times and reports what went wrong (an
    # infeasible boundary placement, a text running past the audio): the
    # words still carry their times, the error is not the session's.
    fake_torch(monkeypatch)
    record = {}
    fake_transformers(monkeypatch, record)
    _cfg(monkeypatch)
    model = cohere_asr.build_cohere_model()

    def erroring_align(*args, **kwargs):
        return [
            {
                "text": "The weather.",
                "chunks": [{"text": "The", "timestamp": (0.0, 0.2)}],
                "unaligned_words": [{"text": "weather.", "index": 1}],
                "alignment_error": "The last 1 words of the text could not be aligned.",
            }
        ]

    model.processor.align_word_timestamps = erroring_align
    words = cohere_asr.transcribe_words(model, np.zeros(1600, dtype=np.float32))
    assert [(w.word, w.start, w.end) for w in words] == [("The", 0.0, 0.2)]


def test_warmup_is_one_zero_decode(monkeypatch):
    fake_torch(monkeypatch)
    record = {}
    fake_transformers(monkeypatch, record)
    _cfg(monkeypatch)
    model = cohere_asr.build_cohere_model()
    cohere_asr.warmup_cohere(model)
    audio = record["request"][0][0]
    assert audio.size == cohere_asr.runtime.SR
    assert not audio.any()


# ---- cache + download twins ------------------------------------------------------


def test_has_cohere_files(tmp_path):
    assert not cohere_asr._has_cohere_files(tmp_path)
    _cohere_files(tmp_path)
    assert cohere_asr._has_cohere_files(tmp_path)
    (tmp_path / "config.json").write_text("{broken")
    assert not cohere_asr._has_cohere_files(tmp_path)


def test_has_cohere_files_fp8_scales_alone_is_not_the_weights(tmp_path):
    # Stricter than the parakeet twin's any-safetensors check: the repo
    # also carries a small fp8_scales.safetensors, and a snapshot holding
    # only it must never read as ready (#690).
    (tmp_path / "config.json").write_text("{}")
    (tmp_path / "fp8_scales.safetensors").write_bytes(b"\x00" * 8)
    assert not cohere_asr._has_cohere_files(tmp_path)
    _cohere_files(tmp_path)
    assert cohere_asr._has_cohere_files(tmp_path)


def test_cached_cohere_reports_the_snapshot(monkeypatch, tmp_path):
    seen = []

    def download(repo, **kwargs):
        seen.append((repo, kwargs))
        _cohere_files(tmp_path)
        return tmp_path

    fake_hub(monkeypatch, tmp_path, download=download)
    directory = cohere_asr.cached_cohere("2.0-nano")
    assert directory == tmp_path
    # The same file set as the download twin: configs + tokenizers + chat
    # template + safetensors; the repo's tests/ fixtures stay out.
    assert seen[0][1]["allow_patterns"] == cohere_asr.COHERE_FILES
    assert seen[0][1]["ignore_patterns"] == cohere_asr.COHERE_IGNORE
    assert seen[0][1]["local_files_only"] is True


def test_cached_cohere_none_without_files(monkeypatch, tmp_path):
    fake_hub(monkeypatch, tmp_path)
    assert cohere_asr.cached_cohere("2.0-nano") is None


def test_cached_cohere_none_on_error(monkeypatch, tmp_path):
    def boom(*a, **kw):
        raise OSError("no network")

    fake_hub(monkeypatch, tmp_path, download=boom)
    assert cohere_asr.cached_cohere("2.0-nano") is None


def test_download_success_validates(monkeypatch, tmp_path, capsys):
    seen = []

    def download(repo, **kwargs):
        seen.append((repo, kwargs))
        _cohere_files(tmp_path)
        return tmp_path

    fake_hub(monkeypatch, tmp_path, download=download)
    fake_torch(monkeypatch)
    record = {}
    fake_transformers(monkeypatch, record)
    _cfg(monkeypatch)
    assert cohere_asr.download_cohere("2.0-nano") == 0
    out = capsys.readouterr().out
    assert cohere_asr.VALIDATED_MESSAGE in out
    assert seen[0][1]["allow_patterns"] == cohere_asr.COHERE_FILES
    assert record["model"][1]["device_map"] == "cpu"


def test_download_disk_full(monkeypatch, tmp_path, capsys):
    def full(*a, **kw):
        raise OSError(28, "No space left on device")

    fake_hub(monkeypatch, tmp_path, download=full)
    assert cohere_asr.download_cohere("2.0-nano") == 2
    err = capsys.readouterr().err
    assert "disk space" in err
    assert "No space left" not in err  # the payload is never echoed


def test_download_unavailable(monkeypatch, tmp_path, capsys):
    class _Response:
        status_code = 404

    def gone(*a, **kw):
        error = OSError("unavailable")
        error.response = _Response()
        raise error

    fake_hub(monkeypatch, tmp_path, download=gone)
    assert cohere_asr.download_cohere("2.0-nano") == 3


def test_download_files_missing_is_validation(monkeypatch, tmp_path, capsys):
    fake_hub(monkeypatch, tmp_path)  # snapshot dir without model files
    assert cohere_asr.download_cohere("2.0-nano") == 4


def test_download_validation_failure_names_its_cause(monkeypatch, tmp_path, capsys):
    def download(repo, **kwargs):
        _cohere_files(tmp_path)
        return tmp_path

    fake_hub(monkeypatch, tmp_path, download=download)
    fake_torch(monkeypatch)
    record = {}

    fake_transformers(monkeypatch, record)
    fake = sys.modules["transformers"]

    class AutoModelForSpeechSeq2Seq:
        @staticmethod
        def from_pretrained(repo, **kwargs):
            raise ValueError("corrupt weights")

    fake.AutoModelForSpeechSeq2Seq = AutoModelForSpeechSeq2Seq
    _cfg(monkeypatch)
    assert cohere_asr.download_cohere("2.0-nano") == 4
    err = capsys.readouterr().err
    assert "ValueError" in err  # the cause's class name
    assert "corrupt weights" not in err  # never its message


def test_download_without_extra_is_file_check_only(monkeypatch, tmp_path, capsys):
    def download(repo, **kwargs):
        _cohere_files(tmp_path)
        return tmp_path

    fake_hub(monkeypatch, tmp_path, download=download)
    monkeypatch.setitem(sys.modules, "torch", None)  # no [cohere] extra
    assert cohere_asr.download_cohere("2.0-nano") == 5
    out = capsys.readouterr().out
    assert "file check only" in out


def test_corrupt_config_is_never_ready(tmp_path, capsys, monkeypatch):
    (tmp_path / "config.json").write_text("[]")  # a list, not an object
    (tmp_path / "model.safetensors").write_bytes(b"\x00" * 8)

    def download(repo, **kwargs):
        return tmp_path

    fake_hub(monkeypatch, tmp_path, download=download)
    assert cohere_asr.download_cohere("2.0-nano") == 4


# ---- registry seam ---------------------------------------------------------------


def test_registry_declares_cohere_without_importing_it():
    # A fresh interpreter: the name is valid for config validation without
    # importing the engine module (which would pull the extra's hints).
    src = Path(__file__).resolve().parents[2] / "src"
    code = (
        "import sys"
        "; from type_as_you_speak import engines"
        "; assert 'cohere' in engines.names()"
        "; assert 'type_as_you_speak.cohere_asr' not in sys.modules"
    )
    env = {**os.environ, "PYTHONPATH": str(src)}
    subprocess.run(
        [sys.executable, "-c", code], check=True, capture_output=True, env=env
    )


def test_registry_get_resolves_a_lazy_engine_in_a_fresh_interpreter():
    src = Path(__file__).resolve().parents[2] / "src"
    code = (
        "from type_as_you_speak import engines"
        "; provider = engines.get('cohere')"
        "; assert provider.label() == 'Cohere Transcribe'"
        "; assert callable(provider.download)"
        "; assert provider.has_word_timestamps is True"
        "; assert provider.transcribe_words is not None"
    )
    env = {**os.environ, "PYTHONPATH": str(src)}
    subprocess.run(
        [sys.executable, "-c", code], check=True, capture_output=True, env=env
    )


def test_registry_get_returns_the_cohere_provider():
    provider = engines.get("cohere")
    assert provider.name == "cohere"
    assert provider.has_word_timestamps is True
    assert provider.label() == "Cohere Transcribe"
    assert provider.build is cohere_asr.build_cohere_model
    assert provider.transcribe_words is cohere_asr.transcribe_words
    assert provider.warmup is cohere_asr.warmup_cohere
    assert callable(provider.download)
    # No prompt API: the hotword-leak guard must not fire for this engine.
    assert provider.injects_hotwords is False
    # Blob-only field stays unset: the word round consumes transcribe_words.
    assert provider.transcribe is None


def test_registry_download_slot_uses_the_configured_model(monkeypatch, tmp_path):
    fake_hub(monkeypatch, tmp_path)
    _cohere_files(tmp_path)
    monkeypatch.setitem(sys.modules, "torch", None)  # file-check-only path
    monkeypatch.setattr(cohere_asr.runtime, "CFG", {"cohere_model": "2.0-nano"})
    assert engines.get("cohere").download() == 5


def test_registry_download_slot_prefers_the_explicit_model(monkeypatch):
    # `tays download MODEL` carries an explicit name across the registry
    # seam; it must win over the configured default — and None must fall
    # back to it.
    calls = []
    monkeypatch.setattr(
        cohere_asr,
        "download_cohere",
        lambda name, force=False: calls.append(name) or 0,
    )
    monkeypatch.setattr(cohere_asr.runtime, "CFG", {"cohere_model": "2.0-nano"})
    assert engines.get("cohere").download("2.0") == 0
    assert engines.get("cohere").download() == 0
    assert calls == ["2.0", "2.0-nano"]


# ---- shared tools directory (#288: one tools install serves all three) -----------


def test_shared_tools_dir_fresh_and_legacy(monkeypatch, tmp_path):
    from type_as_you_speak import model_cache, parakeet_asr

    monkeypatch.setattr(sys, "prefix", sys.base_prefix)
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    base = tmp_path / "type-as-you-speak"
    abi = sys.implementation.cache_tag
    # A fresh machine installs the shared chain under tools/.
    assert model_cache.native_tools_dir() == base / "tools" / abi
    # All three engines resolve the SAME directory — one install serves all.
    assert cohere_asr.native_tools_dir() == granite_asr.native_tools_dir()
    assert cohere_asr.native_tools_dir() == parakeet_asr.native_tools_dir()
    # A machine that installed the chain under the legacy granite/ name
    # keeps using it — the rename saves a multi-GB re-download.
    legacy = base / "granite" / abi
    legacy.mkdir(parents=True)
    assert model_cache.native_tools_dir() == legacy
    assert cohere_asr.native_tools_dir() == legacy


def test_shared_tools_dir_is_none_inside_a_venv(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "prefix", "/example/venv")
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    assert cohere_asr.native_tools_dir() is None
    assert cohere_asr.tools_hint().count("pip install") == 1


def test_tools_hint_native_route_points_at_the_button(monkeypatch, tmp_path):
    """#994: the native route no longer asks the user to install uv first —
    Install system tools provides what it needs, so the hint is the button."""
    monkeypatch.setattr(sys, "prefix", sys.base_prefix)
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    assert cohere_asr.tools_hint() == "Choose Install system tools in Settings."


def test_cohere_worker_finds_private_tools_without_running_site_hooks(
    monkeypatch, tmp_path
):
    import sys as _sys
    from type_as_you_speak import cohere_asr

    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("XDG_DATA_HOME", "relative")
    monkeypatch.setattr(_sys, "prefix", _sys.base_prefix)
    ambient = tmp_path / "site-packages"
    ambient.mkdir()
    (ambient / "torch.py").write_text("raise AssertionError('ambient torch')\n")
    monkeypatch.setattr(_sys, "path", [str(tmp_path / "pydeps"), str(ambient)])
    target = cohere_asr.native_tools_dir()
    assert target.is_relative_to(tmp_path / ".local" / "share")
    target.mkdir(parents=True)
    (target / "unsafe.pth").write_text("import sys; sys.path.clear()\n")
    for name in ("torch", "torchaudio", "transformers"):
        (target / f"{name}.py").write_text(
            # The engine's _packages subclasses AutoProcessor to inject the
            # alignment tokenizer, so the stub must be a class, not None.
            "AutoModelForSpeechSeq2Seq = None\n\n\nclass AutoProcessor:\n    pass\n"
        )
        # Evict from the real sys.modules (and every submodule): assigning
        # sys.modules a copy does not redirect the import system, which
        # reads the interpreter's internal dict. Without this, a real
        # torch/transformers imported earlier in the session shadows the
        # private fakes. monkeypatch restores each entry at teardown.
        for key in [k for k in _sys.modules if k == name or k.startswith(name + ".")]:
            monkeypatch.delitem(_sys.modules, key, raising=False)
    torch, _, _ = cohere_asr._packages()
    cohere_asr._packages()
    assert _sys.path == [str(tmp_path / "pydeps"), str(target), str(ambient)]
    assert _sys.path.count(str(target)) == 1
    assert Path(torch.__file__).parent == target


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
                "cohere_model": "2.0-nano",
                "engine": "cohere",
                "device": "auto",
                "strict_offline": True,
            },
            config_warnings=lambda: [],
            corrections_warnings=lambda: [],
        ),
    )
    st = cli._status_dict()
    assert st["engine"] == "cohere"
    assert st["model"] == "cohere-transcribe-2.0-nano"


def test_main_reports_missing_extra_and_exits_2(monkeypatch, capsys):
    from type_as_you_speak import engine

    monkeypatch.setattr(
        engine.runtime,
        "CFG",
        {**engine.runtime.CFG, "strict_offline": False, "engine": "cohere"},
    )
    # runtime.ENGINE is resolved at import (like the app does); patch it too.
    monkeypatch.setattr(engine.runtime, "ENGINE", "cohere")
    monkeypatch.setattr(engine.runtime, "RUNTIME", {})
    monkeypatch.setattr(engine.signal, "signal", lambda *a: None)
    monkeypatch.setattr(engine.state_files, "write_live_state", lambda: None)
    monkeypatch.setattr(engine.state_files, "clear_live_state", lambda: None)
    monkeypatch.setitem(sys.modules, "torch", None)  # no [cohere] extra
    monkeypatch.setattr(
        engine.audio, "AudioReader", lambda: pytest.fail("microphone opened")
    )
    assert engine.main() == 2
    assert "pip install tays[cohere]" in capsys.readouterr().err
