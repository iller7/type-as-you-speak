# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""GUI system probing: the project icon, the Hugging Face cache layout,
model-availability checks, and GPU detection (NVIDIA / AMD / the installed
CTranslate2 build's device count). The settings window (gui_settings) reads
these through this module so tests can patch ``gui.gui_system.<name>``."""

import re
import subprocess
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


def _model_repo(name: str) -> str:
    """Hugging Face repo a model name resolves to — from faster-whisper's
    own mapping, so names like large-v3-turbo (mobiuslabsgmbh/…) are handled
    correctly. A full 'owner/repo' entered by the user passes through."""
    try:
        from faster_whisper.utils import _MODELS

        if name in _MODELS:
            return _MODELS[name]
    except Exception:
        pass
    return name if "/" in name else f"Systran/faster-whisper-{name}"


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


def _nvidia_gpu() -> str | None:
    try:
        out = (
            subprocess.run(
                ["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"],
                capture_output=True,
                text=True,
                timeout=5,
            )
            .stdout.strip()
            .splitlines()
        )
        return out[0].strip() if out and out[0].strip() else None
    except Exception:
        return None


def _amd_gpu() -> str | None:
    """A short name for an AMD GPU, if one is present (lspci, then
    rocm-smi). lspci first: its bracket label is the GPU's own product name
    for discrete cards and APUs alike, while rocm-smi's "Card Series" on an
    APU is the host CPU's name — so rocm-smi is the fallback for machines
    without a usable lspci, parsed in the shape rocm-smi 7.x prints."""
    try:
        out = subprocess.run(
            ["lspci"], capture_output=True, text=True, timeout=5
        ).stdout
        for line in out.splitlines():
            if re.search(r"VGA|3D controller|Display controller", line) and re.search(
                r"AMD|ATI", line
            ):
                name = line.split(":", 2)[-1].strip()
                brackets = re.findall(r"\[([^\]]+)\]", name)
                return brackets[-1] if brackets else name
    except Exception:
        pass
    try:
        out = subprocess.run(
            ["rocm-smi", "--showproductname"], capture_output=True, text=True, timeout=8
        ).stdout
        m = re.search(r"GPU\[\d+\]\s*:\s*Card Series:\s*(.+)", out)
        if m:
            return m.group(1).strip()
    except Exception:
        pass
    return None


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
