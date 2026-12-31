---
lang: fr
title: "Régressions du cycle de vie bureau"
parent: Preuves de tests
nav_order: 8
translated_from: evidence-desktop-lifecycle.md
---

# Régressions du cycle de vie bureau

La suite offscreen ordinaire couvre l'enregistrement de raccourci/la nouvelle tentative après échec d'application et la publication de la transcription finale suivie de l'arrêt avant le prochain cycle de Monitor, la réouverture de Monitor, l'expiration et l'effacement de la session suivante. Ces tests utilisent du texte synthétique et ne capturent pas l'input micro ni n'injectent de frappes. Les tests Linux libseccomp et `/proc` s'exécutent uniquement sur Linux ; le développement local sur un autre OS n'établit pas le support bureau.

Les étapes smoke DEB/RPM natives exécutent `scripts/check-autostart.py` après une installation propre. Il génère une entrée de connexion isolée utilisant l'application installée, invoque le lanceur de cette entrée avec `--version` depuis un répertoire de travail propre sans paramètres d'import Python hérités, et vérifie l'opt-out. Quand une entrée d'auto-démarrage système d'un paquet de distribution existe, la vérification contrôle cette entrée plutôt que la copie par utilisateur que setup saute, et l'opt-out reste l'entrée `Hidden=true` côté utilisateur qui la masque (#585). La suite de release ordinaire sollicite la même vérification avec la roue construite et le modèle de lanceur natif. Ces vérifications contrôlent les contrats de démarrage/import ; une vraie connexion bureau, la visibilité dans la barre système, le focus et l'acceptation GPU restent un travail séparé dans #7 et #6.
