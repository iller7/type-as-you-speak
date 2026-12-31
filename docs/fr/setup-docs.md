---
lang: fr
title: "Construire et prévisualiser la documentation"
parent: Configuration des contributeurs
nav_order: 6
translated_from: setup-docs.md
---

# Construire et prévisualiser la documentation

Depuis la racine du dépôt, avec l'outil de documentation disponible sur le `PATH` (`tays setup` le vérifie et propose de l'installer) :

```sh
make docs
make docs-serve
```

`make docs` génère l'aide CLI, les valeurs par défaut de configuration et les assets publics depuis la source, installe le bundle Ruby verrouillé, construit Jekyll avec un front matter strict et vérifie les liens locaux/fragments/ressources rendus. La première installation du bundle Ruby nécessite un accès réseau. La génération de documentation nécessite Python 3.11+ mais aucune dépendance ML, aucun téléchargement de modèle ni identifiant GitHub. `make docs-serve` démarre une prévisualisation incrémentale à `http://127.0.0.1:4000/type-as-you-speak/` ; arrêtez-la avec Ctrl+C et exécutez `make docs` à nouveau pour la vérification de liens.

Modifiez le Markdown sous `docs/`. Réglez `parent: Developing` et un `nav_order` unique pour un guide développeur. Les fichiers générés `_site/`, `_includes/generated/`, `_data/build.json` et `assets/generated/` sont ignorés : modifiez leurs entrées sources plutôt que de commiter des copies générées. Le générateur de référence utilise localement l'URL de la dernière release ; la CI fournit les métadonnées de release publiques. Le site utilise Jekyll 4.4.1 et Just the Docs 0.12.0, sans polices distantes ni analytics de site ([#19](https://github.com/iller7/type-as-you-speak/issues/19), [#31](https://github.com/iller7/type-as-you-speak/issues/31)).
