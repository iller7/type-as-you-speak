---
lang: fr
title: "Tests et plateformes"
parent: Développement
nav_order: 3
translated_from: testing.md
---

# Tests et cibles de plateforme

La cible produit est Linux, à travers les distributions et les bureaux. L'intégration bureau actuellement fonctionnelle est spécifique à Linux. Un succès CI de code portable ne signifie pas que la dictation bureau ou les installateurs fonctionnent sur ce système d'exploitation.

{% include page-outline.md %}

## Couches automatisées

| Couche | Environnements | Ce qu'elle établit |
| --- | --- | --- |
| Comportement partagé et roue installée | Ubuntu 24.04 avec Python 3.11, 3.12, 3.13 et 3.14 | Régressions configuration/session/confidentialité, aide/version installés et imports de dépendances d'inférence/GUI |
| Paquets natifs DEB/RPM | Cinq profils x86-64 listés ci-dessous | Build/audit de dépendances verrouillées, installation propre, vérifications Qt offscreen et input-helper installés ; mise à niveau depuis un prédécesseur vérifiée, archive rejetée, rétrogradation/nouvelle mise à niveau et désinstallation |
| Inférence sur audio connu | Ubuntu avec Python 3.14, DEB Ubuntu et RPM Fedora 45 installés | Enregistrements publics, variantes bruitées et en flux, et silence sur CPU. Le traçage réseau commence après la préparation du modèle et inclut 15 secondes d’inactivité. |
| Arch | Image Arch x86-64 épinglée par empreinte | [Métadonnées et compilation hors ligne, installation, imports, CLI et Qt hors écran](install-arch.md) |
| Documentation | Build Jekyll/Just the Docs verrouillé sur Ubuntu 24.04 | Références CLI/défaut générées et URL de liens locaux/fragments/ressources HTML rendus ; publication Pages après le merge |
| Bureau, permissions et GPU | Matériel cible ou machines graphiques jetables | Micro, saisie vers la fenêtre active, raccourcis, presse-papiers, permissions, accélération et comportement des installateurs/mises à jour ; l'acceptation manuelle reste ouverte |

La suite partagée exécute aussi des tests par propriété (hypothesis, dépendance de développement uniquement) sur les fonctions de nettoyage texte pur de `text.py` : suppression des hallucinations, détection des boucles de répétition, réduction des espaces blancs et détection de fuite de hotwords (#438). Ils génèrent uniquement des entrées synthétiques, avec des graines déterministes, et s'exécutent dans la suite rapide par défaut.

### Matrice des environnements de paquets natifs

| Distribution | ABI Python natif | Profil ONNX Runtime | Qualification |
| --- | --- | --- | --- |
| Debian 12 | 3.11 | Roue groupée verrouillée | Installation propre et cycle de vie complet du paquet |
| Debian 13 | 3.13 | Roue groupée verrouillée | Installation propre et cycle de vie complet du paquet |
| Ubuntu 24.04 | 3.12 | Roue groupée verrouillée | Installation propre, cycle de vie du paquet, reconnaissance CPU et traçage réseau en mode strictement hors ligne |
| Ubuntu 26.04 | 3.14 | Roue groupée verrouillée | Installation propre, cycle de vie du paquet, reconnaissance CPU et traçage réseau en mode strictement hors ligne |
| Fedora 45 | 3.15 | Le RPM `python3-onnxruntime` natif de Fedora | Installation propre, cycle de vie du paquet, reconnaissance CPU et traçage réseau en mode strictement hors ligne |

Ce sont les interpréteurs natifs des distributions consignés par la [CI des paquets](https://github.com/iller7/type-as-you-speak/blob/master/.github/workflows/packages.yml), séparés de la matrice Python partagée à quatre versions. Les versions de patch suivent les mises à jour de sécurité des distributions. Le profil ONNX natif de Fedora 45 n'établit pas le support de Python 3.15 pour les installations sources ordinaires depuis PyPI uniquement ; celles-ci utilisent actuellement Python 3.11–3.14.

Chaque voie DEB/RPM vérifie un prédécesseur stable signé strictement plus ancien que le candidat. Le harnais de cycle de vie s'exécute en tant que root du conteneur, vérifie les versions installées du paquet/CLI et préserve les contenus de configuration/données/cache synthétiques, les permissions et la propriété à travers les transactions. Il rejette une archive invalide avant décompression ; il ne simule pas les écritures interrompues ni les coupures d'alimentation. Le [guide d'empaquetage](https://github.com/iller7/type-as-you-speak/blob/master/packaging/README.md#native-upgrade-qualification) possède le processus détaillé et les instructions de qualification locale.

La PR #157 a vérifié v0.5.7 → le candidat v0.6.0 sur les six profils. C'est une preuve pour cette paire testée ; les builds candidats futurs sélectionnent leur propre prédécesseur. Merger les vérifications ne publie pas une nouvelle release de l'application et ne certifie pas les migrations de comportement/configuration des utilisateurs bureau.

Le workflow Linux ARM64 vérifie un paquet DEB expérimental Ubuntu 24.04 sur une machine ARM64 native. Il teste l’installation, Qt, la reconnaissance hors ligne sur CPU et les appels réseau en mode strict. Les roues ARM64 de PySide6 et Shiboken aux versions verrouillées exigent glibc 2.39 ou une version ultérieure. Les paquets publiés ciblent toujours x86-64. Les tests CPU ne valident pas l’accélération GPU.

## Périmètre de validation CI

| Changement ou événement | Validation |
| --- | --- |
| Pull request contenant uniquement de la documentation statique reconnue | Lint qualité/sécurité, régressions de politique CI et vérifications de métadonnées roue/source ; vérifications de build/liens du site quand les entrées du site changent ; pas de matrice de plateformes, de téléchargements de reconnaissance ni de builds de paquets natifs |
| Autres pull requests, incluant les changements d'exécution, de dépendances, d'empaquetage ou de workflow | Validation complète qualité, plateforme/reconnaissance et paquets natifs ; les PRs qualifient Ubuntu 26.04, Fedora 45 et Arch. Les builds planifiés, manuels et de release exécutent la matrice DEB complète |
| CI manuelle et planifiée par défaut | Validation complète application/paquet et build de documentation |
| CI manuelle avec `validation=granite`, `validation=parakeet` ou `validation=cohere` | Uniquement la [sonde CPU sélectionnée](evidence-cpu-probes.md) |
| Publisher de tag de release | Qualification application/paquet complète et vérification de release ; Pages a un déclencheur de publication séparé |
| Pushs sur master | Pas de CI application/paquet en double ; les changements de toolchain pertinents rafraîchissent les caches partagés sans qualification applicative ; CodeQL, release-please et Pages conservent des déclencheurs séparés |

La [politique de sélection](https://github.com/iller7/type-as-you-speak/blob/master/scripts/ci-policy.py) vérifie le merge réel de la PR par rapport aux commits base/tête de l'événement et considère les deux côtés d'un renommage. Des chemins inconnus, des fichiers exécutables, des symlinks ou des métadonnées ambiguës sélectionnent la validation complète. Une sélection échouée, des jobs échoués/annulés et des skips inattendus ne peuvent pas satisfaire le gate `passed` requis. Les vérifications de release retombent par défaut sur la validation complète quand elles sont appelées sans entrées de sélection.

Les vérifications PR requises valident les changements avant le merge. Le publisher déclenché par le tag possède la qualification de release et les builds d'artefacts pour le commit mergé exact, suivis des sommes de contrôle, de la provenance, de la publication immuable et de la vérification de téléchargement public. La CI application/paquet complète ne s'exécute pas aussi sur les pushs vers master. La CI hebdomadaire et manuelle conservent la validation complète. Les jobs natifs restaurent le cache de toolchain master partagé et qualifient les paquets qu'ils construisent — la suite de tests elle-même est conditionnée par la matrice de plateformes ; les rafraîchissements de cache de confiance et l'invalidation de dépendances sont décrits dans le [guide d'empaquetage](https://github.com/iller7/type-as-you-speak/blob/master/packaging/README.md#shared-toolchain-cache). Les pushs directs ou contournés sur master ne reçoivent pas automatiquement la matrice applicative ; utilisez la CI manuelle quand nécessaire.

CodeQL conserve ses déclencheurs séparés PR, master et hebdomadaire. Release-please met toujours à jour la PR de release après les merges sur master, et Pages conserve ses déclencheurs de documentation/publication. Ces frontières de déclenchement ne changent pas les plateformes supportées et ne réduisent pas les vérifications complètes requises pour les PRs d'exécution et les releases.

## Matrice d'acceptation bureau

Le workflow `desktop-probe` vérifie le recours au presse-papiers lorsque l’outil de saisie est indisponible. Il place à l’avance un presse-papiers précédent connu, envoie du texte synthétique via Xvfb avec xclip et Sway sans écran avec wl-clipboard, compare les octets et vérifie le chemin de sauvegarde/restauration : le recours capture le presse-papiers précédent avant de l’écraser, et l’assistant de restauration détaché le remet en place tant que le presse-papiers contient encore le texte dicté — et épargne un presse-papiers modifié. Le mode strict doit toujours refuser une socket Internet. Exécutez `timeout 60 bash scripts/check-desktop-clipboard.sh` sous Linux sans privilèges avec Python 3.11+, libseccomp, xvfb-run, xauth et ces outils. Le test utilise des affichages privés. La saisie dans la fenêtre active, les gestionnaires de presse-papiers et les sessions KDE/GNOME restent à vérifier sur un bureau réel.

La tâche audio de `desktop-probe` utilise un serveur PulseAudio privé avec deux sorties virtuelles. Elle vérifie la restauration du volume après un changement de sortie et une perte de connexion, puis transmet un son synthétique au lecteur FFmpeg en direct en mode strictement hors ligne et vérifie son arrêt. Exécutez `timeout 60 /usr/bin/python3 -I scripts/check-desktop-audio.py` sous Linux sans privilèges avec Python 3.11+, NumPy, libseccomp, PulseAudio, ses outils clients et FFmpeg. Ce test n’utilise ni microphone ni haut-parleurs. Les périphériques physiques, PipeWire et le début de la parole sous charge restent à tester en conditions réelles.

| Cible de plateforme | Couverture à établir avant de revendiquer le support |
| --- | --- |
| Linux sur Wayland | KDE Plasma, GNOME et des compositors wlroots représentatifs comme Sway ; vérifiez indépendamment les outils de saisie/presse-papiers et les chemins de permissions |
| Linux sur X11 | KDE Plasma, GNOME et des bureaux représentatifs comme Xfce, Cinnamon, MATE ou LXQt ; vérifiez le comportement du protocole d'affichage plutôt que de présumer qu'un nom de bureau implique la compatibilité |

Utilisez une matrice basée sur les risques plutôt que chaque combinaison distro × bureau × GPU × Python. Commencez par chaque API de plateforme, protocole d'affichage et ABI de paquet distincts ; ajoutez des régressions pour les combinaisons signalées. Consignez les versions et les preuves réelles dans [#6](https://github.com/iller7/type-as-you-speak/issues/6), le QA bureau Linux dans [#7](https://github.com/iller7/type-as-you-speak/issues/7) et les preuves d'inférence matérielle dans l'issue consacrée à cette exécution — [#8](https://github.com/iller7/type-as-you-speak/issues/8) a collecté les premières exécutions CPU/NVIDIA consignées et est fermé.

## Lacunes actuelles

La couverture automatisée n'est pas une certification plateforme complète. [#4](https://github.com/iller7/type-as-you-speak/issues/4) consigne le travail de suite automatisée terminé, incluant les régressions GUI/sauvegarde/téléchargement, de cache de modèle et de cycle de vie. L'acceptation réelle des compositors/inputs/micro reste dans [#7](https://github.com/iller7/type-as-you-speak/issues/7), l'installation/migration depuis les sources dans [#18](https://github.com/iller7/type-as-you-speak/issues/18). Les preuves d'inférence matérielle sont consignées par issue — [#8](https://github.com/iller7/type-as-you-speak/issues/8) a collecté les premières exécutions consignées et est fermé ; [Preuves de tests](test-evidence.md) décrit ce qui a été mesuré et ce qui reste. Gardez chaque lacune ouverte jusqu'à ce que ses propres critères d'acceptation soient satisfaits ; un seul runner hébergé ne certifie pas une plateforme bureau.

## Où vivent les détails

Les lignes de base de reconnaissance, les sondes, les vérifications matérielles et les preuves de cycle de vie vivent dans [Preuves de tests](test-evidence.md) ; comment exécuter localement la suite rapide vit dans [Exécuter la suite de tests](setup-tests.md).