---
lang: en
title: "Arch"
parent: Installation
nav_order: 3
---

# Arch

The x86-64 recipe is unofficial. [AUR submission](https://github.com/iller7/type-as-you-speak/issues/15) is pending.

{% include page-outline.md %}

## Prerequisites

Install `base-devel`, `git`, `github-cli` and `python` with pacman. Review and install [python-faster-whisper](https://aur.archlinux.org/packages/python-faster-whisper) and its AUR dependencies. Use `pyside6` for Qt and choose `python-onnxruntime-cpu` for CPU inference. Review the remaining dependencies in `packaging/aur/PKGBUILD.in` and install them before building. Every runtime dependency declared in `pyproject.toml` must have a matching entry in that `depends` list; `scripts/check-release.py` enforces this in `make check` and CI (#484).

## Build and install

Run this as a regular user in a fresh shell. The recipe on master selects the matching published source archive. GitHub CLI verifies both release assets and the renderer checks the exact source filename and SHA-256. If verification fails, stop and check the release. Never copy a checksum from another version.

```sh
set -e
repo=iller7/type-as-you-speak
work=$(mktemp -d)
cd "$work"
git clone --depth 1 "https://github.com/$repo.git" source
version=$(sed -n 's/^pkgver=\([^ ]*\).*/\1/p' source/packaging/aur/PKGBUILD.in)
archive="tays-$version.tar.gz"
gh release download "v$version" -R "$repo" -p "$archive" -p SHA256SUMS
gh release verify-asset "v$version" "$archive" -R "$repo"
gh release verify-asset "v$version" SHA256SUMS -R "$repo"
python source/scripts/render-aur.py . > PKGBUILD
makepkg --printsrcinfo > .SRCINFO
makepkg --cleanbuild
sudo pacman -U type-as-you-speak-*.pkg.tar.zst
tays --version
```

## Updates and verification

Repeat the build in a fresh directory for each update. Back up your configuration and models before switching installations. To remove, run `tays uninstall` — the removal command for every install route — which prints the exact plan, keeps configuration, model cache and session history by default and prints (never runs) the package-manager command for the last step: `sudo pacman -R type-as-you-speak`. The package-manager command alone removes the package and its system files, but not the user-level surfaces: configuration, model cache, session history, the dictation-key binding and the add-ons stay in place. The full cross-route contract is on the [Remove the installation](remove.md) page.

CI generates `.SRCINFO` and runs `makepkg` offline as a regular user. It installs the package with pacman and checks imports, offscreen Qt, CLI and login integration. The disposable test system supplies Faster Whisper, CTranslate2 and Tokenizers from hash-locked wheels. It does not test third-party AUR recipes, the microphone, GPU or a live desktop.

Continue with [First run and models](install-first-run.md).
