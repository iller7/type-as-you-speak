---
lang: en
title: "Repository layout"
parent: Architecture
nav_order: 6
---

# Repository layout

| Directory | Contents |
| --- | --- |
| `src/` | Python package and `tays` CLI entry point |
| `tests/` | Core, GUI, platform, privacy, recognition, installation, release, CI-policy and site regressions |
| `config/` | Shipped defaults and example hotwords; not private user configuration |
| `data/` | Runtime icons, desktop entry and AppStream identity shared with packaging |
| `src/type_as_you_speak/data/applet/` and `data/gnome-extension/` | First-party KDE Plasma QML / GNOME Shell integrations, shipped as package data and installed by `tays setup` for the detected desktop |
| `packaging/` | DEB/RPM/Arch/Flatpak definitions, container qualification and private input-helper build |
| `packaging/third-party-notices/` | Supplemental upstream licence texts and manifest (exact versions, immutable release commits, SHA256) preserved in native packages |
| `scripts/` | Installation, dependency audit, recognition, release verification, offline third-party-notice verification and documentation tooling |
| `.github/` | CI/release/Pages workflows, dependency updates, labels and contribution templates |
| `docs/` | User and developer site sources; generated output stays ignored |

[#20](https://github.com/iller7/type-as-you-speak/issues/20) keeps these responsibility boundaries. Move or split code when a concrete ownership problem requires it; a new wrapper directory or framework is not needed to navigate the existing application. Start with [contributor setup](contributor-setup.md), then choose checks from [Testing and platforms](testing.md).

Tray login entries select the installation launcher rather than assuming the interpreter can import private native-package modules.

Monitor consumes the last committed transcript independently of live process metadata: Stop removes live PID/level state, a new session clears the previous capture state under the session lock, and transcript readers enforce a one-hour display lifetime with deletion on access. See [privacy](privacy.md) for disk-retention limits.
