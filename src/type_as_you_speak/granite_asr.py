# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""Granite Speech engine (config `engine = "granite"`): IBM's granite-speech
models via transformers, in-process — the same install story as whisper, but
an optional extra (the multi-GB torch/transformers chain).

  build_granite_model()  — device ladder + strict-offline cache check
  transcribe_granite()   — one text blob per call (NO word timestamps — the
                           session's wordless commit gate settles readings
                           across rounds; see session.do_round_blob)
  warmup_granite()       — one throwaway zero decode before capture opens

The model card documents no prompt/context API, so the session's committed-
tail prompt is ignored here — gate-verified behaviour (#274, 2026-12-14):
zero bait deviation, clean pause composites, WER 0.0–0.083 on the fixture
set. The `torch`/`transformers` packages are imported lazily so the core
install — and the CPU-only store builds — never touch them (like `tays gui`
with the [gui] extra: it degrades with an install hint instead of failing
to import).
"""
import errno
import os
import sys
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from . import engines, runtime
from .model_cache import (
    DOWNLOAD_ERRORS, ModelValidationError, cache_root, failure_cause_line,
)


# Sizes the AutoModelForCTC adapter runs (2026-12-15, checked against the
# Hub: the CTC family - the 470M TurboCTC - is the only release it loads;
# IBM's other granite-speech models are different architectures, the
# autoregressive 2b/4.x line and the custom_code 4.1/3.x families). The
# dict keeps room for the next CTC release without a code change.
GRANITE_SIZES = {
    "470m": "ibm-granite/granite-speech-5.0-470m-turboctc",
}

# Display extras per size (download size + short note) for `tays models`
# and the settings window. A size missing here still lists with a generic
# note, so a new granite release needs no code change.
GRANITE_INFO = {
    "470m": ("946 MB", "granite-speech-5.0 TurboCTC - native punctuation; "
                       "needs the [granite] extra (torch)"),
}


@dataclass
class GraniteModel:
    """The bundle the session's `model` seam carries: torch (for no_grad),
    the processor, and the CTC model."""
    torch: object
    processor: object
    model: object


class GraniteNotCachedError(RuntimeError):
    """strict-offline build found no cached weights — kept distinct from the
    device-failure error so the cuda ladder never masks it."""


def _packages():
    """(torch, AutoModelForCTC, AutoProcessor), or a clear install hint if
    the [granite] extra is missing — never a bare ImportError."""
    try:
        import torch
        import torchaudio  # noqa: F401 — the granite feature extractor
        # requires it; checking it HERE keeps the hint the one error path
        from transformers import AutoModelForCTC, AutoProcessor
    except ImportError as error:
        raise RuntimeError(
            "engine=granite needs the optional [granite] extra: "
            "`pip install type-as-you-speak[granite]` (installs torch + "
            "transformers + torchaudio). Whisper is unaffected — "
            'set engine = "whisper" to keep the default.') from error
    return torch, AutoModelForCTC, AutoProcessor


def missing_deps() -> list[str]:
    """The [granite] extra's packages that are NOT importable from this
    interpreter — find_spec only, no import and no side effects, so the
    settings window can call it on every engine switch without ever
    loading torch (issue #274 step 5: the Install-tools button).
    torchaudio counts: transformers' granite feature extractor requires
    it, so "installed ✓" must mean the engine can actually run."""
    import importlib.util
    missing = []
    for name in ("torch", "transformers", "torchaudio"):
        try:
            found = importlib.util.find_spec(name) is not None
        except (ImportError, ValueError):
            found = False
        if not found:
            missing.append(name)
    return missing


def cpu_torch_build() -> bool:
    """True when the installed torch is the CPU-only build — the +cpu
    local label in its dist-info metadata ("2.15.0+cpu" vs "2.15.0",
    verified 2026-12-15), read without importing torch — the same
    no-import discipline as missing_deps(). Absent or unreadable
    metadata reads False: the GPU-capable assumption is the safe
    direction (a missed GPU would strand the machine until a reinstall,
    while a false GPU only costs disk)."""
    import importlib.metadata
    try:
        return importlib.metadata.version("torch").endswith("+cpu")
    except importlib.metadata.PackageNotFoundError:
        return False


def repo_for(name) -> str:
    """A granite model name -> Hugging Face repo id (the short size names map
    to the official repos, case-insensitively; anything else — e.g. a full
    'owner/repo' id — is accepted as-is for advanced use)."""
    n = str(name).strip()
    return GRANITE_SIZES.get(n.lower(), n)


def repo_id():
    """Config `granite_model` -> Hugging Face repo id."""
    return repo_for(runtime.CFG.get("granite_model", "470m"))


def model_label(cfg=None) -> str:
    """Short status label for live.json / `tays status` (a full repo id is an
    implementation detail — it reports the generic label)."""
    cfg = runtime.CFG if cfg is None else cfg
    name = str(cfg.get("granite_model", "470m")).strip().lower()
    return f"granite-speech-{name}" if name in GRANITE_SIZES else "granite-speech"


def _no_hub_kernels() -> None:
    """transformers' hub-kernels integration resolves fused kernels from
    the Hub at load time (local_files_only does not cover the trust
    check) — a network call that strict-offline sessions seccomp-block,
    surfacing as a ValueError the device ladder misread as a GPU failure
    (root-caused 2026-12-15, walk). The fused path is an optimization;
    granite runs eager. Force the official opt-out regardless of the
    parent environment — the same stance as the telemetry opt-outs."""
    os.environ["USE_HUB_KERNELS"] = "NO"


def build_granite_model():
    """Load Granite Speech from config (device ladder + offline cache check).

    device:
      auto (default) — CUDA if torch sees one, else CPU (logged).
      cuda           — force the GPU; fail clearly rather than fall back.
      cpu            — force CPU (float32); never touch the GPU.
    Precision: bfloat16 on the GPU, float32 on CPU (gate-verified).
    strict_offline: the weights must already be in the Hugging Face cache —
    a missing model is a clear error, not a download (same contract as
    models._load_model).
    """
    _no_hub_kernels()
    torch, AutoModelForCTC, AutoProcessor = _packages()  # hint beats import errors

    repo = repo_id()
    label = model_label()
    device = str(runtime.CFG.get("device", "auto")).lower()
    offline = bool(runtime.CFG.get("strict_offline", True))

    def _load(device_map, dtype):
        try:
            processor = AutoProcessor.from_pretrained(repo, local_files_only=offline)
            model = AutoModelForCTC.from_pretrained(
                repo, device_map=device_map, dtype=dtype,
                local_files_only=offline)
            model.eval()
            return GraniteModel(torch, processor, model)
        except Exception as error:
            if offline and type(error).__name__ in (
                    "LocalEntryNotFoundError", "EntryNotFoundError",
                    "RepositoryNotFoundError"):
                # The pre-fetch twin of this error is `tays download`
                # (engine-aware since #274 step 5): with engine=granite it
                # fetches the configured granite model and validates it.
                raise GraniteNotCachedError(
                    "Granite model is not cached. Pre-fetch it with:\n"
                    "  tays download\n"
                    "(fetches the configured granite model into the Hugging "
                    "Face cache and validates it for offline dictation; "
                    "the [granite] extra is only needed to actually run it)."
                ) from error
            raise

    if device == "cpu":
        runtime._log(f"granite model: {repo} on cpu (float32) [device=cpu]")
        runtime.RUNTIME.update(model=label, device="cpu")
        return _load("cpu", torch.float32)

    try:
        if not torch.cuda.is_available():
            raise RuntimeError("no CUDA device visible to torch")
        bundle = _load("cuda:0", torch.bfloat16)
    except Exception as error:
        if isinstance(error, GraniteNotCachedError):
            raise   # a missing cache is not a GPU problem — never mask it
        if device == "cuda":
            raise RuntimeError(
                "device=cuda was requested but the Granite Speech model could "
                f"not load on the GPU ({type(error).__name__}). Check the "
                "NVIDIA driver and that CUDA torch is installed in the "
                "[granite] extra's environment."
            ) from error
        runtime._log(f"granite: GPU unavailable ({type(error).__name__}) — cpu")
        runtime._log(f"granite model: {repo} on cpu (float32)")
        runtime.RUNTIME.update(model=label, device="cpu")
        return _load("cpu", torch.float32)

    runtime._log(f"granite model: {repo} on cuda (bfloat16)")
    runtime.RUNTIME.update(model=label, device="cuda")
    return bundle


def transcribe_granite(model, audio, prompt=None):
    """One round: 16 kHz float32 mono -> one text blob.

    Non-autoregressive greedy CTC decode (gate-verified). The `prompt`
    (committed tail) is ignored — the model card documents no prompt/context
    API. No word timestamps: the wordless commit gate in session.do_round_blob
    settles the reading across rounds instead of per word.
    """
    inputs = model.processor([np.asarray(audio, dtype=np.float32)],
                             sampling_rate=runtime.SR, device=model.model.device)
    inputs.to(model.model.device, dtype=model.model.dtype)
    with model.torch.no_grad():
        outputs = model.model.generate(**inputs)
    return str(model.processor.batch_decode(outputs, skip_special_tokens=True)[0]).strip()


def warmup_granite(model):
    """One throwaway zero decode, so the first real round isn't penalised."""
    transcribe_granite(model, np.zeros(runtime.SR, dtype=np.float32))


# ---- cache + explicit download (the granite twins of model_cache) -------------
def _has_granite_files(directory: Path) -> bool:
    """Cheap offline-readiness check: a non-empty config.json plus at least
    one non-empty weight file (the repo ships model.safetensors). The real
    load happens at first use, or during `tays download` when the [granite]
    extra is installed."""
    try:
        cfg = directory / "config.json"
        if not cfg.is_file() or cfg.stat().st_size == 0:
            return False
        return any(
            f.suffix == ".safetensors" and f.is_file() and f.stat().st_size > 0
            for f in directory.glob("*.safetensors"))
    except OSError:
        return False


def cached_granite(name) -> Path | None:
    """The local snapshot directory when the granite model is fully cached
    (no network is made), else None — the twin of model_cache.cached_model_path
    (GUI availability marks use it)."""
    try:
        from huggingface_hub import snapshot_download

        directory = Path(snapshot_download(
            repo_for(name),
            cache_dir=str(cache_root()),
            local_files_only=True,
            token=False,
        ))
        return directory if _has_granite_files(directory) else None
    except Exception:
        return None


def _validate_granite_load(directory: Path) -> None:
    """A full model load to catch corrupt weights — the twin of the
    faster-whisper validation load. Needs the [granite] extra; without it a
    download is still a useful pre-fetch, so the file check stands alone
    (and is said, so it isn't mistaken for a full validation)."""
    _no_hub_kernels()
    try:
        _torch, AutoModelForCTC, AutoProcessor = _packages()
    except RuntimeError:
        print("(no [granite] extra in this environment — file check only. "
              "A full load-validation runs after `pip install "
              "type-as-you-speak[granite]`. Dictation with engine=granite "
              "needs the extra either way.)")
        return

    import torch

    try:
        device_map = "cuda:0" if torch.cuda.is_available() else "cpu"
        dtype = torch.bfloat16 if device_map != "cpu" else torch.float32
        AutoProcessor.from_pretrained(str(directory), local_files_only=True)
        model = AutoModelForCTC.from_pretrained(
            str(directory), device_map=device_map, dtype=dtype,
            local_files_only=True)
        model.eval()
        del model
    except Exception as error:
        raise ModelValidationError from error


def download_granite(name, *, force: bool = False) -> int:
    """Download a Granite Speech model into the Hugging Face cache and
    validate it — the twin of model_cache.download_command with the SAME
    exit codes (0 ok, 1 failed, 2 disk full, 3 unavailable, 4 validation)."""
    try:
        from huggingface_hub import snapshot_download

        directory = Path(snapshot_download(
            repo_for(name),
            cache_dir=str(cache_root()),
            force_download=force,
            token=False,
        ))
        if not _has_granite_files(directory):
            raise ModelValidationError
        _validate_granite_load(directory)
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
        print(failure_cause_line(error), file=sys.stderr)
        return code
    print("Model downloaded and validated for offline use.")
    return 0


def _register() -> None:
    def download(model=None, force=False):
        return download_granite(
            str(model or runtime.CFG.get("granite_model", "470m")), force=force)

    engines.register(engines.EngineProvider(
        name="granite",
        has_word_timestamps=False,
        build=build_granite_model,
        warmup=warmup_granite,
        transcribe=transcribe_granite,
        label=lambda: "Granite Speech",
        download=download,
    ))


_register()
