---
lang: en
title: "GPU vs CPU"
parent: Engines and devices
nav_order: 3
---

# GPU vs CPU

- **`device = "auto"`** (default): tries the GPU with the biggest model it can hold, then falls back to CPU. Good default if other apps (e.g. an LLM) are reserving some VRAM. A fallback to CPU arrives as one desktop notification per session naming the classified cause and pointing at `tays doctor` — never a silent switch.
- **`device = "cuda"`**: forces the GPU and fails clearly if none is usable — no silent slow-CPU fallback. When the CUDA runtime is missing the start is refused before the session begins, with the fix hint (see [troubleshooting](troubleshooting.md#gpu-runtime)).
- **`device = "rocm"`**: forces the AMD GPU. Needs a ROCm-enabled CTranslate2 build — the standard pip wheel is CUDA/CPU only; see [troubleshooting](troubleshooting.md#gpu-runtime) and [test evidence](test-evidence.md).
- **`device = "cpu"`**: always CPU (int8). Works on any machine, just slower.

Pick a smaller `model_name` (e.g. `small.en`) to reduce per-round GPU/CPU cost and increase transcription rate, at a small accuracy cost. If accuracy suffers — a first word or phrase-edge word keeps coming out wrong, for example — a bigger model is the usual fix on a GPU; see the [troubleshooting guide](troubleshooting.md#typing-and-recognition).

`tays doctor` states which device a session will use and why; the [troubleshooting guide](troubleshooting.md#gpu-runtime) covers a CPU session on a GPU machine and the consent-gated runtime fix.
