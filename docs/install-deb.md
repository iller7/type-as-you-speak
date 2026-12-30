---
lang: en
title: "Debian and Ubuntu"
parent: Installation
nav_order: 1
---

# Debian and Ubuntu

Install the published `.deb` matching your exact distribution, version and x86-64 (`amd64`) architecture. Start from [the latest release](https://github.com/iller7/type-as-you-speak/releases/latest); do not install a package built for another distro or Python ABI.

{% include page-outline.md %}

## Choose your package

| Your system | Profile | Native Python |
| --- | --- | --- |
| Debian 12 | `debian12` | 3.11 |
| Debian 13 | `debian13` | 3.13 |
| Ubuntu 24.04 | `ubuntu24.04` | 3.12 |
| Ubuntu 26.04 | `ubuntu26.04` | 3.14 |

Select your profile below; the example is Ubuntu 24.04. The release page must contain the resulting filename. These packages include compatible private input tools; installation does not grant input-device access or silently enable the daemon.

```sh
profile=ubuntu24.04
tag="$(gh release view --repo iller7/type-as-you-speak --json tagName --jq .tagName)"
package="type-as-you-speak_${tag#v}_${profile}_amd64.deb"
```

## Download and verify

{% include verify-install-download.md %}

## Install

After verification succeeds:

```sh
sudo apt install "./$package"
```

Continue with [First run and models](install-first-run.md). Ordinary dictation requires a Linux desktop; automated package checks do not establish microphone, focused-window input or GPU compatibility. See the [qualification matrix](testing.md#native-package-environment-matrix) for tested boundaries.

## Update or remove

Stop dictation, select a newer release for the same profile, then repeat the download and verification steps before installing it with the same `apt install` command. There is no published APT repository configured by these steps.

To remove the package:

```sh
sudo apt remove type-as-you-speak
```

Automated package lifecycle tests preserve seeded home configuration/data/cache files during removal. Back up your configuration and model cache before changing installations.

Continue with [First run and models](install-first-run.md).
