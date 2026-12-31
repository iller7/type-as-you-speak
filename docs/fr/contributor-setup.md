---
lang: fr
title: "Configuration des contributeurs"
parent: Développement
nav_order: 1
translated_from: contributor-setup.md
has_children: true
has_toc: false
---

# Configuration des contributeurs

Utilisez un checkout éditable pour développer l'application. Le `install.sh` destiné aux utilisateurs crée une installation verrouillée, non éditable, avec activation progressive et retour arrière ; mettre à jour par pull son checkout source ne met pas à jour cette copie installée. Lancé depuis un clone, `install.sh` installe les sources de ce checkout ; la voie en une étape `curl` installe quant à elle la dernière release publiée — [Installer depuis les sources](install-source.md) compare les voies. Voir [installation](install.md) et [issue #18](https://github.com/iller7/type-as-you-speak/issues/18) pour ce flux séparé.

Chaque étape de la configuration, une page chacune :

- [Outils et machines supportées](setup-tools.md) — Python 3.14, uv 0.9+ et les machines que la CI supporte.
- [Créer l'environnement de développement](setup-env.md) — l'environnement éditable que `make setup` construit.
- [Exécuter l'application sur Linux](setup-run.md) — exécuter l'application face aux prérequis système.
- [Choisir les vérifications pour le changement](setup-checks.md) — l'échelle de vérifications : quelle commande répond à quel changement.
- [Exécuter la suite de tests](setup-tests.md) — exécuter la suite de tests.
- [Construire et prévisualiser la documentation](setup-docs.md) — construire et prévisualiser la documentation.
- [Proposer un changement](setup-propose.md) — proposer le changement : les conventions de branche, PR et revue.

<!-- Redirect stubs: the fragments below moved to the child pages
listed above; the anchors keep older links resolving to this page. -->
