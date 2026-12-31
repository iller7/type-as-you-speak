---
lang: fr
title: "Historique de transcription"
parent: Confidentialité et sécurité
nav_order: 2
translated_from: transcript-history.md
---

# Historique de transcription

Le texte dicté est conservé dans l'historique local par défaut (désactivez-le dans l'onglet History des paramètres). Quand `transcript_history` est activé, le texte final de chaque session de dictation terminée est ajouté à une base SQLite qui vous appartient, dans `$XDG_DATA_HOME/type-as-you-speak/history.db` (fichier `0600`, répertoire `0700`) : un horodatage et le texte, rien d'autre — jamais d'audio, jamais l'application qui a reçu le texte, et rien ne quitte votre machine. Un ancien fichier JSONL en texte clair est importé une seule fois au premier accès. L'onglet History des paramètres liste les entrées, supprime une entrée ou toutes, et définit une période de conservation automatique (aucune / 7 jours / 30 jours) ; la purge a lieu la prochaine fois que l'historique est lu ou écrit — sans minuterie, sans processus d'arrière-plan. La fonctionnalité est activée par défaut, purement locale, et le mode strictement hors ligne n'est pas affecté.
