---
lang: en
title: "Fedora"
parent: Installation
nav_order: 2
---

# Fedora

Install the published binary RPM matching Fedora 45 and x86-64 architecture from [the latest release](https://github.com/iller7/type-as-you-speak/releases/latest). Source RPMs (`.src.rpm`) are for rebuilding, not the normal desktop installation.

{% include page-outline.md %}

## Choose your package

| Your system | Profile | Native Python / ONNX Runtime |
| --- | --- | --- |
| Fedora 45 | `fc45` | Python 3.15 with Fedora's native ONNX Runtime RPM |

Choose the matching profile below; the example is Fedora 45. The release page must contain the resulting filename.

```sh
profile=fc45
tag="$(gh release view --repo iller7/type-as-you-speak --json tagName --jq .tagName)"
package="type-as-you-speak-${tag#v}-1.${profile}.x86_64.rpm"
```

## Download and verify

{% include verify-install-download.md %}

## Install

After verification succeeds:

```sh
sudo dnf install "./$package"
```

The Fedora 45 package pulls in its native ONNX Runtime dependency and uses the system interpreter without replacing it. The regular source installer expects Python 3.11–3.14, so use the native RPM on Fedora 45. Source-installer adaptation remains in [#18](https://github.com/iller7/type-as-you-speak/issues/18).

Continue with [First run and models](install-first-run.md). Installed-package CPU recognition is checked on Fedora 45; real desktop input and GPU operation still need target-machine acceptance. See the [qualification matrix](testing.md#native-package-environment-matrix).

## Update or remove

Stop dictation, select a newer release for the same Fedora profile, and repeat the download and verification steps. Then update with:

```sh
sudo dnf upgrade "./$package"
```

These steps use GitHub Release downloads; they do not configure a Copr repository. To remove, run `tays uninstall` — the removal command for every install route. It detects the route and every desktop surface the app may have placed, prints the exact plan — what is removed and what is kept (configuration, model cache and session history by default) — applies only the steps you approve, offers to copy the session history out and to remove the add-ons the app placed, and prints (never runs) the package-manager command for the last step:

```sh
sudo dnf remove type-as-you-speak
```

The package-manager command alone removes the package and its system files, but not the user-level surfaces: configuration, model cache, session history, the dictation-key binding and the add-ons stay in place. The full cross-route contract — what goes, what stays, what is yours, the manual fallback and the after-removal notes — is on the [Remove the installation](remove.md) page.

Automated package lifecycle tests preserve seeded home configuration/data/cache files during removal. Back up your configuration and model cache before changing installations.

Continue with [First run and models](install-first-run.md).
