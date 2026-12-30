# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""Granite Speech engine (config `engine = "granite"`): IBM's granite-speech
models via transformers, in-process — the same install story as whisper, but
an optional extra (the multi-GB torch/transformers chain).

  build_granite_model()  — device ladder + strict-offline cache check
  transcribe_granite()   — one text blob per call (NO word timestamps — the
                           session's wordless commit gate settles readings
                           across rounds; see session._round_blob)
  warmup_granite()       — one throwaway zero decode before capture opens

The model card documents no prompt/context API, so the session's committed-
tail prompt is ignored here — gate-verified behaviour (#274, 2026-12-14):
zero bait deviation, clean pause composites, WER 0.0–0.083 on the fixture
set. The `torch`/`transformers` packages are imported lazily so the core
install — and the CPU-only store builds — never touch them (like `tays gui`
with the [gui] extra: it degrades with an install hint instead of failing
to import).
"""

from dataclasses import dataclass
from pathlib import Path

import numpy as np

from . import engines, runtime, torch_backend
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
    "470m": (
        "946 MB",
        "granite-speech-5.0 TurboCTC - native punctuation; "
        "needs the [granite] extra (torch)",
    ),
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
        # #994: the button owns uv now — it resolves it beyond PATH and the
        # published packages provide it; no user prerequisite to install first.
        return "Choose Install system tools in Settings."
    return "Choose Install system tools in Settings or run pip install tays[granite] in a pip virtual environment."


def tools_missing_message() -> str:
    """The one install hint for a missing or incomplete [granite] chain —
    shared by the _packages raise paths and the start preflight in
    lifecycle, so a refused start says exactly what the session would have
    said (#288 first-load walk)."""
    target = native_tools_dir()
    if target and target.is_dir():
        return "Incomplete Granite tools. Retry Install system tools in Settings."
    return (
        "engine=granite needs the optional [granite] extra. "
        f"{tools_hint()} Whisper is unaffected — "
        'set engine = "whisper" to keep the default.'
    )


def not_cached_message() -> str:
    """The one cache-miss hint, shared by the load path and the start
    preflight (lifecycle)."""
    return (
        "Granite model is not cached. Run `tays download --engine granite` "
        "before starting strict offline dictation."
    )


def _packages():
    with torch_backend.import_tools(
        GraniteToolsMissing, tools_missing_message
    ) as torch:
        from transformers import AutoModelForCTC, AutoProcessor

        return torch, AutoModelForCTC, AutoProcessor


def repo_for(name) -> str:
    """A granite model name -> Hugging Face repo id (the short size names map
    to the official repos, case-insensitively; anything else — e.g. a full
    'owner/repo' id — is accepted as-is for advanced use)."""
    n = str(name).strip()
    return GRANITE_SIZES.get(n.lower(), n)


def repo_id():
    """Config `granite_model` -> Hugging Face repo id."""
    return repo_for(runtime.CFG.get("granite_model"))


def model_label(cfg=None) -> str:
    """Short status label for live.json / `tays status` (a full repo id is an
    implementation detail — it reports the generic label)."""
    cfg = runtime.CFG if cfg is None else cfg
    name = str(cfg.get("granite_model")).strip().lower()
    return f"granite-speech-{name}" if name in GRANITE_SIZES else "granite-speech"


def build_granite_model():
    """Load Granite Speech using the configured device and offline policy."""
    return torch_backend.build_model(
        name="granite",
        display_name="Granite Speech",
        repo=repo_id(),
        label=model_label(),
        packages=_packages(),
        bundle=GraniteModel,
        cache_error=GraniteNotCachedError,
        cache_message=not_cached_message,
    )


def transcribe_granite(model, audio, prompt=None):
    """One round: 16 kHz float32 mono -> one text blob.

    Non-autoregressive greedy CTC decode (gate-verified). The `prompt`
    (committed tail) is ignored — the model card documents no prompt/context
    API. No word timestamps: the wordless commit gate in session._round_blob
    settles the reading across rounds instead of per word.
    """
    inputs = model.processor(
        [np.asarray(audio, dtype=np.float32)],
        sampling_rate=runtime.SR,
        device=model.model.device,
    )
    inputs.to(model.model.device, dtype=model.model.dtype)
    with model.torch.no_grad():
        outputs = model.model.generate(**inputs)
    return str(
        model.processor.batch_decode(outputs, skip_special_tokens=True)[0]
    ).strip()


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
            for f in directory.glob("*.safetensors")
        )
    except OSError:
        return False


def cached_granite(name) -> Path | None:
    """The local snapshot directory when the granite model is fully cached
    (no network is made), else None — the twin of model_cache.cached_model_path
    (GUI availability marks use it)."""
    try:
        from huggingface_hub import snapshot_download

        directory = Path(
            snapshot_download(
                repo_for(name),
                cache_dir=str(cache_root()),
                local_files_only=True,
                token=False,
            )
        )
        return directory if _has_granite_files(directory) else None
    except Exception:
        return None


def download_granite(name, *, force: bool = False) -> int:
    """Download and check the snapshot, distinguishing prefetch from a full load."""
    try:
        from huggingface_hub import snapshot_download

        with download_progress():
            directory = Path(
                snapshot_download(
                    repo_for(name),
                    cache_dir=str(cache_root()),
                    force_download=force,
                    token=False,
                )
            )
        if not _has_granite_files(directory):
            raise ModelValidationError
        if not torch_backend.validate_snapshot(
            directory, _packages, GraniteToolsMissing
        ):
            print(
                "Granite model downloaded (file check only). Install the [granite] extra and repeat tays download with the same engine and model to verify it."
            )
            return PREFETCHED
    except Exception as error:
        return report_download_error(error)
    print(VALIDATED_MESSAGE)
    return 0


def _register() -> None:
    def download(model=None, force=False):
        return download_granite(
            str(model or runtime.CFG.get("granite_model")), force=force
        )

    engines.register(
        engines.EngineProvider(
            name="granite",
            has_word_timestamps=False,
            build=build_granite_model,
            warmup=warmup_granite,
            transcribe=transcribe_granite,
            label=lambda: "Granite Speech",
            download=download,
        )
    )


_register()
