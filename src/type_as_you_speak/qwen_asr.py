# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""Qwen3-ASR engine (config `engine = "qwen"`): the official `qwen-asr`
package, transformers backend, in-process — the same install story as
faster-whisper, but an optional extra (multi-GB torch/transformers).

  build_qwen_model()  — device ladder + strict-offline cache check
  transcribe_qwen()   — one text blob per call (NO word timestamps — the
                        session's wordless commit gate settles readings
                        across rounds; see session.do_round_qwen)
  language_name()     — config `language` (Whisper code) -> Qwen name

The `qwen_asr` package is imported lazily so the core install — and the
CPU-only store builds — never touch it (like `tays gui` with the [gui]
extra: it degrades with an install hint instead of failing to import).
"""
import errno
import sys
from pathlib import Path

import numpy as np

from . import runtime
from .model_cache import DOWNLOAD_ERRORS, ModelValidationError, cache_root


# Official Qwen3-ASR sizes (2026-12-10: 0.6B and 1.7B are the only two).
QWEN_SIZES = {
    "0.6b": "Qwen/Qwen3-ASR-0.6B",
    "1.7b": "Qwen/Qwen3-ASR-1.7B",
}

# Whisper language codes -> Qwen3-ASR language names (the two engines share
# one `language` setting; Qwen speaks names, Whisper speaks codes). Anything
# not mapped -> None = auto-detect (Qwen identifies its 52 languages itself).
_WHISPER_TO_QWEN = {
    "en": "English", "zh": "Chinese", "yue": "Cantonese", "de": "German",
    "fr": "French", "es": "Spanish", "pt": "Portuguese", "id": "Indonesian",
    "it": "Italian", "ko": "Korean", "ru": "Russian", "th": "Thai",
    "vi": "Vietnamese", "ja": "Japanese", "tr": "Turkish", "hi": "Hindi",
    "ms": "Malay", "nl": "Dutch", "sv": "Swedish", "da": "Danish",
    "fi": "Finnish", "pl": "Polish",
}


def _package():
    """The qwen_asr package, or a clear install hint if the [qwen] extra is
    missing — never a bare ImportError."""
    try:
        import qwen_asr
    except ImportError as error:
        raise RuntimeError(
            "engine=qwen needs the optional [qwen] extra: "
            "`pip install type-as-you-speak[qwen]` (installs the official "
            "qwen-asr package). Whisper is unaffected — "
            'set engine = "whisper" to keep the default.') from error
    return qwen_asr


def repo_for(name) -> str:
    """A qwen model name -> Hugging Face repo id (the short size names map
    to the official repos, case-insensitively; anything else — e.g. a full
    'owner/repo' id — is accepted as-is for advanced use)."""
    n = str(name).strip()
    return QWEN_SIZES.get(n.lower(), n)


def repo_id():
    """Config `qwen_model` -> Hugging Face repo id."""
    return repo_for(runtime.CFG.get("qwen_model", "0.6b"))


def model_label():
    """Short status label for live.json / `tays status`."""
    name = str(runtime.CFG.get("qwen_model", "0.6b")).strip().lower()
    return f"qwen3-asr-{name}" if name in QWEN_SIZES else "qwen3-asr"


def language_name():
    """Config `language` for the Qwen engine: the mapped name, or None for
    auto-detection (an unmapped code would otherwise raise)."""
    code = str(runtime.CFG.get("language", "")).strip().lower()
    name = _WHISPER_TO_QWEN.get(code)
    if name is None and code:
        runtime._log(f"qwen: language {code!r} not mapped — auto-detecting")
    return name


def build_qwen_model():
    """Load Qwen3-ASR from config (device ladder + offline cache check).

    device:
      auto (default) — CUDA if torch sees one, else CPU (logged).
      cuda           — force the GPU; fail clearly rather than fall back.
      cpu            — force CPU (float32); never touch the GPU.
    Precision: bfloat16 on the GPU (the package's native training dtype),
    float32 on CPU. strict_offline: the weights must already be in the
    Hugging Face cache — a missing model is a clear error, not a download
    (same contract as models._load_model).
    """
    qwen_asr = _package()  # first: the install hint beats a torch import error
    import torch

    repo = repo_id()
    label = model_label()
    device = str(runtime.CFG.get("device", "auto")).lower()
    offline = bool(runtime.CFG.get("strict_offline", True))

    def _load(device_map, dtype):
        try:
            return qwen_asr.Qwen3ASRModel.from_pretrained(
                repo, device_map=device_map, dtype=dtype,
                local_files_only=offline)
        except Exception as error:
            if offline and type(error).__name__ in (
                    "LocalEntryNotFoundError", "EntryNotFoundError",
                    "RepositoryNotFoundError"):
                raise RuntimeError(
                    "Qwen model is not cached. Use `tays download` (or the "
                    "GUI Download button) before strict offline dictation.") from error
            raise

    if device == "cpu":
        runtime._log(f"qwen model: {repo} on cpu (float32) [device=cpu]")
        runtime.RUNTIME.update(model=label, device="cpu")
        return _load("cpu", torch.float32)

    try:
        if not torch.cuda.is_available():
            raise RuntimeError("no CUDA device visible to torch")
        m = _load("cuda:0", torch.bfloat16)
    except Exception as error:
        if device == "cuda":
            raise RuntimeError(
                "device=cuda was requested but the Qwen3-ASR model could not "
                "load on the GPU. Check the NVIDIA driver and that CUDA torch "
                "is installed in the [qwen] extra's environment.") from error
        runtime._log(f"qwen: GPU unavailable ({type(error).__name__}) — cpu")
        runtime._log(f"qwen model: {repo} on cpu (float32)")
        runtime.RUNTIME.update(model=label, device="cpu")
        return _load("cpu", torch.float32)

    runtime._log(f"qwen model: {repo} on cuda (bfloat16)")
    runtime.RUNTIME.update(model=label, device="cuda")
    return m


def transcribe_qwen(model, audio, context=None):
    """One round: 16 kHz float32 mono -> (language, text).

    Qwen3-ASR `transcribe` already parses the `language X<asr_text>`
    envelope (returns one ASRTranscription per input) — no word timestamps;
    the wordless commit gate in session.do_round_qwen settles the reading
    across rounds instead of per word.
    """
    results = model.transcribe(
        audio=(np.asarray(audio, dtype=np.float32), runtime.SR),
        context=str(context or ""),
        language=language_name(),
    )
    r = results[0]
    lang = str(getattr(r, "language", "") or "").strip()
    text_ = str(getattr(r, "text", "") or "").strip()
    return lang, text_


# ---- cache + explicit download (the qwen twins of model_cache) ---------------
def _has_qwen_files(directory: Path) -> bool:
    """Cheap offline-readiness check: a non-empty config.json plus at least
    one non-empty weight file. (The real load happens at first use, or
    during `tays download` when the [qwen] extra is installed.)"""
    try:
        cfg = directory / "config.json"
        if not cfg.is_file() or cfg.stat().st_size == 0:
            return False
        return any(
            f.suffix == ".safetensors" and f.is_file() and f.stat().st_size > 0
            for f in directory.glob("*.safetensors"))
    except OSError:
        return False


def cached_qwen(name) -> Path | None:
    """The local snapshot directory when the Qwen model is fully cached
    (no network is made), else None — the qwen twin of
    model_cache.cached_model_path (GUI availability marks use it)."""
    try:
        from huggingface_hub import snapshot_download

        directory = Path(snapshot_download(
            repo_for(name),
            cache_dir=str(cache_root()),
            local_files_only=True,
            token=False,
        ))
        return directory if _has_qwen_files(directory) else None
    except Exception:
        return None


def _validate_qwen_load(directory: Path) -> None:
    """A full model load to catch corrupt weights — the twin of the
    faster-whisper validation load. Needs the [qwen] extra; without it a
    download is still a useful pre-fetch, so the file check stands alone
    (and is said, so it isn't mistaken for a full validation)."""
    try:
        package = _package()   # RuntimeError (install hint) if the extra is missing
        import torch
    except (ImportError, RuntimeError):
        print("(no [qwen] extra in this environment — file check only. "
              "A full load-validation runs after `pip install "
              "type-as-you-speak[qwen]`. Dictation with engine=qwen needs "
              "the extra either way.)")
        return

    try:
        if torch.cuda.is_available():
            model = package.Qwen3ASRModel.from_pretrained(
                str(directory), device_map="cuda:0",
                dtype=torch.bfloat16, local_files_only=True)
        else:
            model = package.Qwen3ASRModel.from_pretrained(
                str(directory), device_map="cpu",
                dtype=torch.bfloat16, local_files_only=True)
        del model
    except Exception as error:
        raise ModelValidationError from error


def download_qwen(name, *, force: bool = False) -> int:
    """Download a Qwen3-ASR model into the Hugging Face cache and validate
    it — the qwen twin of model_cache.download_command with the SAME exit
    codes (0 ok, 1 failed, 2 disk full, 3 unavailable, 4 validation)."""
    try:
        from huggingface_hub import snapshot_download

        directory = Path(snapshot_download(
            repo_for(name),
            cache_dir=str(cache_root()),
            force_download=force,
            token=False,
        ))
        if not _has_qwen_files(directory):
            raise ModelValidationError
        _validate_qwen_load(directory)
    except Exception as error:
        code = 1
        if isinstance(error, ModelValidationError):
            code = 4
        elif isinstance(error, OSError) and error.errno in (
                errno.ENOSPC, getattr(errno, "EDQUOT", errno.ENOSPC)):
            code = 2
        elif getattr(getattr(error, "response", None), "status_code", None) in (
                401, 403, 404):
            code = 3
        print(DOWNLOAD_ERRORS[code], file=sys.stderr)
        return code
    print("Model downloaded and validated for offline use.")
    return 0
