---
lang: en
title: "What each setting does"
parent: Settings window
nav_order: 2
---

# What each setting does

- **Engine**
  - selects Whisper (default), [Granite Speech](engine.md#granite-speech), [Parakeet](engine.md#parakeet) or [Cohere Transcribe](engine.md#cohere-transcribe).
  - Each engine owns one row, with a short trade-off line beside its name (what it costs, what it gives) and the vendor's logo next to it — OpenAI for Whisper, Cohere, IBM for Granite Speech, NVIDIA for Parakeet. The dedicated engines grey out every control they cannot honour — one applicability registry ([configuration](engine.md), per-engine session defaults) decides which — and the re-transcription cadence shows the selected engine's default until you set it yourself.
  - Granite and Parakeet show their supported size as text, and Cohere shows a size slider instead. Use **Install system tools** to add their optional dependencies — one shared chain serves all three.
  - The progress area shows recognised package names and sizes. If installation fails, you can copy the command to retry.
- **Language** is the active engine’s matrix, and each engine keeps its own choice. Whisper gets every code: English and Auto-detect use English-only variants where available, other languages use multilingual variants. Cohere offers Auto-detect (its default) plus the 14 codes its API accepts — passing a code also sidesteps auto-detect being least accurate on very short clips. Granite and Parakeet accept no language hint at all, so their row shows only Auto-detect, greyed.
- **Model size** selects a Whisper model from tiny through large-v3; Cohere has its own slider between the 450M nano and the 2B weight. The line under the slider names the current selection, its download size and whether it is cached locally; when the selected size is not on this machine yet but another size of the same engine is cached, the line names the cached one too, so a size change cannot read as a lost model. Settings shows custom names separately — the row wears the callout treatment and says Download uses the name as-is, so a typo is visible before the failed download. Use `tays models --engine <name>` for the terminal list.
- **Download** uses the selection on screen, even before saving. Progress counts files, so one large weight file may take most of the time. See [model download results](install-first-run.md#download-a-model) for verification and repair.
- **Device** is a radio choice (Auto / GPU-CUDA / GPU-ROCm(AMD) / CPU) — each vendor option is enabled only when the _installed CTranslate2 build_ can actually use that GPU (hardware presence alone isn't enough: an AMD iGPU with the CUDA build stays greyed out, with the reason in the tooltip). AMD ROCm needs CTranslate2's ROCm wheel (the standard pip install is CUDA/CPU only).
- **Input device** picks which capture source dictation listens to: "default" follows the audio server's default source, or choose a named source — the same list `tays devices` prints, enumerated in the background so the window never blocks on the audio server. The choice survives a restart; a name the audio server no longer knows stays visible (the next session start warns about it and falls back to the default). See [configuration](input-device.md).
- **Background audio** — Choose the reduced volume (0 mutes) and fade time. The app leaves muted outputs alone and skips fades above 150% volume. It saves the original output name, volume or mute action and process ID in a private `duck.json` file. Switching outputs leaves the new device untouched. If restoration fails, the app keeps the file and retries on the next start. A successful restore removes it.
