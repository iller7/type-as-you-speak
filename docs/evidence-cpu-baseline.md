---
lang: en
title: "Real CPU recognition baseline"
parent: Test evidence
nav_order: 1
---

# Real CPU recognition baseline

The Python 3.14 matrix job explicitly downloads a pinned public tiny.en model, verifies every model-file hash, then runs the recognition marker with offline loading and Python socket guards. Recognition runs only on Linux jobs — the policy is to test the OSes we ship releases for — without uploading weights/audio as artifacts. Public model downloads need no token or cloud inference account.

Run the same two stages locally on Linux, using a writable model directory:

```sh
uv run --locked python scripts/prepare-test-model.py --output PATH_TO_MODEL_DIRECTORY
uv run --locked pytest -m recognition tests/recognition/test_recognition.py --recognition-model PATH_TO_MODEL_DIRECTORY -q -s
```

The first command deliberately uses the network to obtain and verify model files. The second requires those local files, blocks Python network connections and desktop commands, and does not use a microphone. Normal pytest runs exclude recognition tests and never download models. A missing or corrupt model fails an explicitly requested recognition run; it is not silently skipped.

The [fixture provenance and thresholds](https://github.com/iller7/type-as-you-speak/blob/master/tests/fixtures/audio/README.md) record each reference transcript, CC-BY-4.0 attribution, WAV conversion, corpus ID, per-entry WER/CER limits and hashes. The suite covers three speakers (6930, 121, 260), a 10.9 s long utterance, an explicit internal pause (generated composite: speech + 2 s silence + speech), two deterministic noise profiles at the same SNR (seeded Gaussian and a 1/f colored profile), and a deterministic streaming replay (the long utterance delivered in 0.3 s chunks, with session time advanced by samples consumed so decoder speed and tracing overhead cannot change the partial audio windows; bounded by a dedicated streaming limit band because words commit over growing partial context). The session clock is controlled only in the streaming replay; elapsed inference time and the native-network probe’s 15-second idle window still use real time. This replay checks streaming correctness, while live microphone pacing and hardware latency need desktop QA. Every accuracy run asserts the latency budget (≤ 30× real time — a catastrophe ceiling, not a speed target). WER/CER normalize case/punctuation and the baseline permits the documented Concord/Concorde homophone. Silence must commit no text. The decoder and Silero VAD are real; only input, notifications and the audio source boundary are controlled.

Known gaps in the recognition suite: broad non-US accent coverage (LibriSpeech is predominantly US English) and GPU inference (see below). OS-level network isolation is separate. The Python network guard is not a substitute for an OS firewall or a complete privacy audit. Live dictation and the recognition suite use float32 arrays.

DEB and RPM install tests run `scripts/check-native-audio.py`. It rejects bundled PyAV and codec libraries, then decodes a synthetic stereo WAV from memory and a local path with system FFmpeg. It checks exact channel samples and mono resampling. [#42](https://github.com/iller7/type-as-you-speak/issues/42) tracks file decoding with unmodified Python dependencies.
