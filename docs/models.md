---
title: "Engines and models"
nav_order: 8
---

# Engines and models

type-as-you-speak recognises speech with one of two engines:

{% include page-outline.md %}

- **Whisper** (the default) — the faster-whisper (CTranslate2) family. Types
  **word by word** as each word settles, and supports hotwords and the
  decode-stability options.
- **Qwen3-ASR** — Qwen's audio model (AuT encoder + Qwen3 decoder), running
  in-process via the official `qwen-asr` package. It needs the optional
  `[qwen]` extra, and commits **per round** instead of word-by-word
  ([why](#how-text-lands)).

Whisper stays fully intact and is the default; switching back is one setting.

## Choosing the engine

- **Settings window** — the **Engine** radio in the *Model & device* group
  (Whisper / Qwen3-ASR). The model slider swaps its notches to the
  selected engine's sizes, and the options the engine doesn't use are
  greyed out with the reason in the tooltip.
- **Config** — `engine = "whisper"` (default) or `engine = "qwen"` in
  `~/.config/type-as-you-speak/config.toml`.
- **Per run** — `DICTATE_ENGINE=qwen tays start`.

Each engine keeps its own saved model (`model_name` / `qwen_model`), so
switching back restores the other engine's choice.

## Model families

### Whisper

| model          | size    | notes                                                    |
|----------------|---------|----------------------------------------------------------|
| `tiny.en`      | 75 MB   | fastest, weakest — quick drafts or very low power        |
| `base.en`      | 145 MB  | light and fast, noticeably rougher accuracy              |
| `small.en`     | 484 MB  | good everyday balance — the default for most people      |
| `medium.en`    | 1.5 GB  | very good accuracy; best quality-per-size for English    |
| `large-v3-turbo` | 1.6 GB | top-tier accuracy and still fast; needs more VRAM        |
| `large-v3`     | 3 GB    | highest accuracy, slowest and heaviest                   |

The `.en` models are English-only (fastest and most accurate for
English); with any other language the app uses the multilingual model of
the same size (same name without `.en`).

### Qwen3-ASR

| model  | size    | notes                                                    |
|--------|---------|----------------------------------------------------------|
| `0.6b` | ≈1.2 GB | the Qwen default — fast, 52 languages                    |
| `1.7b` | ≈4.7 GB | higher accuracy; needs more VRAM/RAM (see [GPU budget](#gpu-budget)) |

Those are the **only two official sizes** (verified 2026-12-10;
`Qwen/Qwen3-ASR-0.6B` and `Qwen/Qwen3-ASR-1.7B` on Hugging Face). The
`1.7b` size (≈4.7 GB) was measured from the Hub download; the `0.6b`
figure is estimated from the parameter count. Qwen3-ASR supports 52
languages and identifies the language itself; the `language` setting maps
to a Qwen language name where it can, otherwise auto-detection is used.

## Quality

What is documented here is measured or attributed; the numbers the vendor
claims are labelled as such.

- **Qwen's own report** (arXiv 2601.21337) calls 1.7B "state-of-the-art
  among open-source ASR models, competitive with the strongest
  proprietary APIs" — that is their benchmark. Third-party standing: the
  [HF open ASR leaderboard](https://huggingface.co/spaces/hf-audio/open_asr_leaderboard).
- **Verified on this project's machine** (2026-12-10, clean LibriSpeech
  fixtures): Whisper and both Qwen sizes agree with each other and produce
  correct transcripts with proper punctuation and capitalisation. A
  silence-tail bait (speech followed by 4 s of silence) produced **no
  hallucination** from either Qwen size — nor from `large-v3-turbo`.
- **Whisper's known weakness** is the other class: trailing-silence
  hallucinations on conversational speech ("thanks for watching" and
  similar). The app mitigates it (the `hallucination_tails` strip list and
  a re-decode guard), and Qwen is the alternate engine for it.
- **The deciding test is still open:** conversational-speech quality on
  your own voice, with pauses — `small.en` vs `1.7b`, the same
  conversations, counting "weird ending" hallucinations per 1000
  characters. That A/B (acceptance) has not been run yet, so no
  per-character hallucination rate is published here; it will be added
  when it is done.

## Latency and cold start

Measured 2026-12-10 on an RTX 5090 (32 GB) / Ryzen 7 9700X:

| path (measured via)            | warm round (5 s audio) | cold load | first use (one-time) |
|--------------------------------|------------------------|-----------|----------------------|
| Qwen 0.6B, Ollama 0.40.14      | 0.08 s                 | 1.7 s     | ≈17.8 s              |
| Qwen 1.7B, Ollama 0.40.14      | 0.09 s                 | 3.0 s     | —                    |
| Whisper `large-v3-turbo`, in-process, CUDA | 0.09–0.24 s | 1.1 s | (the download, sizes above) |

In-process Qwen load/round numbers on this machine are **not measured
yet** (the test needs a GPU-free window while the GPU is not shared with
another LLM); the first-use cost is the one-time weight download (sizes
above). The app loads its model per session — the "preparing" phase
already covers that for every engine.

## How text lands

- **Whisper:** word-by-word — a word is typed as soon as it has settled
  (survived a re-decode and crossed `commit_lag_s`).
- **Qwen3-ASR:** the model returns one text blob per round and **no word
  timestamps** — an accepted limitation of the model family. The app
  therefore commits the stable part of each round: a reading commits once
  it *survives a re-decode* and has crossed `commit_lag_s`. Words land per
  round (roughly the `transcribe_every_s` pacing, ~1–3 s) instead of
  word-by-word. Everything else applies to both engines: `commit_lag_s`,
  `max_pending_s`, the silence auto-stop, and the hallucination-tail
  strip.

## Offline story

Strict offline dictation (`strict_offline`, on by default) works the same
for both engines: the model must already be in the local Hugging Face
cache, and loading uses `local_files_only` — a missing model is a clear
error, never a network fetch.

- **Whisper:** `tays download [MODEL]`, `tays setup --download-model`, or
  the GUI Download button.
- **Qwen:** `tays download --engine qwen [SIZE]` (or the GUI Download
  button with the Qwen engine selected). The download is a pre-fetch: it
  works even without the `[qwen]` extra (with a "file check only" note),
  and validates with a full model load when the extra is installed.
  **Running** `engine = "qwen"` needs the extra:
  `pip install type-as-you-speak[qwen]`.

## Dependencies and provenance

- **Whisper:** faster-whisper (CTranslate2) + onnxruntime (the VAD).
- **Qwen:** the official `qwen-asr==0.0.6` package (pinned; 0.0.x means
  breaking changes are possible), which pins `transformers==4.57.6` and
  pulls `accelerate` + `torch`, plus `gradio`/`flask` (the package's demo
  tooling — bloat a dictation app doesn't use). Weights:
  `Qwen/Qwen3-ASR-*`, Apache-2.0, official on Hugging Face.
- The Qwen stack is quarantined in the optional `[qwen]` extra — the same
  pattern as the existing `gui`/`dev` extras — so the core install stays
  lean. Dependency licences: see the [licensing guide](licensing.md).

## GPU budget

Measured 2026-12-10 on the shared 32 GB GPU (also used by a resident
assistant LLM at ≈25.9 GiB):

| GPU state                    | 1.7B (≈3.5–4 GB)      | 0.6B (≈1.5 GB)         |
|------------------------------|-----------------------|------------------------|
| assistant idle (unloaded)    | fits                  | fits                   |
| assistant resident (≈25.9 GiB) | **does not fit** (OOM measured) | expected to fit (verification pending) |

That is why **0.6B is the default** Qwen size: it works in both GPU
states; 1.7B is for accuracy-critical use when the other GPU tenant is
idle (Ollama-style runtimes free their memory a few minutes after the
last turn).

## Alternative: Qwen3-ASR via Ollama (documented fallback)

Qwen3-ASR also runs on Ollama through community GGUF packages (e.g.
`frozenlab/qwen3-asr` — the official weights repackaged, Apache-2.0).
That route was verified working on this project's machine (the Ollama
rows in the latency table above are it), with zero new Python
dependencies — the cost is a running Ollama daemon and a
community-packaged model. The app's built-in engine uses the official
in-process package instead. Ollama's `keep_alive` semantics (default
300 s; `-1` stay resident; `0` unload immediately) are a property of
**that** route only — the in-process engine has no keep-alive: it loads
the model per session, like Whisper does.
