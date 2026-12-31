---
lang: en
title: "Engines and devices"
parent: Configuration
nav_order: 2
---

# Engines and devices

Choosing the recognition engine and its model and language, the device it runs on, the microphone it listens to, and keeping the engine warm between sessions.

{% include page-outline.md %}

## Engine

<img src="{{ '/assets/generated/vendor-openai.svg' | relative_url }}" width="20" height="20" alt="OpenAI logo"> Whisper — the default engine — is OpenAI's model.

`engine` selects the recognition engine: `"whisper"` (the default), `"cohere"` (Cohere Transcribe — optional extras, see below), `"granite"` (IBM's Granite Speech) or `"parakeet"` (NVIDIA's Parakeet TDT). An unknown value falls back to `whisper`, and `DICTATE_ENGINE` overrides it per run. Each engine's model is a separate setting: `model_name` for whisper, `granite_model` for granite, `parakeet_model` for parakeet, `cohere_model` for cohere (all in the reference).

**Commit lag.** The sample configuration sets `commit_lag_s` to 1.2 seconds. Settings and the engine apply a 2.5-second minimum for Whisper and Parakeet, a 1.5-second minimum for Cohere and a 0.5-second minimum for Granite. This controls how much recent speech to hold for context. A pause or the end of a session can commit words sooner.

Check `commit_lag_s` in `tays status --json`. While stopped, it shows the effective value for the next session. During dictation it shows the current session’s value, or `null` if unavailable. Changing settings mid-session only affects the next launch.

**Per-engine session defaults.** Each engine carries its own default bundle for the session knobs, applied when you have not set the key yourself — an explicit key in the config (or the per-run environment override) always wins. Note that a config seeded by `tays setup` carries the shared default explicitly (the bundled sample ships the key): on such a file, removing the key is what lets the engine bundle apply. Today Cohere's bundle spaces the re-transcription cadence (`transcribe_every_s`) further apart than the shared default (the #753 measurement): at the shared 0.9-second pace Cohere's re-decodes churn measurably, and the wider spacing is what stabilises its chat-template decoding — the rounds themselves are modest, so this is not a cost trade-off. The values are finalised by measurement. Saving honours the same rule: while the cadence shows the engine default and you have not set the key, saving Settings leaves the key out of the config — a floating default is never written as a choice; choosing a value is what records one. The Settings window likewise greys out any control the selected engine cannot honour — the whisper-only decode knobs, the hotwords row, CPU threads, and the language row for engines that accept no hint — so an enabled control never poses as one that works.

**Boundary overlap.** After a whole commit — forced progress or a pause — the committed region's `overlap_s` tail (default 1.5 seconds) stays decodable, so the next round re-hears the boundary in full: a word truncated at the region edge is recovered there instead of dropped. The re-hearing is gated like every other reading — it commits once it survives a re-decode, and a drifted re-hearing is held, never typed. Wordless engines only (Granite); Whisper, Parakeet and Cohere commit with word timestamps and are unaffected. `0` turns retention off.

### Granite Speech

<img src="{{ '/assets/generated/vendor-ibm.svg' | relative_url }}" width="40" height="15" alt="IBM logo"> Granite Speech is IBM's speech-recognition model.

```toml
engine = "granite"
granite_model = "470m"   # the only release; a full owner/repo id also works
```

Choose **Install system tools** in Settings, then **Verify** to check that the model loads. Whisper needs none of these optional packages.

- **DEB, RPM and system Python installs** run the chain through `uv`. The AUR and Fedora packages depend on `uv`; the deb recommends it — a distribution that does not package it (Ubuntu 24.04 LTS, for instance) installs fine, and the app covers the gap: it resolves `uv` beyond the desktop PATH (e.g. `~/.local/bin`, where pipx puts it), and if `uv` is genuinely missing **Install system tools** prints the exact install command instead of failing. The button installs binary wheels for torch, transformers and torchaudio under `$XDG_DATA_HOME/type-as-you-speak/tools/<python-tag>`. The default is `~/.local/share/type-as-you-speak/tools/` followed by a directory such as `cpython-314`. One tools directory serves Granite, Parakeet and Cohere alike — installs that predate the rename keep using the legacy `granite/` directory, so no re-download. No administrator privileges or system pip changes are needed for the tools.
- **[Source installs](install-source.md#optional-engine-tools) and virtual environments** install the matching extra into the app environment using its pip or, if absent, uv.

After a distro Python upgrade, choose **Install system tools** again for the new Python version. If an interrupted native install leaves tools that fail verification, close the app, move the affected Python tag directory aside and retry. Keep the separate model cache. Avoid `sudo pip` and `--break-system-packages`.

| Device choice | What Settings installs |
| --- | --- |
| CPU | CPU wheels from the PyTorch CPU index, about 1.3 GB in the measured environment |
| GPU-CUDA | GPU-capable torch, about 5.5 GB with dependencies. Press **Install system tools** again after changing from a CPU-only build. |
| Auto | CPU wheels when the PCI scan confirms there is no NVIDIA card. Otherwise it uses the GPU-capable build. |

The supported model is Granite Speech 470m TurboCTC, about 946 MB. If you specify a compatible Hub repository as `granite_model = "owner/repo"`, Settings preserves that ID when saving and uses it for downloads. You can [download it before installing the tools](install-first-run.md#download-a-model). Strict-offline sessions need a cached model. The adapter disables Hub kernels with `USE_HUB_KERNELS` to avoid resolving them online at load time.

Granite detects English, French, German, Spanish, Portuguese, Italian and Japanese and supplies punctuation and capitalisation. The Whisper `language` and `prompt_tail_words` settings have no effect on Granite.

### Parakeet

<img src="{{ '/assets/generated/vendor-nvidia.svg' | relative_url }}" width="20" height="20" alt="NVIDIA logo"> Parakeet is NVIDIA's speech-recognition model.

```toml
engine = "parakeet"
parakeet_model = "0.6b-v3"   # the only release; a full owner/repo id also works
```

The install story is identical to Granite's — same **Install system tools** button, same shared tools directory, same two-step **Download** → **Verify** flow (the two extras carry the same packages). The supported model is Parakeet TDT 0.6B v3, about 2.5 GB; the repository's `.nemo` and `.gguf` files belong to other runtimes and are not downloaded. The weights are [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/) — attribution required, see the [licensing guide](licensing.md). Strict-offline sessions need a cached model, and the adapter disables Hub kernels with `USE_HUB_KERNELS` like Granite's.

Parakeet detects 25 European languages (including English) and supplies native punctuation. It transcribes word timestamps, so dictation commits word by word like Whisper's. The Whisper `language`, `hotwords` and `prompt_tail_words` settings have no effect on it.

### Cohere Transcribe

<img src="{{ '/assets/generated/vendor-cohere.svg' | relative_url }}" width="20" height="20" alt="Cohere logo"> Cohere Transcribe is the model from Cohere.

```toml
engine = "cohere"
cohere_model = "2.0-nano"   # "2.0" is the heavier weight; a full owner/repo id also works
```

The install story is identical to Granite's and Parakeet's — same **Install system tools** button, same shared tools directory, same two-step **Download** → **Verify** flow (the three extras carry the same packages). The two official weights are Cohere Transcribe 2 Nano — about 0.9 GB, 450M parameters, the default — and Cohere Transcribe 2, about 4.3 GB; the repository's `tests/` sample fixtures are not downloaded. The weights are [Apache 2.0](https://www.apache.org/licenses/LICENSE-2.0), see the [licensing guide](licensing.md). Strict-offline sessions need a cached model, and the adapter disables Hub kernels with `USE_HUB_KERNELS` like the other torch-chain engines.

Cohere detects 14 languages (English, French, German, Italian, Spanish, Portuguese, Greek, Dutch, Polish, Mandarin Chinese, Japanese, Korean, Vietnamese and Arabic) and supplies punctuation. It transcribes word timestamps, so dictation commits word by word like Whisper's, and it stays quiet on silence — clips with no speech commit nothing. Audio longer than 35 seconds is split at quiet points and rejoined transparently, word times included. `cohere_language` (default `"auto"`) passes one of those 14 codes to the decode instead of detecting, which also sidesteps auto-detection being least accurate on very short clips (the model card measures the rise on clips under about 3–4 seconds); a code outside the 14 degrades to detection with a log line. The Whisper `language`, `hotwords` and `prompt_tail_words` settings have no effect on it — the model documents no prompt or context API, so the committed-tail prompt is ignored.

### Resident engine

Off by default. With `resident_engine = true`, a separate long-lived holder process keeps the engine's model warm between sessions: it loads the model once — including the throwaway warmup decode — and serves each session's decode requests over a Unix-domain socket in the owner-only state directory. A session that finds the holder warm connects to it instead of loading the model locally; the socket only appears once the load and warmup are done, so a warm connect never waits on a half-loaded model. A cold holder never costs you a session: it loads locally exactly as before and, best-effort, spawns a holder for the next session. A holder that dies mid-session is always surfaced to the session, but what happens to the words in flight is engine-dependent: whisper re-decodes on its in-process CPU fallback, the same path a GPU failure takes; granite, parakeet and cohere recover through the same shape of ladder (#812) — the affected round probes for a respawned holder first, and with none, rebuilds the same engine's model locally on CPU. The rebuild is cache-only: a machine without the cached weights degrades to reporting that nothing was delivered, never claiming success. The ladder runs whether or not the holder feature is on — a plain decode failure recovers the same way — and it is not free: rounds stall for the seconds the model load takes, and the session keeps the CPU model in RAM for its lifetime.

The holder exits after `holder_idle_s` (300 seconds by default) with no open session connection and no request in flight, releasing RAM and VRAM completely — process exit, not merely dropping the model. A running session holds one persistent connection for its lifetime, so the timer can never fire mid-session; the connection drop at session end starts the countdown. A value that is not a positive finite number falls back to the default — the `text_hook_timeout_s` pattern; there is deliberately no "0 means forever" sentinel, because a forgotten holder pinning memory forever is a footgun. `tays stop` does not stop the holder: keeping it warm between sessions is the feature.

The cost is disclosed, never hidden. While warm, the holder keeps the whole model resident, and `tays status` reports whether the feature is on, the holder's pid, its measured RSS from `/proc` (never an estimate) and the idle bound. On GPU the resident weights can contend with other GPU tenants — users who need that VRAM back keep the default (off) or shorten the idle bound. The first session after the holder starts (or after an idle unload) still pays the cold load; the holder removes the load cost from subsequent sessions inside the window.

Linux-only: the feature needs `flock`, `AF_UNIX` and the strict-offline process guard; elsewhere the key is ignored with a warning naming the key, never a value. Every registered engine is a valid holder engine — whisper, granite, parakeet and cohere (maintainer decision 2026-12-28). The holder announces the engine it loaded on each fresh connection, and a session whose engine differs — a per-run `--engine` override, say — loads locally instead: a session never meets another engine's holder, the guarantee the whisper-only v1 gave, now engine-agnostic. The holder is the app's own inference code, so it runs under strict offline: it applies the same irreversible process guard before importing the inference stack, and fails closed — exits without loading a model — if the guard cannot be installed. Audio travels as base64 float32 over the socket; no dictated text, audio or config value is ever logged. Per-run overrides: `DICTATE_RESIDENT_ENGINE`, `DICTATE_HOLDER_IDLE_S`. A change to the engine, the model or the device config takes effect within one idle window: the holder re-checks its fingerprint (which covers every engine's model key) on every new connection and exits on a mismatch, and turning the feature off ends the same way — the holder ages out after the last connection.

## Input device

`input_device` picks the microphone dictation listens to: `"default"` (the built-in) follows the audio server's default capture source, or set it to a source name from `tays devices` (PulseAudio / PipeWire — both, since capture runs through ffmpeg's pulse input). A name the audio server does not list gets one warning at session start and falls back to the default — never silence. `tays devices` lists the sources and marks the current one; the settings window offers the same list as a picker under **Model & device**. `DICTATE_INPUT` overrides the choice for one run. The output of `tays devices` is names only — it never touches audio content.

## GPU vs CPU

- **`device = "auto"`** (default): tries the GPU with the biggest model it can hold, then falls back to CPU. Good default if other apps (e.g. an LLM) are reserving some VRAM. A fallback to CPU arrives as one desktop notification per session naming the classified cause and pointing at `tays doctor` — never a silent switch.
- **`device = "cuda"`**: forces the GPU and fails clearly if none is usable — no silent slow-CPU fallback. When the CUDA runtime is missing the start is refused before the session begins, with the fix hint (see [troubleshooting](troubleshooting.md#gpu-runtime)).
- **`device = "rocm"`**: forces the AMD GPU. Needs a ROCm-enabled CTranslate2 build — the standard pip wheel is CUDA/CPU only; see [troubleshooting](troubleshooting.md#gpu-runtime) and [test evidence](test-evidence.md).
- **`device = "cpu"`**: always CPU (int8). Works on any machine, just slower.

Pick a smaller `model_name` (e.g. `small.en`) to reduce per-round GPU/CPU cost and increase transcription rate, at a small accuracy cost. If accuracy suffers — a first word or phrase-edge word keeps coming out wrong, for example — a bigger model is the usual fix on a GPU; see the [troubleshooting guide](troubleshooting.md#typing-and-recognition).

`tays doctor` states which device a session will use and why; the [troubleshooting guide](troubleshooting.md#gpu-runtime) covers a CPU session on a GPU machine and the consent-gated runtime fix.
