---
lang: en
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
tays cancel    # cancel the running session — discards pending audio and held text, types nothing
tays toggle    # one-key: stop if running, else start — bind THIS to your Dictation key
tays status    # show session state and the active model and device, without log contents
tays logs      # read the bounded session log — private by construction; --follow keeps streaming new lines, --lines N picks the tail size
tays setup     # check requirements and the daemon socket, write a sample config
tays download  # fetch a model for offline dictation (your configured engine's model; --cleanup fetches the optional session-end cleanup model)
tays keybind   # print copy-paste steps to bind a Dictation key for your desktop
tays models    # list the models and sizes for your engine, and your current choice
tays devices   # list the capture sources dictation can read from, and your current choice
tays doctor    # read-only readiness report: desktop, tools, audio, model, keybind, config warnings (--json for scripts)
tays gui       # alias: opens the main window on the settings pages (optional extra)
tays tray      # system tray icon — the default always-present surface, every desktop (optional extra)
```

`man tays` documents the full command line — every packaged install and the source install ships the page.

**Typical day:** bind your Logitech **Dictation** key (or any spare key) to `toggle`, then just press it, talk, press it again to stop. Background audio is ducked (lowered to `duck_volume_pct`) while the mic is live and ramped back up the moment the session ends.

## Bind the key

Easiest: the settings window's **Desktop → Dictation key** row — click it, press the combo (at least one modifier), hit **Save**. On XFCE, Sway and Hyprland the app applies the binding right away (the Sway/Hyprland writes are marker-guarded in your config file, so saving twice never duplicates); on KDE and GNOME it shows the desktop's own steps, personalised with your combo. The combo itself is remembered in `monitor.conf`, not the engine's config.

To remove a recorded combo, click the × inside the recorder box (no key clears it — Backspace and friends would be recorded) and Save again. The recorder accepts one combination with a modifier, such as `Ctrl+Shift+M`; an unsupported older multi-stroke record must be replaced. Save retries a failed desktop binding after you fix its tool/configuration, including after reopening Settings; unchanged successfully applied shortcuts are not applied again.

No settings window handy? `tays keybind` prints the exact steps for any desktop (auto-detects KDE/GNOME/Sway/…; `--de <name>` to pick one).

`tays keybind` never leaves you with a dead path: it resolves the command to a launcher that exists (a `tays` on your `PATH`, the installed `~/.local/bin/tays`, or your development environment's own launcher on the contributor route), and when no launcher exists yet it says so plainly and points at the installation route — the same binding works unchanged once the installer creates it.

- **OpenLogi:** the `KeyDictation` action → _Run shell command_ → `tays toggle`.
- **KDE:** _System Settings → Keyboard → Custom Shortcuts_ → new shortcut, action _Run command/URL_ → `tays toggle`.
- **Any compositor:** point its keybinding at `tays toggle` (it restores a stripped environment itself, so it also works when triggered from a background agent).

## Where the rest lives

The settings pages have their own guide: [Settings window](settings-window.md) — the tabs, the Help panel and what **Save** writes. The Monitor window, the KDE panel applet, the tray icon and the per-desktop compatibility table live in [Desktop integration](desktop-integration.md).

<a id="settings"></a>
<a id="panel-applet-kde-plasma"></a>
<a id="tray-icon"></a>
<a id="desktop-compatibility"></a>