---
lang: en
title: "Arch"
parent: Installation
nav_order: 3
---

# Arch

There is no published Arch package yet. The repository ships a `PKGBUILD` template (`packaging/aur/PKGBUILD.in`) that CI builds and qualifies as a non-root package build, and AUR submission is tracked in [#15](https://github.com/iller7/type-as-you-speak/issues/15). This page shows how to build the same package on your own Arch system; until the submission lands, treat the result as unofficial. Native packages target x86-64 only.

{% include page-outline.md %}

## Prerequisites

`base-devel`, the Python toolchain and the runtime tools below. Some inference dependencies may live in the AUR rather than the official repositories — review and install them before building; the packaging check does not certify desktop operation. The supported interpreter range is 3.11–3.14.

```sh
sudo pacman -Syu --needed base-devel \
  python-build python-installer python-setuptools python-wheel \
  python-numpy python-pyside6 python-tomlkit python-faster-whisper python-onnxruntime \
  ydotool wl-clipboard xclip ffmpeg libpulse libnotify libseccomp
```

## Render the recipe

The checked-in template is not a published recipe: CI supplies a source archive and its checksum before `makepkg`. Replicate those steps as a non-root user:

```sh
tag="$(gh release view --repo iller7/type-as-you-speak --json tagName --jq .tagName)"
git clone --depth 1 --branch "$tag" https://github.com/iller7/type-as-you-speak.git ~/tays-src
version=$(sed -nE 's/^pkgver=([0-9]+\.[0-9]+\.[0-9]+).*$/\1/p' ~/tays-src/packaging/aur/PKGBUILD.in)
mkdir -p ~/package
tar -czf ~/package/"type-as-you-speak-$version.tar.gz" \
  --transform "s,^,type-as-you-speak-$version/," -C ~/tays-src .
cp ~/tays-src/packaging/aur/PKGBUILD.in ~/package/PKGBUILD
cd ~/package
hash=$(sha256sum "type-as-you-speak-$version.tar.gz" | cut -d' ' -f1)
sed -i "s/^sha256sums=.*/sha256sums=('$hash')/" PKGBUILD
```

## Build and install

With the dependencies above installed, build as the same non-root user and install the result:

```sh
makepkg --cleanbuild --noconfirm
sudo pacman -U type-as-you-speak-*.pkg.tar.zst
```

If `makepkg` reports a missing dependency, install it first — from the AUR when it is not in the official repositories — and rebuild.

## Update or remove

To update, repeat the steps at a newer release tag and install the new package with `sudo pacman -U`. To remove:

```sh
sudo pacman -R type-as-you-speak
```

Back up your configuration and model cache before changing installations.

## What this build does not certify

The CI Arch lane qualifies the packaging — a non-root `makepkg` build whose archive contains `usr/bin/tays` — not microphone, GPU or desktop runtime operation. AUR publication, runtime dependency validation and `.SRCINFO` remain separate work ([#15](https://github.com/iller7/type-as-you-speak/issues/15), [#16](https://github.com/iller7/type-as-you-speak/issues/16)). See the [qualification matrix](testing.md#native-package-environment-matrix) for what is checked where.

Continue with [First run and models](install-first-run.md).