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
tays download  # fetch a model for offline dictation (your configured engine's model)
tays keybind   # print copy-paste steps to bind a Dictation key for your desktop
tays models    # list the models and sizes for your engine, and your current choice
tays gui       # alias: opens the main window on the settings pages (optional extra)
tays tray      # system tray icon — the default always-present surface, every desktop (optional extra)
```

`man tays` documents the full command line — every packaged install and the source install ships the page.

**Typical day:** bind your Logitech **Dictation** key (or any spare key) to `toggle`, then just press it, talk, press it again to stop. Background audio is ducked (lowered to `duck_volume_pct`) while the mic is live and ramped back up the moment the session ends.

## Bind the key

Easiest: the settings window's **Desktop → Dictation key** row — click it, press the combo (at least one modifier), hit **Save**. To remove a recorded combo, click the × inside the recorder box (no key clears it — Backspace and friends would be recorded) and Save again. On XFCE, Sway and Hyprland the app applies the binding right away (the Sway/Hyprland writes are marker-guarded in your config file, so saving twice never duplicates); on KDE and GNOME it shows the desktop's own steps, personalised with your combo. The combo itself is remembered in `monitor.conf`, not the engine's config.

No settings window handy? `tays keybind` prints the exact steps for any desktop (auto-detects KDE/GNOME/Sway/…; `--de <name>` to pick one).

- **OpenLogi:** the `KeyDictation` action → _Run shell command_ → `tays toggle`.
- **KDE:** _System Settings → Keyboard → Custom Shortcuts_ → new shortcut, action _Run command/URL_ → `tays toggle`.
- **Any compositor:** point its keybinding at `tays toggle` (it restores a stripped environment itself, so it also works when triggered from a background agent).

## Settings

The settings pages live in the Monitor window — one window, one navigation level. Open them with either:

```sh
tays monitor    # the window, on the Live tab
tays gui        # alias: the same window, opened on the settings pages
```

If a window is already open, either command brings it forward and switches to the requested tab.

Published packages and the default source installer include the settings UI. For a pipx/pip installation, include the GUI extra as shown in [Install from source](install-source.md#alternative-pipx-or-pip).

It shows a live start/stop panel (driven by `tays status --json`; the bar names the model and the exact runtime device — e.g. "● Listening - small.en on NVIDIA GeForce RTX 5090 (CUDA)" — and adds a tail only on a genuine disagreement with the saved config: the privacy tail when the running policy differs ("privacy setting changed; stop and restart to apply"), or "(configured: … - applies to the next session)" when the configured device is not what the session runs on; "auto" always resolves to the running device, so it never counts as drift) and every config option, on one flat tab strip — no tabs within tabs:

- **Model & device** — the engine radios, the Tools row (one-click install of the granite extra), the model size + **Download** button, and the device radios
- **System** — Background audio ducking, and **Desktop** (the system tray icon + the dictation key — see below; unlike the engine settings it applies the moment you Save)
- **Corrections** — Hotwords and Hallucination tails. Each list has **one editor** (the words/phrases that are actually in effect — inline and file combined, one per line) and **one file entry** (where the list is kept; it comes pre-filled with the natural home next to your settings, and saving creates the file if it doesn't exist yet). Save writes the list to exactly one place — the file when a path is set (the inline copy is cleared so the list isn't in two places), or the settings when no path.
- **Typing/Stability** — Typing & pacing, Decode stability
- **About** — the product name, the app version, a table of every `tays` command and what it does, its license (AGPL-3.0-only), and links that open in your browser: the repository, the issue tracker, and the sponsors/donation page. No config, no network of its own.

Details:

- **Engine** is a radio choice — **Whisper** (the default; needs nothing extra) or **Granite Speech** (an optional extra: language detection and punctuation are built in, and it needs `pip install "type-as-you-speak[granite]"` before it can run). Hovering the row label explains what an engine is; hovering either radio explains that engine's capabilities and the trade-off from its side. Selecting granite swaps the model slider for the size as text (the engine runs one supported size — the 470m CTC release; hovering it explains why there is no control), shows an **Install tools** button that runs the pip install for you (it installs the wheels the Device choice needs — CPU takes PyTorch's CPU index, ≈1.3 GB instead of ≈5.5 GB; switching Device to GPU after a CPU install and pressing again brings the GPU torch in; hovering it explains why the extra is required; clicking it opens a fixed three-line area that pip's output flows into — a rolling tail of phase lines with package names and sizes (pip reports no percentages, so the bar stays indeterminate and nothing is faked); success closes the area again so an idle window wastes no space, a failure keeps the manual command there; greyed "Tools installed ✓" once the extra is present; on failure the exact manual command appears, copyable), and greys out the whisper-only knobs (language, CPU threads, decode stability, hotwords). `tays models --engine <name>` lists each engine's models from the terminal.
- **Language** is first (a dropdown with flags and native names — 🇬🇧 English, 🇫🇷 Français, … — editable for the long tail): it decides what the model slider means. Whisper-only: granite detects the language itself.
- **Model size** is a **notched slider**, smallest → largest (tiny → base → small → medium → large-v3-turbo → large-v3). With English (or Auto-detect) the notches mean the English-only `.en` models (fastest and most accurate for English); with any other language they automatically mean the multilingual model of the same size. The line under the slider shows the current model as _downloaded_ / _not downloaded_, and the **Download** button fetches the model at the current notch (download before starting dictation; strict offline sessions cannot fetch missing models). Pressing Download opens a fixed three-line output area that the downloader's progress flows into while it runs — the hub's file-count lines (`Fetching 14 files — 6/14 (43%)`) — and failures keep their copyable error texts there, plus one line naming the cause (its class, or the missing library when a backend error names one — never the raw message); success and cancel close the area again, so an idle window wastes no space. A model set directly in the config that isn't on the slider is shown as-is, with a note. Under granite, the same row shows the granite size picker and the Download button fetches the granite model (~946 MB) instead.
- **Device** is a radio choice (Auto / GPU-CUDA / GPU-ROCm(AMD) / CPU) — each vendor option is enabled only when the _installed CTranslate2 build_ can actually use that GPU (hardware presence alone isn't enough: an AMD iGPU with the CUDA build stays greyed out, with the reason in the tooltip). AMD ROCm needs CTranslate2's ROCm wheel (the standard pip install is CUDA/CPU only).
- **Background audio** — "Reduce background volume to (% - 0 = mute)" (that quiet-down is the so-called _ducking_) plus the fade time.
- **Hover any field or its label** (or **Tab** to the field) and the **Help** panel explains what it does in plain English — the panel is the help surface, so hover shows no duplicate tooltip. The **Help** button — on the shared status line, right of **Start** — opens and shuts the panel: it appears beside the tabs (below the status line, above the action row), resizable by dragging its edge, word-wrapped (long tips are never cropped), and it keeps updating while shut, so opening it always shows what the cursor is on. A **✕** in the panel's corner shuts it too; **F1** toggles it from the keyboard as well — F1 is never part of dictated text, so the dictation can't re-trigger it. Its open/shut state and width are remembered.

**Save** writes your `config.toml` preserving its comments, and writes the hotwords / tails files when their contents were edited; **Revert** reloads; **Open config file** opens it in your editor. Changes apply to the next session.

## Panel applet (KDE Plasma)

For an always-present mic icon in your panel. The applet is a pure control — it runs inside `plasmashell` (no extra process) and drives `tays status --json` / `tays toggle` / `tays monitor` as short-lived commands:

- **Grey mic icon** while stopped, **red** while the session is live.
- **Left-click** — a compact control: the status (model + where it runs — GPU name, or the CPU name on CPU), Start/Stop, a **Monitor** button, and a Settings gear (the app version is in the corner); if an action fails, the popup says why instead of doing nothing.
- **Right-click** — Start/Stop (flips with the live state), Monitor, Settings.

**Monitor window** — the live capture surface is a separate, passive window: `tays monitor`, or the applet's **Monitor** button. It mirrors the session — a scrolling waveform of your voice activity (amplitude only, never audio content) plus the transcript of exactly what the engine committed — by reading the state files the engine already writes, so it never grabs keyboard focus (the engine types into whatever window you have focused, e.g. your editor). **Copy** grabs the transcript when you're done (explicit — nothing is copied automatically), and Start/Stop and Pin-on-top live on the window itself. Pin-on-top is an X11 behaviour: on Wayland the desktop owns stacking (there is no client-side "stay on top" request), so there the button explains your desktop's own control instead — on KDE, right-click the title bar and choose **Keep Above Others**. It also hosts the settings — Model & device, System, Corrections and Typing/Stability sit as top-level tabs beside Live, one navigation level (no tabs within tabs), with the shared status bar above every tab and a **Help** button beside Start that opens a resizable panel explaining whichever field — or the waveform, the transcript, or the window's own buttons — you hover or Tab to. It's for dictating while you watch what it heard, or reviewing what you dictated into a field. The transcript stays visible and copyable after Stop for up to one hour from its last update, or until the next session starts. It uses a `0600` local state file; Monitor removes expired data when it reads it. If the app is closed, those bytes remain on disk until Monitor next accesses them or a new session clears them. This is a last-session convenience, not secure erasure or a background deletion service; nothing leaves the machine.

Install it (needs the app installed as above — the applet finds `tays` in your usual locations; the mic icons go into your icon theme, where Plasma looks for applet icons):

```bash
cd type-as-you-speak
./install.sh --applet
# or, manually:
#   mkdir -p ~/.local/share/icons/hicolor/scalable/apps
#   cp src/type_as_you_speak/icons/type-as-you-speak-idle.svg ~/.local/share/icons/hicolor/scalable/apps/
#   cp src/type_as_you_speak/icons/type-as-you-speak-active.svg ~/.local/share/icons/hicolor/scalable/apps/
#   cp -r applet ~/.local/share/plasma/plasmoids/org.iller7.tays
```

Then right-click your panel → **Add Widgets…** → search "type-as-you-speak" → add.

**Updating the applet:** remove it from the panel, re-run the install step, re-add. Plasma keeps the version it first loaded in memory for the life of the session — if the applet still misbehaves after remove/re-add, the running session itself is holding the old code, and a desktop logout (or restarting `plasmashell`) is the one-time fix.

## Tray icon

The standard freedesktop **system tray icon** is the same surface on every desktop — the same grey/red mic pair, the same status line, the same quick controls — though whether it *appears* depends on your desktop's tray host; see [Desktop compatibility](#desktop-compatibility) below. On KDE you can additionally place the [panel applet](#panel-applet-kde-plasma) inside the panel; the two can coexist:

```bash
tays tray
```

- **Grey mic icon** while stopped, **red** while the session is live — the same pair and the same status line the applet shows, polled from `tays status --json` (the line is also the icon's tooltip).
- **Left-click** — the quick dictate control: while stopped it **starts dictation and opens the Monitor window**; while recording it **stops the dictation** and leaves the Monitor window open (it keeps the transcript after the session ends). A double-click counts as one click. There is deliberately no popup: a tray app cannot draw one that sits next to the icon — on Wayland the desktop, not the app, places windows — and one behaviour on every desktop beats two. The Monitor window is the visual surface everywhere.
- **Right-click** — Start/Stop, Monitor, Settings, and **Quit tray icon**.

It is a passive surface exactly like the applet: it reads the state the engine already publishes and drives the CLI (`tays toggle`, `tays monitor --detach`) — it never touches the microphone or the keyboard, and one instance runs at a time (a second `tays tray` is a clean no-op).

It is on by default (`tray_visible = true`):

- **Packages and the source installer** install the standard autostart entry, so the icon is there from first install.
- **`tays setup`** writes the per-user autostart entry for pip/pipx installs.
- **The settings window** has the switch (Settings → **Desktop** → "Show the system tray icon (and at login)"). It is a UI surface, not an engine setting: **Save** applies it right away — starting or stopping the icon — and writes/removes the per-user autostart entry (unchecking hides it with `Hidden=true`, which also shadows the system-wide entry a package may have installed).

On KDE you may prefer the [applet](#panel-applet-kde-plasma) alone — an in-panel icon you can place anywhere — and turn the tray icon off in the settings window to avoid a double icon. On a desktop with no tray host at all, `tays tray` says so and exits instead of running invisibly — use `tays monitor` or bind `tays toggle`.

The Dictation key recorder accepts one combination with a modifier, such as `Ctrl+Shift+M`. An unsupported older multi-stroke record must be replaced. Save retries a failed desktop binding after you fix its tool/configuration, including after reopening Settings; unchanged successfully applied shortcuts are not applied again.

## Desktop compatibility

The GUI is plain Qt on freedesktop standards — ordinary windows, the StatusNotifierItem tray protocol, the XDG autostart spec — with no desktop-specific tooling required anywhere. What varies per desktop is the chrome around those standards:

| Desktop | Monitor / Settings windows | Tray icon | Dictation key | Login autostart |
| --- | --- | --- | --- | --- |
| KDE Plasma | yes | yes — native tray host (or the [panel applet](#panel-applet-kde-plasma)) | guided steps | yes |
| GNOME | yes | needs the AppIndicator extension¹ | guided steps (Custom Shortcut extension) | yes |
| XFCE | yes | yes — native tray host | applied by the app | yes |
| Cinnamon | yes | X11-era tray only² | generic guidance | yes |
| MATE | yes | X11-era tray only² | generic guidance | yes |
| Sway / Hyprland / other WMs | yes | via your bar's tray host (e.g. waybar) | Sway/Hyprland: written by the app; others: generic guidance | your compositor's own mechanism |

¹ GNOME Shell does not render tray icons itself: enable the *AppIndicator and KStatusNotifierItem Support* extension (Ubuntu enables it by default; most other distros ship it as the `gnome-shell-extension-appindicator` package). The Monitor window — the main visual surface — is unaffected.

² The tray icon is Qt's `QSystemTrayIcon`: on Linux it speaks the freedesktop **StatusNotifierItem** D-Bus protocol (Qt's documented hosts include KDE, GNOME, Xfce and LXQt) and, for X11 window managers, the older **XEmbed** protocol. KDE and XFCE host StatusNotifierItem natively; Cinnamon and MATE's trays predate it — they host X11-era XEmbed/xapp indicators instead ([linuxmint/cinnamon#9176](https://github.com/linuxmint/cinnamon/issues/9176)) — and Wayland sessions have no XEmbed to fall back to (Cinnamon's tray applet is X11-only, [linuxmint/cinnamon#14210](https://github.com/linuxmint/cinnamon/issues/14210); MATE 1.28's Wayland tray shows indicator-style applets only). Where no tray host answers, `tays tray` says so and exits with guidance instead of running invisibly.

Windows are unaffected by any of the above: the Monitor and Settings windows are ordinary application windows on any X11 window manager or Wayland compositor. Login autostart is the standard XDG entry (`~/.config/autostart/type-as-you-speak-tray.desktop`), which compliant desktops — GNOME, KDE, XFCE, Cinnamon, MATE, LXQt — run at login. One thing no desktop can do for the app: on Wayland the compositor, not the application, decides window stacking, so there is no client-side "keep above" request anywhere — the Monitor's Pin on top button explains your desktop's own control instead (X11 is the exception, where the flag works).
