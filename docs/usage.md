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
tays tray      # system tray icon for GNOME, XFCE, …: live scope + start/stop (optional extra)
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

- **General** — Model & device, Background audio, and **Desktop** (the system tray icon — see below; unlike the engine settings it applies the moment you Save)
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

For an always-present mic icon in your panel. The applet is a pure control — it runs inside `plasmashell` (no extra process) and drives `tays status --json` / `tays toggle` / `tays monitor` as short-lived commands:

- **Grey mic icon** while stopped, **red** while the session is live.
- **Left-click** — a compact control: the status (model + where it runs — GPU name, or the CPU name on CPU), Start/Stop, a **Monitor** button, and a Settings gear (the app version is in the corner); if an action fails, the popup says why instead of doing nothing.
- **Right-click** — Start/Stop (flips with the live state), Monitor, Settings.

**Monitor window** — the live capture surface is a separate, passive window: `tays monitor`, or the applet's **Monitor** button. It mirrors the session — a scrolling waveform of your voice activity (amplitude only, never audio content) plus the transcript of exactly what the engine committed — by reading the state files the engine already writes, so it never grabs keyboard focus (the engine types into whatever window you have focused, e.g. your editor). **Copy** grabs the transcript when you're done (explicit — nothing is copied automatically), and Start/Stop and Pin-on-top live on the window itself. It's for dictating while you watch what it heard, or reviewing what you dictated into a field. The transcript is kept in a `0600` state file and stays visible and copyable after the session ends — nothing leaves the machine.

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

## Tray icon (every other desktop)

KDE gets the applet; GNOME, XFCE, Cinnamon, MATE and the like get the standard freedesktop **system tray icon** — the same grey/red mic pair, the same one-line status, the same three controls:

```bash
tays tray
```

- **Grey mic icon** while stopped, **red** while the session is live — the same pair and the same status line the applet shows, polled from `tays status --json`.
- **Left-click** — a compact popup (it closes itself when you click away) with the live voice-level scope — the same shared scope the Monitor window hosts — and Start/Stop, **Monitor**, **Settings**.
- **Right-click** — Start/Stop, Monitor, Settings, and **Quit tray icon** (there is no window to close).

It is a passive surface exactly like the applet: it reads the state the engine already publishes and drives the CLI (`tays toggle`, `tays monitor --detach`) — it never touches the microphone or the keyboard, and one instance runs at a time (a second `tays tray` is a clean no-op).

It is on by default (`tray_visible = true`):

- **Packages and the source installer** install the standard autostart entry, so the icon is there from first install.
- **`tays setup`** writes the per-user autostart entry for pip/pipx installs.
- **The settings window** has the switch (General → **Desktop** → "Show the system tray icon (and at login)"). It is a UI surface, not an engine setting: **Save** applies it right away — starting or stopping the icon — and writes/removes the per-user autostart entry (unchecking hides it with `Hidden=true`, which also shadows the system-wide entry a package may have installed).

On KDE the applet already fills this role, so you can turn the tray icon off there to avoid a double icon. On a desktop with no tray host at all, `tays tray` says so and exits instead of running invisibly — use `tays monitor` or bind `tays toggle`.
