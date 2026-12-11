---
title: "Using dictation"
nav_order: 2
---

# Usage

Download your selected model first with `tays download`, `tays setup --download-model`, or the GUI Download button. Strict offline dictation is on by default; see [privacy controls](privacy.md).

{% include page-outline.md %}

## Commands

```bash
tays start     # run a live session in the foreground (ducks output; Ctrl-C stops)
tays stop      # stop the running session (commits pending text, restores volume)
tays toggle    # one-key: stop if running, else start — bind THIS to your Dictation key
tays status    # show state + the model/device in use + recent log
tays setup     # check requirements, enable the daemon, write a sample config
tays keybind   # print copy-paste steps to bind a Dictation key for your desktop
tays models    # list the models for both engines, their sizes, and your current choice
tays gui       # settings window: pick model & options, start/stop (optional extra)
```

**Typical day:** bind your Logitech **Dictation** key (or any spare key) to `toggle`, then just press it, talk, press it again to stop. Background audio is ducked (lowered to `duck_volume_pct`) while the mic is live and ramped back up the moment the session ends.

## Bind the key

Easiest: `tays keybind` prints the exact steps for your desktop (auto-detects KDE/GNOME/Sway/…; `--de <name>` to pick one).

- **OpenLogi:** the `KeyDictation` action → _Run shell command_ → `tays toggle`.
- **KDE:** _System Settings → Keyboard → Custom Shortcuts_ → new shortcut, action _Run command/URL_ → `tays toggle`.
- **Any compositor:** point its keybinding at `tays toggle` (it restores a stripped environment itself, so it also works when triggered from a background agent).

## Settings window

Open the settings window:

```sh
tays gui
```

Published packages and the default source installer include the settings UI. For a pipx/pip installation, include the GUI extra as shown in [Install from source](install-source.md#alternative-pipx-or-pip).

It shows a live start/stop panel (driven by `tays status --json`, naming the exact runtime device — e.g. "small.en on NVIDIA GeForce RTX 5090 (CUDA)"; while a session is running on one device but the config selects another, it says "(configured: … — applies to the next session)" so the two never look out of sync) and every config option, on three tabs plus an About tab:

- **General** — Model & device, Background audio
- **Corrections** — Hotwords and Hallucination tails. Each list has **one editor** (the words/phrases that are actually in effect — inline and file combined, one per line) and **one file entry** (where the list is kept; it comes pre-filled with the natural home next to your settings, and saving creates the file if it doesn't exist yet). Save writes the list to exactly one place — the file when a path is set (the inline copy is cleared so the list isn't in two places), or the settings when no path.
- **Advanced** — Typing & pacing, Decode stability
- **About** — the app version, its license (AGPL-3.0-only), and links that open in your browser: the repository, the issue tracker, and the sponsors/donation page. No config, no network of its own.

Details:

- **Language** is first (a dropdown with flags and native names — 🇬🇧 English, 🇫🇷 Français, … — editable for the long tail): it decides what the model slider means.
- **Engine** is the first choice in the group (Whisper / Qwen3-ASR): it decides what the model slider means and which options apply. Whisper-only controls (CPU threads, decode-stability, the ROCm device option, hotwords) are greyed out under Qwen3-ASR, with the reason in the tooltip.
- **Model size** is a **notched slider**, smallest → largest. With **Whisper** the notches are tiny → base → small → medium → large-v3-turbo → large-v3 (with English or Auto-detect the `.en` models — fastest and most accurate for English; with any other language the multilingual model of the same size). With **Qwen3-ASR** the notches are the two official sizes, 0.6b (default) → 1.7b. The line under the slider shows the current model as _downloaded_ / _not downloaded_, and the **Download** button fetches the model at the current notch for the selected engine (download before starting dictation; strict offline sessions cannot fetch missing models). A model set directly in the config that isn't on the slider is shown as-is, with a note.
- **Device** is a radio choice (Auto / GPU-CUDA / GPU-ROCm(AMD) / CPU) — each vendor option is enabled only when the _installed CTranslate2 build_ can actually use that GPU (hardware presence alone isn't enough: an AMD iGPU with the CUDA build stays greyed out, with the reason in the tooltip). AMD ROCm needs CTranslate2's ROCm wheel (the standard pip install is CUDA/CPU only).
- **Background audio** — "Reduce background volume to (% — 0 = mute)" (that quiet-down is the so-called _ducking_) plus the fade time.
- **Hover any field** and the window's status bar explains what it does in plain English (plus a native tooltip).

**Save** writes your `config.toml` preserving its comments, and writes the hotwords / tails files when their contents were edited; **Revert** reloads; **Open config file** opens it in your editor. Changes apply to the next session.

## Engines

Two recognition engines; **Whisper is the default** and stays fully intact.

- **Whisper** (faster-whisper / CTranslate2) — types word by word as words
  settle; supports hotwords and the decode-stability options.
- **Qwen3-ASR** — Qwen's audio model, in-process via the official
  `qwen-asr` package. Needs the optional extra:
  `pip install type-as-you-speak[qwen]` (the weights download works
  without it). It commits the stable part of each round instead of
  word-by-word — an accepted limitation (no word timestamps from the
  model).

Switch in the settings window (the **Engine** radio), with
`engine = "qwen"` in the config, or `DICTATE_ENGINE=qwen tays start`.
Each engine keeps its own saved model. Sizes, quality, measured latency
and the offline story: see the [engines and models guide](models.md).

## Panel applet (KDE Plasma)

For an always-present mic icon in your panel — no window, no extra process (it runs inside `plasmashell`, and drives `tays status --json` / `tays toggle` as short-lived commands):

- **Grey mic icon** while stopped, **red** while the session is live.
- **Left-click** — a live **level meter** that shows voice activity (amplitude only — never audio content), the status (model + where it's running — GPU name, or the CPU name on CPU), the **transcript** of exactly what it committed (live while it runs, editable once it stops), a compact Start/Stop with a Settings gear beside it, and the app version in the corner; if an action fails, the popup says why instead of doing nothing.
- **Right-click** — Start/Stop (flips with the live state), Settings.

**Transcript panel** — while a session runs the applet shows the words as they commit (the same text it types into the focused field), so you can always see what it heard; once the session ends the box is editable and **Copy** grabs it (explicit — nothing is copied automatically). It's for dictating when there's no field handy (watch the panel, then copy), or reviewing what you dictated into a field. The transcript lives in memory and a `0600` state file that is cleared when the session ends — nothing is kept on disk and nothing leaves the machine.

Install it (needs the app installed as above — the applet finds `tays` in your usual locations; the mic icons go into your icon theme, where Plasma looks for applet icons):

```bash
cd type-as-you-speak
./install.sh --applet
# or, manually:
#   mkdir -p ~/.local/share/icons/hicolor/scalable/apps
#   cp applet/contents/icons/*.svg ~/.local/share/icons/hicolor/scalable/apps/
#   cp -r applet ~/.local/share/plasma/plasmoids/org.iller7.tays
```

Then right-click your panel → **Add Widgets…** → search "type-as-you-speak" → add.

**Updating the applet:** remove it from the panel, re-run the install step, re-add. Plasma keeps the version it first loaded in memory for the life of the session — if the applet still misbehaves after remove/re-add, the running session itself is holding the old code, and a desktop logout (or restarting `plasmashell`) is the one-time fix.
