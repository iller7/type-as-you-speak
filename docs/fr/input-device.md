---
lang: fr
title: "Périphérique d'entrée"
parent: Moteurs et périphériques
nav_order: 2
translated_from: input-device.md
---

# Périphérique d'entrée

`input_device` choisit le micro que la dictation écoute : `"default"` (la valeur intégrée) suit la source de capture par défaut du serveur audio, ou réglez-le sur un nom de source donné par `tays devices` (PulseAudio / PipeWire — les deux, puisque la capture passe par l'entrée pulse de ffmpeg). Un nom que le serveur audio ne répertorie pas reçoit un seul avertissement au démarrage de la session et retombe sur le défaut — jamais le silence. `tays devices` liste les sources et marque la source actuelle ; la fenêtre de paramètres propose la même liste sous forme de sélecteur dans **Model & device**. `DICTATE_INPUT` remplace le choix pour une exécution. La sortie de `tays devices` ne contient que des noms — elle ne touche jamais au contenu audio.
