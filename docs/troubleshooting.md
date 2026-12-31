---
lang: en
title: "Troubleshooting"
nav_order: 7
---

# Troubleshooting

Find the symptom below, then check session state before changing configuration or permissions.

{% include page-outline.md %}

## Typing and recognition

- **Nothing types, but I hear a "The text is on the clipboard" notification** —
  - ydotool failed to inject, so the text sits on the clipboard for you to paste. Check the configured daemon socket and narrowly scoped `/dev/uinput` permissions; see [SECURITY.md](https://github.com/iller7/type-as-you-speak/blob/master/SECURITY.md).
  - `tays setup` offers the guided fix for both: it prints every command and, with your approval, applies the narrowly scoped udev rule and the user daemon. The same guided fix lives in the app — **Fix input stack…** in the **Typing input** section of the **System** tab shows every command before it runs and applies only what you approve.
  - Source installs may use the distro service; Debian/Ubuntu packages also include private input tools.
  - Your previous clipboard is restored automatically a short time afterwards — see [configuration](text-processing.md#clipboard-fallback). Use a disposable editor when testing input.
- **Keys are dropped or doubled** — raise `type_ms` (default `10`) further, e.g. to `15`–`20`.
- **Words keep changing / punctuation is off** — raise `commit_lag_s` a touch so more context is available when a word is finalised. Whisper and Parakeet hold a 2.5 s minimum, Cohere 1.5 s (short lags make their word timing flip-flop — duplicates and dropped words); Granite can go down to 0.5 s. The settings spin offers no value below the selected engine's floor, and a session clamps a hand-written short lag to it.
- **A word at the end of a committed chunk goes missing (wordless engines)** — a forced or paused commit can truncate a word at the region edge. `overlap_s` (default `1.5`) keeps that tail decodable so the next round re-hears the boundary and recovers the word, gated by survival like every other reading. If a boundary word still goes missing, raise `overlap_s`; `0` turns retention off.
- **The first word (or a phrase edge word) comes out wrong** — use a bigger model: set `model_name = "medium.en"` in the settings. #150 resolved this way on the reporter's machine: a soft-spoken "the" at the start of a live sentence kept arriving as "a" under `small.en`, and `medium.en` stopped it; on a fast GPU the per-round cost is still small. On a CPU-only machine keep `small.en` or smaller for usable speed.
- **It types a closing phrase I didn't say** — the word-evidence gate drops every decoded word the VAD cannot hear, mid-stream as well as trailing, so a phrase invented over a pause or breath is not typed. If one still gets through, add the phrase (lowercase) to `hallucination_tails`; for attribution, enable `log_decoded_text` for one evidence dictation (the live log then tags each decode's text by path, `main` vs `tail-recovery`) and turn it back off afterwards — normal diagnostics carry char counts, never dictated text.

## Dictation key

- **The dictation key does nothing** — the binding names a launcher that no longer exists (most often the installed `~/.local/bin/tays`, which `tays uninstall` removes), so every press fails inside the desktop's shortcut tool — silently. `tays doctor` reports it under the keybind section when the launcher a binding the product recorded names is gone: the report names the launcher and the fix. Re-bind with `tays keybind` — it prints the current command — and set that command in your desktop's shortcut settings; the settings window's Dictation key row shows the same steps. After `tays uninstall` the binding is expected to die — the uninstall says so when it removes the launcher — and you should remove it from the desktop's shortcut settings.

## GPU runtime

- **`libcublas.so.12 is not found`** —
  - the inference backend cannot find the required NVIDIA runtime libraries. A detected GPU card proves nothing here: the backend loads these libraries at its first decode, not at model load, so the failure can land mid-session. `tays doctor` reports the check under the GPU ladder, so you can verify it before dictating.
  - `tays setup` offers the guided fix: it prints every command and, with your approval, installs the locked CUDA runtime libraries into the app's own environment — a development checkout, an installed snapshot or pipx; `tays setup --fix-gpu` is explicit consent for unattended runs. The report then proves the installed libraries actually load: a library that fails to load is named with its exact error and the command exits non-zero, never reporting success. On a distro package prefix it prints the manual remedy instead, because the app never installs into /usr.
  - Remedy by install route: the locked source installer's `--cuda` profile ships the libraries and its generated launcher puts them on the loader path; on a development checkout one `uv sync --locked --extra gui --extra cuda` does the same; a distro CUDA package providing `libcublas.so.12` to the system loader also works.
  - A forced `device = "cuda"` with the runtime missing is refused before the session starts: the reason and this entry's remedy arrive as a notification and in the status line, never as a session that dies in silence.
  - Note the major version — the backend dlopens the CUDA 12 runtime, so a system CUDA 13 install does not provide what it loads; upstream CTranslate2 support for CUDA 13 is an open request (OpenNMT/CTranslate2#1933). Do not assume upgrading faster-whisper alone supplies those libraries.
- **Dictation runs on CPU even though the machine has a GPU** —
  - `device = "auto"` tries the GPU first, so a CPU session means the GPU path failed. The session says so when it happens: one desktop notification per session ("Dictation runs on CPU") names the classified cause and points at `tays doctor`, and the log keeps the detail.
  - Usual causes: the CUDA runtime libraries are missing (the entry above — `tays setup` offers the fix), the torch toolchain cannot run on CUDA (the settings install row proves this — see the torch-chain entry below), or the GPU ran out of memory or was contended mid-session — the session then continues on CPU `small.en` and the log names the cause.
  - That fallback model must be cached under strict offline, and one that cannot load never interrupts a session already dictating: the log names the cause and the outcome is reported.
  - `tays doctor` states which device a session will use and why; a forced `device = "cuda"`/`"rocm"` fails clearly instead of falling back. See [GPU vs CPU](engines-and-devices.md#gpu-vs-cpu) for the device ladder.
- **An AMD card, but dictation stays on CPU** — the standard CTranslate2 wheel is CUDA/CPU only: an AMD GPU needs a separate ROCm-enabled build that the app never installs for you. `tays setup` and `tays doctor` detect the card and print the exact manual steps — your distribution's ROCm stack, a ROCm-enabled CTranslate2 build, `device = "rocm"` in the config — and execute nothing. An AMD card beside an NVIDIA one is not the dictation GPU (`device = auto` prefers CUDA), so it gets no remedy of its own. AMD acceleration is experimental — see [test evidence](test-evidence.md) before relying on it.
- **Granite, Parakeet or Cohere: which device, and how the toolchain is proved** —
  - the runtime-library layer above is whisper-scoped: CTranslate2 dlopens the CUDA 12 libraries at its first decode, so the app can probe them, offer the guided fix, prove the load and refuse a forced `device = "cuda"` before the session starts. The torch-chain engines have no separately-loadable runtime library to probe — their CUDA libraries ship inside the engine extra's wheels, and a system CUDA install neither provides nor replaces them.
  - Instead the app proves the toolchain itself: a lightweight child process imports torch + transformers + torchaudio and — when the device choice demands a GPU — runs a real CUDA test computation.
  - The settings install row earns its "Tools installed ✓" from that proof: a pending proof reads "Checking tools…", a proven gap keeps the install button live and names the exact gap, and a proof that could not run never claims the check. `tays doctor` runs the same proof and reports what it proved; a proven toolchain gap also speaks in the "sessions will run on" decision line.
  - The engines decide in-session: `device = "auto"` tries the GPU first and falls back to CPU (float32) when the model cannot load — with the notification above; a forced `device = "cuda"` fails clearly with a classified reason instead of falling back. A preparation failure on any engine surfaces as a notification, never as a session that dies in silence.

## Commands and logs

- **Something feels off but I can't tell what** — run `tays doctor`: one read-only report of the desktop session, the ydotool client and daemon, notifications, the strict-offline guard, the capture sources, the model cache, the GPU fallback ladder and its CUDA runtime library check, the torch toolchain proof under the torch-chain engines, the recorded keybind, and the configuration warnings (unknown settings, wrong types, failed overrides). It writes nothing, and it never shows speech, hotwords, credentials or private paths beyond your own config file (the one exception: the product's own launcher path, named when a dictation-key binding is dead), so it is safe to share or paste. `tays status` shows the same configuration warnings; `tays doctor --json` gives scripts the same report.
- **`tays: command not found`** — by install route: a source install (`./install.sh`) creates `~/.local/bin/tays` and verifies it runs — if the link is missing, re-run `./install.sh`; if `~/.local/bin` isn't on your PATH, add it to your shell profile and open a new terminal. A package install or pipx puts `tays` on PATH through the package manager — reinstall it. A dev checkout: `uv run --locked tays setup` writes the stable `~/.local/bin/tays` pointing at the checkout's venv — if the link is missing, re-run `tays setup` from the checkout. `tays doctor` reports the launcher state once `tays` runs.
- **Where's the log?** — `tays logs` tails it for you (`--follow` keeps streaming new lines, `--lines N` picks the tail size); the file itself is `~/.local/state/type-as-you-speak/live.log`. The log is private by construction — no raw backend text, speech or hotwords — so reading it adds no exposure.
- **Qt font warnings on launch** — lines like `OpenType support missing for "Noto Sans", script 12` are Qt probing the system font's script coverage; on a clean install they are cosmetic — every window renders — and nothing you can act on, so the app filters them from the terminal and the log by default. Set `TAYS_QT_VERBOSE=1` to see every Qt message again while debugging fonts; the diagnostics switch (#965) still governs the rest.

## Session locks and upgrades

Close the settings window and stop dictation before upgrading or rolling back the app. Older versions use PID files as locks; current versions keep persistent `live.lock` and `gui.lock` files alongside removable status metadata.

Do not delete lock files to resolve a running-instance warning: the kernel releases ownership when the process exits, including after forced termination. Stale PID metadata is replaced on the next successful start; status queries leave it intact to avoid racing a new session.
