---
lang: en
title: "Linux performance benchmark"
parent: Test evidence
nav_order: 2
---

# Linux performance benchmark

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
