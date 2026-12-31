---
lang: fr
title: "Disposition du dépôt"
parent: Architecture
nav_order: 6
translated_from: repo-layout.md
---

# Disposition du dépôt

| Répertoire | Contenu |
| --- | --- |
| `src/` | Paquet Python et point d'entrée CLI `tays` |
| `tests/` | Régressions core, GUI, plateforme, confidentialité, reconnaissance, installation, release, politique CI et site |
| `config/` | Valeurs par défaut livrées et hotwords d'exemple ; pas la configuration privée de l'utilisateur |
| `data/` | Icônes d'exécution, entrée bureau et identité AppStream partagées avec l'empaquetage |
| `src/type_as_you_speak/data/applet/` et `data/gnome-extension/` | Intégrations first-party KDE Plasma QML / GNOME Shell, livrées en données du paquet et installées par `tays setup` pour le bureau détecté |
| `packaging/` | Définitions DEB/RPM/Arch/Flatpak, qualification en conteneur et build privé de l'input-helper |
| `packaging/third-party-notices/` | Textes de licence amont supplémentaires et manifeste (versions exactes, commits de release immuables, SHA256) préservés dans les paquets natifs |
| `scripts/` | Outils d'installation, d'audit de dépendances, de reconnaissance, de vérification de release, de vérification hors ligne des notices tierces et de documentation |
| `.github/` | Workflows CI/release/Pages, mises à jour de dépendances, libellés et modèles de contribution |
| `docs/` | Sources du site utilisateur et développeur ; la sortie générée reste ignorée |

[#20](https://github.com/iller7/type-as-you-speak/issues/20) maintient ces frontières de responsabilité. Déplacez ou divisez le code quand un problème de propriété concret l'exige ; aucun nouveau répertoire d'emballage ni framework n'est nécessaire pour naviguer dans l'application existante. Commencez par [Configuration des contributeurs](contributor-setup.md), puis choisissez les vérifications dans [Tests et plateformes](testing.md).

Les entrées de connexion de la barre système sélectionnent le lanceur d'installation plutôt que de présumer que l'interpréteur peut importer des modules privés des paquets natifs.

Monitor consomme la dernière transcription validée indépendamment des métadonnées du processus en direct : Stop retire l'état PID/niveau en direct, une nouvelle session efface l'état de capture précédent sous le verrou de session, et les lecteurs de transcription appliquent une durée d'affichage d'une heure avec suppression à l'accès. Voir [Confidentialité et sécurité](privacy.md) pour les limites de rétention sur disque.
