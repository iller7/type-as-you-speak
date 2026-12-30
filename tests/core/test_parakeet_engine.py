# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""The Parakeet TDT engine module: config surface, the package import
contract, device ladder, the token-joining adapter (the #274 recorded
design), the cache/download twins (with the file-set contract that keeps
the repo's other-runtime weights out of the journey), the registry seam,
the engine-aware status label, the shared tools directory (#288), and the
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

from type_as_you_speak import config, engines, granite_asr, parakeet_asr, session_log

REPO = "nvidia/parakeet-tdt-0.6b-v3"


def _clear_env(monkeypatch, tmp_path):
    for name in config._ENV_MAP:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))


@pytest.fixture(autouse=True)
def fake_torchaudio(monkeypatch):
    """The shared chain's package contract imports torchaudio (granite's
    feature extractor requires it; the tools directory serves both engines);
    the heavy packages are faked per-test via sys.modules, so this one gets
    a standing stub."""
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


# The token chunks the model's tokenizer actually emits (verified against
# the Hub tokenizer, 2026-12-15): word-initial chunks carry a leading
# space, continuations do not, punctuation attaches.
SAMPLE_TIMESTAMPS = [
    {"token": "The", "start": 0.0, "end": 0.2},
    {"token": " we", "start": 0.2, "end": 0.35},
    {"token": "ather", "start": 0.35, "end": 0.5},
    {"token": ".", "start": 0.5, "end": 0.5},
]


def fake_transformers(monkeypatch, record, load_error=None):
    """A stand-in transformers package: records every call the engine makes
    (from_pretrained kwargs, the processor call, inputs.to, generate,
    decode) so the adapter seam is checked as a call chain. generate yields
    the gate-verified ParakeetRNNTGenerateOutput shape (.sequences +
    .durations); decode yields the batched (text, timestamps) tuple."""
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
        # No device parameter on purpose: the engine must NOT pass device=
        # (the real feature extractor would split the stft window/waveform
        # across devices and crash on GPU — #288 pre-walk probe). A device
        # kwarg fails this fake with a TypeError at the call site.
        def __call__(self, audio_list, sampling_rate):
            record["processor_call"] = (audio_list, sampling_rate)
            return _Inputs()

        def decode(self, sequences, durations=None, skip_special_tokens=True):
            record["decode"] = (sequences, durations, skip_special_tokens)
            return "the weather.", [list(SAMPLE_TIMESTAMPS)]

    class AutoProcessor:
        @staticmethod
        def from_pretrained(repo, **kwargs):
            record["processor"] = (repo, kwargs)
            return _Processor()

    class _Output:
        sequences = "outputs-sentinel"
        durations = "durations-sentinel"

    class _Model:
        device = "cuda:0"
        dtype = "bfloat16"

        def eval(self):
            record["eval"] = True

        def generate(self, **kwargs):
            record["generated"] = kwargs
            return _Output()

    class AutoModelForTDT:
        @staticmethod
        def from_pretrained(repo, **kwargs):
            record["model"] = (repo, kwargs)
            if load_error is not None:
                raise load_error
            return _Model()

    fake.AutoProcessor = AutoProcessor
    fake.AutoModelForTDT = AutoModelForTDT
    monkeypatch.setitem(sys.modules, "transformers", fake)
    return fake


def fake_hub(monkeypatch, tmp_path, download=None):
    """A stand-in huggingface_hub: snapshot_download is the test's callable
    (recording its kwargs); constants.HF_HUB_CACHE points at tmp so
    model_cache.cache_root() works."""
    hub = types.ModuleType("huggingface_hub")
    hub.constants = SimpleNamespace(HF_HUB_CACHE=str(tmp_path))
    hub.snapshot_download = download or (lambda *a, **kw: tmp_path)
    monkeypatch.setitem(sys.modules, "huggingface_hub", hub)
    return hub


def _parakeet_files(directory: Path) -> None:
    (directory / "config.json").write_text("{}")
    (directory / "model.safetensors").write_bytes(b"\x00" * 8)


def _cfg(monkeypatch, **overrides):
    cfg = {"parakeet_model": "0.6b-v3", "device": "auto", "strict_offline": True}
    cfg.update(overrides)
    monkeypatch.setattr(parakeet_asr.runtime, "CFG", cfg)
    monkeypatch.setattr(parakeet_asr.runtime, "RUNTIME", {})
    monkeypatch.setattr(session_log, "log", lambda msg: None)


# ---- config surface -----------------------------------------------------------


def test_default_engine_is_whisper_with_the_parakeet_model(tmp_path, monkeypatch):
    _clear_env(monkeypatch, tmp_path)
    cfg = config.load_config()
    assert cfg["engine"] == "whisper"
    assert cfg["parakeet_model"] == "0.6b-v3"


def test_parakeet_env_overrides(tmp_path, monkeypatch):
    _clear_env(monkeypatch, tmp_path)
    monkeypatch.setenv("DICTATE_ENGINE", "parakeet")
    monkeypatch.setenv("DICTATE_PARAKEET_MODEL", "me/my-variant")
    cfg = config.load_config()
    assert cfg["engine"] == "parakeet"
    assert cfg["parakeet_model"] == "me/my-variant"


def test_parakeet_validates_without_the_extra(tmp_path, monkeypatch):
    # engine = "parakeet" must never fall back to whisper just because the
    # [parakeet] extra — or even the engine module — is absent.
    _clear_env(monkeypatch, tmp_path)
    monkeypatch.setenv("DICTATE_ENGINE", "PARAKEET")
    assert config.load_config()["engine"] == "parakeet"


# ---- repo mapping + labels ------------------------------------------------------


def test_parakeet_sizes_is_the_one_official_model():
    assert parakeet_asr.PARAKEET_MODELS == {"0.6b-v3": REPO}


def test_repo_id_short_case_and_full(monkeypatch):
    monkeypatch.setattr(parakeet_asr.runtime, "CFG", {"parakeet_model": "0.6b-v3"})
    assert parakeet_asr.repo_id() == REPO
    monkeypatch.setattr(parakeet_asr.runtime, "CFG", {"parakeet_model": "0.6B-V3"})
    assert parakeet_asr.repo_id() == REPO
    monkeypatch.setattr(parakeet_asr.runtime, "CFG", {"parakeet_model": "me/x"})
    assert parakeet_asr.repo_id() == "me/x"


def test_model_label():
    assert (
        parakeet_asr.model_label({"parakeet_model": "0.6b-v3"})
        == "parakeet-tdt-0.6b-v3"
    )
    assert parakeet_asr.model_label({"parakeet_model": "me/x"}) == "parakeet"


# ---- package import contract ----------------------------------------------------


def test_missing_extra_gives_install_hint(monkeypatch):
    monkeypatch.setitem(sys.modules, "torch", None)  # import -> ImportError
    with pytest.raises(RuntimeError, match=r"pip install tays\[parakeet\]"):
        parakeet_asr.build_parakeet_model()


def test_missing_transformers_gives_install_hint(monkeypatch):
    fake_torch(monkeypatch)
    monkeypatch.setitem(sys.modules, "transformers", None)
    with pytest.raises(RuntimeError, match=r"pip install tays\[parakeet\]"):
        parakeet_asr.build_parakeet_model()


def test_missing_deps_reports_without_importing(monkeypatch):
    """The settings window calls this on every engine switch (the
    Install-tools button): it must never raise, never import the heavy
    packages (find_spec only), and only ever name the shared chain's
    deps — torchaudio included even though parakeet's own feature
    extractor needs only numpy (the tools directory serves granite too)."""
    import importlib.util

    seen = []

    def fake_find_spec(name, package=None):
        seen.append(name)
        return None if name == "torch" else object()

    monkeypatch.setattr(importlib.util, "find_spec", fake_find_spec)
    assert parakeet_asr.missing_deps() == ["torch"]
    assert seen == ["torch", "transformers", "torchaudio"]

    def raising_find_spec(name, package=None):
        raise ValueError("no finder")

    monkeypatch.setattr(importlib.util, "find_spec", raising_find_spec)
    assert parakeet_asr.missing_deps() == ["torch", "transformers", "torchaudio"]


def test_cpu_torch_build_reads_the_metadata_label(monkeypatch):
    import importlib.metadata

    monkeypatch.setattr(importlib.metadata, "version", lambda name: "2.15.0+cpu")
    assert parakeet_asr.cpu_torch_build() is True
    monkeypatch.setattr(importlib.metadata, "version", lambda name: "2.15.0")
    assert parakeet_asr.cpu_torch_build() is False

    def missing(name):
        raise importlib.metadata.PackageNotFoundError(name)

    monkeypatch.setattr(importlib.metadata, "version", missing)
    assert parakeet_asr.cpu_torch_build() is False


# ---- device ladder + strict-offline cache check ---------------------------------


def test_build_auto_uses_gpu_bfloat16(monkeypatch):
    fake_torch(monkeypatch, cuda_available=True)
    record = {}
    fake_transformers(monkeypatch, record)
    _cfg(monkeypatch)
    bundle = parakeet_asr.build_parakeet_model()
    assert record["processor"] == (REPO, {"local_files_only": True})
    assert record["model"] == (
        REPO,
        {"device_map": "cuda:0", "dtype": "bfloat16", "local_files_only": True},
    )
    assert record["eval"] is True
    assert isinstance(bundle, parakeet_asr.ParakeetModel)
    assert bundle.model is not None
    assert parakeet_asr.runtime.RUNTIME == {
        "model": "parakeet-tdt-0.6b-v3",
        "device": "cuda",
    }


def test_build_auto_falls_back_to_cpu(monkeypatch):
    fake_torch(monkeypatch, cuda_available=False)
    record = {}
    fake_transformers(monkeypatch, record)
    _cfg(monkeypatch)
    parakeet_asr.build_parakeet_model()
    assert record["model"][1]["device_map"] == "cpu"
    assert record["model"][1]["dtype"] == "float32"
    assert parakeet_asr.runtime.RUNTIME["device"] == "cpu"


def test_build_cpu_forces_cpu(monkeypatch):
    fake_torch(monkeypatch, cuda_available=True)
    record = {}
    fake_transformers(monkeypatch, record)
    _cfg(monkeypatch, device="cpu")
    parakeet_asr.build_parakeet_model()
    assert record["model"][1]["device_map"] == "cpu"
    assert record["model"][1]["dtype"] == "float32"
    assert parakeet_asr.runtime.RUNTIME == {
        "model": "parakeet-tdt-0.6b-v3",
        "device": "cpu",
    }


def test_build_forced_cuda_fails_clearly(monkeypatch):
    fake_torch(monkeypatch, cuda_available=False)
    record = {}
    fake_transformers(monkeypatch, record)
    _cfg(monkeypatch, device="cuda")
    with pytest.raises(RuntimeError) as excinfo:
        parakeet_asr.build_parakeet_model()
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
        parakeet_asr.build_parakeet_model()
    text = str(excinfo.value)
    assert "(RuntimeError)" in text  # the bar stays type-only
    assert "CUDA out of memory" not in text  # ...and carries no payload
    assert any("GPU failure: insufficient memory" in line for line in lines)
    assert "private-sentinel" not in str(lines + term + [text])


def test_parakeet_load_forces_hub_kernels_off(monkeypatch):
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
    parakeet_asr.build_parakeet_model()
    assert os.environ["USE_HUB_KERNELS"] == "NO"


def test_build_strict_offline_not_cached(monkeypatch):
    fake_torch(monkeypatch)
    record = {}
    fake_transformers(monkeypatch, record, load_error=OSError("missing"))
    # The wrapped cause is what the strict-offline check matches.
    fake_transformers(
        monkeypatch,
        record,
        load_error=LocalEntryNotFoundError("not in cache"),
    )
    _cfg(monkeypatch, device="cpu")
    with pytest.raises(parakeet_asr.ParakeetNotCachedError) as excinfo:
        parakeet_asr.build_parakeet_model()
    assert "tays download --engine parakeet" in str(excinfo.value)


def test_wrapped_cache_miss_is_not_misreported_as_gpu_failure(monkeypatch):
    fake_torch(monkeypatch, cuda_available=True)
    record = {}

    class _Wrapped(Exception):
        def __init__(self):
            super().__init__("hub miss")
            self.__cause__ = LocalEntryNotFoundError("not in cache")

    fake_transformers(monkeypatch, record, load_error=_Wrapped())
    _cfg(monkeypatch, device="auto")
    with pytest.raises(parakeet_asr.ParakeetNotCachedError):
        parakeet_asr.build_parakeet_model()
    assert parakeet_asr.runtime.RUNTIME.get("device") != "cpu"  # never fell back


def test_build_non_offline_error_not_wrapped(monkeypatch):
    fake_torch(monkeypatch)
    record = {}
    fake_transformers(monkeypatch, record, load_error=ValueError("real failure"))
    _cfg(monkeypatch, device="cpu", strict_offline=False)
    with pytest.raises(ValueError):
        parakeet_asr.build_parakeet_model()


# ---- token joining (the #274 recorded adapter design) ---------------------------


def test_join_token_words_word_boundaries():
    words = parakeet_asr.join_token_words(SAMPLE_TIMESTAMPS)
    assert [(w.word, w.start, w.end) for w in words] == [
        ("The", 0.0, 0.2),
        ("weather.", 0.2, 0.5),  # ' we' + 'ather'; the '.' attaches (no
        # separate word — that would type "weather .") without extending
        # the span (TDT punctuation carries the previous token's end)
    ]


def test_join_token_words_sentencepiece_marker():
    # The ▁ marker is the word boundary too (defensive: the verified chunks
    # carry rendered spaces, but the marker is the tokenizer's own form).
    words = parakeet_asr.join_token_words(
        [
            {"token": "▁hello", "start": 0.0, "end": 0.3},
            {"token": "▁world", "start": 0.3, "end": 0.7},
        ]
    )
    assert [(w.word, w.start, w.end) for w in words] == [
        ("hello", 0.0, 0.3),
        ("world", 0.3, 0.7),
    ]


def test_join_token_words_leading_and_trailing_edge_shapes():
    # A sentence-initial token arrives without a leading space; a lone
    # punctuation token must not crash; a trailing space-only token just
    # flushes.
    words = parakeet_asr.join_token_words(
        [
            {"token": "Con", "start": 0.0, "end": 0.2},
            {"token": "cord", "start": 0.2, "end": 0.4},
        ]
    )
    assert [(w.word, w.start, w.end) for w in words] == [("Concord", 0.0, 0.4)]
    assert [
        (w.word, w.start, w.end)
        for w in parakeet_asr.join_token_words(
            [{"token": ".", "start": 0.0, "end": 0.0}]
        )
    ] == [(".", 0.0, 0.0)]
    assert parakeet_asr.join_token_words(
        [
            {"token": "end ", "start": 0.0, "end": 0.3},
            {"token": " ", "start": 0.3, "end": 0.35},
        ]
    ) == [parakeet_asr.ParakeetWord("end", 0.0, 0.3)]


def test_join_token_words_empty():
    assert parakeet_asr.join_token_words([]) == []


# ---- transcribe seam ------------------------------------------------------------


def test_transcribe_words_is_one_call_and_ignores_the_prompt(monkeypatch):
    fake_torch(monkeypatch)
    record = {}
    fake_transformers(monkeypatch, record)
    _cfg(monkeypatch)
    model = parakeet_asr.build_parakeet_model()
    words = parakeet_asr.transcribe_words(
        model, np.zeros(1600, dtype=np.float32), prompt="ignored tail"
    )
    # The gate-verified call chain (#274): processor -> inputs.to ->
    # generate(return_dict_in_generate=True) -> decode(durations=...).
    assert record["processor_call"][1] == parakeet_asr.runtime.SR
    assert record["inputs_to"] == ("cuda:0", "bfloat16")
    assert record["generated"]["return_dict_in_generate"] is True
    assert record["decode"] == ("outputs-sentinel", "durations-sentinel", True)
    # The batched (text, timestamps) tuple normalises to the single sample;
    # the prompt is ignored (the model card documents no prompt API).
    assert [(w.word, w.start, w.end) for w in words] == [
        ("The", 0.0, 0.2),
        ("weather.", 0.2, 0.5),
    ]


def test_transcribe_words_without_durations_returns_empty(monkeypatch):
    fake_torch(monkeypatch)
    record = {}
    fake_transformers(monkeypatch, record)
    _cfg(monkeypatch)
    model = parakeet_asr.build_parakeet_model()

    class _NoDurations:
        sequences = "outputs-sentinel"

    record.clear()

    class _ModelWithoutDurations:
        device = "cuda:0"
        dtype = "bfloat16"

        def generate(self, **kwargs):
            return _NoDurations()

    model.model = _ModelWithoutDurations()
    assert parakeet_asr.transcribe_words(model, np.zeros(1600, dtype=np.float32)) == []


def test_transcribe_words_accepts_a_flat_timestamp_list(monkeypatch):
    # Some processor shapes return the sample's list unwrapped; the adapter
    # must handle both.
    fake_torch(monkeypatch)
    record = {}
    fake_transformers(monkeypatch, record)
    _cfg(monkeypatch)
    model = parakeet_asr.build_parakeet_model()

    def flat_decode(sequences, durations=None, skip_special_tokens=True):
        record["decode"] = (sequences, durations, skip_special_tokens)
        return "the weather.", list(SAMPLE_TIMESTAMPS)  # not batch-wrapped

    model.processor.decode = flat_decode
    words = parakeet_asr.transcribe_words(model, np.zeros(1600, dtype=np.float32))
    assert [w.word for w in words] == ["The", "weather."]


def test_warmup_is_one_zero_decode(monkeypatch):
    fake_torch(monkeypatch)
    record = {}
    fake_transformers(monkeypatch, record)
    _cfg(monkeypatch)
    model = parakeet_asr.build_parakeet_model()
    parakeet_asr.warmup_parakeet(model)
    audio = record["processor_call"][0][0]
    assert audio.size == parakeet_asr.runtime.SR
    assert not audio.any()


# ---- cache + download twins ------------------------------------------------------


def test_has_parakeet_files(tmp_path):
    assert not parakeet_asr._has_parakeet_files(tmp_path)
    _parakeet_files(tmp_path)
    assert parakeet_asr._has_parakeet_files(tmp_path)
    (tmp_path / "config.json").write_text("{broken")
    assert not parakeet_asr._has_parakeet_files(tmp_path)


def test_cached_parakeet_reports_the_snapshot(monkeypatch, tmp_path):
    seen = []

    def download(repo, **kwargs):
        seen.append((repo, kwargs))
        _parakeet_files(tmp_path)
        return tmp_path

    fake_hub(monkeypatch, tmp_path, download=download)
    directory = parakeet_asr.cached_parakeet("0.6b-v3")
    assert directory == tmp_path
    # The same file set as the download twin: configs + tokenizer +
    # safetensors — the repo's .nemo/.gguf (other runtimes) stay out.
    assert seen[0][1]["allow_patterns"] == parakeet_asr.PARAKEET_FILES
    assert seen[0][1]["local_files_only"] is True


def test_cached_parakeet_none_without_files(monkeypatch, tmp_path):
    fake_hub(monkeypatch, tmp_path)
    assert parakeet_asr.cached_parakeet("0.6b-v3") is None


def test_cached_parakeet_none_on_error(monkeypatch, tmp_path):
    def boom(*a, **kw):
        raise OSError("no network")

    fake_hub(monkeypatch, tmp_path, download=boom)
    assert parakeet_asr.cached_parakeet("0.6b-v3") is None


def test_download_success_validates(monkeypatch, tmp_path, capsys):
    seen = []

    def download(repo, **kwargs):
        seen.append((repo, kwargs))
        _parakeet_files(tmp_path)
        return tmp_path

    fake_hub(monkeypatch, tmp_path, download=download)
    fake_torch(monkeypatch)
    record = {}
    fake_transformers(monkeypatch, record)
    _cfg(monkeypatch)
    assert parakeet_asr.download_parakeet("0.6b-v3") == 0
    out = capsys.readouterr().out
    assert parakeet_asr.VALIDATED_MESSAGE in out
    assert seen[0][1]["allow_patterns"] == parakeet_asr.PARAKEET_FILES
    assert record["model"][1]["device_map"] == "cpu"


def test_download_disk_full(monkeypatch, tmp_path, capsys):
    def full(*a, **kw):
        raise OSError(28, "No space left on device")

    fake_hub(monkeypatch, tmp_path, download=full)
    assert parakeet_asr.download_parakeet("0.6b-v3") == 2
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
    assert parakeet_asr.download_parakeet("0.6b-v3") == 3


def test_download_files_missing_is_validation(monkeypatch, tmp_path, capsys):
    fake_hub(monkeypatch, tmp_path)  # snapshot dir without model files
    assert parakeet_asr.download_parakeet("0.6b-v3") == 4


def test_download_validation_failure_names_its_cause(monkeypatch, tmp_path, capsys):
    def download(repo, **kwargs):
        _parakeet_files(tmp_path)
        return tmp_path

    fake_hub(monkeypatch, tmp_path, download=download)
    fake_torch(monkeypatch)
    record = {}

    class _Broken:
        pass

    fake_transformers(monkeypatch, record)
    fake = sys.modules["transformers"]

    class AutoModelForTDT:
        @staticmethod
        def from_pretrained(repo, **kwargs):
            raise ValueError("corrupt weights")

    fake.AutoModelForTDT = AutoModelForTDT
    _cfg(monkeypatch)
    assert parakeet_asr.download_parakeet("0.6b-v3") == 4
    err = capsys.readouterr().err
    assert "ValueError" in err  # the cause's class name
    assert "corrupt weights" not in err  # never its message


def test_download_without_extra_is_file_check_only(monkeypatch, tmp_path, capsys):
    def download(repo, **kwargs):
        _parakeet_files(tmp_path)
        return tmp_path

    fake_hub(monkeypatch, tmp_path, download=download)
    monkeypatch.setitem(sys.modules, "torch", None)  # no [parakeet] extra
    assert parakeet_asr.download_parakeet("0.6b-v3") == 5
    out = capsys.readouterr().out
    assert "file check only" in out


def test_corrupt_config_is_never_ready(tmp_path, capsys, monkeypatch):
    (tmp_path / "config.json").write_text("[]")  # a list, not an object
    (tmp_path / "model.safetensors").write_bytes(b"\x00" * 8)

    def download(repo, **kwargs):
        return tmp_path

    fake_hub(monkeypatch, tmp_path, download=download)
    assert parakeet_asr.download_parakeet("0.6b-v3") == 4


# ---- registry seam ---------------------------------------------------------------


def test_registry_declares_parakeet_without_importing_it():
    # A fresh interpreter: the name is valid for config validation without
    # importing the engine module (which would pull the extra's hints).
    src = Path(__file__).resolve().parents[2] / "src"
    code = (
        "import sys"
        "; from type_as_you_speak import engines"
        "; assert 'parakeet' in engines.names()"
        "; assert 'type_as_you_speak.parakeet_asr' not in sys.modules"
    )
    env = {**os.environ, "PYTHONPATH": str(src)}
    subprocess.run(
        [sys.executable, "-c", code], check=True, capture_output=True, env=env
    )


def test_registry_get_resolves_a_lazy_engine_in_a_fresh_interpreter():
    src = Path(__file__).resolve().parents[2] / "src"
    code = (
        "from type_as_you_speak import engines"
        "; provider = engines.get('parakeet')"
        "; assert provider.label() == 'Parakeet'"
        "; assert callable(provider.download)"
        "; assert provider.has_word_timestamps is True"
        "; assert provider.transcribe_words is not None"
    )
    env = {**os.environ, "PYTHONPATH": str(src)}
    subprocess.run(
        [sys.executable, "-c", code], check=True, capture_output=True, env=env
    )


def test_registry_get_returns_the_parakeet_provider():
    provider = engines.get("parakeet")
    assert provider.name == "parakeet"
    assert provider.has_word_timestamps is True
    assert provider.label() == "Parakeet"
    assert provider.build is parakeet_asr.build_parakeet_model
    assert provider.transcribe_words is parakeet_asr.transcribe_words
    assert provider.warmup is parakeet_asr.warmup_parakeet
    assert callable(provider.download)
    # No prompt API: the hotword-leak guard must not fire for this engine.
    assert provider.injects_hotwords is False
    # Blob-only field stays unset: the word round consumes transcribe_words.
    assert provider.transcribe is None


def test_registry_download_slot_uses_the_configured_model(monkeypatch, tmp_path):
    fake_hub(monkeypatch, tmp_path)
    _parakeet_files(tmp_path)
    monkeypatch.setitem(sys.modules, "torch", None)  # file-check-only path
    monkeypatch.setattr(parakeet_asr.runtime, "CFG", {"parakeet_model": "0.6b-v3"})
    assert engines.get("parakeet").download() == 5


def test_registry_download_slot_prefers_the_explicit_model(monkeypatch):
    # `tays download MODEL` carries an explicit name across the registry
    # seam; it must win over the configured default — and None must fall
    # back to it.
    calls = []
    monkeypatch.setattr(
        parakeet_asr,
        "download_parakeet",
        lambda name, force=False: calls.append(name) or 0,
    )
    monkeypatch.setattr(parakeet_asr.runtime, "CFG", {"parakeet_model": "0.6b-v3"})
    assert engines.get("parakeet").download("custom-size") == 0
    assert engines.get("parakeet").download() == 0
    assert calls == ["custom-size", "0.6b-v3"]


# ---- shared tools directory (#288: one tools install serves both engines) --------


def test_shared_tools_dir_fresh_and_legacy(monkeypatch, tmp_path):
    from type_as_you_speak import model_cache

    monkeypatch.setattr(sys, "prefix", sys.base_prefix)
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    base = tmp_path / "type-as-you-speak"
    abi = sys.implementation.cache_tag
    # A fresh machine installs the shared chain under tools/.
    assert model_cache.native_tools_dir() == base / "tools" / abi
    # Both engines resolve the SAME directory — one install serves both.
    assert parakeet_asr.native_tools_dir() == granite_asr.native_tools_dir()
    # A machine that installed the chain under the legacy granite/ name
    # keeps using it — the rename saves a multi-GB re-download.
    legacy = base / "granite" / abi
    legacy.mkdir(parents=True)
    assert model_cache.native_tools_dir() == legacy
    assert parakeet_asr.native_tools_dir() == legacy


def test_shared_tools_dir_is_none_inside_a_venv(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "prefix", "/example/venv")
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    assert parakeet_asr.native_tools_dir() is None
    assert parakeet_asr.tools_hint().count("pip install") == 1


def test_tools_hint_native_route_points_at_the_button(monkeypatch, tmp_path):
    """#994: the native route no longer asks the user to install uv first —
    Install system tools provides what it needs, so the hint is the button."""
    monkeypatch.setattr(sys, "prefix", sys.base_prefix)
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    assert parakeet_asr.tools_hint() == "Choose Install system tools in Settings."


def test_parakeet_worker_finds_private_tools_without_running_site_hooks(
    monkeypatch, tmp_path
):
    import sys as _sys
    from type_as_you_speak import parakeet_asr

    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("XDG_DATA_HOME", "relative")
    monkeypatch.setattr(_sys, "prefix", _sys.base_prefix)
    ambient = tmp_path / "site-packages"
    ambient.mkdir()
    (ambient / "torch.py").write_text("raise AssertionError('ambient torch')\n")
    monkeypatch.setattr(_sys, "path", [str(tmp_path / "pydeps"), str(ambient)])
    target = parakeet_asr.native_tools_dir()
    assert target.is_relative_to(tmp_path / ".local" / "share")
    target.mkdir(parents=True)
    (target / "unsafe.pth").write_text("import sys; sys.path.clear()\n")
    for name in ("torch", "torchaudio", "transformers"):
        (target / f"{name}.py").write_text("AutoModelForTDT = AutoProcessor = None\n")
        # Evict from the real sys.modules (and every submodule): assigning
        # sys.modules a copy does not redirect the import system, which
        # reads the interpreter's internal dict. Without this, a real
        # torch/transformers imported earlier in the session (e.g. via
        # ctranslate2.converters) shadows the private fakes. monkeypatch
        # restores each entry at teardown.
        for key in [k for k in _sys.modules if k == name or k.startswith(name + ".")]:
            monkeypatch.delitem(_sys.modules, key, raising=False)
    torch, _, _ = parakeet_asr._packages()
    parakeet_asr._packages()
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
                "parakeet_model": "0.6b-v3",
                "engine": "parakeet",
                "device": "auto",
                "strict_offline": True,
            },
            config_warnings=lambda: [],
            corrections_warnings=lambda: [],
        ),
    )
    st = cli._status_dict()
    assert st["engine"] == "parakeet"
    assert st["model"] == "parakeet-tdt-0.6b-v3"


def test_main_reports_missing_extra_and_exits_2(monkeypatch, capsys):
    from type_as_you_speak import engine

    monkeypatch.setattr(
        engine.runtime,
        "CFG",
        {**engine.runtime.CFG, "strict_offline": False, "engine": "parakeet"},
    )
    # runtime.ENGINE is resolved at import (like the app does); patch it too.
    monkeypatch.setattr(engine.runtime, "ENGINE", "parakeet")
    monkeypatch.setattr(engine.runtime, "RUNTIME", {})
    monkeypatch.setattr(engine.signal, "signal", lambda *a: None)
    monkeypatch.setattr(engine.state_files, "write_live_state", lambda: None)
    monkeypatch.setattr(engine.state_files, "clear_live_state", lambda: None)
    monkeypatch.setitem(sys.modules, "torch", None)  # no [parakeet] extra
    monkeypatch.setattr(
        engine.audio, "AudioReader", lambda: pytest.fail("microphone opened")
    )
    assert engine.main() == 2
    assert "pip install tays[parakeet]" in capsys.readouterr().err
