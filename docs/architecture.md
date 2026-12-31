---
lang: en
title: "Architecture"
parent: Developing
nav_order: 2
has_children: true
has_toc: false
---

# How it works

The Python app uses Silero VAD and PySide6. Whisper runs through faster-whisper and CTranslate2. The optional Granite Speech, Parakeet and Cohere Transcribe adapters load torch and transformers on demand, sharing one tools directory. Native installations keep [optional wheels](engine.md#granite-speech) separate by Python version. Only the engine workers add that directory to their import path, ahead of ambient site packages. Settings checks package metadata without importing torch.

The decisions in [#21](https://github.com/iller7/type-as-you-speak/issues/21) and [#22](https://github.com/iller7/type-as-you-speak/issues/22) retain that stack; no Rust rewrite, Electron shell or Tauri port is currently planned. Desktop integration is Linux-specific. Keep capture, input, permissions and platform paths explicit when implementing the ports tracked in [#106](https://github.com/iller7/type-as-you-speak/issues/106).

Each part of the machine, one page each:

- [Python entry points and processes](entry-points.md) — the installable src layout, the entry commands and the process each one runs.
- [Reading and changing the source](reading-source.md) — where to start reading: the CLI parser, its handler, the focused module and its tests.
- [Dictation pipeline](dictation-pipeline.md) — a session's path from audio to committed text, and the setup that precedes it.
- [Find the responsible module](responsible-module.md) — the map from symptom to module under `src/type_as_you_speak`.
- [Lifecycle and privacy boundaries](privacy-boundaries.md) — the session lock, what runs detached, and the privacy boundaries of each process.
- [Repository layout](repo-layout.md) — the directory table: what lives where in the repository.

<!-- Redirect stubs: the fragments below moved to the child pages
listed above; the anchors keep older links resolving to this page. -->
<a id="python-entry-points-and-processes"></a>
<a id="reading-and-changing-the-source"></a>
<a id="dictation-pipeline"></a>
<a id="find-the-responsible-module"></a>
<a id="lifecycle-and-privacy-boundaries"></a>
<a id="repository-layout"></a>
