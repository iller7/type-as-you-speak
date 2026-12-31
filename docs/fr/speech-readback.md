---
lang: fr
title: "Lecture vocale"
parent: Confidentialité et sécurité
nav_order: 5
translated_from: speech-readback.md
---

# Lecture vocale

La lecture vocale facultative (`speech_readback`, désactivée par défaut) prononce le **dernier segment livré** d'une session après la fin de la dictée — une confirmation de ce qui a été capturé, pas la transcription entière. Ce que l'application garantit autour de lui :

- **Voix locale seule, sur un pipe stdin.** Le texte est remis à la pile speech-dispatcher du bureau (`spd-say` en mode pipe) sur le stdin de l'enfant — jamais dans les arguments, jamais comme variable d'environnement, jamais dans un fichier. L'enfant est détaché et lancé sans attente ; rien n'est journalisé en dehors d'un comptage de caractères. Une machine sans `spd-say` ne parle tout simplement pas.
- **S'exécute en mode strictement hors ligne — l'écart délibéré par rapport au hook texte.** Le hook exécute un code utilisateur arbitraire et est refusé en mode strict ; la lecture vocale exécute une chaîne d'outils locale fixe : la garde de processus héritée nie les sockets réseau de l'enfant, la synthèse réseau est donc structurellement impossible, tandis que l'IPC speech-dispatcher local reste. Désactiver le mode strictement hors ligne n'ajoute aucun service cloud : l'application n'en livre aucun.
- **Ne combat jamais votre audio.** La lecture vocale se déclenche après la restauration complète de l'atténuation, à votre volume normal, et uniquement sur le chemin livré : une session annulée ou silencieuse ne parle jamais.
