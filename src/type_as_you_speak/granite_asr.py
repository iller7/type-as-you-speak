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


class GraniteNotCachedError(engines.ModelSetupError):
    """strict-offline build found no cached weights — kept distinct from the
    device-failure error so the cuda ladder never masks it."""


class GraniteToolsMissing(engines.ModelSetupError):
    """A direct optional dependency is absent, so prefetch can only check files."""


# native_tools_dir moved to model_cache (#288: the per-ABI tools directory is
# shared by granite and parakeet); the import above re-exports it so existing
# callers keep working.


def tools_hint() -> str:
    if native_tools_dir() is not None:
        return "Install uv, then choose Install system tools in Settings."
    return "Choose Install system tools in Settings or run pip install type-as-you-speak[granite] in a pip virtual environment."


def tools_missing_message() -> str:
    """The one install hint for a missing or incomplete [granite] chain —
    shared by the _packages raise paths and the start preflight in
    lifecycle, so a refused start says exactly what the session would have
    said (#288 first-load walk)."""
    target = native_tools_dir()
    if target and target.is_dir():
        return "Incomplete Granite tools. Retry Install system tools in Settings."
    return ("engine=granite needs the optional [granite] extra. "
            f"{tools_hint()} Whisper is unaffected — "
            'set engine = "whisper" to keep the default.')


def not_cached_message() -> str:
    """The one cache-miss hint, shared by the load path and the start
    preflight (lifecycle)."""
    return ("Granite model is not cached. Run `tays download --engine granite` "
            "before starting strict offline dictation.")


def _packages():
    """(torch, AutoModelForCTC, AutoProcessor), or a clear install hint if
    the [granite] extra is missing — never a bare ImportError."""
    # Only the Granite worker needs these imports. Keep bundled packages first and never run .pth files.
    target = native_tools_dir()
    if target and target.is_dir() and str(target) not in sys.path:
        if missing_deps():
            raise GraniteToolsMissing(tools_missing_message())
        index = next((i for i, entry in enumerate(sys.path)
                      if Path(entry).name in {"site-packages", "dist-packages"}), len(sys.path))
        sys.path.insert(index, str(target))
    try:
        import torch
        import torchaudio  # noqa: F401 — the granite feature extractor
        # requires it; checking it HERE keeps the hint the one error path
        from transformers import AutoModelForCTC, AutoProcessor
    except ImportError as error:
        missing = isinstance(error, ModuleNotFoundError) and error.name in {
            "torch", "torchaudio", "transformers"
        }
        failure = GraniteToolsMissing if missing else engines.ModelSetupError
        raise failure(tools_missing_message()) from error
    return torch, AutoModelForCTC, AutoProcessor


def missing_deps() -> list[str]:
    """The [granite] extra's packages that are NOT importable from this
    interpreter — find_spec only, no import and no side effects, so the
    settings window can call it on every engine switch without ever
    loading torch (issue #274 step 5: the Install-tools button).
    torchaudio counts: transformers' granite feature extractor requires
    it, so "installed ✓" must mean the engine can actually run."""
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
    local label in its dist-info metadata ("2.15.0+cpu" vs "2.15.0",
    verified 2026-12-15), read without importing torch — the same
    no-import discipline as missing_deps(). Absent or unreadable
    metadata reads False: the GPU-capable assumption is the safe
    direction (a missed GPU would strand the machine until a reinstall,
    while a false GPU only costs disk)."""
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
            # Transformers can wrap the Hub cache miss in an OSError.
            if offline and any(
                type(cause).__name__ in (
                    "LocalEntryNotFoundError", "EntryNotFoundError", "RepositoryNotFoundError"
                )
                for cause in (error, error.__cause__)
            ):
                raise GraniteNotCachedError(not_cached_message()) from error
            raise

    if device == "cpu":
        runtime._log(f"granite model: {label} on cpu (float32) [device=cpu]")
        runtime.RUNTIME.update(model=label, device="cpu")
        return _load("cpu", torch.float32)

    try:
        if not torch.cuda.is_available():
            raise RuntimeError("no CUDA device visible to torch")
        bundle = _load("cuda:0", torch.bfloat16)
    except Exception as error:
        if isinstance(error, GraniteNotCachedError):
            raise   # a missing cache is not a GPU problem — never mask it
        # The terminal line stays type-only (the #293 sanitisation: backend
        # payloads never reach a shared surface); the private live.log takes
        # the whole reason — the #288 GPU walk left two transient failures
        # as a bare "(RuntimeError)" with no way to root-cause them.
        system._log_line(f"granite GPU failure: {engines.error_detail(error)}")
        if device == "cuda":
            raise engines.ModelSetupError(
                "device=cuda was requested but the Granite Speech model could "
                f"not load on the GPU ({type(error).__name__}). Check the "
                "NVIDIA driver and that CUDA torch is installed in the "
                "[granite] extra's environment."
            ) from error
        runtime._log(f"granite: GPU unavailable ({type(error).__name__}) — cpu")
        runtime._log(f"granite model: {label} on cpu (float32)")
        runtime.RUNTIME.update(model=label, device="cpu")
        return _load("cpu", torch.float32)

    runtime._log(f"granite model: {label} on cuda (bfloat16)")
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
    """Check snapshot metadata and weight presence without importing the runtime."""
    if not has_json_object(directory / "config.json"):
        return False
    try:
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


def _validate_granite_load(directory: Path) -> bool:
    """Return False only when missing optional tools prevent a full local load."""
    _no_hub_kernels()
    try:
        torch, AutoModelForCTC, AutoProcessor = _packages()
    except GraniteToolsMissing:
        return False
    except Exception as error:
        raise ModelToolsError from error
    try:
        AutoProcessor.from_pretrained(str(directory), local_files_only=True)
        model = AutoModelForCTC.from_pretrained(
            str(directory), device_map="cpu", dtype=torch.float32,
            local_files_only=True)
        model.eval()
        return True
    except Exception as error:
        raise ModelValidationError from error


def download_granite(name, *, force: bool = False) -> int:
    """Download and check the snapshot, distinguishing prefetch from a full load."""
    try:
        from huggingface_hub import snapshot_download

        with download_progress():
            directory = Path(snapshot_download(
                repo_for(name),
                cache_dir=str(cache_root()),
                force_download=force,
                token=False,
            ))
        if not _has_granite_files(directory):
            raise ModelValidationError
        if not _validate_granite_load(directory):
            print("Granite model downloaded (file check only). Install the [granite] extra and repeat tays download with the same engine and model to verify it.")
            return PREFETCHED
    except Exception as error:
        return report_download_error(error)
    print(VALIDATED_MESSAGE)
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
