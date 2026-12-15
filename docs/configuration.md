---
title: "Configuration"
nav_order: 3
---

# Configuration

Choose model, device and privacy preferences in the settings window or configuration file. Changes apply to the next session.

{% include page-outline.md %}

## Edit settings

Every key is optional. Use the settings window or download the sample from the [generated reference](reference.md#configuration-defaults). If you are working from a source checkout, copy its sample:

```bash
mkdir -p ~/.config/type-as-you-speak
cp config/default.toml ~/.config/type-as-you-speak/config.toml
```

Use the settings window for model, device, language and privacy options. Set `strict_offline = true` to require local dictation and download models separately. For terminology and proper nouns, use `hotwords` or a hotwords file (whisper engine only — the other engines have no prompt API to inject them into).

![Settings window showing model, language, device and strict offline controls](assets/settings-window.png)

Actual settings window with the default configuration, rendered on a Linux offscreen test display. Desktop integration and GPU operation were not exercised.

The [generated reference](reference.md#configuration-defaults) lists every option and its shipped default. Download the complete sample there instead of maintaining a second copy of the defaults in this guide.

## Engine

`engine` selects the recognition engine: `"whisper"` (the default) or `"granite"` (IBM's Granite Speech, an optional extra — see below). An unknown value falls back to `whisper`, and `DICTATE_ENGINE` overrides it per run. Each engine's model is a separate setting: `model_name` for whisper, `granite_model` for granite (both in the reference).

### Granite Speech

```toml
engine = "granite"
granite_model = "470m"   # the only release; a full owner/repo id also works
```

The engine needs the optional extra — `pip install "type-as-you-speak[granite]"` (the multi-GB torch + transformers + torchaudio chain; the core install stays lean — transformers' granite feature extractor requires torchaudio). Without it, `engine = "granite"` fails at session start with an install hint, never a silent whisper switch. On Linux the default wheels are GPU-capable — torch carries its CUDA libraries as dependencies — so the install adds ≈5.5 GB to the venv (measured 2026-12-15). Machines without a graphics card can install the CPU-only wheels instead: append `--extra-index-url https://download.pytorch.org/whl/cpu` to the pip command (uv: `--torch-backend cpu`) and the same version ranges resolve from PyTorch's CPU index — ≈1.3 GB measured, none of the GPU packages — with dictation then running on the CPU. The settings window's Install tools button follows the Device choice: CPU installs the CPU-only chain; GPU-CUDA the GPU-capable one; Auto scans PCI sysfs for an NVIDIA device and takes the CPU path when none is present — any uncertain case (no sysfs, an unreadable vendor id) keeps the GPU-capable default. If a CPU-only install is followed by a switch to GPU-CUDA, pressing Install tools again reinstalls torch from the GPU-capable index (a plain install would leave the CPU build in place — it already satisfies the extra). The engine forces transformers' hub-kernels integration off (`USE_HUB_KERNELS`): the fused kernels resolve from the Hub at load time — a network call strict-offline sessions block — so granite runs eager on every device. The model (~946 MB) must be in the Hugging Face cache before strict-offline dictation; pre-fetch it with `tays download` — it is engine-aware: with `engine = "granite"` it downloads the configured granite model and validates it for offline use (the extra is only needed to actually run it, so the pre-fetch works before the extra is installed). The settings window's Download button does the same, and its Install tools button runs the pip install itself (a failure leaves the exact manual command on screen). The adapter runs the CTC family (`470m`); IBM's other granite-speech releases — the autoregressive 2b/4.x line, the custom_code 4.1/3.x families — are different architectures and are not wired in (checked against the Hub, 2026-12-15). Granite speaks seven languages (English, French, German, Spanish, Portuguese, Italian, Japanese) with native punctuation and capitalisation; the `language` setting is a whisper setting and is not consulted. Committed-tail context (`prompt_tail_words`) applies to whisper; the Granite model card documents no prompt API, so granite sessions ignore it.

## Per-run overrides

Override settings without editing the file:

```bash
DICTATE_DEVICE=cpu DICTATE_MODEL=small.en tays start
DICTATE_CPU_THREADS=4 tays start
```

Precedence: **env var > config file > built-in default**.

## GPU vs CPU

- **`device = "auto"`** (default): tries the GPU with the biggest model it can hold, then falls back to CPU. Good default if other apps (e.g. an LLM) are reserving some VRAM.
- **`device = "cuda"`**: forces the GPU and fails clearly if none is usable — no silent slow-CPU fallback.
- **`device = "cpu"`**: always CPU (int8). Works on any machine, just slower.

Pick a smaller `model_name` (e.g. `small.en`) to reduce per-round GPU/CPU cost and increase transcription rate, at a small accuracy cost. If accuracy suffers — a first word or phrase-edge word keeps coming out wrong, for example — a bigger model is the usual fix on a GPU; see the [troubleshooting guide](troubleshooting.md#typing-and-recognition).
