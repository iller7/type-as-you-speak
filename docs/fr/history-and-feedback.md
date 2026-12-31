---
lang: fr
title: "Historique et lecture vocale"
parent: Configuration
nav_order: 3
translated_from: history-and-feedback.md
---

# Historique et lecture vocale

Ce que la dictée conserve et ce qu'elle redit — l'historique de transcription et la lecture vocale.

{% include page-outline.md %}

## Historique de transcription

Activé par défaut. Quand `transcript_history` est activé, le texte final de chaque session de dictation terminée est ajouté à une base SQLite qui vous appartient — `$XDG_DATA_HOME/type-as-you-speak/history.db` (fichier `0600`, répertoire `0700`) — avec un horodatage et le texte uniquement : jamais d'audio, jamais l'application qui a reçu le texte. Un ancien fichier JSONL en texte clair (`history.jsonl`) est importé une seule fois au premier accès ; la base est le stockage. C'est un seul fichier réservé au propriétaire que vous pouvez inspecter avec n'importe quel outil SQLite ou supprimer vous-même ; rien ne quitte la machine, la fonctionnalité est purement locale et le mode strictement hors ligne n'est pas affecté. Voir la [confidentialité](privacy.md#historique-de-transcription-facultatif) pour la déclaration complète.

`history_retention` définit la durée de conservation des entrées avant leur suppression automatique : `"off"` (tout conserver — le défaut), `"7d"` ou `"30d"`. La purge a lieu la prochaine fois que l'historique est lu ou écrit — ouverture de l'onglet History, nouvel enregistrement — jamais sur une minuterie ni depuis un processus d'arrière-plan. Une valeur inconnue conserve tout, la même direction sûre que le reste de la configuration. La fenêtre de paramètres expose les deux dans **History** ; la liste des entrées y supprime une entrée ou toutes. Remplacements par exécution : `DICTATE_TRANSCRIPT_HISTORY`, `DICTATE_HISTORY_RETENTION`.

**Map…** (à côté de **Delete all entries**) ouvre dans sa propre fenêtre un nuage de mots en lecture seule de ce dont vous parlez : les mots récurrents sont agencés bord à bord — plus un sujet revient souvent, plus il est grand — dans une palette mélangée, la forme d'un nuage de mots dense plutôt qu'un graphe (ni cercle, ni liens). C'est une carte lexicale, non sémantique : ni modèle, ni réseau, ni compréhension du sens, seulement vos mots récurrents (normalisation interne, mots vides courants et contractions filtrés). Elle examine les 200 entrées les plus récentes et affiche jusqu'à 40 sujets (la légende indique ce qui est montré), lit le même entrepôt via le même lecteur — la rétention et la purge à l'accès s'appliquent — et n'y écrit jamais : la carte est une projection, pas un second stockage, et rien n'est journalisé au sujet des entrées. Un sujet doit revenir dans au moins deux entrées, donc une mention unique ne devient jamais un sujet.

## Lecture vocale

Désactivé par défaut. Quand `speech_readback` est activé, le **dernier segment livré** à votre application est lu à voix haute après la fin de la dictée — une confirmation parlée de ce qui vient d'être capturé, pas la transcription entière. Une session que vous avez annulée, une session en dépassement ou une session qui n'a rien livré ne parle jamais, et une commande vocale (livrée comme frappes, sans texte) ne parle jamais non plus.

La voie est la pile speech-dispatcher du bureau — `spd-say` en mode pipe, la même pile locale que les lecteurs d'écran utilisent — aucune dépendance nouvelle n'est donc ajoutée, et une machine sans l'outil ne parle tout simplement pas (un avertissement au démarrage nomme la clé). Le contrat de confidentialité est celui du hook texte, appliqué à un outil local fixe : le texte ne voyage que sur le **stdin** de l'enfant — jamais dans les arguments, jamais comme variable d'environnement, jamais dans un fichier — et l'enfant est détaché et lancé sans attente, la session ne traîne donc jamais sur la synthèse. La lecture vocale se déclenche **après la restauration de l'atténuation** : elle joue à votre volume normal et ne combat jamais l'atténuation de l'audio d'arrière-plan. Les journaux ne portent que des comptages de caractères.

Le mode strictement hors ligne ne refuse pas cette fonctionnalité — l'écart délibéré par rapport au hook texte (la décision #441) : le hook exécute un code utilisateur arbitraire dont le comportement réseau est invérifiable, tandis que la lecture vocale exécute une chaîne d'outils locale fixe dont les sockets réseau sont niés par la garde de processus héritée, laissant l'IPC speech-dispatcher local. Ce réglage est en TOML uniquement (pas de contrôle dans la fenêtre de paramètres dans cette première version). Remplacement par exécution : `DICTATE_SPEECH_READBACK`. Voir la [confidentialité](privacy.md#lecture-vocale) pour la déclaration complète.
