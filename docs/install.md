---
lang: en
title: "Installation"
nav_order: 1
has_children: true
has_toc: false
---

# Install tays Dictation

Choose the package for your Linux distribution. Published downloads come first; source installation is available separately. Desktop integration currently targets Linux x86-64, and real desktop/GPU acceptance remains in progress.

<a id="package-environments"></a>
<a id="option-c--ready-made-linux-packages"></a>
<a id="option-c--ready-made-linux-packages-cpu-validated"></a>

## Published packages

Get binaries from [the latest published release](https://github.com/iller7/type-as-you-speak/releases/latest), then follow the matching guide to verify and install them.

| Your environment | Published download | Installation guide |
| --- | --- | --- |
| Debian 12 / 13 | Distro-specific `.deb` for x86-64 | [Debian and Ubuntu](install-deb.md) |
| Ubuntu 24.04 / 26.04 | Distro-specific `.deb` for x86-64 | [Debian and Ubuntu](install-deb.md) |
| Fedora 45 | Distro-specific binary `.rpm` for x86-64 | [Fedora](install-fedora.md) |

The release also contains a Python wheel and source archive. Use the package matching your exact distro/version; a build for a different Python ABI is not interchangeable. Release assets and notes define what is available in that version.

<a id="requirements"></a>
<a id="verify"></a>

## After installing

Continue with [First run and models](install-first-run.md) to check desktop tools and input permissions, explicitly download a model and start dictation. Models are separate downloads; strict offline processing remains enabled by default.

<a id="install"></a>
<a id="option-a--clone--installsh-source-route"></a>
<a id="option-b--pipx--pip"></a>
<a id="update"></a>
<a id="remove-a-native-package"></a>
<a id="fedora-45-rpm-profile"></a>

## Other installation routes

[Install from source](install-source.md) covers the one-step `curl … | bash` route, `install.sh`, pipx/pip, system prerequisites, updates, rollback and removal. The top of that page compares the three routes — including the `install.sh` duality: run from a clone it installs the checkout's source; piped from the one-step URL it installs the latest published release. `tays uninstall` removes any of these installations with consent — it detects the route, prints the exact plan and prints (never runs) the commands for the steps it does not own, such as the package manager — see [Remove the installation](remove.md). For package updates or removal, use the [Debian/Ubuntu](install-deb.md#update-or-remove) or [Fedora](install-fedora.md#update-or-remove) guide. Arch users can build an unofficial package with the [Arch guide](install-arch.md). Contributors should use [contributor setup](contributor-setup.md).

## Planned package-manager channels

These channels are **not yet published**. Use the published packages above today.

| Channel | Status | Tracking |
| --- | --- | --- |
| [PyPI](install-pypi.md) | In progress — name ownership and trusted publishing being set up | [#327](https://github.com/iller7/type-as-you-speak/issues/327) / [#15](https://github.com/iller7/type-as-you-speak/issues/15) |
| Arch / AUR | Planned — [unofficial build guide](install-arch.md); not submitted | [#15](https://github.com/iller7/type-as-you-speak/issues/15) |
| [Fedora / Copr](install-copr.md) | Planned — SRPM profile and FOSS eligibility review pending | [#326](https://github.com/iller7/type-as-you-speak/issues/326) |
| [Flatpak / Flathub](install-flathub.md) | Experimental — not published; submission to be authored by hand | [#328](https://github.com/iller7/type-as-you-speak/issues/328) / [#25](https://github.com/iller7/type-as-you-speak/issues/25) |

See [Distribution](distribution.md) for channel boundaries and package provenance. Windows and macOS native packages are not planned before v1; ARM native packages are not currently published.
