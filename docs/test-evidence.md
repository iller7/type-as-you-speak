---
lang: en
title: "Test evidence"
parent: Developing
nav_order: 4
---

# Test evidence

The measurements and regressions behind the coverage claims on [Testing and platforms](testing.md): CPU baselines, probes, hardware checks and lifecycle evidence.

{% include page-outline.md %}

## Real CPU recognition baseline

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

## Linux performance benchmark

The Python 3.14 job reuses the verified model on weekly and manually dispatched full CI runs. To opt in on a full PR, use a branch starting with `test/benchmark-`. Ordinary PRs and release builds skip the benchmark. Read the job summary for the median and range of three fresh processes per scenario. Timings have no pass threshold. An incorrect transcript, missing commit or backend fallback invalidates the run.

For a local Linux run, install the GUI extra with `make setup`, install libseccomp and prepare the model as above — add `--model-name small.en` to prepare the app's default model instead of tiny.en. Use `--device cuda` only for a separate GPU baseline.

```sh
uv run --locked --extra gui python tests/recognition/benchmark.py --model PATH_TO_MODEL_DIRECTORY
```

- CLI time covers a fresh `status --json` process. Engine startup runs from engine import through model loading and warm-up to the first audio request. It excludes fixture verification and microphone setup.
- The first commit is timed from the start of paced replay to the first accepted text in memory. Streaming rounds use the same audio clock as the accuracy test. Throughput divides audio duration by active wall time, excluding waits for audio. Peak RSS covers the whole recognition worker, including the test harness.
- Idle measurements use five seconds of offscreen Qt tray activity after warm-up. Wakeups count Qt event dispatcher signals. CPU time covers the tray process. Compare similar hosts, backend and revision. Real compositor, microphone and keyboard latency require desktop tests.
- The capture comparison measures time from a complete synthetic chunk entering the buffer until the reader returns. It compares condition signalling with 10 ms polling over eight arrival delays (2–9 ms). It also times the level calculation for 480 samples and joining 26 chunks of 4,800 samples with a new or reused destination. These timings exclude meter file writes and inference.

The workers enforce strict offline mode, isolate configuration and state, and discard child logs and recognized text. The summary contains timings, resource use and public environment and fixture metadata.

### Compare Whisper timings

```sh
uv run --locked --extra gui python tests/recognition/benchmark.py --model PATH_TO_MODEL_DIRECTORY --compare-whisper
```

This opt-in comparison runs in place of the regular benchmark on full PRs with branches starting with `test/benchmark-whisper-`. Weekly runs keep the historical benchmark. Both profiles use the same pinned model — tiny.en by default — two CPU threads, 300 ms chunks and audio clock. **Fixed** keeps the accuracy replay settings. **Shipped** reads the app’s streaming timings with isolated configuration, applies the Whisper minimum and checks the effective lag against the CLI. The default app model is small.en; pass `--model-name small.en` to run the same comparison on the shipped model.

The comparison alternates profile order across three pairs per recording. It uses the four reviewed recordings, including the pause composite, and a copy of the first speaker’s clip with gain increasing linearly from 10% to 100% over the first 600 ms. First commit includes any initial silence. **First at EOF** counts runs where the first text appeared only during the final flush. Compare the medians within each recording.

Each error column shows the highest value observed across three runs. Word and character error rates use the existing normalization. Minimum-edit word alignment counts deletions and insertions separately from substitutions. A repeated span is an insertion matching an immediately adjacent span. These are text differences and cannot establish whether capture or recognition caused a missing word. Comparison errors are informational. The existing accuracy tests still enforce their limits.

### Measure model reuse

Run `uv run --locked --extra gui python tests/recognition/benchmark.py --model PATH_TO_MODEL_DIRECTORY --compare-reuse` on Linux. Full PRs on `test/benchmark-reuse-` branches run this instead of the regular benchmark. Each of three offline workers plays the same reviewed recording twice using the shipped timings and the pinned model (tiny.en by default). Both sessions must pass the streaming accuracy limits. Each session has its own temporary state and simulated audio reader.

Cold startup includes engine import, model loading and warm-up. Warm startup uses the same process, loaded model and cached libraries. First text includes startup plus paced replay until the first accepted text. Savings are calculated within each pair. After one idle second the worker reports its whole resident memory and growth since before engine import. For CUDA, add `--device cuda` on a host where `nvidia-smi` reports the worker's PID and memory.

The comparison excludes CLI launch, microphone setup and IPC. It measures the potential benefit of keeping a process alive. The app still exits after each session.

## Granite, Parakeet and Cohere CPU probes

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

## Explicit GPU recognition

Hardware validation uses the same hash-verified recording suite, noise profiles, silence case and accuracy thresholds as the CPU baseline. Run it manually on a Linux machine with a supported GPU and a compatible installed backend; standard hosted CI continues to run CPU tests. This does not require a GitHub self-hosted runner or expose a personal machine to public PR jobs.

Prepare the public model once, then select the GPU explicitly:

```sh
uv run --locked python scripts/prepare-test-model.py --output PATH_TO_MODEL_DIRECTORY
uv run --locked pytest -m recognition tests/recognition/test_recognition.py --recognition-model PATH_TO_MODEL_DIRECTORY --recognition-device cuda -q -s
```

The test requests float16 inference and checks the loaded CTranslate2 model's actual device and compute type before recognition. Unsupported hardware, missing GPU libraries, a CPU/precision fallback or any attempt to load a session fallback model fails the run; none is treated as a skip or a GPU pass. Without `--recognition-device cuda`, the existing default remains CPU int8. An int8 CPU model may report its resolved type as `int8_float32`.

For NVIDIA, check the [faster-whisper GPU prerequisites](https://github.com/SYSTRAN/faster-whisper#gpu) and the [pinned CTranslate2 4.9.1 hardware guidance](https://github.com/OpenNMT/CTranslate2/blob/v4.9.1/docs/hardware_support.md). A detected graphics card or a successful `nvidia-smi` command alone does not prove inference works. No GPU drivers, alternate wheels or system libraries are installed by the recognition command.

AMD acceleration remains experimental and unverified for this app. It requires a separate ROCm-enabled CTranslate2 build; the normal PyPI CUDA/CPU wheel does not establish AMD support. Upstream exposes both NVIDIA CUDA and AMD HIP through `device="cuda"`, so the reported device string cannot identify the GPU vendor. Validate the origin/version of any alternate build separately, and record the actual hardware alongside results; do not treat an ordinary locked-environment CPU pass as ROCm evidence. See [upstream backend support](https://github.com/OpenNMT/CTranslate2/blob/v4.9.1/docs/hardware_support.md). Apple GPU acceleration is outside this app's current device selection; current hosted CI runs Ubuntu x86-64, not Apple Silicon.

The JSON output records the actual backend/precision, OS family, architecture, Python and inference-library versions, pinned model revision, WER/CER and elapsed inference time. It contains no hostname, GPU serial number, personal audio or dictated transcript. When recording a hardware run, attach these public-fixture metrics with the tested commit, distro/version, GPU model, driver/runtime versions, backend package origin and installation channel; record failures too. [#8](https://github.com/iller7/type-as-you-speak/issues/8) collected the first such runs (CPU and NVIDIA, source/locked-environment route) and is closed — its comments hold the evidence. AMD and packaged-GPU results remain pending until run on their respective hardware; no hardware validation is inferred from unit tests.

This recognition harness controls capture/input/notification boundaries and blocks Python network connections. It does not certify microphone capture, desktop input, strict Linux kernel enforcement on GPU drivers, GPU out-of-memory recovery or concurrent GPU workloads. Those require separate target-hardware runs: desktop integration is tracked under [#7](https://github.com/iller7/type-as-you-speak/issues/7), local-mode privacy under [#45](https://github.com/iller7/type-as-you-speak/issues/45), and the GPU-driver, out-of-memory and contention checks remain unmeasured gaps beyond the runs recorded in [#8](https://github.com/iller7/type-as-you-speak/issues/8), which is closed. Do not add a strict GPU speed threshold from a CPU-only baseline.

## Fedora 45 and Python 3.15

The Fedora matrix builds Fedora 45, which uses its system Python 3.15 and `python3-onnxruntime` RPM rather than a nonexistent cp315 PyPI wheel. The ONNX Runtime API floor is 1.26; ordinary wheel bundles remain locked to 1.32. A Fedora build records its native ONNX provider NEVRA, validates the combined environment, and audits the actual provider plus its installed Python dependency closure. It rejects a bundled ONNX copy shadowing the declared native provider.

After a clean Fedora 45 RPM install and an offscreen Qt check, CI runs CPU recognition with system Python in a separate test stage. It downloads and verifies the pinned model first. With external networking disabled, it then traces the public recognition suite and 15 seconds of idle time. The offline guard and recognition engine must load from the RPM. The test reports counts, without exposing transcripts. This covers the packaged CPU path. Microphone, desktop, GPU and PyPI-only Python 3.15 installations need separate checks.

The CI lane using the default image checks its expected Fedora version, so a future Dependabot major-image change cannot silently test or label a different distro. Native OS libraries are serviced by Fedora; the Python advisory scan is not a complete OS vulnerability scan.

## Privacy probe diagnostics

The Linux native-network probe captures subprocess output privately and exposes only the failing stage, numeric exit/signal status and bounded recognition counts/case numbers. Tracer warnings and timeouts still fail closed. A case number is its one-based position in this collection, using the same checkout and locked dependencies:

```sh
uv run --locked pytest --collect-only -q -m recognition tests/recognition/test_recognition.py
```

Collection does not download a model or use a microphone. Reports omit node IDs, parameters, paths, transcripts, assertion payloads and raw stdout/stderr. The standalone recognition step retains its accuracy/latency acceptance; the traced probe runs the same cases and thresholds plus its telemetry attempt and 15-second idle window. A skipped, deselected, empty or incomplete probe cannot report success. An ARM64 pause-composite accuracy failure was reproduced with and without tracing under #45; that does not establish the cause of the earlier intermittent x86 CI failure or certify ARM packages.

## Model download lifecycle

Ordinary tests use temporary snapshots and synthetic model files to reject incomplete, empty, corrupt-JSON and broken-link caches; public downloads must suppress implicit credentials, while custom repositories preserve configured Hub authentication. Real Qt child-process tests exercise cancellation, timeout, launch failure, window close and metadata-only logging without accessing a microphone or downloading a model. The opt-in recorded-audio suite reuses its pinned model to exercise local-only CPU validation under the same native network check; it adds no extra model download.

Issue #27 records explicit public-model integration checks for partial-cache resume, corrupt-weight rejection and force repair, disk-full handling in a bounded tmpfs, unavailable repositories, and cached CPU/VAD/inference with the Linux process guard plus container networking disabled. These checks do not certify real desktop input/GPU behavior or private-repository account access. Cache presence is distinct from successful model loading and from a cryptographic verification of every local file.

## Desktop lifecycle regressions

The ordinary offscreen suite covers shortcut recording/failed-application retry and final transcript publication followed by stop before the next Monitor poll, reopening Monitor, expiry and next-session clearing. These tests use synthetic text and do not capture microphone input or inject keystrokes. Linux libseccomp and `/proc` tests run only on Linux; local development on another OS does not establish desktop support.

Native DEB/RPM smoke stages run `scripts/check-autostart.py` after clean installation. It generates an isolated login entry using the installed application, invokes that entry’s launcher with `--version` from a clean working directory without inherited Python import settings, and verifies the opt-out. When a distro package's system autostart entry exists, the check verifies that entry instead of the per-user copy setup skips, and the opt-out remains the user-side `Hidden=true` entry that shadows it (#585). The ordinary release suite exercises the same check with the built wheel and native launcher template. These checks verify startup/import contracts; a real desktop login, tray visibility, focus and GPU acceptance remain separate work in #7 and #6.