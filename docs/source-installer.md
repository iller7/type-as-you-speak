---
lang: en
title: "Install with the source installer"
parent: Install from source
nav_order: 3
---

# Install with the source installer

```bash
git clone https://github.com/iller7/type-as-you-speak.git
cd type-as-you-speak
./install.sh
```

The installer uses your existing Python 3.11–3.14 and never replaces system Python or downloads another interpreter. The installer checks OS prerequisites, including uv 0.9 or later (reported with its version); when a tool is missing or too old it shows the exact command and offers to install it, on a terminal you answer y/N (default no), and `--install-deps` consents for unattended runs. OS packages use the distro package-manager command. The uv offer is distro-aware: distros that package uv get the package-manager command, but Ubuntu's LTS archives do not package it — those systems are offered `pipx install uv` where pipx exists, and otherwise uv's official standalone installer; both fallbacks land uv in `~/.local/bin`, which the installer adds to its own PATH so the locked build sees it. sudo drives the distro package manager only for packages you approve, and a non-interactive run only prints the command. Stop dictation before installing or updating.

Normal installation uses `uv.lock` and installs a snapshot of the application with its GUI into a new private environment. Build, dependency consistency and CLI checks must pass before the active environment changes. Editing or pulling the checkout then leaves the installed snapshot unchanged. Contributors who want editable code should use `make setup`; see [CONTRIBUTING.md](https://github.com/iller7/type-as-you-speak/blob/master/CONTRIBUTING.md).

The default profile detects an NVIDIA driver and selects the locked CUDA 12/cuDNN 9 runtime libraries on Linux x86-64; other machines use CPU dependencies. Choose `./install.sh --cpu` to skip these large downloads or `./install.sh --cuda` to request them explicitly.

The launcher supplies their library paths before starting Python, as [faster-whisper requires](https://github.com/SYSTRAN/faster-whisper#gpu). Installing runtime wheels is not hardware certification: a detected card proves nothing until real inference is measured on that machine. The first recorded CPU and NVIDIA runs are in [#8](https://github.com/iller7/type-as-you-speak/issues/8), now closed; [Test evidence](test-evidence.md) describes what was measured and which hardware gaps remain. No models are downloaded automatically.

Use `--no-daemon` to leave daemon setup to you, `--install-deps` to install missing OS packages without prompting, and `--applet` / `--gnome-extension` to force a specific panel add-on. The installer installs the panel add-on for the detected desktop by default (the KDE widget on Plasma, the GNOME Shell extension on GNOME) — the same step `tays setup` runs; `tays setup --no-addons` opts out. When the daemon socket is unreachable, the installer offers the same consent-gated input fix (minus the package step it already offered), printing every command before it asks.

The source installer reserves `~/.local/bin/tays`. If a different program owns that path, installation stops before changing the active environment. Check the path with `ls -ld ~/.local/bin/tays` and resolve the conflict before retrying. For a custom installation, use the same absolute `TAYS_HOME` on every run.

The installer uses `XDG_CONFIG_HOME` and `XDG_DATA_HOME` for desktop settings and entries. By default the tray starts at login. Setting `tray_visible = false` also disables an existing login entry on upgrade. The application menu still opens the Monitor. For pipx or pip, run `tays setup` to create these entries.

Configuration already present is preserved; new sample configuration is private. The [published package routes](install.md#published-packages) have their own verified build and lifecycle paths. Fedora 45 source installation with Python 3.15 remains outside this profile; use its native RPM.

### Optional engine tools

The source installer creates a private environment without pip. **Install system tools** uses `uv pip install` with the app’s exact interpreter and version. The app resolves `uv` beyond the desktop PATH — including `~/.local/bin`, where pipx and the Astral installer put it — so an installed-but-invisible `uv` works; if `uv` is genuinely missing the button prints the exact install command instead of dead-ending. Avoid `sudo` and system Python.

The optional tools (Granite, Parakeet and Cohere share one chain) are installed on demand, outside the initial locked sync. A source upgrade creates a fresh environment, so check **Install system tools** again after upgrading. The [model cache](install-first-run.md#download-a-model) is separate.

A later explicit `uv sync` that omits these extras removes the installed chain from the environment (uv's precise sync prunes packages outside the lock and the requested extras); re-add them with **Install system tools** or `uv sync --locked --extra gui --extra granite` (likewise `--extra parakeet` / `--extra cohere`).
