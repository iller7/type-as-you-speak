# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""Model selection and loading (faster-whisper + Silero VAD), with the GPU/CPU
device ladder, the NVIDIA preload, and the in-session CPU fallback helper."""

import ctypes
import os
import site

from . import privacy as _privacy
from . import runtime, session_log, system
from .engines import ModelSetupError, diagnostic_model, error_detail

# The one cache-miss hint, shared by the load path below and the start
# preflight in lifecycle (#288 first-load walk).
NOT_CACHED_HINT = (
    "Model is not cached. Use the GUI Download button or "
    "`tays download` before strict offline dictation."
)

# The whisper GPU fallback order: when the configured model does not fit,
# the session tries these next, biggest first. build_model walks this;
# doctor's report and the start preflight read it from here so all three
# surfaces agree by construction (#782 — one owner, no copies).
FALLBACK_ORDER = ("medium.en", "small.en", "base.en")


def fallback_ladder(name: str) -> list[str]:
    """The models the session tries when `name` does not fit: the
    configured model first, then FALLBACK_ORDER minus the configured one."""
    return [name] + [n for n in FALLBACK_ORDER if n != name]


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


def cuda_runtime_present() -> bool:
    """Whether libcublas.so.12 — the library CTranslate2 dlopens at the
    first inference, not at model load (#553) — resolves in this
    environment: from the locked NVIDIA pip wheels or the system loader.
    The wheel branch is file presence; the load test is _preload_nvidia's
    at build time. The system branch resolves that exact soname, the way
    the backend dlopens it: a generic libcublas lookup matches any major,
    so a CUDA 13 host's libcublas.so.13 would read as a runtime the first
    decode cannot load — and the #559 fixer, which gates its offer on this
    probe, would never fire there (#781)."""
    try:
        sp = site.getsitepackages()[0]
    except Exception:
        sp = None
    if sp is not None and os.path.exists(
        os.path.join(sp, "nvidia", "cublas", "lib", "libcublas.so.12")
    ):
        return True
    try:
        ctypes.CDLL("libcublas.so.12")
    except Exception:
        return False
    return True


def _validate_gpu_decode(m):
    """The throwaway decode that validates a loaded GPU candidate (#553):
    CTranslate2 loads its GPU runtime libraries at the first inference, so
    a successful construction proves nothing. faster-whisper's transcribe()
    is lazy — the decode runs when the segment generator is consumed."""
    import numpy as np

    segments, _info = m.transcribe(
        np.zeros(runtime.SR * 2, dtype=np.float32), language=runtime.LANG
    )
    list(segments)


def _load_model(name, **options):
    _privacy.disable_inference_telemetry()
    from faster_whisper import WhisperModel
    from huggingface_hub.errors import LocalEntryNotFoundError

    try:
        # Cache-only regardless of strict_offline: unchecking it disables the
        # process guard, not the Hub. Downloads happen only via explicit
        # commands (tays download / setup), never at dictation time.
        return WhisperModel(name, local_files_only=True, **options)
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
        session_log.log(f"model: {diagnostic_model(name)} on cpu (int8) [device=cpu]")
        runtime.RUNTIME.update(model=name, device="cpu")
        return m

    # device in (auto, cuda, rocm): try the GPU, biggest model that fits first.
    # (A CTranslate2 ROCm build presents its AMD GPU as a "cuda" device via
    # HIP, so all GPU paths use the same device string.)
    gpu_label = device if device in ("cuda", "rocm") else "cuda"
    ladder = fallback_ladder(name)
    last_error = None
    # The terminal error must name every candidate's cause (#765): keeping
    # only the last one drops the actionable middle — the libcublas case
    # failed a mid-ladder validation decode, but the last candidate was a
    # cache miss, and the terminal error said "backend failure".
    causes = []
    for cand in ladder:
        try:
            m = _load_model(
                cand, device="cuda", compute_type="float16", cpu_threads=cpu_threads
            )
            # A constructed model is not a working one (#553): CTranslate2
            # loads its GPU runtime libraries at the first inference, so the
            # candidate must survive a throwaway decode before it counts.
            _validate_gpu_decode(m)
            session_log.log(
                f"model: {diagnostic_model(cand)} on {gpu_label} (cpu_threads={cpu_threads})"
            )
            runtime.RUNTIME.update(model=cand, device=gpu_label)
            return m
        except _privacy.TelemetryOptOutError:
            # The opt-out is a process-wide precondition, not a per-model
            # condition: it must escape the ladder, never be logged as
            # "unavailable" and masked by the device-failure error below.
            raise
        except Exception as e:
            last_error = e
            # Type name + the classified category — safe identifiers, never
            # the backend's raw text (error_detail's contract, #378).
            cache_miss = (
                isinstance(e, ModelSetupError)
                and bool(e.args)
                and e.args[0] == NOT_CACHED_HINT
            )
            if cache_miss:
                detail = "not cached"
            else:
                detail = f"{type(e).__name__}: {error_detail(e)}"
            causes.append(f"{diagnostic_model(cand)}: {detail}")
            session_log.log(
                f"{gpu_label} {diagnostic_model(cand)} unavailable ({type(e).__name__})"
            )
            system._log_line(f"{gpu_label} model failure: {error_detail(e)}")

    # No GPU model loaded.
    specifics = "; ".join(causes)
    if device == "cuda":
        if any("runtime library" in c for c in causes):
            # The driver is fine; the runtime libraries are what failed
            # (#553) — name the real cause instead of pointing at the driver.
            raise ModelSetupError(
                "device=cuda was requested but the CUDA runtime library is "
                f"missing or could not load, so no GPU decode can run ({specifics}). "
                "`tays doctor` reports the check; the runtime libraries ship "
                "with the installer's CUDA profile (dev checkout: "
                "`uv sync --locked --extra cuda`)."
            )
        # The driver hint applies to device/backend causes only (#765): when
        # every candidate was merely uncached, the download hint is the
        # actionable one.
        if all(c.endswith(": not cached") for c in causes):
            hint = NOT_CACHED_HINT
        else:
            hint = (
                "Check the NVIDIA driver, and that faster-whisper is built "
                "with CUDA support (on a fresh install: "
                "`pip install -U faster-whisper`)."
            )
        raise ModelSetupError(
            f"device=cuda was requested but no CUDA model could load ({specifics}). {hint}"
        )
    if device == "rocm":
        raise ModelSetupError(
            "device=rocm was requested but no GPU model could load"
            f" ({specifics}). AMD ROCm support needs CTranslate2's ROCm "
            "wheel — the standard pip wheel is CUDA/CPU only. See "
            "https://github.com/OpenNMT/CTranslate2/releases for the ROCm "
            "build (then reinstall faster-whisper against it)."
        )
    m = _load_model(name, device="cpu", compute_type="int8")
    # The decision line names why (#648): a silent CPU fallback reads as a
    # stall, and "runtime missing vs GPU busy" is the difference between
    # running `tays setup` and waiting the contention out. The cause is the
    # fixed category error_detail() already classifies — never a backend
    # message.
    why = ""
    if last_error is not None:
        why = f" [auto: GPU unavailable — {error_detail(last_error)}]"
    session_log.log(f"model: {diagnostic_model(name)} on cpu (int8){why}")
    runtime.RUNTIME.update(model=name, device="cpu")
    return m


def get_vad():
    _privacy.disable_inference_telemetry()
    from faster_whisper.vad import get_vad_model

    return get_vad_model()
