# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""Model selection and loading (faster-whisper + Silero VAD), with the GPU/CPU
device ladder, the NVIDIA preload, and the in-session CPU fallback helper."""

import ctypes
import os
import site

from . import privacy as _privacy
from . import runtime, system
from .engines import ModelSetupError, error_detail

# The one cache-miss hint, shared by the load path below and the start
# preflight in lifecycle (#288 first-load walk).
NOT_CACHED_HINT = ("Model is not cached. Use the GUI Download button or "
                   "`tays download` before strict offline dictation.")


def _preload_nvidia():
    try:
        sp = site.getsitepackages()[0]
    except Exception:
        return
    for sub, name in (
        ("nvidia/cublas/lib", "libcublas.so.12"),
        ("nvidia/cuda_runtime/lib", "libcudart.so.12"),
        ("nvidia/cuda_nvrtc/lib", "libnvrtc.so.12"),
    ):
        p = os.path.join(sp, sub, name)
        if os.path.exists(p):
            try:
                ctypes.CDLL(p, mode=ctypes.RTLD_GLOBAL)
            except OSError:
                pass


def _load_model(name, **options):
    _privacy.disable_inference_telemetry()
    from faster_whisper import WhisperModel
    from huggingface_hub.errors import LocalEntryNotFoundError

    try:
        return WhisperModel(
            name, local_files_only=runtime.CFG.get("strict_offline", True), **options
        )
    except LocalEntryNotFoundError as error:
        raise ModelSetupError(NOT_CACHED_HINT) from error


def build_model():
    """Pick a model + device from config.

    device (config key `device` / DICTATE_DEVICE):
      auto  (default) — GPU if it can hold a model, else CPU.
                        (Ollama may be reserving most of the VRAM for its KV
                        cache, so a big model can fail and a smaller one fit.)
      cuda             — force the NVIDIA GPU; if nothing loads, fail clearly
                         rather than silently falling back to slow CPU.
      rocm             — force an AMD GPU. CTranslate2's ROCm build exposes
                         the GPU through the same "cuda" device string (HIP),
                         so this path is shared — the difference is the build:
                         standard pip wheels are CUDA/CPU only.
      cpu              — force CPU (int8); never touch the GPU.

    `model_name` is the primary choice. On the GPU we try it first, then fall
    back down the standard ladder if it doesn't fit in the current VRAM
    headroom. cpu_threads (config `cpu_threads` / DICTATE_CPU_THREADS) caps
    CTranslate2's CPU-side bookkeeping on every transcription round, which
    narrows the per-round CPU spike; the GPU does the actual ASR, so capping
    barely costs speed. On a CPU model the threads *are* the compute, so we
    leave that at the library default."""
    device = runtime.CFG["device"]
    name = runtime.CFG["model_name"]
    cpu_threads = int(runtime.CFG["cpu_threads"])

    if device == "cpu":
        m = _load_model(name, device="cpu", compute_type="int8")
        runtime._log(f"model: {name} on cpu (int8) [device=cpu]")
        runtime.RUNTIME.update(model=name, device="cpu")
        return m

    # device in (auto, cuda, rocm): try the GPU, biggest model that fits first.
    # (A CTranslate2 ROCm build presents its AMD GPU as a "cuda" device via
    # HIP, so all GPU paths use the same device string.)
    gpu_label = device if device in ("cuda", "rocm") else "cuda"
    actual_gpu = runtime._detect_gpu_name()
    ladder = [name] + [n for n in ("medium.en", "small.en", "base.en") if n != name]
    for cand in ladder:
        try:
            m = _load_model(
                cand, device="cuda", compute_type="float16", cpu_threads=cpu_threads
            )
            runtime._log(
                f"model: {cand} on {gpu_label} (cpu_threads={cpu_threads})"
                + (f" [actual GPU: {actual_gpu}]" if actual_gpu else "")
            )
            runtime.RUNTIME.update(model=cand, device=gpu_label)
            return m
        except _privacy.TelemetryOptOutError:
            # The opt-out is a process-wide precondition, not a per-model
            # condition: it must escape the ladder, never be logged as
            # "unavailable" and masked by the device-failure error below.
            raise
        except Exception as e:
            # Terminal type-only (the #293 sanitisation); the private log
            # keeps the whole reason for the root-cause (#288 GPU walk).
            runtime._log(f"{gpu_label} {cand} unavailable ({type(e).__name__})")
            system._log_line(f"{gpu_label} model failure: {error_detail(e)}")

    # No GPU model loaded.
    if device == "cuda":
        raise ModelSetupError(
            "device=cuda was requested but no CUDA model could load. Check the "
            "NVIDIA driver, and that faster-whisper is built with CUDA support "
            "(on a fresh install: `pip install -U faster-whisper`)."
        )
    if device == "rocm":
        raise ModelSetupError(
            "device=rocm was requested but no GPU model could load. AMD ROCm "
            "support needs CTranslate2's ROCm wheel — the standard pip wheel "
            "is CUDA/CPU only. See https://github.com/OpenNMT/CTranslate2/releases "
            "for the ROCm build (then reinstall faster-whisper against it)."
        )
    m = _load_model(name, device="cpu", compute_type="int8")
    runtime._log(f"model: {name} on cpu (int8)")
    runtime.RUNTIME.update(model=name, device="cpu")
    return m


def get_vad():
    _privacy.disable_inference_telemetry()
    from faster_whisper.vad import get_vad_model

    return get_vad_model()
