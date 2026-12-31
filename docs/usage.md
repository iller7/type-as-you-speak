---
lang: en
title: "Using dictation"
nav_order: 2
has_children: true
---

# Usage

Download your selected model first with `tays download`, `tays setup --download-model`, or the GUI Download button. Strict offline dictation is on by default; see [privacy controls](privacy.md).

{% include page-outline.md %}

![The Monitor's Live tab — the rounded-bar waveform of a completed session and the transcript it committed, with the global action row beneath](assets/monitor-live.png)

## Commands

```bash
tays start        # run a live session in the foreground (ducks output; Ctrl-C stops)
tays stop         # stop the running session (commits pending text, restores volume)
tays cancel       # cancel the running session — discards pending audio and held text, types nothing
tays toggle       # one-key: stop if running, else start — bind THIS to your Dictation key
tays status       # show session state and the active model and device, without log contents; exits 0 whether the session runs or is stopped — the state is the report, not a failure
tays logs         # read the bounded session log — private by construction; --follow keeps streaming new lines, --lines N picks the tail size
tays setup        # check requirements and the daemon socket, write a sample config
tays download     # fetch a model for offline dictation (your configured engine's model; --cleanup fetches the optional session-end cleanup model)
tays keybind      # print copy-paste steps to bind a Dictation key for your desktop (--push-to-talk: the optional hold-to-talk pair)
tays models       # list the models and sizes for your engine, and your current choice
tays use-checkout # make a source checkout authoritative for every desktop surface (tray autostart, app-menu entry, PATH tays, venv link)
tays use-snapshot # revert that wiring back to the installed snapshot
tays devices      # list the capture sources dictation can read from, and your current choice
tays doctor       # read-only readiness report: desktop, tools, audio, model, keybind, config warnings (--json for scripts)
tays debug        # read-only full diagnostic dataset for error hunts — state dir, desktop, doctor+status in full, config vs disk vs log, log signature inventory, caches (--decode adds a real-path decode)
tays bug-report   # save your diagnostics and open GitHub's bug report form prefilled with your environment — describe the problem and paste your diagnostics there (--output PATH)
tays gui          # alias: opens the main window on the settings pages (optional extra)
tays monitor      # open the main window — the Monitor and the Settings tabs (optional extra)
tays pill         # show the floating dictation pill in its own window — independent of the Monitor (optional extra)
tays tray         # system tray icon — the default always-present surface, every desktop (optional extra)
tays uninstall    # remove this installation — detect the route, print the plan, apply only what you approve
```

`man tays` documents the full command line — every packaged install and the source install ships the page. `tays use-checkout` and `tays use-snapshot` are the source-first wiring pair: they make a checkout authoritative for every desktop surface and revert it — documented in [Install from source](install-source.md#source-first-wiring). `tays uninstall` is the removal twin of `tays setup` for every install route: it detects the route, prints the exact plan — what goes, what is kept — and removes only what you approve — documented in [Remove the installation](remove.md).

**Typical day:** bind your Logitech **Dictation** key (or any spare key) to `toggle`, then just press it, talk, press it again to stop. Background audio is ducked (lowered to `duck_volume_pct`) while the mic is live and ramped back up the moment the session ends.

## Shell completion (optional)

The repository ships static bash and zsh completion scripts in `completions/`: they offer every subcommand and every flag the command line declares, and the test suite keeps them in step with the parser — a new command or flag cannot ship unlisted. Every install path stages them: the deb, RPM and AUR packages place the scripts in the distro's standard completion directories, and the source install stages them under `$XDG_DATA_HOME` (`bash-completion/completions/tays` and `zsh/site-functions/_tays`).

Completion stays opt-in — nothing runs until your shell is set up to use it:

- **bash:** nothing to do on a typical desktop — bash-completion is enabled by default and reads both the system directory and `~/.local/share/bash-completion/completions`. Without an install, from a repository checkout, source `completions/tays.bash` from your `~/.bashrc`, e.g. `source /path/to/type-as-you-speak/completions/tays.bash`.
- **zsh:** the completion directory must be on `$fpath` ahead of the `compinit` line in `~/.zshrc`. Packaged installs place `_tays` where your distro's zsh already looks, so the standard zsh completion setup picks it up. The source install stages to `$XDG_DATA_HOME/zsh/site-functions`, which is not on `$fpath` by default — add `fpath=("$XDG_DATA_HOME/zsh/site-functions" $fpath)` there. Without an install, from a repository checkout, copy `completions/_tays` into a directory on your `$fpath` (e.g. `~/.zsh/completions`) the same way.

## Bind the key

Easiest: the settings window's **Desktop → Dictation key** row — click it, press the combo (at least one modifier), and the change saves on its own. On XFCE, Sway and Hyprland the app applies the binding right away (the Sway/Hyprland writes are marker-guarded in your config file, so saving twice never duplicates); on KDE and GNOME it shows the desktop's own steps, personalised with your combo. The combo itself is remembered in `monitor.conf`, not the engine's config.

To remove a recorded combo, click the × inside the recorder box (no key clears it — Backspace and friends would be recorded) and the empty record saves on its own. The recorder accepts one combination with a modifier, such as `Ctrl+Shift+M`; an unsupported older multi-stroke record must be replaced. A save retries a failed desktop binding after you fix its tool/configuration, including after reopening Settings; unchanged successfully applied shortcuts are not applied again.

No settings window handy? `tays keybind` prints the exact steps for any desktop (auto-detects KDE/GNOME/Sway/…; `--de <name>` to pick one).

`tays keybind` never leaves you with a dead path: it resolves the command to a launcher that exists (a `tays` on your `PATH`, the installed `~/.local/bin/tays`, or your development environment's own launcher on the contributor route), and when no launcher exists yet it says so plainly and points at the installation route — the same binding works unchanged once the installer creates it.

- **OpenLogi:** the `KeyDictation` action → _Run shell command_ → `tays toggle`.
- **KDE:** _System Settings → Keyboard → Custom Shortcuts_ → new shortcut, action _Run command/URL_ → `tays toggle`.
- **Any compositor:** point its keybinding at `tays toggle` (it restores a stripped environment itself, so it also works when triggered from a background agent).

## Push-to-talk (optional)

The toggle stays the default interaction. If you prefer hold-to-talk — hold the key down to talk, release it to stop — bind the command pair `tays start` (on press) and `tays stop` (on release). `tays keybind --push-to-talk` prints the exact steps for your desktop:

- **Sway and Hyprland** can express the pair: their configs can bind a command to a key's *release* event (`bindsym --release`; Hyprland's `bindr`). Sway caveat: if another key is pressed during the hold, the release binding may not fire — `tays stop` (or `tays toggle`) then ends the session.
- **KDE, GNOME, XFCE and generic run-command shortcuts** fire on key press only — no release event is delivered — so the pair cannot be expressed there; the toggle stays the mode. On X11 an app-side key grab could express hold-to-talk; this app does not grab keys itself.

The pair reuses the existing commands, so it inherits their guarantees: the single-instance lock refuses a duplicate session (a `tays start` while one is running reports the running session instead of starting a second one, and still exits 0 — `start` is idempotent, so scripts tell "already running" from the message, not the exit code), and the desktop notifications carry the flow: “Preparing dictation…” when the session starts, “Dictation ready” when the model can hear you — the signal to start speaking — and “Stopped.” when it ends. If model preparation fails, the flow does not go silent: a failure notification (“Dictation session failed to prepare”) carries the diagnosed cause, and the session log records the details. The same promise covers deaths outside preparation: a session crash, a strict-offline guard refusal, or an audio source that stops before any speech arrives each notify with the diagnosed category or the source's diagnostics, and the session log records the details. A session failure also offers the report flow (#970): under the diagnosis, a product-authored pointer names both submission surfaces — Settings → System → **Submit bug report**, or `tays bug-report` — so a broken session still produces a usable report.

## Where the rest lives

The settings pages have their own guide: [Settings window](settings-window.md) — the tabs, the Help panel and how saving works. The Monitor window, the KDE panel applet, the tray icon and the per-desktop compatibility table live in [Desktop integration](desktop-integration.md).

<a id="settings"></a>
<a id="panel-applet-kde-plasma"></a>
<a id="tray-icon"></a>
<a id="desktop-compatibility"></a>