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

Use the settings window for model, device, language and privacy options. Set `strict_offline = true` to require local dictation and download models separately. For terminology and proper nouns, use `hotwords` or a hotwords file.

![Settings window showing model, language, device and strict offline controls](assets/settings-window.png)

Actual settings window with the default configuration, rendered on a Linux offscreen test display. Desktop integration and GPU operation were not exercised.

The [generated reference](reference.md#configuration-defaults) lists every option and its shipped default. Download the complete sample there instead of maintaining a second copy of the defaults in this guide.

## Engine

`engine = "whisper"` selects the recognition engine. Whisper is the only engine today; further engines arrive as optional extras in later releases. An unknown value falls back to `whisper`, and `DICTATE_ENGINE` overrides it per run. The engine's model is a separate setting — `model_name` in the reference.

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
