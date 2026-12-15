# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""Parakeet TDT engine (config `engine = "parakeet"`): NVIDIA's
parakeet-tdt-0.6b models via transformers, in-process — the same shared
torch/transformers chain as granite (released transformers carries
AutoModelForTDT; the model card's "source-only" warning is stale —
gate-verified 2026-12-14, #274), with one optional extra.

  build_parakeet_model()  — device ladder + strict-offline cache check
  transcribe_words()      — one round: word-timestamped words (the TDT
                            decode's token timestamps, joined by
                            join_token_words; #274's recorded adapter design)
  warmup_parakeet()       — one throwaway zero decode before capture opens

The model card documents no prompt/context API ("transcribes without
requiring additional prompting"), so the session's committed-tail prompt is
ignored here — the same stance as granite, and no hotword injection.
Unlike granite, parakeet HAS word timestamps: the session's word-level
commit gate (#120) runs over the joined words (do_round_words).

Gate facts (#274, 2026-12-14): identical fixture WER to granite (one shared
substitution), one bait near-miss ("Concorde" for "Concord"), 2.34 GiB VRAM
at float32, 25 European languages. The model weights are CC-BY-4.0 —
attribution required wherever the model is named (docs/licensing.md).

The `torch`/`transformers` packages are imported lazily so the core install
— and the CPU-only store builds — never touch them (like granite: a missing
extra degrades with an install hint instead of failing to import).
"""
import os
import sys
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from . import engines, runtime, system
from .model_cache import (
    PREFETCHED, VALIDATED_MESSAGE, ModelValidationError, cache_root,
    download_progress, has_json_object,
    ModelToolsError, native_tools_dir, report_download_error,
)


# Sizes the AutoModelForTDT adapter runs (gate-verified 2026-12-14 against
# the Hub: the 0.6B TDT v3 is the release the transformers path loads; the
# dict keeps room for the next version without a code change).
PARAKEET_MODELS = {
    "0.6b-v3": "nvidia/parakeet-tdt-0.6b-v3",
}

# Display extras per size (download size + short note) for `tays models`
# and the settings window. A size missing here still lists with a generic
# note, so a new parakeet release needs no code change. The size counts the
# safetensors + config files the transformers path loads — the repo's .nemo
# and .gguf files are for other runtimes and are not downloaded (#288).
PARAKEET_INFO = {
    "0.6b-v3": ("2.5 GB", "parakeet TDT 0.6B v3 - 25 European languages; "
                          "native punctuation; CC-BY-4.0 (attribution); "
                          "needs the [parakeet] extra (torch)"),
}

# The files the transformers path loads (verified against the Hub tree,
# 2026-12-15): configs + tokenizer + safetensors. The repo also carries a
# 2.5 GB NeMo checkpoint and a 0.7 GB GGUF quantisation for other runtimes —
# downloading them would triple the journey for files nothing loads.
PARAKEET_FILES = ["*.json", "*.safetensors"]


@dataclass
class ParakeetModel:
    """The bundle the session's `model` seam carries: torch (for no_grad),
    the processor, and the TDT model."""
    torch: object
    processor: object
    model: object


@dataclass
class ParakeetWord:
    """One word with timestamps in seconds — the shape the session's word
    gate consumes (the same attributes faster-whisper's Word carries)."""
    word: str
    start: float
    end: float


class ParakeetNotCachedError(engines.ModelSetupError):
    """strict-offline build found no cached weights — kept distinct from the
    device-failure error so the cuda ladder never masks it."""


class ParakeetToolsMissing(engines.ModelSetupError):
    """A direct optional dependency is absent, so prefetch can only check files."""


def tools_hint() -> str:
    if native_tools_dir() is not None:
        return "Install uv, then choose Install system tools in Settings."
    return "Choose Install system tools in Settings or run pip install type-as-you-speak[parakeet] in a pip virtual environment."


def tools_missing_message() -> str:
    """The parakeet twin of granite's: the one install hint for a missing or
    incomplete chain, shared by _packages and the start preflight."""
    target = native_tools_dir()
    if target and target.is_dir():
        return "Incomplete Parakeet tools. Retry Install system tools in Settings."
    return ("engine=parakeet needs the optional [parakeet] extra. "
            f"{tools_hint()} Whisper is unaffected — "
            'set engine = "whisper" to keep the default.')


def not_cached_message() -> str:
    """The one cache-miss hint, shared by the load path and the start
    preflight (lifecycle)."""
    return ("Parakeet model is not cached. Run `tays download --engine parakeet` "
            "before starting strict offline dictation.")


def _packages():
    """(torch, AutoModelForTDT, AutoProcessor), or a clear install hint if
    the [parakeet] extra is missing — never a bare ImportError.

    torchaudio is part of the shared chain even though parakeet's own
    feature extractor needs only numpy: the tools directory serves granite
    too, and "installed" must mean the whole chain is present (#288)."""
    # Only the Parakeet worker needs these imports. Keep bundled packages
    # first and never run .pth files.
    target = native_tools_dir()
    if target and target.is_dir() and str(target) not in sys.path:
        if missing_deps():
            raise ParakeetToolsMissing(tools_missing_message())
        index = next((i for i, entry in enumerate(sys.path)
                      if Path(entry).name in {"site-packages", "dist-packages"}), len(sys.path))
        sys.path.insert(index, str(target))
    try:
        import torch
        import torchaudio  # noqa: F401 — the shared chain's completeness
        from transformers import AutoModelForTDT, AutoProcessor
    except ImportError as error:
        missing = isinstance(error, ModuleNotFoundError) and error.name in {
            "torch", "torchaudio", "transformers"
        }
        failure = ParakeetToolsMissing if missing else engines.ModelSetupError
        raise failure(tools_missing_message()) from error
    return torch, AutoModelForTDT, AutoProcessor


def missing_deps() -> list[str]:
    """The shared chain's packages that are NOT importable from this
    interpreter — find_spec only, no import and no side effects, so the
    settings window can call it on every engine switch without ever
    loading torch (the same contract as granite's)."""
    import importlib.util
    from importlib.machinery import PathFinder
    target = native_tools_dir()
    names = ("torch", "transformers", "torchaudio")
    if target and target.is_dir():
        return [name for name in names if PathFinder.find_spec(name, [str(target)]) is None]
    missing = []
    for name in names:
        try:
            found = importlib.util.find_spec(name) is not None
        except (ImportError, ValueError):
            found = False
        if not found:
            missing.append(name)
    return missing


def cpu_torch_build() -> bool:
    """True when the installed torch is the CPU-only build — the +cpu
    local label in its dist-info metadata, read without importing torch
    (the same no-import discipline and safe direction as granite's)."""
    import importlib.metadata
    target = native_tools_dir()
    if target and target.is_dir():
        dist = next(importlib.metadata.distributions(path=[str(target)], name="torch"), None)
        return bool(dist and dist.version.endswith("+cpu"))
    try:
        return importlib.metadata.version("torch").endswith("+cpu")
    except importlib.metadata.PackageNotFoundError:
        return False


def repo_for(name) -> str:
    """A parakeet model name -> Hugging Face repo id (the short size names
    map to the official repos, case-insensitively; anything else — e.g. a
    full 'owner/repo' id — is accepted as-is for advanced use)."""
    n = str(name).strip()
    return PARAKEET_MODELS.get(n.lower(), n)


def repo_id():
    """Config `parakeet_model` -> Hugging Face repo id."""
    return repo_for(runtime.CFG.get("parakeet_model", "0.6b-v3"))


def model_label(cfg=None) -> str:
    """Short status label for live.json / `tays status` (a full repo id is an
    implementation detail — it reports the generic label)."""
    cfg = runtime.CFG if cfg is None else cfg
    name = str(cfg.get("parakeet_model", "0.6b-v3")).strip().lower()
    return f"parakeet-tdt-{name}" if name in PARAKEET_MODELS else "parakeet"


def _no_hub_kernels() -> None:
    """transformers' hub-kernels integration resolves fused kernels from the
    Hub at load time (local_files_only does not cover the trust check) — a
    network call that strict-offline sessions seccomp-block, surfacing as a
    ValueError the device ladder misreads as a GPU failure (root-caused for
    granite 2026-12-15, walk). The fused path is an optimization; parakeet
    runs eager. Force the official opt-out regardless of the parent
    environment — the same stance as the telemetry opt-outs."""
    os.environ["USE_HUB_KERNELS"] = "NO"


def build_parakeet_model():
    """Load Parakeet TDT from config (device ladder + offline cache check).

    device:
      auto (default) — CUDA if torch sees one, else CPU (logged).
      cuda           — force the GPU; fail clearly rather than fall back.
      cpu            — force CPU (float32); never touch the GPU.
    Precision: bfloat16 on the GPU, float32 on CPU — granite's ladder, so
    both engines behave alike. The #274 gate measured parakeet at float32
    ("auto"); the explicit bf16 GPU load is the #288 walk's first live check.
    strict_offline: the weights must already be in the Hugging Face cache —
    a missing model is a clear error, not a download (same contract as
    models._load_model).
    """
    _no_hub_kernels()
    torch, AutoModelForTDT, AutoProcessor = _packages()  # hint beats import errors

    repo = repo_id()
    label = model_label()
    device = str(runtime.CFG.get("device", "auto")).lower()
    offline = bool(runtime.CFG.get("strict_offline", True))

    def _load(device_map, dtype):
        try:
            processor = AutoProcessor.from_pretrained(repo, local_files_only=offline)
            model = AutoModelForTDT.from_pretrained(
                repo, device_map=device_map, dtype=dtype,
                local_files_only=offline)
            model.eval()
            return ParakeetModel(torch, processor, model)
        except Exception as error:
            # Transformers can wrap the Hub cache miss in an OSError.
            if offline and any(
                type(cause).__name__ in (
                    "LocalEntryNotFoundError", "EntryNotFoundError", "RepositoryNotFoundError"
                )
                for cause in (error, error.__cause__)
            ):
                raise ParakeetNotCachedError(not_cached_message()) from error
            raise

    if device == "cpu":
        runtime._log(f"parakeet model: {label} on cpu (float32) [device=cpu]")
        runtime.RUNTIME.update(model=label, device="cpu")
        return _load("cpu", torch.float32)

    try:
        if not torch.cuda.is_available():
            raise RuntimeError("no CUDA device visible to torch")
        bundle = _load("cuda:0", torch.bfloat16)
    except Exception as error:
        if isinstance(error, ParakeetNotCachedError):
            raise   # a missing cache is not a GPU problem — never mask it
        # Terminal type-only (the #293 sanitisation), private log whole —
        # granite's twin comment explains the split.
        system._log_line(f"parakeet GPU failure: {engines.error_detail(error)}")
        if device == "cuda":
            raise engines.ModelSetupError(
                "device=cuda was requested but the Parakeet TDT model could "
                f"not load on the GPU ({type(error).__name__}). Check the "
                "NVIDIA driver and that CUDA torch is installed in the "
                "[parakeet] extra's environment."
            ) from error
        runtime._log(f"parakeet: GPU unavailable ({type(error).__name__}) — cpu")
        runtime._log(f"parakeet model: {label} on cpu (float32)")
        runtime.RUNTIME.update(model=label, device="cpu")
        return _load("cpu", torch.float32)

    runtime._log(f"parakeet model: {label} on cuda (bfloat16)")
    runtime.RUNTIME.update(model=label, device="cuda")
    return bundle


def join_token_words(timestamps) -> list:
    """Subword token timestamps -> word timestamps (#274's recorded adapter
    design, #288). A chunk starting with a space opens a new word — the
    chunk shapes are verified against the model's tokenizer (2026-12-15):
    word-initial ' we', continuations 'at'/'her', punctuation '.' attaches
    to the current word. TDT punctuation carries the previous token's end,
    so attaching it never extends a word. A word starts at its first
    token's start and ends at its last token's end (seconds)."""
    words = []
    parts = None  # [text, start, end] of the word being built
    for item in timestamps:
        token = str(item["token"])
        start = float(item["start"])
        end = float(item["end"])
        if token[:1] in (" ", "▁"):
            if parts is not None:
                words.append(ParakeetWord(parts[0].strip(), parts[1], parts[2]))
                parts = None
            remainder = token.lstrip(" ▁")
            if remainder:
                parts = [remainder, start, end]
        else:
            if parts is None:
                parts = [token, start, end]
            else:
                parts[0] += token
                parts[2] = end
    if parts is not None:
        words.append(ParakeetWord(parts[0].strip(), parts[1], parts[2]))
    return words


def transcribe_words(model, audio, prompt=None):
    """One round: 16 kHz float32 mono -> word-timestamped words.

    Greedy TDT decode (gate-verified call shape, #274). The `prompt`
    (committed tail) is ignored — the model card documents no prompt/context
    API. The decode's token-level timestamps are joined into words by
    join_token_words; the session's word-level gate (#120) commits from
    them. Returns [] when the runtime yields no durations (an empty answer
    the round loop holds, never a crash).
    """
    # No device= on the processor call: the feature extractor would build
    # its stft window on the GPU while the waveform tensor stays on CPU,
    # and torch.stft rejects the mismatch (live-verified 2026-12-15, #288
    # pre-walk probe — CPU machines were unaffected). Extraction runs on
    # CPU — one 16 kHz buffer — and inputs.to() moves everything after.
    inputs = model.processor([np.asarray(audio, dtype=np.float32)],
                             sampling_rate=runtime.SR)
    inputs.to(model.model.device, dtype=model.model.dtype)
    with model.torch.no_grad():
        output = model.model.generate(**inputs, return_dict_in_generate=True)
    durations = getattr(output, "durations", None)
    if durations is None:
        return []
    _, timestamps = model.processor.decode(
        output.sequences, durations=durations, skip_special_tokens=True)
    # Batched input -> batched output: one list of token dicts per sample.
    # Normalise the single-sample call to that sample's list.
    if isinstance(timestamps, list) and timestamps and isinstance(timestamps[0], list):
        timestamps = timestamps[0]
    return join_token_words(timestamps or [])


def warmup_parakeet(model):
    """One throwaway zero decode, so the first real round isn't penalised."""
    transcribe_words(model, np.zeros(runtime.SR, dtype=np.float32))


# ---- cache + explicit download (the parakeet twins of model_cache) ------------
def _has_parakeet_files(directory: Path) -> bool:
    """Check snapshot metadata and weight presence without importing the runtime."""
    if not has_json_object(directory / "config.json"):
        return False
    try:
        return any(
            f.suffix == ".safetensors" and f.is_file() and f.stat().st_size > 0
            for f in directory.glob("*.safetensors"))
    except OSError:
        return False


def cached_parakeet(name) -> Path | None:
    """The local snapshot directory when the parakeet model is fully cached
    (no network is made), else None — the twin of cached_granite (GUI
    availability marks use it). Same allow_patterns as the download twin,
    so both see the same file set."""
    try:
        from huggingface_hub import snapshot_download

        directory = Path(snapshot_download(
            repo_for(name),
            cache_dir=str(cache_root()),
            local_files_only=True,
            allow_patterns=PARAKEET_FILES,
            token=False,
        ))
        return directory if _has_parakeet_files(directory) else None
    except Exception:
        return None


def _validate_parakeet_load(directory: Path) -> bool:
    """Return False only when missing optional tools prevent a full local load."""
    _no_hub_kernels()
    try:
        torch, AutoModelForTDT, AutoProcessor = _packages()
    except ParakeetToolsMissing:
        return False
    except Exception as error:
        raise ModelToolsError from error
    try:
        AutoProcessor.from_pretrained(str(directory), local_files_only=True)
        model = AutoModelForTDT.from_pretrained(
            str(directory), device_map="cpu", dtype=torch.float32,
            local_files_only=True)
        model.eval()
        return True
    except Exception as error:
        raise ModelValidationError from error


def download_parakeet(name, *, force: bool = False) -> int:
    """Download and check the snapshot, distinguishing prefetch from a full load."""
    try:
        from huggingface_hub import snapshot_download

        with download_progress():
            directory = Path(snapshot_download(
                repo_for(name),
                cache_dir=str(cache_root()),
                force_download=force,
                allow_patterns=PARAKEET_FILES,
                token=False,
            ))
        if not _has_parakeet_files(directory):
            raise ModelValidationError
        if not _validate_parakeet_load(directory):
            print("Parakeet model downloaded (file check only). Install the [parakeet] extra and repeat tays download with the same engine and model to verify it.")
            return PREFETCHED
    except Exception as error:
        return report_download_error(error)
    print(VALIDATED_MESSAGE)
    return 0


def _register() -> None:
    def download(model=None, force=False):
        return download_parakeet(
            str(model or runtime.CFG.get("parakeet_model", "0.6b-v3")), force=force)

    engines.register(engines.EngineProvider(
        name="parakeet",
        has_word_timestamps=True,
        build=build_parakeet_model,
        warmup=warmup_parakeet,
        transcribe_words=transcribe_words,
        label=lambda: "Parakeet",
        download=download,
    ))


_register()
