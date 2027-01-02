---
lang: fr
title: "Créer l'environnement de développement"
parent: Configuration des contributeurs
nav_order: 2
translated_from: setup-env.md
---

# Créer l'environnement de développement

```sh
git clone https://github.com/iller7/type-as-you-speak.git
cd type-as-you-speak
uv sync --locked --python 3.14 --extra gui
uv run --locked tays --help
uv run --locked tays --version
uv run --locked tays setup
```

`make setup` exécute `uv sync --locked --extra gui` avec l'interpréteur sélectionné. 

Si le venv porte déjà la famille runtime GPU cu12 verrouillée — installée par `tays setup --fix-gpu` ou une synchronisation `--extra cuda` explicite — `make setup` la détecte et synchronise aussi avec `--extra cuda`, pour qu'une synchronisation ultérieure ne retire jamais un runtime déjà installé (#855). La même détection préserve aussi une chaîne de moteur installée : si le venv porte la chaîne de moteur ajoutée par une installation antérieure par une voie produit (le bouton **Install system tools** de l'interface ou une synchronisation extra explicite), `make setup` la détecte et synchronise avec l'extra de moteur correspondant, pour qu'une synchronisation ultérieure ne retire jamais un moteur déjà installé (#859). Si la chaîne est absente ou partiellement installée, rien ne change — la voie d'installation du produit est relancée. Si la famille runtime est absente ou partiellement installée, la commande reste exactement la synchronisation légère d'avant : la détection n'installe rien de nouveau, et une famille partielle n'est jamais préservée — le correctif consenti est relancé pour réinstaller et re-prouver la famille complète. 

uv installe le projet en mode éditable et inclut le groupe de dépendances `dev` par défaut ; l'extra `gui` ajoute PySide6 et le support d'édition TOML. Aucun compte LLM cloud ni audio privé n'est requis. 

Exécutez ensuite `uv run --locked tays setup` une fois : `make setup` ne synchronise que l'environnement, et la seconde étape est celle qui diagnostique les outils système et écrit les entrées bureau (démarrage du plateau et entrée du menu d'applications) pour ce dépôt, plus l'addon de panneau du bureau détecté (applet KDE ou extension GNOME ; `--no-addons` s'en dispense). Il détecte aussi le GPU : sur une machine avec une carte NVIDIA mais sans runtime CUDA, il propose le correctif consenti — chaque commande est affichée avant de s'exécuter et rien n'est installé avant votre accord ; refusez et la dictation continue sur le CPU. Dans un dépôt source, il vérifie aussi l'outil de build de documentation (Ruby, Bundler et les en-têtes de développement pour `make docs`) et propose la même installation consentie lorsqu'ils manquent. `tays doctor` indique sur quel appareil tournera une session et pourquoi. 

`uv run --locked tays setup` écrit aussi le lanceur stable `~/.local/bin/tays` pointant vers le venv de ce dépôt — le même chemin que `./install.sh` écrit — de sorte que `tays` fonctionne ensuite et que l'addon de panneau et la touche de raccourci se résolvent par son intermédiaire. Utilisez `uv run --locked tays …` pour garantir ce dépôt quand une autre installation est présente.

Utilisez `uv run --locked` pour que les commandes s'exécutent contre ce checkout plutôt que contre un `tays` installé séparément. Gardez `uv.lock` commité. Un rafraîchissement de dépendances délibéré utilise `uv lock --upgrade`, suivi de tests appropriés, d'audits de dépendances et de vérifications de paquets ; ne modifiez pas le fichier de verrouillage à la main.

La configuration vient d'écrire les entrées bureau, donc l'application est installée sur cette machine : ouvrez-la depuis le menu des applications sous **tays Dictation**, ou, depuis un terminal, lancez `uv run --locked tays download` pour récupérer le modèle que votre configuration sélectionne puis `uv run --locked tays start` pour commencer la dictation. La page suivante, [Exécuter l'application sur Linux](setup-run.md), détaille le premier lancement complet.
