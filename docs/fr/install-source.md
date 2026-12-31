---
lang: fr
title: "Installer depuis les sources"
parent: Installation
nav_order: 4
translated_from: install-source.md
has_children: true
has_toc: false
---

# Installer depuis les sources

Utilisez cette voie si vous voulez une installation depuis les sources et pouvez gérer ses prérequis système. Pour un paquet de distribution publié, revenez à [Installation](install.md). Ces instructions suivent le checkout courant ; le comportement de la release installée peut différer.

Trois voies partagent cette page ; choisissez celle qui correspond à ce que vous voulez :

| Vous voulez | Voie | Ce qui est installé |
| --- | --- | --- |
| Développer ou modifier le code | `make setup` / `uv sync` — [configuration des contributeurs](contributor-setup.md) | le checkout éditable |
| Exécuter la dernière version des sources | `./install.sh` depuis votre clone | un instantané verrouillé et non éditable des sources de ce checkout |
| Exécuter la dernière release stable | la voie en une étape `curl … \| bash` ci-dessous | le tag de la dernière release publiée — aucun checkout nécessaire |

**Le même script, deux sources.** `install.sh` installe ce qui se trouve à côté de lui : lancé depuis un checkout, il installe les sources de ce checkout ; passé à Bash depuis l'URL ci-dessous (sans checkout), il télécharge et installe la dernière release publiée. L'URL nomme la release précisément pour cette raison.
## Premier lancement
Poursuivez avec [Premier lancement et modèles](install-first-run.md) pour la configuration, les permissions de saisie et le téléchargement explicite du modèle.

<a id="remove-the-installation"></a>

## Supprimer l'installation
Le contrat de suppression inter-voies vit sur sa propre page : [Supprimer l'installation](remove.md) — `tays uninstall` pour chaque voie, ce qu'elle conserve et ce qu'elle signale, les étapes du gestionnaire de paquets qu'elle affiche, la procédure manuelle de repli et les notes d'après-suppression. La voie source ajoute deux notes : un checkout depuis lequel vous lancez la commande est votre propre code et reste intact, et après la suppression, n'exécutez pas `tays setup` depuis un checkout sauf si vous voulez câbler une nouvelle installation.


L'installation elle-même, une étape par page :

- [Prérequis](requirements.md) — le tableau de ce que la route source exige et pourquoi.
- [Installation en une étape](one-step-install.md) — la commande d'installation en une étape.
- [Installer avec l'installeur source](source-installer.md) — le déroulé de l'installeur, et les outils de moteur optionnels qu'il couvre.
- [Alternative : pipx ou pip](pipx-or-pip.md) — l'alternative pipx/pip et ses compromis.
- [Câblage source-first](source-first-wiring.md) — faire du checkout l'installation autoritaire sans liens bureau édités à la main.
- [Mise à jour et retour en arrière](update-and-rollback.md) — mettre à jour checkout et instantané ensemble, et revenir en arrière.
- [Supprimer les anciens environnements source](remove-old-source-envs.md) — nettoyer les environnements laissés sous TAYS_HOME.
- [Construire des paquets de distribution](build-distro-packages.md) — les cibles conteneur pour les paquets de distribution.

<!-- Redirect stubs: the fragments below moved to the child pages
listed above; the anchors keep older links resolving to this page. -->
<a id="prerequis"></a>
<a id="installation-en-une-etape"></a>
<a id="alternative-pipx-ou-pip"></a>
<a id="premier-lancement"></a>
<a id="mise-a-jour-et-retour-en-arriere"></a>
<a id="supprimer-les-anciens-environnements-source"></a>
<a id="supprimer-l-installation"></a>
<a id="construire-des-paquets-de-distribution"></a>
