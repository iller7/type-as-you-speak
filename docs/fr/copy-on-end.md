---
lang: fr
title: "Copie en fin de session"
parent: Traitement du texte
nav_order: 6
translated_from: copy-on-end.md
---

# Copie en fin de session

Activé par défaut : la transcription finale est copiée dans le presse-papiers à la fin de la session — et elle y reste : l'assistant de restauration du presse-papiers ne s'applique pas à ce trajet, parce que vous avez demandé le texte. La copie utilise le même outil de presse-papiers du bureau que le recours, et le texte circule par un pipe — jamais dans les arguments, l'environnement, un fichier ou les journaux (comptes de caractères uniquement). Le mode strict hors ligne n'est pas affecté.

C'est la réponse de la session qui n'a rien placé : quand aucune zone de texte n'avait le focus, les mots tapés n'avaient nulle part où aller. Avec `copy_on_end` activé, le presse-papiers porte la transcription finale et la notification d'un placement raté la nomme. Avec le réglage off, la pastille s'ouvre plutôt avec la transcription — le chemin manuel (#917), pour que la suppression de la pastille automatique par le Monitor (#834) ne l'avale pas — et le texte reste accessible depuis, jamais silencieusement absent ; la notification de fin de session nomme alors l'interrupteur, pour que la réponse arrive au moment même où l'attente se présente. Le recours est la surface de livraison, pas la pastille de dictée : il ne s'ouvre qu'au placement raté, et le fermer suit les règles de fermeture habituelles de la pastille.

Visible dans la fenêtre de paramètres sous **Typing** (When dictation ends) — le groupe nommé d'après le moment où le comportement a lieu. Remplacement par exécution : `DICTATE_COPY_ON_END`.
