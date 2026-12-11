---
title: "Troubleshooting"
nav_order: 5
---

# Troubleshooting

Find the symptom below, then check session state before changing configuration or permissions.

{% include page-outline.md %}

## Typing and recognition

- **Nothing types, but I hear a "copied to clipboard" notification** — ydotool failed to inject. Check the configured daemon socket and narrowly scoped `/dev/uinput` permissions; see [SECURITY.md](https://github.com/iller7/type-as-you-speak/blob/master/SECURITY.md). Source installs may use the distro service; Debian/Ubuntu packages also include private input tools. Use a disposable editor when testing input.
- **Keys are dropped or doubled** — raise `type_ms` to `10`.
- **Words keep changing / punctuation is off** — raise `commit_lag_s` a touch (e.g. `1.4`) so more context is available when a word is finalised.
- **The first word (or a phrase edge word) comes out wrong** — use a bigger model: set `model_name = "medium.en"` in the settings. #150 resolved this way on the reporter's machine: a soft-spoken "the" at the start of a live sentence kept arriving as "a" under `small.en`, and `medium.en` stopped it; on a fast GPU the per-round cost is still small. On a CPU-only machine keep `small.en` or smaller for usable speed.
- **It types a closing phrase I didn't say** — add that phrase (lowercase) to `hallucination_tails`.
- **Qwen3-ASR: "engine=qwen needs the optional [qwen] extra"** — the engine is selected but the extra isn't installed in this environment: `pip install type-as-you-speak[qwen]` (or switch back with `engine = "whisper"`; Whisper is unaffected).
- **Qwen3-ASR: "Qwen model is not cached"** — strict offline is on and the weights aren't downloaded yet: `tays download --engine qwen` (or the GUI Download button), then start again.
- **Qwen3-ASR is slow to start or fails on the GPU** — the app loads the model per session (the "preparing" phase), and a big 1.7B model needs the GPU to itself: see the [GPU budget note](models.md#gpu-budget) (on a shared GPU, `0.6b` or `device = "cpu"` are the light options).

## GPU runtime

- **`libcublas.so.12 is not found`** — the inference backend cannot find the required NVIDIA runtime libraries. Check the backend/driver compatibility and the locked source installer's `--cuda` profile and its generated launcher. Do not assume upgrading faster-whisper alone supplies those libraries; hardware QA remains [#8](https://github.com/iller7/type-as-you-speak/issues/8).
## Commands and logs

- **`tays: command not found`** — `~/.local/bin` isn't on your PATH, or run `venv/bin/tays` directly; re-run `./install.sh`.
- **Where's the log?** — `~/.local/state/type-as-you-speak/live.log`.

## Session locks and upgrades

Close the settings window and stop dictation before upgrading or rolling back the app. Older versions use PID files as locks; current versions keep persistent `live.lock` and `gui.lock` files alongside removable status metadata. Do not delete lock files to resolve a running-instance warning: the kernel releases ownership when the process exits, including after forced termination. Stale PID metadata is replaced on the next successful start; status queries leave it intact to avoid racing a new session.
