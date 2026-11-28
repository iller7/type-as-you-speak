# Changelog

All notable changes to **type-as-you-speak** are documented here. New entries are generated automatically by [release-please](https://github.com/googleapis/release-please) from the Conventional Commit titles of merged pull requests; the same entry becomes the GitHub release notes, so the two never drift. The project follows [Semantic Versioning](https://semver.org/). Do not hand-edit entries above the pre-automation history.

## [0.6.0](https://github.com/iller7/type-as-you-speak/compare/v0.5.4...v0.6.0) (2026-11-28)


### Features

* app identity + CPU packaging for all distribution channels (0.5.0) ([6776c71](https://github.com/iller7/type-as-you-speak/commit/6776c71dc1f3dd6d02613dd256e106836f960faf))
* **audio:** duck background audio instead of muting it ([3108004](https://github.com/iller7/type-as-you-speak/commit/3108004ada82c67c6cc1020fd1a2afcc97cf4779))
* **dictation:** external hotwords file (hotwords_file) ([9e6ea7e](https://github.com/iller7/type-as-you-speak/commit/9e6ea7eb7afb107844a965949aa74da0f4f2c517))
* **gui:** language-first model slider; fix(applet): dead buttons, stuck menu, compact popup; cpu name in status ([69c1eca](https://github.com/iller7/type-as-you-speak/commit/69c1ecac237726b9089ef7847201bc8bd95c77e4))
* **gui:** model availability + download, device radios, language list, tooltips ([6bfad99](https://github.com/iller7/type-as-you-speak/commit/6bfad99db511bced91120c9031f0fa7474ac4126))
* **gui:** settings window (tays gui) + machine-readable status --json ([e82c312](https://github.com/iller7/type-as-you-speak/commit/e82c312fb5854739cd3767e9435d09efde5f54ab))
* **gui:** tabs, flagged languages, AMD/ROCm device, context help, exact status ([57d0239](https://github.com/iller7/type-as-you-speak/commit/57d0239e809693748c24c69e7592e1cc8921c54a))
* new SVG icon + automated release pipeline (0.5.1) ([20ad5ac](https://github.com/iller7/type-as-you-speak/commit/20ad5ac89086d6bf01e21543058b41d0ed46c9e9))
* **privacy:** enforce strict offline dictation by default ([#49](https://github.com/iller7/type-as-you-speak/issues/49)) ([d7cc029](https://github.com/iller7/type-as-you-speak/commit/d7cc029745fd2ac18dcc24e3f9eabdfcd8a5c573))
* tays keybind — per-desktop Dictation-key setup ([10e76c9](https://github.com/iller7/type-as-you-speak/commit/10e76c94e5be5fd8315932402a890328851169f9))
* tays models + per-run --model; default is now small.en ([b8e920d](https://github.com/iller7/type-as-you-speak/commit/b8e920dc32d61ec38d34086b7c028255a01614ba))
* X11 support (detect-and-choose clipboard tool) ([4adeb53](https://github.com/iller7/type-as-you-speak/commit/4adeb53ae69e69f2e47b97fc6391ffe86e0108ff))


### Bug Fixes

* **applet:** icon theme install, fresh package id, gui --detach; gui: one-list Corrections, plain-English help ([0c2726a](https://github.com/iller7/type-as-you-speak/commit/0c2726aabdecdc972af2151628fb2939e6fc8313))
* **applet:** use Kirigami.LinkButton — PC3 does not export it ([e15bae0](https://github.com/iller7/type-as-you-speak/commit/e15bae0ed89d58d603050cc06a2ac7cced06a800))
* **applet:** use Kirigami.LinkButton — PC3 does not export it ([45fe988](https://github.com/iller7/type-as-you-speak/commit/45fe98886dbfd34366f6f73a5cd956768e42744e))
* **ci:** audit script cd depth (scripts/ is one level); zizmor v1.32.0 ([9fa9d68](https://github.com/iller7/type-as-you-speak/commit/9fa9d686cb688c21df060f3310f6767b1916998c))
* **ci:** build sdist/wheel with python -m build directly ([40af35a](https://github.com/iller7/type-as-you-speak/commit/40af35afc1797bf70a4ad12bbbb864238bf2f782))
* **ci:** provide setuptools before the --no-build-isolation deb build ([d2aa88a](https://github.com/iller7/type-as-you-speak/commit/d2aa88ace8fccf7e32f910f7a193949e806a1904))
* **ci:** pypa/build@1.6.1 (v0 tag does not exist) ([11f4f7f](https://github.com/iller7/type-as-you-speak/commit/11f4f7ff38063a2265921b841d051fb6592618e8))
* **cli:** single-instance start guard; applet Qt.env fix; gui round 3 ([e1b3090](https://github.com/iller7/type-as-you-speak/commit/e1b309046865ff059ae4eced772936e7adfdb0d4))
* **dictation:** drop hotword prompt leaks (segment-level guard) ([d7ca3ed](https://github.com/iller7/type-as-you-speak/commit/d7ca3ed5e05c1e6c3b59a2fed2611e0a23caee5a))
* **dictation:** drop trailing hallucinations stamped faster than speech ([f9bec3f](https://github.com/iller7/type-as-you-speak/commit/f9bec3f044fc1289a6a2a772bfa17683f78e844e))
* **dictation:** hotwords bias, calmer tripwire, VAD-checked tail ([bb00722](https://github.com/iller7/type-as-you-speak/commit/bb007228a615ca67a3926a9a4247532d9add325e))
* **dictation:** stop degenerate decodes when the GPU is contended ([0eb2eb2](https://github.com/iller7/type-as-you-speak/commit/0eb2eb299eee5ac5aa3084466b1bc277b065fbd8))
* **dictation:** stop tail recovery re-decoding silence (the 'Hi.' bug) ([f5e4722](https://github.com/iller7/type-as-you-speak/commit/f5e4722b54c59bcefbbf6a7ac36e0439541f4ce2))
* **gui:** download result clobbered by next status tick; wrong cache name ([7be52a8](https://github.com/iller7/type-as-you-speak/commit/7be52a8e7e781b522cf9acaedcb1cbb75c99e8cd))
* keep diagnostic metadata private ([#67](https://github.com/iller7/type-as-you-speak/issues/67)) ([81e398d](https://github.com/iller7/type-as-you-speak/commit/81e398d6651b233cafa3978d1afcad5a0fe33931))
* **packaging:** support Fedora 45 native ONNX runtime ([#46](https://github.com/iller7/type-as-you-speak/issues/46)) ([858e3f6](https://github.com/iller7/type-as-you-speak/commit/858e3f6f21f8898f216d01cecdc6d63751fd4de5))
* **privacy:** disable inference dependency telemetry before initialization ([#47](https://github.com/iller7/type-as-you-speak/issues/47)) ([0fd2caa](https://github.com/iller7/type-as-you-speak/commit/0fd2caa3b30bc4b3a0599b56ba6e207f062873b7))
* report dictation readiness accurately ([#65](https://github.com/iller7/type-as-you-speak/issues/65)) ([c54c564](https://github.com/iller7/type-as-you-speak/commit/c54c564dd706728f76534ccd0456293478a6f4fb))
* resume verified draft release uploads ([#69](https://github.com/iller7/type-as-you-speak/issues/69)) ([8789c6a](https://github.com/iller7/type-as-you-speak/commit/8789c6a07363be60a5598fb7de2060b74fdee60a))
* strip Whisper hallucinations anywhere, not just at the tail ([874acd3](https://github.com/iller7/type-as-you-speak/commit/874acd3ff84bed84ab7f7e3c19a9f706dd1aed74))


### Documentation

* add maintained backlog and local project guidance ([#3](https://github.com/iller7/type-as-you-speak/issues/3)) ([89e3204](https://github.com/iller7/type-as-you-speak/commit/89e32045b0e8ebb9a37a5193e0b1b7adddbd3359))
* add the hotword leak guard to the CHANGELOG ([f70cd12](https://github.com/iller7/type-as-you-speak/commit/f70cd122bbf9a777ae4d30261cb1b5957493096e))
* explain CI validation scope ([#63](https://github.com/iller7/type-as-you-speak/issues/63)) ([408be0d](https://github.com/iller7/type-as-you-speak/commit/408be0d06355bd95b515459c4c3688b677736547))
* record audio ducking in the CHANGELOG ([6b1a30a](https://github.com/iller7/type-as-you-speak/commit/6b1a30a9bf2a17eec4b9c78503c1cdb30f3fe135))
* record the post-0.5.1 dictation fixes + hotwords in CHANGELOG ([80cdae0](https://github.com/iller7/type-as-you-speak/commit/80cdae0201b7e6a62c603624a17134a1e8756a80))
* RELEASES.md — default branch is master ([ed196b3](https://github.com/iller7/type-as-you-speak/commit/ed196b30847c52af9c67b3ee58bc37c429233b54))

## [0.5.4](https://github.com/iller7/type-as-you-speak/compare/v0.5.3...v0.5.4) (2026-11-28)


### Bug Fixes

* keep diagnostic metadata private ([#67](https://github.com/iller7/type-as-you-speak/issues/67)) ([81e398d](https://github.com/iller7/type-as-you-speak/commit/81e398d6651b233cafa3978d1afcad5a0fe33931))
* report dictation readiness accurately ([#65](https://github.com/iller7/type-as-you-speak/issues/65)) ([c54c564](https://github.com/iller7/type-as-you-speak/commit/c54c564dd706728f76534ccd0456293478a6f4fb))
* resume verified draft release uploads ([#69](https://github.com/iller7/type-as-you-speak/issues/69)) ([8789c6a](https://github.com/iller7/type-as-you-speak/commit/8789c6a07363be60a5598fb7de2060b74fdee60a))


### Documentation

* explain CI validation scope ([#63](https://github.com/iller7/type-as-you-speak/issues/63)) ([408be0d](https://github.com/iller7/type-as-you-speak/commit/408be0d06355bd95b515459c4c3688b677736547))

## 0.5.2 – 0.5.3 (2026-11-24)

Recorded before release-please automation; v0.5.2 was withdrawn and replaced by v0.5.3.

### Security

- Fail closed on dependency advisories and scanner failures; audit the versions bundled in native packages.
- Remove dictated text from normal and dry-run logs, restrict session state/log permissions, and replace broad input-group setup advice.

### Build and maintenance

- Refresh runtime/tool dependencies, commit a universal uv lockfile, and use Python 3.14 for development while testing 3.11–3.14.
- Add shared code checks, Linux package build/install matrices, portable macOS/Windows checks, release metadata validation, checksums and provenance.
- Include downstream build inputs in source archives, bind Debian packages to their Python ABI, use offline RPM inputs, and fix Arch build commands.
- Add pinned developer tools, ownership, contribution/security policies, issue forms and weekly dependency updates. Reduce Qt to Essentials.
- Pin experimental Flatpak sources and add an offline dependency generator; keep it out of published release assets pending desktop/sandbox validation.

### Added

- **Settings GUI — `tays gui`** (optional `gui` extra: PySide6 + tomlkit): a window to pick models and options instead of editing TOML — General tab (Model & device, Background audio), Corrections tab (hotwords + hallucination tails, each inline and file-backed), and Advanced tab (Typing & pacing, Decode stability). Model picker marks each model _downloaded_ / _not downloaded_ with an on-demand **Download** button; device is a radio choice (Auto / GPU-CUDA / GPU-ROCm(AMD) / CPU — vendor options greyed out with a reason when absent); language is a dropdown of flags + native names; hovering any field shows what it does. Saving preserves the config file's comments.
- **`status --json` / `stop --json` / `toggle --json`:** machine-readable state (running, pid, model, device, **and the exact runtime GPU**) — the contract desktop applets drive the app through.
- **Audio ducking instead of hard-mute:** while the mic is live the default sink is lowered to `duck_volume_pct` (default 5%) with a graceful fade (`duck_ramp_ms`, default 400 ms) and ramped back up on stop — background music keeps playing quietly. `duck_volume_pct = 0` restores the old hard-mute. A hard-killed session's duck state is restored on the next start.
- **`hotwords` + `hotwords_file` config keys:** bias the decoder toward words Whisper otherwise mishears (proper nouns, names, jargon). `hotwords` is an inline comma-separated list; `hotwords_file` points at a plain text file (one entry per line, `#` comments allowed) — a shareable list for a team or topic. Both combine, deduped case-insensitively. A starter list ships at `config/hotwords.example.txt` and `tays setup` drops a copy next to your config. (`DICTATE_HOTWORDS` / `DICTATE_HOTWORDS_FILE` overrides.)
- **CPU fallback model `small.en`:** when the GPU decode is unstable, the session continues on CPU `small.en` int8 (was `base.en`).
- **KDE Plasma panel applet** (`org.iller7.tays`): an always-present mic icon in the panel — **grey** while stopped, **red** while a dictation session is live. Left-click pops up the compact status (model + where it runs — GPU name, or the CPU name on CPU) with Start/Stop and Settings (failures are shown in the popup instead of doing nothing); right-click is deliberately short: Start/Stop (flips with the live state) + Settings (→ `tays gui --detach`). Runs entirely inside `plasmashell` — no extra process, no daemon — driving `tays status --json` / `tays toggle` as short-lived commands and finding `tays` in the usual install locations. Shipped at `applet/` in the repo; `./install.sh --applet` installs it plus the mic icons into the icon theme (where Plasma looks for applet icons), writing a standard `index.theme` if the hicolor theme is missing one and refreshing the icon cache.
- **CPU name in the status:** `tays status --json` now includes the CPU model name (`"cpu": "AMD Ryzen 7 9700X …"`, from `/proc/cpuinfo`, `lscpu` fallback) — the settings status line and the panel applet show it when the session runs on the CPU, mirroring the GPU name on GPU.
- **`tays gui --detach`:** launches the settings window in its own session and returns immediately — used by the panel applet so it is never blocked for the lifetime of the window.
- **`hallucination_tails_file`:** a file of extra tail phrases (one per line, `#` comments allowed), combined with the inline `hallucination_tails` list and deduped — the shareable-list treatment of `hotwords_file`, mirrored for tails (`DICTATE_TAILS_FILE` override).
- **Corrections tab in the settings GUI (redesigned):** hotwords and hallucination tails each get **one editor** showing the list that's actually in effect (inline + file combined, one per line) and **one file entry** — pre-filled with the natural home next to your settings (e.g. `~/.config/type-as-you-speak/hotwords.txt`), so there is always a visible, sensible path and an existing hotwords file is picked up and wired in on Save. Save writes the list to exactly one place — the file when a path is set (the inline copy is cleared so the list isn't duplicated), or the settings when no path is set.
- **Model as a notched slider in the settings GUI:** the model dropdown is now a slider with one notch per standard model, smallest → largest (tiny → base → small → medium → large-v3-turbo → large-v3), with **the language row first** above it. The language decides the meaning of the notch: English/Auto means the English-only `.en` model; any other language automatically means the multilingual model of the same size — so "dictating French into a `.en` model" (the top cause of degraded recognition) can no longer happen silently. Each notch shows _downloaded_ / _not downloaded_; the **Download** button fetches the model at the current notch. A model set in the config that isn't on the slider is shown as-is, with a note.
- **Settings GUI status-line sync:** while a session is running on one device and the config selects another, the status line appends "(configured: … — applies to the next session)" — the panel and the radio buttons can no longer look out of sync.

### Changed

- **Settings GUI device radios gated on the installed CTranslate2 build:** a vendor option (CUDA / ROCm) is enabled only when the installed build can actually use that GPU — hardware presence alone no longer enables it. (An AMD iGPU with the CUDA build now greys out ROCm and explains why in the tooltip.)
- **Settings GUI i18n-ready:** all window strings route through `QObject.tr()` (and the applet uses QML `i18n()`), ready for `.ts`/`.qm` translations.
- **Settings GUI help text rewritten in plain English:** every hover explanation now starts with what the option does in everyday language ("How quiet the music and other sound get while you're talking…"), with the technical detail after — no degree required.
- **Plain-English labels in the settings GUI:** the "duck level" row is now "Reduce background volume to (% — 0 = mute)" (the word _ducking_ lives in the hover help, where the technical belongs).
- **Settings window sized to its content:** with the compact tabs the fixed 780 px height left an empty band at the bottom — the window now sizes to the tabs (`adjustSize`).
- **Saving a list file keeps its header comments:** a GUI Save of the hotwords/tails editor no longer strips the "# one entry per line…" explanation that makes the file self-documenting.
- **Applet made compact:** the left-click popup is smaller (slim buttons, tighter margins) and the right-click menu is just Start/Stop + Settings.

### Fixed

- **Dictation duplicated everything (two sessions at once):** `tays start` had no single-instance guard — a second `start` while a session ran launched a second engine and overwrote the pidfile (the first became an unstoppable zombie); both listened on the same mic and both typed into the same window, so every phrase landed 2–3×. `start` now refuses when a session is already running ("already running (pid N) — use 'tays stop' first") and the engine logs its own pid so log lines are attributable. (`toggle` was already safe.)
- **Applet blank icon + empty popup:** the QML called `Qt.env("HOME")`, which does not exist in QML — the resulting TypeError killed the icon binding and the popup at once. Command paths now use `$HOME` shell expansion (the `executable` data source runs commands through a shell), verified under plasmashell's own environment. Follow-ups from the first re-add: the **icon was still blank** because applet icons resolve through the icon theme (no system applet ships `contents/icons`) — the mic icons are now installed into the `hicolor` theme by `./install.sh --applet`; and **Settings did nothing** because (a) the running `plasmashell` kept the first-compiled version of the applet in memory for the life of the session (the applet now ships under a fresh package id, `org.iller7.tays`, which loads cleanly; if a session ever holds stale code, a desktop logout clears it) and (b) the settings window ran in the foreground, holding the applet's "busy" flag — it now launches with `tays gui --detach`.
- **Applet buttons dead + menu stuck on "Start dictation" while a session ran:** the Plasma `executable` data source does not re-run a source string it has already connected — so after the first command, both the 2-second status polls and repeat Start/Stop clicks silently no-opped, leaving the menu on "Start" and `busy` held forever. Every run now gets a UNIQUE source (a trailing shell comment — `tays toggle #42` still runs `tays toggle`, verified through the engine's own `sh -c` path); a 20-second watchdog clears `busy` if a command never reports; failures show the CLI's stderr line in the popup instead of a silent no-op; and state changes / failures are `console.log`/`console.warn`'d so `journalctl _PID=<plasmashell>` carries the evidence.
- **Applet QML binding error (`Unable to assign double to int` at main.qml:283 in the journal):** `font.pixelSize: Kirigami.Units.fontPixelSize - 1` is a JS double; wrapped in `Math.floor(…)`.
- **Applet icon not resolving on a fresh hicolor theme:** the user-level hicolor theme can ship without an `index.theme` (as on a stock install), which icon lookups ignore. `./install.sh --applet` now writes a standard `index.theme` (listing every directory already present) when one is missing, and refreshes the icon cache when `gtk-update-icon-cache` exists.
- **GUI model download result clobbered:** the status timer re-consumed the finished download every tick, so the true outcome (e.g. a successful "Downloaded ✓") was overwritten by "unknown error" a second later. The result is now consumed exactly once; the final message stays. Related: `large-v3-turbo` was always shown "not downloaded" (its Hugging Face repo is `mobiuslabsgmbh/…`, not `Systran/…`) — availability now resolves the repo via faster-whisper's own mapping, and downloads log to `~/.local/state/type-as-you-speak/model-download.log`.
- **Degenerate decodes under GPU contention** (observed with Ollama serving on the same GPU): repetition loops (`Cl- Cl- Cl-`), re-emitted phrases (the same sentence typed 3–4×), and mishears. Suppressed at the decode level (`no_repeat_ngram_size=2`, `condition_on_previous_text=false` — both configurable, `0`/`true` restores old behaviour) and at the commit level (runs of the same word 2+ are stripped).
- **Stray trailing hallucinations over silence** (`All right.` on 0.14 s, `you` on 0.08 s, `ships.` on 0.18 s, `Hi.` after a long pause): a trailing run stamped faster than ~0.1 s per word is dropped, and a trailing word whose audio span has no VAD speech energy is dropped (max two, real words untouched).
- **Hotword prompt leaks:** whisper can re-emit the hotword prompt itself as "transcription" (observed: `for the Linux, glue, productised, per-disk, for all the` stamped over 0.06 s). A segment naming 3+ distinct hotwords is now dropped as a leak and logged; the real words around it survive.
- **Tail recovery re-decoding your silence:** the leftover-audio recovery path now checks the VAD first (its own comment always claimed it did) — a silent tail is consumed instead of being re-decoded into a hallucinated closing word. Recovered words pass the same trailing guard as the main path, and genuine recoveries (real speech the model stopped before) still work.
- **False CPU-fallback trigger:** the repetition-loop tripwire now requires 3+ back-to-back (a Whisper segmentation stutter on a legit word like `end end` no longer locks the session to CPU).

## [0.5.1] - 2026-11-23

### Changed

- **New app icon:** a clean, simplified vector design (smooth edges, no bitmap noise) in a soft pastel palette — periwinkle outline and stand, mint top, coral body, and a soft-rose accent band. Shipped as a hand-authored SVG master plus all five rendered PNG sizes (512/256/128/64/32), so the icon in every package is crisp and metadata-free.

### Added

- **Automated release pipeline:** a GitHub Actions `release` workflow that, on a `v*` tag, checks the tag matches the project version, builds the sdist, wheel, and a `.deb`, and publishes them as a GitHub release with the CHANGELOG slice as the notes.
- **`RELEASES.md`:** the step-by-step checklist for cutting a release through the new pipeline (tag → CI → artifacts → AUR hash update).

## [0.5.0] - 2026-11-22

### Added

- **App identity:** an icon (transparent background, no embedded metadata), a `.desktop` file, and AppStream `.metainfo.xml` in `data/` — so the app shows up cleanly in app stores (KDE Discover / KDE Marketplace via Flathub, GNOME Software, …).
- **Packaging scaffolds for the distribution channels**, all CPU builds, under `packaging/`: a Flatpak/Flathub manifest, an AUR `PKGBUILD`, a `.deb` builder (`build-deb.sh`), and a Fedora/Copr `spec`.
- `tays` now **auto-starts the `ydotoold` daemon** if it isn't running (needed inside the Flatpak sandbox, and handy on any host without a user service).

## [0.4.0] - 2026-11-22

### Added

- **`tays models`** — lists the Whisper models with their download sizes and a one-line note each, and marks your current choice.
- **`tays start --model NAME`** (and `tays toggle --model NAME`) — pick a model for a single run without editing config (sets `DICTATE_MODEL`).

### Changed

- **Default model is now `small.en`** (~484 MB) — a lighter, faster first-run that still sounds good. Bump to `medium.en` or `large-v3-turbo` for more accuracy. (Set your own in `~/.config/type-as-you-speak/config.toml`.)

## [0.3.0] - 2026-11-22

### Added

- **`tays keybind`** helper: prints the exact, copy-paste steps to bind a Dictation key for your desktop — auto-detects KDE / GNOME / Sway / Hyprland / XFCE, or `--de <name>` to target one. It recommends the env-safe wrapper already on your PATH and notes the binding is a _run-command_ (so it never types into your window). `tays setup` now points here too.

## [0.2.0] - 2026-11-22

### Added

- **X11 support.** Keystroke injection via `ydotool` already works on both Wayland and X11; the clipboard-fallback tool is now chosen per session (`wl-copy` on Wayland, `xclip` on X11). `install.sh`, `tays setup`, and the docs no longer treat X11 as unsupported — a GUI session (Wayland _or_ X11) is all that's required. On X11, install `xclip` for the clipboard fallback.

## [0.1.1] - 2026-11-22

### Fixed

- **Hallucination filter now strips Whisper's stock "closing" phrases wherever they appear in a commit — not only at the tail.** A spliced-in phrase such as `… what would it take? Thank you for watching. Please` is now cleaned even when real words follow it (Whisper inserts these mid-stream, not just at the end). `clean_hallucinations` was also lifted to a module-level, testable function.

## [0.1.0] - 2026-11-22

### Added

- First public release: Mac-like, **type-as-you-speak dictation for Linux (Wayland)** — the words you say are typed into the focused window as you talk.
- `tays` CLI: `start` / `stop` / `toggle` / `status` / `setup`.
- Config-driven: `config/default.toml`, a user file at `~/.config/type-as-you-speak/config.toml`, and `DICTATE_*` env overrides.
- GPU auto-detect (`auto` | `cuda` | `cpu`) using the CTranslate2 CUDA build, with a CPU fallback.
- `install.sh`: idempotent, no `sudo`, and an **editable install** so the repo stays the single source of truth (`git pull` updates the tool with no reinstall).
- Silero VAD, streaming commit with sentence-context finalisation, prompt-echo stripping, trailing-hallucination filter, output muting while live, and a `DICTATE_DRY_RUN` test mode.
