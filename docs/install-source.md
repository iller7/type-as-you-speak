---
lang: en
title: "Install from source"
parent: Installation
nav_order: 4
---

# Install from source

Use this route if you want a source installation and can manage its system prerequisites. For a published distro package, return to [Installation](install.md). These instructions follow the current checkout; installed release behaviour can differ.

Three routes share this page; pick the one that matches what you want:

| You want | Route | What gets installed |
| --- | --- | --- |
| Develop or edit the code | `make setup` / `uv sync` — [contributor setup](contributor-setup.md) | the editable checkout |
| Run the latest source | `./install.sh` from your clone | a locked, non-editable snapshot of that checkout's source |
| Run the latest stable release | the one-step `curl … \| bash` below | the latest published release tag — no checkout needed |

**The same script, two sources.** `install.sh` installs what is next to it: run from a checkout it installs that checkout's source; piped to Bash from the URL below (no checkout) it downloads and installs the latest published release. The URL names the release for exactly that reason.

{% include page-outline.md %}

## Requirements

| What                                                 | Why                                             | Install                                          |
| ---------------------------------------------------- | ----------------------------------------------- | ------------------------------------------------ |
| **Wayland or X11** (KDE, GNOME, Niri, Hyprland, …)   | keystrokes are injected into the focused window | your compositor / window manager — either works  |
| **NVIDIA GPU** _(optional, recommended)_             | fast, low-CPU transcription                     | your driver — otherwise it runs on CPU (slower)  |
| **Python**                                 | the engine                                      | An existing Python 3.11–3.14 interpreter                                        |
| **ffmpeg**                                           | mic capture                                     | `apt install ffmpeg` / `dnf install ffmpeg-free`      |
| **PulseAudio/PipeWire** (`pactl`)                    | duck output while the mic is live               | `apt install pulseaudio-utils` / `dnf install pulseaudio-utils` |
| **Compatible ydotool** + its daemon                  | type into the focused window                    | `dnf install ydotool` on Fedora; on Debian/Ubuntu see the compatibility check below |
| **Clipboard** (`wl-copy` on Wayland, `xclip` on X11) | clipboard fallback if typing fails              | `apt install wl-clipboard` / `apt install xclip` |
| **libnotify** (`notify-send`)                        | desktop notifications                           | usually present                                  |

Run `tays setup` to check the input client and daemon separately. The client must advertise `--file`, `--escape`, `--key-delay` and `--key-hold`. Dictation passes speech through stdin with literal backslashes.

The daemon check connects to `YDOTOOL_SOCKET` or the session’s default socket without sending keystrokes. A reachable socket does not prove that typing works in your desktop session.

[Debian 12’s client](https://packages.debian.org/bookworm/ydotool) is too old. Debian 13 offers [ydotool in trixie-backports](https://packages.debian.org/trixie-backports/ydotool). The [Debian and Ubuntu app packages](install-deb.md) include private input tools. On other distributions, check the available client and daemon before enabling a user service. After installing these tools on a new distribution, run `tays setup` to verify them. Setup also offers the consent-gated fix for the rest of the input stack — the narrowly scoped `/dev/uinput` udev rule and the user daemon — printing every command first and changing nothing you decline.

## One-step install

```bash
curl -fsSL https://github.com/iller7/type-as-you-speak/releases/latest/download/install.sh | bash
```

With the updated installer, piping the script to Bash always selects the latest published release, even inside a checkout. To install your local changes, run `./install.sh` from the checkout instead. The one-line command downloads and executes code from GitHub. It does not independently verify the release attestation.

## Install with the source installer

```bash
git clone https://github.com/iller7/type-as-you-speak.git
cd type-as-you-speak
./install.sh
```

The installer uses your existing Python 3.11–3.14 and never replaces system Python or downloads another interpreter. The installer checks OS prerequisites, including uv 0.9 or later (reported with its version); when a tool is missing or too old it shows the exact command — the distro package-manager command for OS packages, `pipx install uv` for uv — and offers to install it, on a terminal you answer y/N (default no), and `--install-deps` consents for unattended runs. sudo drives the distro package manager only for packages you approve, and a non-interactive run only prints the command. Stop dictation before installing or updating.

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

## Alternative: pipx or pip

```bash
pipx install "tays[gui] @ git+https://github.com/iller7/type-as-you-speak.git"
# or, into your own venv:
python3 -m venv .venv
. .venv/bin/activate
python -m pip install "tays[gui] @ git+https://github.com/iller7/type-as-you-speak.git"
```

These examples include the settings UI extra. The venv route requires activating that environment in each new terminal to use `tays`. You still need the OS prerequisites above (especially **ydotool + its daemon**) — `pip` can't set those up, but `tays setup` offers the consent-gated input fix afterwards; source setup/upgrade verification remains in [#18](https://github.com/iller7/type-as-you-speak/issues/18).

## First run

Continue with [First run and models](install-first-run.md) for setup, input permissions and the explicit model download.

## Source-first wiring

A source checkout does not have to hand-edit desktop links to become the authoritative install. `tays use-checkout <path>` points every surface at the checkout — the tray autostart entry, the app-menu entry, the `tays` link on your PATH and, on a managed snapshot install, the environment link the snapshot launcher runs through — and `tays use-snapshot` reverts the same wiring. Both commands validate everything before they change anything: a legacy venv directory, an incomplete managed install or a foreign launcher standing in the way is refused rather than moved.

Every surface discloses where the install lives and which checkout a wiring points at: `tays status` prints the install path and the wiring (its `--json` snapshot carries the same keys for the applet, the GNOME extension and the tray), the tray tooltip and the Settings About panel show the install path, and the KDE applet corner appends a source-first label — in warning colour when the wiring disagrees with the running install. Drift is visible before a session misbehaves.

The installer takes an active wiring over with explicit disclosure: `./install.sh` prints `replacing source-first wiring at <path>`, restores the recorded links and wires the fresh snapshot — no refusal, no silent takeover. `--prune` and `--rollback` refuse over an active wiring; run `tays use-snapshot` first.

## Update and rollback

For a normal source installation, stop dictation and update the checkout and installed snapshot together:

```bash
cd type-as-you-speak
git pull
./install.sh --cpu  # or retain your original auto/CUDA profile
```

A dependency download, lock mismatch, build or CLI validation failure leaves the active environment in place. Once a successful update has retained a predecessor, `./install.sh --rollback` restores it without uv or network access. Stop dictation first.

Configuration and model caches are not versioned or rolled back; review migration guidance before running an older app. A retained legacy editable environment still depends on its original checkout, so it cannot restore historical source code.

If the installer stops abruptly during activation, run the same command again from the checkout. The installer checks the pending switch under its installation lock before starting another update or rollback. If you were rolling back, retry `./install.sh --rollback` to finish the interrupted switch. Once rollback completes, running it again deliberately swaps the two versions. A standalone copy of `install.sh` needs the network to fetch the checkout first.

Keep `.previous-venv.pending` and the environment directories intact during recovery. The installer accepts a symlinked `TAYS_HOME` but expects the `environments` directory and its managed targets inside that root. If recovery reports missing or ambiguous state, preserve the directory for inspection. Recovery covers process interruption. It cannot guarantee recovery from power loss or filesystem damage.

For contributors, `make setup` creates the editable development environment. After pulling changes, run it again to synchronise the lock.

## Remove old source environments

Source environments live under `${TAYS_HOME:-~/.local/share/type-as-you-speak}/environments`. Stop dictation, close the monitor and quit the tray. From the checkout, use the same `TAYS_HOME` as the original installation. Cleanup works offline without uv.

```bash
./install.sh --prune          # preview only
./install.sh --prune --apply  # check again and permanently remove eligible environments
```

The installer keeps the active and rollback environments and requires both links to be valid. Finish any interrupted update or rollback first. Cleanup skips running app sessions, mounted directories, legacy installs and snapshots made before the installer started marking them. It leaves configuration and the standard model cache alone.

Keep personal files outside the environment directories. Cleanup removes the entire eligible directory, including any files you added. Close any shells or other tools using these environments first, as only app commands hold the cleanup lock.

## Remove the installation

`tays uninstall` is the removal command for every install route — the snapshot tree, the source-first wiring, the distro package, pipx. It detects the route and every desktop surface the app may have placed, prints the exact plan — what will be removed, what is kept (configuration, model cache and session history by default) — and applies only the steps you approve. Declining, or a non-interactive run, leaves the system unchanged; nothing is removed partially. A running dictation session blocks removal until it is stopped, and the session history is offered a copy before the install tree takes it, so it is never silently lost.

The steps the app cannot or must not own — the distro package manager, pipx — are printed as exact commands and never executed. The add-ons the app placed (the KDE panel applet, the GNOME Shell extension) are offered for consented removal instead: with consent they join the plan — the GNOME extension is disabled before its files go — and declined or non-interactive runs keep the printed commands. When the plan removes the PATH launcher it also carries a dictation-key reminder: a binding made from the command `tays keybind` printed names that launcher and does nothing once it is removed — take it out of your desktop's shortcut settings. A source checkout you run from is your own code and is left untouched.

Stop dictation, close the monitor and quit the tray first. The manual procedure below stays as the fallback — for example when the app itself is broken — and covers the same surfaces: the install tree, the PATH link, the desktop entries and icons, the staged manual page, the shell completions and the wiring state.

```bash
# The install tree: environments, launcher, links and the install lock.
rm -rf "${TAYS_HOME:-$HOME/.local/share/type-as-you-speak}"

# The stable launcher on your PATH (rm -f is a no-op if it is absent).
rm -f "$HOME/.local/bin/tays"

# The tray autostart entry and the app-menu entry.
rm -f "${XDG_CONFIG_HOME:-$HOME/.config}/autostart/type-as-you-speak-tray.desktop"
rm -f "${XDG_DATA_HOME:-$HOME/.local/share}/applications/type-as-you-speak.desktop"

# The icons the installer placed in your hicolor theme: the app-menu icon,
# plus the grey/red status pair when the KDE applet was installed.
rm -f "${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor/scalable/apps/type-as-you-speak.svg" \
      "${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor/scalable/apps/type-as-you-speak-idle.svg" \
      "${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor/scalable/apps/type-as-you-speak-active.svg"

# The manual page and the shell completions the source installer staged.
rm -f "${XDG_DATA_HOME:-$HOME/.local/share}/man/man1/tays.1"
rm -f "${XDG_DATA_HOME:-$HOME/.local/share}/bash-completion/completions/tays"
rm -f "${XDG_DATA_HOME:-$HOME/.local/share}/zsh/site-functions/_tays"

# The source-first wiring state: without it, `tays` resolves to the
# snapshot install (or your PATH) again instead of the checkout.
rm -f "${XDG_STATE_HOME:-$HOME/.local/state}/type-as-you-speak/wiring.json"
```

The session history is the one user file inside the default tree: the `history.db` store lives under `$XDG_DATA_HOME/type-as-you-speak/`, which is the install-tree root when `TAYS_HOME` is unset. `tays uninstall` offers to copy it out before removal (as `type-as-you-speak-history.db` beside the data directory); the manual procedure removes the tree without asking — copy it out yourself if you want to keep it.

Optional add-ons live in their own places: the KDE panel applet (`${XDG_DATA_HOME:-~/.local/share}/plasma/plasmoids/org.iller7.tays`) and the GNOME Shell extension (`~/.local/share/gnome-shell/extensions/tays@iller7-github`). `tays uninstall` offers to remove both with consent: for the KDE applet, if your panel layout still references it you are guided to remove the widget from the panel first (right-click the widget → Remove Panel Widget) — the app cannot do that shell operation for you; the GNOME extension is disabled before its files are removed. Decline — or a non-interactive run — and the exact commands are printed instead; add-ons the app did not place are never touched. Their install steps are in [desktop integration](desktop-integration.md). The pipx/pip alternative needs no install tree: `pipx uninstall type-as-you-speak`, or delete your venv, then remove the same desktop entries.

`tays setup` re-creates the tray autostart and app-menu entries — and the app-menu icon — from whatever environment runs it; it never removes an installation. After removing, do not run `tays setup` from a checkout unless you intend to wire a fresh install. The desktop menu and icon caches refresh at the next login; `gtk-update-icon-cache -f --ignore-theme-index` on the hicolor directory refreshes the icons immediately when that tool is installed.

## Building distro packages

Use the container targets in the [packaging guide](https://github.com/iller7/type-as-you-speak/blob/master/packaging/README.md) to build the current checkout for a matching distribution. These provide the build tools and avoid mixing Python ABIs. Publishing to a package-manager channel is separate from building its recipe.
