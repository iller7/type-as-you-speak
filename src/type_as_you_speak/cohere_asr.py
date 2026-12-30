# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""Cohere Transcribe engine (config `engine = "cohere"`): Cohere's
cohere-transcribe-2 models via transformers, in-process — the same shared
torch/transformers chain as granite and parakeet (released transformers 5.27
carries native CohereAsrV2 support; the model card's Quick Start requires
transformers>=5.27.0), with one optional extra.

  build_cohere_model()   — device ladder + strict-offline cache check
  transcribe_words()     — one round: word-timestamped words (the alignment
                           heads' CTC + word-boundary logits, refined by
                           the processor's align_word_timestamps to 10 ms)
  warmup_cohere()        — one throwaway zero decode before capture opens

The model documents no prompt/context API (the decoder prompt is a fixed
chat template carrying only the language and the transcript mode), so the
session's committed-tail prompt is ignored here — the same stance as granite
and parakeet, and no hotword injection. Cohere HAS word timestamps: the
session's word-level commit gate (#120) runs over them (_round_words).

Language is the model's own choice by default (config `cohere_language` =
"auto", the model card's auto-detect path: the chat template's <|unklang|>
token). A configured code is passed through when it is in COHERE_LANGUAGES,
which also sidesteps detection being slightly less accurate on clips
shorter than ~3 s (transformers docs); gate facts measure real round lengths
against that caveat. Granite and Parakeet accept no language hint at all
(verified against their processors), so their settings language row offers
only auto-detect — Cohere's offers its supported codes (user walk,
2026-12-27).

The alignment tokenizer (the CTC head's own vocabulary, `alignment_tokenizer/`
subfolder) is loaded explicitly and passed to the processor: transformers
5.27.1's subfolder resolution silently falls back to the root tokenizer when
the subfolder carries no config.json, which corrupts the word timestamps
(see _CohereProcessor in _packages()).

The model weights are Apache 2.0 (docs/licensing.md).

The `torch`/`transformers` packages are imported lazily so the core install
— and the CPU-only store builds — never touch them (like granite/parakeet: a
missing extra degrades with an install hint instead of failing to import).
"""

from dataclasses import dataclass
from pathlib import Path

import numpy as np

from . import engines, runtime, session_log, torch_backend
from .torch_backend import (
    cpu_torch_build as cpu_torch_build,
    missing_deps as missing_deps,
)
from .model_cache import (
    PREFETCHED,
    VALIDATED_MESSAGE,
    ModelValidationError,
    cache_root,
    download_progress,
    has_json_object,
    native_tools_dir,
    report_download_error,
)


# Sizes the AutoModelForSpeechSeq2Seq adapter runs (verified against the Hub
# 2026-12-27: both official Apache-2.0 weights; the dict keeps room for a
# later version without a code change, like parakeet's).
COHERE_MODELS = {
    "2.0-nano": "CohereLabs/cohere-transcribe-2.0-nano",
    "2.0": "CohereLabs/cohere-transcribe-2.0",
}

# The language codes the model accepts — the upstream processor's own set
# (transformers, models/cohere_asr_v2 processing: LANGUAGES). An "auto" or
# empty config value means the model detects (the <|unklang|> template
# token); anything outside this set degrades to detection with a log line
# rather than failing a session over a hint.
COHERE_LANGUAGES = frozenset(
    {"ar", "de", "el", "en", "es", "fr", "it", "ja", "ko", "nl", "pl", "pt", "vi", "zh"}
)

# Display extras per size (download size + short note) for `tays models`
# and the settings window. A size missing here still lists with a generic
# note, so a new Cohere release needs no code change. The size counts the
# safetensors + config + tokenizer files the transformers path loads — the
# repo's tests/ audio and samples.json are the model author's fixtures and
# are not downloaded, and the small fp8_scales.safetensors is for an fp8
# runtime, not the bf16 path (#690).
COHERE_INFO = {
    "2.0-nano": (
        "0.9 GB",
        "cohere transcribe 2 nano - 450M parameters, 14 languages; "
        "word timestamps; Apache-2.0; needs the [cohere] extra (torch)",
    ),
    "2.0": (
        "4.3 GB",
        "cohere transcribe 2 - 2.15B parameters, 14 languages; "
        "word timestamps; Apache-2.0; needs the [cohere] extra (torch)",
    ),
}

# The files the transformers path loads (verified against the Hub tree,
# 2026-12-27): configs + tokenizer + the alignment tokenizer's subfolder
# (the CTC head's vocabulary, which align_word_timestamps needs) + the
# standalone chat template + safetensors. fnmatch's `*` crosses `/`, so
# *.json also covers alignment_tokenizer/; tests/ is ignored because it
# carries the model author's audio fixtures (parakeet skips its .nemo/.gguf
# for the same reason — #690).
COHERE_FILES = ["*.json", "*.jinja", "*.safetensors"]
COHERE_IGNORE = ["tests/*"]


@dataclass
class CohereModel:
    """The bundle the session's `model` seam carries: torch (for no_grad),
    the processor, and the speech-seq2seq model."""

    torch: object
    processor: object
    model: object


@dataclass
class CohereWord:
    """One word with timestamps in seconds — the shape the session's word
    gate consumes (the same attributes faster-whisper's Word carries)."""

    word: str
    start: float
    end: float


class CohereNotCachedError(engines.ModelSetupError):
    """strict-offline build found no cached weights — kept distinct from the
    device-failure error so the cuda ladder never masks it."""


class CohereToolsMissing(engines.ModelSetupError):
    """A direct optional dependency is absent, so prefetch can only check files."""


def tools_hint() -> str:
    if native_tools_dir() is not None:
        # #994: the button owns uv now — it resolves it beyond PATH and the
        # published packages provide it; no user prerequisite to install first.
        return "Choose Install system tools in Settings."
    return "Choose Install system tools in Settings or run pip install tays[cohere] in a pip virtual environment."


def tools_missing_message() -> str:
    """The cohere twin of granite's/parakeet's: the one install hint for a
    missing or incomplete chain, shared by _packages and the start
    preflight."""
    target = native_tools_dir()
    if target and target.is_dir():
        return "Incomplete Cohere tools. Retry Install system tools in Settings."
    return (
        "engine=cohere needs the optional [cohere] extra. "
        f"{tools_hint()} Whisper is unaffected — "
        'set engine = "whisper" to keep the default.'
    )


def not_cached_message() -> str:
    """The one cache-miss hint, shared by the load path and the start
    preflight (lifecycle)."""
    return (
        "Cohere model is not cached. Run `tays download --engine cohere` "
        "before starting strict offline dictation."
    )


def _alignment_subfolder(repo) -> Path:
    """The snapshot's `alignment_tokenizer/` subfolder — the CTC head's own
    vocabulary. `repo` is a Hub repo id (resolved from the cache, no network,
    the same patterns the download twins use) or the local snapshot directory
    itself (the download-validation path)."""
    if Path(repo).is_dir():
        return Path(repo) / "alignment_tokenizer"
    from huggingface_hub import snapshot_download

    directory = snapshot_download(
        repo,
        cache_dir=str(cache_root()),
        local_files_only=True,
        allow_patterns=["alignment_tokenizer/*"],
        token=False,
    )
    return Path(directory) / "alignment_tokenizer"


def _packages():
    with torch_backend.import_tools(CohereToolsMissing, tools_missing_message) as torch:
        from transformers import AutoModelForSpeechSeq2Seq, AutoProcessor

        class _CohereProcessor(AutoProcessor):
            """AutoProcessor with the alignment tokenizer loaded explicitly.

            transformers 5.27.1 resolves the `alignment_tokenizer/`
            subfolder through AutoTokenizer, which looks for a config.json
            inside the subfolder first; the official weight repos ship none,
            so the load silently falls back to the ROOT tokenizer — a
            different vocabulary (spike 2026-12-27: ▁ = 13764 vs 14964,
            "the" = 527 vs 273). CTC labels from the wrong vocabulary stretch
            word times across the whole clip and crash the aligner on
            multi-chunk audio (over 35 s). ProcessorMixin prefers a
            user-provided sub-processor over loading one, so passing the
            subfolder tokenizer in explicitly is deterministic on every
            version — and keeps working when the deprecated fallback is
            removed upstream.
            """

            @classmethod
            def from_pretrained(cls, repo, **kwargs):
                from transformers import AutoTokenizer

                subfolder = _alignment_subfolder(repo)
                if not subfolder.is_dir():
                    raise ModelValidationError(
                        f"{repo}: no alignment_tokenizer/ subfolder — the "
                        "word timestamps need the CTC head's own vocabulary "
                        "(the official Cohere Transcribe weights carry it)."
                    )
                align = AutoTokenizer.from_pretrained(
                    str(subfolder), local_files_only=True
                )
                return super().from_pretrained(
                    repo, alignment_tokenizer=align, **kwargs
                )

        return torch, AutoModelForSpeechSeq2Seq, _CohereProcessor


def repo_for(name) -> str:
    """A cohere model name -> Hugging Face repo id (the short size names
    map to the official repos, case-insensitively; anything else — e.g. a
    full 'owner/repo' id — is accepted as-is for advanced use, the
    parakeet/granite stance)."""
    n = str(name).strip()
    return COHERE_MODELS.get(n.lower(), n)


def repo_id():
    """Config `cohere_model` -> Hugging Face repo id."""
    return repo_for(runtime.CFG.get("cohere_model"))


def model_label(cfg=None) -> str:
    """Short status label for live.json / `tays status` (a full repo id is an
    implementation detail — it reports the generic label)."""
    cfg = runtime.CFG if cfg is None else cfg
    name = str(cfg.get("cohere_model")).strip().lower()
    return f"cohere-transcribe-{name}" if name in COHERE_MODELS else "cohere"


def build_cohere_model():
    """Load Cohere Transcribe using the configured device and offline policy."""
    return torch_backend.build_model(
        name="cohere",
        display_name="Cohere Transcribe",
        repo=repo_id(),
        label=model_label(),
        packages=_packages(),
        bundle=CohereModel,
        cache_error=CohereNotCachedError,
        cache_message=not_cached_message,
    )


def _language_hint() -> str | None:
    """The configured cohere language for the decode, or None to let the
    model detect. An unsupported code degrades to detection with a log
    line — a hint is an optimisation, never a reason to fail a session."""
    lang = str(runtime.COHERE_LANG).strip().lower()
    if lang in ("", "auto"):
        return None
    if lang not in COHERE_LANGUAGES:
        session_log.log(f"cohere: unsupported language {lang!r} - detecting instead")
        return None
    return lang


def transcribe_words(model, audio, prompt=None):
    """One round: 16 kHz float32 mono -> word-timestamped words.

    Greedy decode with the alignment heads on (return_alignment_logits: the
    word timestamp (CTC) head gives 80 ms times, the word boundary head
    refines them to 10 ms spectrogram frames — one encoder pass, gate-
    verified call shape, #690). The `prompt` (committed tail) is ignored —
    the model documents no prompt/context API.

    Audio over the feature extractor's chunk length is split at quiet
    points; audio_chunk_index rejoins the chunks in decode and shifts the
    word times by their chunk starts in align_word_timestamps, so long
    rounds come back as one word list. Silence decodes to no text and no
    words — the round loop holds an empty answer, never a crash.

    Extraction runs on CPU — one 16 kHz buffer — and inputs.to() moves
    everything after (the parakeet lesson: a GPU-built stft window meets a
    CPU waveform tensor otherwise). Returns [] when the decode yields no
    words (words without a CTC label, such as punctuation-only pieces, are
    left out by the aligner).
    """
    # No device= on the processor call: apply_transcription_request builds
    # the mel features itself; .to() moves them with the prompt after.
    language = _language_hint()
    inputs = model.processor.apply_transcription_request(
        [np.asarray(audio, dtype=np.float32)],
        language=language,
        transcript_mode="verbatim",
    )
    inputs.to(model.model.device, dtype=model.model.dtype)
    with model.torch.no_grad():
        output = model.model.generate(**inputs, return_alignment_logits=True)
    texts = model.processor.decode(
        output.sequences,
        skip_special_tokens=True,
        audio_chunk_index=inputs.audio_chunk_index,
    )
    timestamps = model.processor.align_word_timestamps(
        texts,
        output.alignment_logits,
        inputs.attention_mask,
        language=language,
        audio_chunk_index=inputs.audio_chunk_index,
    )
    # Batched input -> one dict per audio; normalise the single-audio call.
    if isinstance(timestamps, list) and timestamps:
        timestamps = timestamps[0]
    return [
        CohereWord(
            word["text"], float(word["timestamp"][0]), float(word["timestamp"][1])
        )
        for word in timestamps.get("chunks", [])
    ]


def warmup_cohere(model):
    """One throwaway zero decode, so the first real round isn't penalised."""
    transcribe_words(model, np.zeros(runtime.SR, dtype=np.float32))


# ---- cache + explicit download (the cohere twins of model_cache) ------------
def _has_cohere_files(directory: Path) -> bool:
    """Check snapshot metadata and weight presence without importing the
    runtime. Stricter than the parakeet twin's any-safetensors check: the
    repo also carries a small fp8_scales.safetensors, so the check names
    model.safetensors — the file the bf16 transformers path loads."""
    if not has_json_object(directory / "config.json"):
        return False
    try:
        weights = directory / "model.safetensors"
        return weights.is_file() and weights.stat().st_size > 0
    except OSError:
        return False


def cached_cohere(name) -> Path | None:
    """The local snapshot directory when the cohere model is fully cached
    (no network is made), else None — the twin of cached_parakeet (GUI
    availability marks use it). Same allow/ignore patterns as the download
    twin, so both see the same file set."""
    try:
        from huggingface_hub import snapshot_download

        directory = Path(
            snapshot_download(
                repo_for(name),
                cache_dir=str(cache_root()),
                local_files_only=True,
                allow_patterns=COHERE_FILES,
                ignore_patterns=COHERE_IGNORE,
                token=False,
            )
        )
        return directory if _has_cohere_files(directory) else None
    except Exception:
        return None


def download_cohere(name, *, force: bool = False) -> int:
    """Download and check the snapshot, distinguishing prefetch from a full load."""
    try:
        from huggingface_hub import snapshot_download

        with download_progress():
            directory = Path(
                snapshot_download(
                    repo_for(name),
                    cache_dir=str(cache_root()),
                    force_download=force,
                    allow_patterns=COHERE_FILES,
                    ignore_patterns=COHERE_IGNORE,
                    token=False,
                )
            )
        if not _has_cohere_files(directory):
            raise ModelValidationError
        if not torch_backend.validate_snapshot(
            directory, _packages, CohereToolsMissing
        ):
            print(
                "Cohere model downloaded (file check only). Install the [cohere] extra and repeat tays download with the same engine and model to verify it."
            )
            return PREFETCHED
    except Exception as error:
        return report_download_error(error)
    print(VALIDATED_MESSAGE)
    return 0


def _register() -> None:
    def download(model=None, force=False):
        return download_cohere(
            str(model or runtime.CFG.get("cohere_model")), force=force
        )

    engines.register(
        engines.EngineProvider(
            name="cohere",
            has_word_timestamps=True,
            build=build_cohere_model,
            warmup=warmup_cohere,
            transcribe_words=transcribe_words,
            label=lambda: "Cohere Transcribe",
            download=download,
        )
    )


_register()
