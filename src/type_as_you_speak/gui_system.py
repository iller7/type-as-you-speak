# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""GUI system probing: the project icon, the Hugging Face cache layout,
model-availability checks, and the installed CTranslate2 build's device
count. Card detection itself belongs to gpus.py (#784) — the settings
window reads that owner directly. The settings window (gui_settings) reads
these through this module so tests can patch ``gui.gui_system.<name>``."""

from pathlib import Path

from PySide6.QtGui import QIcon

from . import model_cache


def _icon() -> QIcon | None:
    """The project icon — the canonical copy in the package's icons folder,
    so the window icon resolves on every route (pip included), not just from
    a source checkout."""
    p = Path(__file__).resolve().parent / "icons" / "type-as-you-speak.svg"
    return QIcon(str(p)) if p.is_file() else None


def _hf_hub_dir() -> Path:
    """Where faster-whisper/Hugging Face caches model weights."""
    return model_cache.cache_root()


def _model_available(name: str) -> bool:
    return model_cache.cached_model_path(name) is not None


def _granite_available(name: str) -> bool:
    """The granite twin of _model_available (issue #274 step 5): the weights
    are in the Hugging Face cache. The engine module is imported lazily —
    it is a core-install module (numpy only), but only load it when the
    granite rows are actually shown."""
    from . import granite_asr

    return granite_asr.cached_granite(name) is not None


def _parakeet_available(name: str) -> bool:
    """The parakeet twin (#288): same lazy-import contract as granite's."""
    from . import parakeet_asr

    return parakeet_asr.cached_parakeet(name) is not None


def _cohere_available(name: str) -> bool:
    """The cohere twin (#690): same lazy-import contract as granite's."""
    from . import cohere_asr

    return cohere_asr.cached_cohere(name) is not None


def _any_model_cached() -> bool:
    """Any engine's weights in the local cache — the journey's first-run
    signal (#1083 QA walk): a user who already has models on the machine
    is not a first-run user, and the step-one language follows the
    distinction. Composed from the four availability checks above (the
    patchable surface), over every standard weight — the multilingual
    twins are separate cache entries. Short-circuits on the first hit."""
    from . import gui_data

    names = [en for en, _ml in gui_data.MODEL_RANKS]
    names += [ml for _en, ml in gui_data.MODEL_RANKS if ml not in names]
    if any(_model_available(name) for name in names):
        return True
    if any(_cohere_available(name) for name in gui_data._cohere_sizes()):
        return True
    if any(_granite_available(name) for name in gui_data._granite_sizes()):
        return True
    return any(_parakeet_available(name) for name in gui_data._parakeet_sizes())


def _gpu_count() -> int | None:
    """GPUs the INSTALLED CTranslate2 build can actually use (via the HIP
    layer this covers ROCm too). 0 = no usable GPU with this build (CPU-only
    wheel, or no GPU). None = ctranslate2 not importable (fall back to
    hardware-only detection)."""
    try:
        import ctranslate2

        return int(ctranslate2.get_cuda_device_count())
    except Exception:
        return None
