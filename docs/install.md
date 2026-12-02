---
title: "Installation"
nav_order: 1
---

# Installation

This guide describes the current source checkout. Download binaries from [the latest published release](https://github.com/iller7/type-as-you-speak/releases/latest); unreleased source changes may differ. Desktop/GPU acceptance remains in progress.

## Package environments

| Package target | Native Python |
| --- | --- |
| Debian 12 / Debian 13 | 3.11 / 3.13 |
| Ubuntu 24.04 / Ubuntu 26.04 | 3.12 / 3.14 |
| Fedora 44 / Fedora 45 | 3.14 / 3.15 |

Use the package matching your exact distro/version and x86-64 architecture. All six profiles have automated clean-install and predecessor upgrade/downgrade/uninstall checks. Fedora 45 uses the system ONNX Runtime RPM; see the [environment and qualification matrix](testing.md#native-package-environment-matrix) for coverage and limits. These checks follow current development; use a release's own assets and notes for its available binaries.

## Requirements

| What                                                 | Why                                             | Install                                          |
| ---------------------------------------------------- | ----------------------------------------------- | ------------------------------------------------ |
| **Wayland or X11** (KDE, GNOME, Niri, Hyprland, …)   | keystrokes are injected into the focused window | your compositor / window manager — either works  |
| **NVIDIA GPU** _(optional, recommended)_             | fast, low-CPU transcription                     | your driver — otherwise it runs on CPU (slower)  |
| **Python**                                 | the engine                                      | Distro Python from the matrix above; source installs use 3.11–3.14                                        |
| **ffmpeg**                                           | mic capture                                     | `apt install ffmpeg` / `dnf install ffmpeg-free`      |
| **PulseAudio/PipeWire** (`pactl`)                    | mute output while the mic is live               | usually present with any DE                      |
| **Compatible ydotool** + its daemon                  | type into the focused window                    | `apt install ydotool` / `dnf install ydotool`    |
| **Clipboard** (`wl-copy` on Wayland, `xclip` on X11) | clipboard fallback if typing fails              | `apt install wl-clipboard` / `apt install xclip` |
| **libnotify** (`notify-send`)                        | desktop notifications                           | usually present                                  |

For source installs, `ydotool type` must support `--file=-` and `--escape=0`: speech is sent through stdin with literal backslashes. An unsupported or failed client falls back to the clipboard without retrying speech in process arguments. For source installs, verify the client/daemon version and current distro availability. Debian 12 supplies an older ydotool, while Debian 13 may require backports or a reviewed source build. The new Debian/Ubuntu packages include private compatible tools. Source-installer validation is tracked under [#18](https://github.com/iller7/type-as-you-speak/issues/18).

Download your selected Whisper model before the first strict-offline session with `tays download` or the GUI Download button. Both paths validate the model on CPU using local files before reporting success. The Hub owns resumable transfers and its cache, honoring `HF_HUB_CACHE`, `HF_HOME` and `XDG_CACHE_HOME`; model size depends on your selection.

The GUI offers **Cancel download** while a transfer or validation is running; closing settings also stops its child. Normal retries let the Hub resume compatible partial files after cancellation or interruption; force repair can restart the full transfer. Downloads time out after one hour, and failures leave dictation offline. A **cached locally** label checks the selected snapshot’s required files and JSON, not every byte of the weights; actual model loading still validates before microphone capture. Cached models remain available for **Download / verify**.

If files are incomplete or you suspect cache corruption, use **Repair download** or `tays download tiny.en --force` (replace `tiny.en` with your model). Repair deliberately downloads fresh Hub files and can transfer the full model again. Local model directories are validated without network access and are never overwritten by repair; replace invalid local files from a trusted source. Free cache disk space and retry after a disk-full error. No cache files are automatically pruned. A snapshot’s commit directory identifies its upstream revision; review the upstream model card and its separate weight licence, as described in [licensing scope](licensing.md).

## Install

### Option A — clone + `install.sh` (source route)

```bash
git clone https://github.com/iller7/type-as-you-speak.git
cd type-as-you-speak
./install.sh
```

Install [uv 0.13.9](https://docs.astral.sh/uv/getting-started/installation/) first (for example, `pipx install uv==0.13.9`). The installer uses your existing Python 3.11–3.14 and never replaces system Python or downloads another interpreter. It reports OS prerequisites without sudo. Stop dictation before installing or updating.

Normal installation uses `uv.lock` and installs a snapshot of the application with its GUI into a new private environment. Build, dependency consistency and CLI checks must pass before the active environment changes. Editing or pulling the checkout then leaves the installed snapshot unchanged. Contributors who want editable code should use `make setup`; see [CONTRIBUTING.md](https://github.com/iller7/type-as-you-speak/blob/master/CONTRIBUTING.md).

The default profile detects an NVIDIA driver and selects the locked CUDA 12/cuDNN 9 runtime libraries on Linux x86-64; other machines use CPU dependencies. Choose `./install.sh --cpu` to skip these large downloads or `./install.sh --cuda` to request them explicitly. The launcher supplies their library paths before starting Python, as [faster-whisper requires](https://github.com/SYSTRAN/faster-whisper#gpu). Compatible drivers and actual GPU inference still need verification in [#8](https://github.com/iller7/type-as-you-speak/issues/8); installing runtime wheels is not hardware certification. No models are downloaded automatically.

Use `--no-daemon` to leave daemon setup to you and `--applet` to install the optional KDE widget. Configuration already present is preserved; new sample configuration is private. The [native package route](#option-c--ready-made-linux-packages) has its own verified build and lifecycle path. Fedora 45 source installation with Python 3.15 remains outside this profile; use its native RPM.

### Option B — `pipx` / `pip`

```bash
pipx install "git+https://github.com/iller7/type-as-you-speak.git"
# or, into your own venv:
python3 -m venv .venv && .venv/bin/pip install "git+https://github.com/iller7/type-as-you-speak.git"
```

This gets you the `tays` command. You still need the OS prerequisites above (especially **ydotool + its daemon**) — `pip` can't set those up, and source setup/upgrade verification remains in [#18](https://github.com/iller7/type-as-you-speak/issues/18).

<a id="option-c--ready-made-linux-packages-cpu-validated"></a>

### Option C — ready-made Linux packages

[The latest release](https://github.com/iller7/type-as-you-speak/releases/latest) provides distro-specific Debian 12/13, Ubuntu 24.04/26.04 and Fedora 44/45 packages, plus a wheel and source archive. Choose the asset matching your distro, version and x86-64 architecture. Native package builds have clean-install checks, with installed CPU recognition on Fedora; real desktop/GPU acceptance remains open. GitHub release downloads are separate from AUR/Copr/Flathub/PyPI publication.

Download the selected package and `SHA256SUMS` from the same release. Verify its checksum before installing; the following commands use the Ubuntu 24.04 asset as an example:

```sh
tag="$(gh release view --repo iller7/type-as-you-speak --json tagName --jq .tagName)"
package="type-as-you-speak_${tag#v}_ubuntu24.04_amd64.deb"
gh release verify "$tag" --repo iller7/type-as-you-speak
gh release download "$tag" --repo iller7/type-as-you-speak --pattern SHA256SUMS --pattern "$package"
sha256sum --check --ignore-missing SHA256SUMS
gh attestation verify "$package" --repo iller7/type-as-you-speak --signer-workflow iller7/type-as-you-speak/.github/workflows/publish.yml --source-ref "refs/tags/$tag" --deny-self-hosted-runners
sudo apt install "./$package"
```

For a matching Fedora RPM, verify the selected file the same way and install it with `sudo dnf install ./SELECTED_PACKAGE.rpm`. Run commands separately and stop on any verification failure. GitHub CLI verification requires a current `gh`; a checksum confirms matching bytes, while attestation verification also checks the producing repository/workflow. Neither replaces desktop compatibility testing.

Installed-package CPU recognition runs on Fedora 44/45; the shared Ubuntu Python 3.14 lane has separate CPU recognition checks. See the [testing matrix](testing.md) for the scope of the other native profiles. Building without a GPU does not establish whether the installed backend can accelerate on a target machine; packaged GPU operation remains unverified. Source installs allow you to supply compatible GPU runtime libraries, but still need the [explicit hardware recognition check](testing.md#explicit-gpu-recognition).

Other channels have recipes in the repository. Submission/publication status needs confirmation under [#15](https://github.com/iller7/type-as-you-speak/issues/15); a recipe alone is not proof that a channel is published:

- **Arch / AUR:** the `packaging/aur/PKGBUILD.in` template (not a published AUR package)
- **Fedora / Copr:** `packaging/fedora/type-as-you-speak.spec`
- **Flatpak / Flathub:** `packaging/flatpak/…json` (experimental; desktop/sandbox validation remains open)

To build a matching distro package, use the container targets in the [packaging guide](https://github.com/iller7/type-as-you-speak/blob/master/packaging/README.md). These provide the required build tools and avoid mixing Python ABIs.

See [`packaging/README.md`](https://github.com/iller7/type-as-you-speak/blob/master/packaging/README.md) for the full per-channel notes.

### Verify

```bash
tays setup     # re-checks requirements and reports anything missing
tays status    # is a session running? on which model?
```

### Update

For a normal source installation, stop dictation and update the checkout and installed snapshot together:

```bash
cd type-as-you-speak
git pull
./install.sh --cpu  # or retain your original auto/CUDA profile
```

A dependency download, lock mismatch, build or CLI validation failure leaves the active environment in place. Once a successful update has retained a predecessor, `./install.sh --rollback` restores it without uv or network access. Stop dictation first. Configuration and model caches are not versioned or rolled back; review migration guidance before running an older app. A retained legacy editable environment still depends on its original checkout, so it cannot restore historical source code.

Installation environments live under `${TAYS_HOME:-~/.local/share/type-as-you-speak}/environments`; `venv` and `previous-venv` identify the active and rollback environments. Older generations are retained rather than deleting files that a running process may still use. Stop all app processes before removing older generations, and keep both linked targets. Automatic retirement, wider source-platform/CUDA acceptance and desktop integration remain tracked in [#18](https://github.com/iller7/type-as-you-speak/issues/18).

For contributors, `make setup` creates the editable development environment. After pulling changes, run it again to synchronise the lock; `git pull` alone does not update dependencies.

For a native update, download a newer package for the same distro/version and architecture, and repeat the release/checksum/provenance verification above. Debian/Ubuntu use `sudo apt install ./SELECTED_PACKAGE.deb`; Fedora uses `sudo dnf upgrade ./SELECTED_PACKAGE.rpm`. Repository/channel-based updates apply only after that channel is actually published.

### Remove a native package

Use `sudo apt remove type-as-you-speak` on Debian/Ubuntu or `sudo dnf remove type-as-you-speak` on Fedora. The automated lifecycle checks preserve seeded home configuration/data/cache files during removal; back up your own configuration and model cache before changing installations. Source-installer update/removal assurance remains tracked separately in [#18](https://github.com/iller7/type-as-you-speak/issues/18).

## Fedora 45 RPM profile

Fedora 45 uses Python 3.15 with Fedora's native ONNX Runtime package. Choose an RPM built for Fedora 45; installing it pulls in the native runtime dependency. Older releases may not provide this asset yet. To build the current checkout, run `make package-rpm` with Docker available; output is under `dist/packages/fedora/`, and filenames identify `fc45`. Fedora 44 remains a separate CI/build target.

The regular source installer still expects a PyPI-compatible Python 3.11–3.14 environment. On Fedora 45, use the native RPM route for now; source-installer adaptation is tracked in [#18](https://github.com/iller7/type-as-you-speak/issues/18). The package uses the system interpreter without replacing it. See the [distribution guide](https://github.com/iller7/type-as-you-speak/blob/master/packaging/README.md) for native/bundled dependency scope.

Strict offline dictation is enabled by default. Before the first session, run `tays download` or use the GUI Download button. Source installations also need `libseccomp2` (Debian/Ubuntu) or `libseccomp` (Fedora/Arch). Model downloads remain available during `tays setup --download-model`; see [privacy controls](privacy.md).
