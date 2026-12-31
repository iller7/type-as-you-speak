---
lang: en
title: "Granite, Parakeet and Cohere CPU probes"
parent: Test evidence
nav_order: 3
---

# Granite, Parakeet and Cohere CPU probes

Choose **Actions → ci → Run workflow** and set `validation` to `parakeet`, `granite` or `cohere`. Run one of these commands for a reviewed branch.

```sh
gh workflow run ci.yml --ref master -f validation=parakeet
gh workflow run ci.yml --ref master -f validation=granite
gh workflow run ci.yml --ref master -f validation=cohere
```

Use this after changing Parakeet, Granite, Cohere, torch, torchaudio, transformers or the Hub client. The Ubuntu runner uses a non-virtual Python interpreter with the app on a private import path, matching the native launchers. It runs the CPU command from Settings with constraints exported from `uv.lock` and checks where all three tools loaded. The regular DEB and RPM smoke tests check the command against the installed package without downloading optional wheels. Preparation downloads only six pinned files for [NVIDIA Parakeet TDT 0.6B v3](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3/tree/541d1f99c6b0c3cd0b11a95167540bb8edefd82b) or [Granite Speech 470m](https://huggingface.co/ibm-granite/granite-speech-5.0-470m-turboctc/tree/b8e0718e5b6d70b2e079add8a07c7689c95b89f1), and eleven pinned files for [Cohere Transcribe 2 Nano](https://huggingface.co/CohereLabs/cohere-transcribe-2.0-nano/tree/d99838e261282b5198596c33d7a106ca66230ff0) (its `alignment_tokenizer/` subfolder is included), into temporary storage and verifies SHA-256 hashes. Keep each model in a separate directory when running the preparation script locally.

The Linux probe applies the network guard before loading the model. It checks the four public recordings against their existing word and character error limits, verifies silence produces no output and expects an actionable error for an uncached model. After detecting control sockets from a thread and a child process, the tracer checks inference and 15 seconds of idle time. The job summary includes versions, timing, error rates, peak resident memory and temporary disk use. No recordings, transcripts, weights or dependency caches are uploaded.

The probe is manual and independent of the standard PR and release gates. It covers CPU recognition through the session commit path. GPU acceleration and live desktop input need separate testing.

### Cohere measurement record

First Cohere Transcribe 2 Nano measurements, taken 2026-12-27 on a 16-core host with an RTX 5090 32 GB, torch 2.15.0 / transformers 5.27.1 / torchaudio 2.11.1, through the real engine path (not a bare model call):

- CPU float32: four public fixtures WER 0.000 / 0.000 / 0.083 / 0.050, every entry inside its existing per-entry budget; RTF 0.05–0.09; build 1.9 s; peak RSS ~4 GB on the longest clip, ~3.4 GB idle. Word timestamps land at the utterance end (±0.15 s), never stretched across the clip; a 20 s silent clip commits 0 words.
- GPU bfloat16: WER 0.000 on the long-utterance fixture with timestamps identical to CPU; 939 MiB VRAM allocated; 20 s silence → 0 words.
- A 51.6 s clip splits at quiet points and rejoins with 116 words and correct word times — no aligner crash. The pre-fix failure this guards: transformers 5.27.1's `AutoProcessor` silently falls back to the root tokenizer when `alignment_tokenizer/` has no `config.json` (neither official repo ships one), which loads the wrong vocabulary — timestamps stretch across the whole clip and the aligner crashes on multi-chunk audio. The adapter loads the subfolder tokenizer explicitly and fails closed with a clear error if it is missing.
- Gap: the CI probe exercises nano only. The 2B weight (`cohere_model = "2.0"`) ships but has no CI probe; its first hardware evidence needs a manual `validation=cohere` run plus a local 2B download.
