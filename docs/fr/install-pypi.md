---
lang: fr
title: "PyPI"
parent: Installation
nav_order: 7
translated_from: install-pypi.md
---

# PyPI

`tays` est publié sur PyPI. Installez-le avec pip ou pipx :

```bash
pip install tays          # noyau : CLI, dictée, traitement strictement hors ligne
pip install "tays[gui]"   # ajoute la fenêtre Monitor/paramètres
pipx install "tays[gui]"  # ou installez-le dans un environnement isolé
```

L'extra `[gui]` apporte la fenêtre de paramètres (PySide6 et tomlkit). Sans lui, la CLI et la dictée fonctionnent quand même, et les commandes de fenêtre se dégradent avec un indice. Les extras de moteur — `granite`, `parakeet`, `cohere` — et l'extra `cuda` s'installent de la même façon quand vous avez besoin d'un moteur précis ou d'un runtime GPU NVIDIA.

## Ce que pip n'installe pas

pip n'installe que des paquets Python. Les prérequis système restent nécessaires : un bureau Wayland ou X11, la capture du microphone via ffmpeg, les outils PulseAudio/PipeWire, un client/démon ydotool compatible, les outils de repli presse-papiers et les notifications bureau. La page [Prérequis](requirements.md) les liste individuellement.

Après l'installation, lancez `tays setup` — il signale ce qui manque et propose la correction d'entrée sous consentement — puis suivez [Premier lancement et modèles](install-first-run.md) pour télécharger un modèle et démarrer la dictée.

## Comment fonctionne la publication

Le mainteneur a enregistré un publisher de confiance GitHub pour le nom de projet `tays` (workflow `release-pypi.yml`, environnement `pypi`). Un publisher en attente se convertit en projet normal à sa première utilisation réussie, et la publication reste déclenchée par l'utilisateur — la CI ne publie jamais en silence. Les octets publiés sur PyPI sont la wheel et le sdist de la release, empreintes comprises ; les mêmes fichiers sont publiés en tant qu'actifs des [GitHub Releases](install.md). La propriété du nom et la configuration de la publication de confiance sont suivies dans [#327](https://github.com/iller7/type-as-you-speak/issues/327) / [#15](https://github.com/iller7/type-as-you-speak/issues/15).
