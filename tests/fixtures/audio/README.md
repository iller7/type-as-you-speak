# Public recognition fixtures

The recognition suite uses three LibriSpeech test-clean recordings from three speakers (6930, 121, 260), one composite clip and generated silence. Each entry in `manifest.json` (`recordings`) carries its reference transcript, the enforced WER/CER limits, duration, speaker ID, retrieval endpoint and hashes.

| Recording | Speaker | Length | Covers |
| --- | --- | --- | --- |
| `6930-75918-0000.wav` | 6930 | 3.5 s | original regression baseline; also the noise-profile case |
| `121-127105-0023.wav` | 121 | 10.9 s | long audio, natural pauses; also the deterministic streaming replay |
| `260-123288-0001.wav` | 260 | 5.1 s | a third speaker |
| `pause-composite.wav` | 6930+260 | 10.6 s | explicit internal pause (see below) |

All recordings are CC-BY-4.0 LibriSpeech: prepared by Vassil Panayotov with the assistance of Daniel Povey, from LibriVox audiobook recordings. Citation: Vassil Panayotov, Guoguo Chen, Daniel Povey and Sanjeev Khudanpur, _LibriSpeech: an ASR corpus based on public domain audio books_, ICASSP 2015. The corpus is [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/), as declared by [OpenSLR resource 12](https://www.openslr.org/12/) and the [dataset card](https://huggingface.co/datasets/openslr/librispeech_asr/blob/71cacbfb7e2354c4226d01e70d77d5fca3d04ba1/README.md); it retains those terms, independently of the app's AGPL licence. The manifest records each original recording ID, its retrieval endpoint, the dataset-card revision and hashes. The viewer asset endpoint is a retrieval source, not an assertion that it provides commit-addressed audio; the committed WAV hash fixes the actual test bytes.

Retrieved 24–30 November 2026 from the Hugging Face dataset viewer (per-entry offset in the manifest). Modification for every entry: decode the served FLAC to 16 kHz mono signed-16-bit PCM WAV, with no trimming, amplification or text changes; the source FLAC hash is retained in the manifest. Conversion used PyAV 19.0.2 directly (`av.open`, decode audio frames, write mono s16 samples with Python's `wave` module). The normal tests need only the committed WAV; they do not download datasets or use PyAV's file-decoding helper.

## References and limits

Reference transcripts are preserved independently of the model output:

- **6930-75918-0000** — `CONCORD RETURNED TO ITS PLACE AMIDST THE TENTS`. The pinned tiny.en baseline emits “Concorde”, a one-word spelling difference (WER 1/8, CER 1/46 after normalization). Limits WER ≤ 0.25, CER ≤ 0.15 permit that homophone while rejecting larger changes.
- **121-127105-0023** — `LET ME SAY HERE DISTINCTLY TO HAVE DONE WITH IT THAT THIS NARRATIVE FROM AN EXACT TRANSCRIPT OF MY OWN MADE MUCH LATER IS WHAT I SHALL PRESENTLY GIVE`. Baseline: WER 0, CER 0. Limits WER ≤ 0.10, CER ≤ 0.05.
- **260-123288-0001** — `THE WEATHER IF WE MAY USE THAT TERM WILL CHANGE BEFORE LONG`. Baseline: WER 2/12 (`TERM` → “the term”, `WILL` → “we'll”). Limits WER ≤ 0.25, CER ≤ 0.10.
- **pause-composite** — the 6930 transcript followed by the 260 transcript. Baseline: WER 3/20, CER 0.047. Limits WER ≤ 0.25, CER ≤ 0.10.

Normalization is NFKC, casefolding, curly-to-straight apostrophes, and punctuation removal/tokenization; CER includes the single spaces between normalized tokens. Error rates may exceed 1 when insertions dominate.

`pause-composite.wav` is generated locally from the two committed recordings (6930 + 2.0 s of digital silence + 260) with no modification of the component audio — it is a derived test asset, and its hash pins the actual bytes.

## Noise, silence, latency and streaming

Two deterministic noise profiles are applied in-memory to the 6930 recording (they never modify the stored WAV), both at std 0.002 with seed 0:

- **gaussian-seeded** — zero-mean Gaussian noise, NumPy `default_rng(seed)` (the original profile).
- **colored-1over-f** — the same seeded Gaussian noise given a 1/f (pink-ish) spectral shape via `rFFT`, normalized to the same std: the realistic-noise case. The canonical generator is `scripts/recognition.py::colored_noise`, so the manifest, this README and the test cannot drift apart.

Silence is a generated two-second zero array and must produce no committed text.

**Latency budget:** every recognition run asserts elapsed time ≤ `latency_rtf_budget` (30) × audio real time. The baseline is ≈ 0.3×, so the budget is a catastrophe ceiling for slow or shared CI hosts, not a speed target — a healthy hosted runner finishes these fixtures in seconds.

**Streaming replay:** the 10.9 s recording is also delivered in 0.3 s chunks with session time derived from samples consumed, including a partial final chunk. Decoder speed and tracing overhead therefore cannot change the audio windows used for the 1 s rounds and 2 s commit lag/pause gate. Elapsed inference time still uses the real clock and the existing latency budget; this replay does not certify live microphone pacing or hardware latency. Words land across multiple rounds instead of one EOF flush. The streaming run commits over growing partial context — tiny.en's per-round readings can drift a few words versus the single-pass reading, and the commit gate commits what the model reads consistently — so the manifest carries a dedicated `streaming` limit band (WER ≤ 0.25, CER ≤ 0.10): wide enough for the documented trade-off, narrow enough to reject word duplication/loss at scale. The single-pass reading keeps the fixture's strict limits. One documented example: over growing partial context, tiny.en consistently misreads the 6930 clip's first word (“Concord” → “before it”), and the commit gate then commits that reading — the streaming/accuracy trade-off the commit lag exists to manage. The long recording is the streaming fixture.

**Accent coverage note:** LibriSpeech is predominantly US English; the three speakers cover voice variety but not broad international accents. That breadth remains a known gap until a permissibly-licensed non-US fixture set is reviewed.

**Session-path replay (granite):** `scripts/session_replay.py` replays a fixture through the real `run_session` + `AudioReader` lifecycle — paced real-time through a FIFO, commits captured instead of typed, dry-run with isolated XDG bases so a replay never touches the live desktop — and `tests/recognition/test_session_replay.py` pins the results (opt-in `-m recognition`, cached granite model). Measured 2026-12-28 (granite, CUDA bf16): the long recording types WER/CER 0.000 on every run — the pre-#727 force-commit duplication (WER 0.448, the utterance head typed twice) is gone; it is pinned to the fixture's strict limits plus a head-appears-once shape assertion. The pause composite's worst run is WER 0.250 / CER 0.179 — a degraded fragment at the 2 s silence boundary ("Amst the tents,"), deterministic across runs, against a pre-#727 0.400 degraded repetition. Its session-path budget is WER ≤ 0.30, CER ≤ 0.25 (~20% headroom over the measured worst, still failing the pre-fix shapes). **Known limitation (#726, accepted and bounded):** granite's boundary drift at internal pauses is bounded, not eliminated — drifted re-emissions stay held and are never typed (no fuzzy matching), and this budget documents the residual. The drift-hold behaviour itself is pinned word-free in `tests/core/test_session_wordless.py`.

## Model and licensing

The manifest pins the MIT-declared `Systran/faster-whisper-tiny.en` model to a full commit and SHA256 hashes for every downloaded file. Weights are downloaded explicitly for the opt-in suite and are not committed or bundled in the app. Recordings, weights and first-party test code have distinct licensing scopes. This folder contains no private user dictation.
