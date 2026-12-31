---
lang: fr
title: "Installation"
nav_order: 1
has_children: true
has_toc: false
translated_from: install.md
---

# Installer tays Dictation

Choisissez le paquet pour votre distribution Linux. Les téléchargements publiés viennent d'abord ; l'installation depuis les sources est disponible séparément. L'intégration bureau cible actuellement Linux x86-64, et l'acceptation réelle bureau/GPU reste en cours.

## Paquets publiés

Téléchargez les binaires depuis [la dernière release publiée](https://github.com/iller7/type-as-you-speak/releases/latest), puis suivez le guide correspondant pour les vérifier et les installer.

| Votre environnement | Téléchargement publié | Guide d'installation |
| --- | --- | --- |
| Debian 12 / 13 | `.deb` spécifique à la distribution pour x86-64 | [Debian et Ubuntu](install-deb.md) |
| Ubuntu 24.04 / 26.04 | `.deb` spécifique à la distribution pour x86-64 | [Debian et Ubuntu](install-deb.md) |
| Fedora 45 | Binaire `.rpm` spécifique à la distribution pour x86-64 | [Fedora](install-fedora.md) |

La release contient aussi une roue Python et une archive source. Utilisez le paquet correspondant exactement à votre distribution/version ; une build pour une autre ABI Python n'est pas interchangeable. Les artefacts et les notes de release définissent ce qui est disponible dans cette version.

## Après l'installation

Poursuivez avec [Premier lancement et modèles](install-first-run.md) pour vérifier les outils bureau et les permissions de saisie, télécharger explicitement un modèle et démarrer la dictation. Les modèles sont des téléchargements séparés ; le traitement strictement hors ligne reste activé par défaut.

## Autres voies d'installation

[Installer depuis les sources](install-source.md) couvre la voie en une étape `curl … | bash`, `install.sh`, pipx/pip, les prérequis système, les mises à jour, le retour en arrière et la suppression. Le haut de cette page compare les trois voies, dont la dualité d'`install.sh` : lancé depuis un clone il installe les sources de ce checkout ; passé à Bash depuis l'URL en une étape, il installe la dernière release publiée. `tays uninstall` supprime n'importe laquelle de ces installations avec consentement — elle détecte la voie, affiche le plan exact et affiche (sans les exécuter) les commandes des étapes qui ne sont pas les siennes, comme le gestionnaire de paquets — voir [Supprimer l'installation](remove.md). Pour les mises à jour ou la suppression de paquets, utilisez le guide [Debian/Ubuntu](install-deb.md) ou [Fedora](install-fedora.md). Les utilisateurs d'Arch peuvent construire un paquet non officiel avec le [guide Arch](install-arch.md). Les contributeurs doivent utiliser la [configuration des contributeurs](contributor-setup.md).

## Canaux de gestionnaires de paquets planifiés

Ces canaux ne sont **pas encore publiés**. Utilisez aujourd'hui les paquets publiés ci-dessus.

| Canal | Statut | Suivi |
| --- | --- | --- |
| [PyPI](install-pypi.md) | En cours — propriété du nom et trusted publisher en cours de mise en place | [#327](https://github.com/iller7/type-as-you-speak/issues/327) / [#15](https://github.com/iller7/type-as-you-speak/issues/15) |
| Arch / AUR | Planifié — [guide de build non officiel](install-arch.md) ; pas soumis | [#15](https://github.com/iller7/type-as-you-speak/issues/15) |
| [Fedora / Copr](install-copr.md) | Planifié — examen du profil SRPM et de l'éligibilité FOSS en attente | [#326](https://github.com/iller7/type-as-you-speak/issues/326) |
| [Flatpak / Flathub](install-flathub.md) | Expérimental — non publié ; soumission à rédiger à la main | [#328](https://github.com/iller7/type-as-you-speak/issues/328) / [#25](https://github.com/iller7/type-as-you-speak/issues/25) |

Voir [Distribution](distribution.md) pour les frontières des canaux et la provenance des paquets. Les paquets natifs Windows et macOS ne sont pas planifiés avant la v1 ; les paquets natifs ARM ne sont pas publiés actuellement.