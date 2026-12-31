---
lang: en
title: "Model download lifecycle"
parent: Test evidence
nav_order: 7
---

# Model download lifecycle

Ordinary tests use temporary snapshots and synthetic model files to reject incomplete, empty, corrupt-JSON and broken-link caches; public downloads must suppress implicit credentials, while custom repositories preserve configured Hub authentication. Real Qt child-process tests exercise cancellation, timeout, launch failure, window close and metadata-only logging without accessing a microphone or downloading a model. The opt-in recorded-audio suite reuses its pinned model to exercise local-only CPU validation under the same native network check; it adds no extra model download.

Issue #27 records explicit public-model integration checks for partial-cache resume, corrupt-weight rejection and force repair, disk-full handling in a bounded tmpfs, unavailable repositories, and cached CPU/VAD/inference with the Linux process guard plus container networking disabled. These checks do not certify real desktop input/GPU behavior or private-repository account access. Cache presence is distinct from successful model loading and from a cryptographic verification of every local file.
