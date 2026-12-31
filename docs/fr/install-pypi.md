---
lang: fr
title: "PyPI (planifié)"
parent: Installation
nav_order: 7
translated_from: install-pypi.md
---

# PyPI (planifié)

Cette page est un espace réservé. PyPI est une destination approuvée mais **pas encore publiée** : `pip install tays` ne fonctionne pas aujourd'hui, et la recette ne doit jamais être décrite comme un paquet publié. La propriété du nom et la configuration de la publication de confiance sont suivies dans [#327](https://github.com/iller7/type-as-you-speak/issues/327) / [#15](https://github.com/iller7/type-as-you-speak/issues/15).

## Ce qui est en place

Le mainteneur a enregistré un publisher de confiance GitHub pour le nom de projet `tays` (workflow `release-pypi.yml`, environnement `pypi`). Un publisher en attente se convertit en projet normal à sa première utilisation réussie, et la publication reste déclenchée par l'utilisateur — la CI ne publie jamais en silence. En attendant, la wheel et le sdist validés sont publiés en tant qu'actifs des [GitHub Releases](install.md).

## Installer autre chose aujourd'hui

Les [paquets publiés](install.md) pour Debian/Ubuntu et Fedora, ou [installer depuis les sources](install-source.md). Quand la publication PyPI réussira, cet espace réservé sera remplacé par la vraie page d'installation.