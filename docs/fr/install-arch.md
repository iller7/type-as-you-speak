---
lang: fr
title: "Arch"
parent: Installation
nav_order: 3
translated_from: install-arch.md
---

# Arch

Il n'existe pas encore de paquet Arch publié. Le dépôt fournit un modèle `PKGBUILD` (`packaging/aur/PKGBUILD.in`) que la CI construit et qualifie en build de paquet non-root, et la soumission à l'AUR est suivie dans [#15](https://github.com/iller7/type-as-you-speak/issues/15). Cette page montre comment construire le même paquet sur votre propre système Arch ; tant que la soumission n'aboutit pas, considérez le résultat comme non officiel. Les paquets natifs ciblent x86-64 uniquement.

{% include page-outline.md %}

## Prérequis

`base-devel`, la toolchain Python et les outils d'exécution ci-dessous. Certaines dépendances d'inférence peuvent se trouver dans l'AUR plutôt que dans les dépôts officiels — examinez-les et installez-les avant de construire ; la vérification du paquetage ne certifie pas le fonctionnement bureau. La plage d'interprètes supportée est 3.11–3.14.

```sh
sudo pacman -Syu --needed base-devel \
  python-build python-installer python-setuptools python-wheel \
  python-numpy python-pyside6 python-tomlkit python-faster-whisper python-onnxruntime \
  ydotool wl-clipboard xclip ffmpeg libpulse libnotify libseccomp
```

## Générer la recette

Le modèle versionné n'est pas une recette publiée : la CI fournit une archive source et sa somme de contrôle avant `makepkg`. Répliquez ces étapes en tant qu'utilisateur non-root :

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

## Construire et installer

Avec les dépendances ci-dessus installées, construisez en tant que le même utilisateur non-root et installez le résultat :

```sh
makepkg --cleanbuild --noconfirm
sudo pacman -U type-as-you-speak-*.pkg.tar.zst
```

Si `makepkg` signale une dépendance manquante, installez-la d'abord — depuis l'AUR quand elle n'est pas dans les dépôts officiels — puis reconstruisez.

## Mettre à jour ou supprimer

Pour mettre à jour, répétez les étapes avec un tag de release plus récent et installez le nouveau paquet avec `sudo pacman -U`. Pour supprimer :

```sh
sudo pacman -R type-as-you-speak
```

Sauvegardez votre configuration et votre cache de modèles avant de changer d'installation.

## Ce que ce build ne certifie pas

La voie CI Arch qualifie le paquetage — un build `makepkg` non-root dont l'archive contient `usr/bin/tays` — pas le fonctionnement du microphone, du GPU ou du bureau à l'exécution. La publication AUR, la validation des dépendances d'exécution et `.SRCINFO` restent un travail séparé ([#15](https://github.com/iller7/type-as-you-speak/issues/15), [#16](https://github.com/iller7/type-as-you-speak/issues/16)). Voir [la matrice de qualification](testing.md) pour savoir ce qui est vérifié où.

Poursuivez avec [Premier lancement et modèles](install-first-run.md).