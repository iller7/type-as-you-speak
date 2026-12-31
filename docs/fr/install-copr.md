---
lang: fr
title: "Fedora / Copr (planifié)"
parent: Installation
nav_order: 8
translated_from: install-copr.md
---

# Fedora / Copr (planifié)

Cette page est un espace réservé. Un projet Copr est une destination approuvée mais **ne publie aucun paquet aujourd'hui** : les RPM Fedora sont des actifs des GitHub Releases, pas des builds Copr, et aucun dépôt Copr n'est configuré sur votre machine. La qualification — le mapping SRPM-vers-chroot Fedora 44/45 et la revue d'éligibilité des composants FOSS — est suivie dans [#326](https://github.com/iller7/type-as-you-speak/issues/326).

## Ce qui est en place

Le workflow de release construit un SRPM sous les deux profils Fedora ; la qualification Copr reconstruit la même recette en source seule hors ligne et vérifie la qualification des dépendances et de l'exécution avant toute soumission. La publication reste déclenchée par l'utilisateur.

## Installer autre chose aujourd'hui

Le [guide Fedora](install-fedora.md) installe le RPM de release ; ou [installer depuis les sources](install-source.md). Quand la publication Copr réussira, cet espace réservé sera remplacé par la vraie page du dépôt.