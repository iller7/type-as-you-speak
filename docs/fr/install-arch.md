---
lang: fr
title: "Arch"
parent: Installation
nav_order: 3
translated_from: install-arch.md
---

# Arch

La recette x86-64 est non officielle. La [soumission à l’AUR](https://github.com/iller7/type-as-you-speak/issues/15) reste à faire.

{% include page-outline.md %}

## Prérequis

Installez `base-devel`, `git`, `github-cli` et `python` avec pacman. Vérifiez et installez [python-faster-whisper](https://aur.archlinux.org/packages/python-faster-whisper) et ses dépendances AUR. Utilisez `pyside6` pour Qt et choisissez `python-onnxruntime-cpu` pour le processeur. Consultez les autres dépendances dans `packaging/aur/PKGBUILD.in` et installez-les avant la compilation. Chaque dépendance d’exécution déclarée dans `pyproject.toml` doit avoir une entrée correspondante dans cette liste `depends` ; `scripts/check-release.py` l’impose dans `make check` et la CI (#484).

## Compilation et installation

Utilisez un nouveau terminal sans privilèges administrateur. La recette de master sélectionne l’archive source publiée correspondante. GitHub CLI vérifie les deux fichiers et le script contrôle le nom exact de l’archive et son SHA-256. Si la vérification échoue, arrêtez-vous et contrôlez la version. Ne réutilisez jamais le condensat d’une autre version.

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

## Mise à jour et vérification

Recommencez dans un nouveau répertoire à chaque mise à jour. Sauvegardez la configuration et les modèles avant de changer d’installation. Pour supprimer, lancez `tays uninstall` — la commande de suppression pour chaque voie d’installation — qui affiche le plan exact, conserve par défaut la configuration, le cache de modèles et l’historique des sessions, et affiche (sans les exécuter) la commande du gestionnaire de paquets pour la dernière étape : `sudo pacman -R type-as-you-speak`. La commande du gestionnaire de paquets, seule, supprime le paquet et ses fichiers système, mais pas les surfaces de niveau utilisateur : la configuration, le cache de modèles, l’historique des sessions, le lien de la touche Dictée et les modules complémentaires restent en place. Le contrat complet inter-voies est sur la page [Supprimer l’installation](remove.md).

La CI génère `.SRCINFO` et lance `makepkg` hors ligne sans privilèges administrateur. Elle installe le paquet avec pacman et vérifie les imports, Qt hors écran, la CLI et le démarrage à la connexion. Le système de test temporaire utilise des wheels vérifiées par empreinte pour Faster Whisper, CTranslate2 et Tokenizers. Il ne teste ni les recettes AUR tierces, ni le microphone, ni le GPU, ni une session de bureau réelle.

Voir [Premier lancement et modèles](install-first-run.md).
