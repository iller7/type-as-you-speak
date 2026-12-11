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
    """The project icon (repo ``data/icons/``), when we can find it."""
    here = Path(__file__).resolve()
    for base in (here.parents[2], here.parents[1]):
        p = base / "data" / "icons" / "type-as-you-speak.svg"
        if p.is_file():
            return QIcon(str(p))
    return None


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


def _qwen_available(name: str) -> bool:
    """Whether a Qwen3-ASR model is fully cached (the qwen twin of
    _model_available — the GUI's availability marks dispatch on the engine)."""
    from . import qwen_asr

    return qwen_asr.cached_qwen(name) is not None


def _qwen_extra_installed() -> bool:
    """Whether the [qwen] extra (the qwen_asr package) is importable in this
    environment — the settings window says so when it isn't (dictation with
    engine=qwen needs it; downloads work either way)."""
    import importlib.util

    return importlib.util.find_spec("qwen_asr") is not None


def _nvidia_gpu() -> str | None:
    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"],
            capture_output=True, text=True, timeout=5).stdout.strip().splitlines()
        return out[0].strip() if out and out[0].strip() else None
    except Exception:
        return None


def _amd_gpu() -> str | None:
    """A short name for an AMD GPU, if one is present (rocm-smi, then lspci)."""
    try:
        out = subprocess.run(["rocm-smi", "--showproductname"],
                             capture_output=True, text=True, timeout=8).stdout
        m = re.search(r"Card\[\d+\]\s*-\s*(.+)", out)
        if m:
            return m.group(1).strip()
    except Exception:
        pass
    try:
        out = subprocess.run(["lspci"], capture_output=True, text=True,
                             timeout=5).stdout
        for line in out.splitlines():
            if re.search(r"VGA|3D controller|Display controller", line) \
                    and re.search(r"AMD|ATI", line):
                name = line.split(":", 2)[-1].strip()
                brackets = re.findall(r"\[([^\]]+)\]", name)
                return brackets[-1] if brackets else name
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
