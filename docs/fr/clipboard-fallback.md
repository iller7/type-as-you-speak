---
lang: fr
title: "Recours au presse-papiers"
parent: Traitement du texte
nav_order: 7
translated_from: clipboard-fallback.md
---

# Recours au presse-papiers

Quand ydotool ne parvient pas à injecter dans la fenêtre active, le recours livre le texte dicté sur le presse-papiers : chaque bloc validé est copié et vous le collez vous-même. La notification de fin signale que le texte se trouve sur le presse-papiers. Écraser le presse-papiers touche à la confidentialité — les gestionnaires de presse-papiers en conservent un historique et d'autres applications peuvent le lire — le recours préserve donc le presse-papiers précédent :

```mermaid
sequenceDiagram
    participant S as Session
    participant C as Presse-papiers
    participant H as Assistant de restauration
    S->>C: lu une fois avant le premier écrasement, gardé en mémoire
    S->>C: chaque bloc confirmé est copié
    Note over S,C: la session se termine
    S->>H: la copie, remise par un tube, après clipboard_restore_s
    H->>C: restaure seulement tant que le presse-papiers garde le texte dicté
```

- Avant le premier écrasement de la session, le presse-papiers courant est lu une seule fois et conservé en mémoire — uniquement lorsqu'une restauration est planifiée, et seulement pour la durée de la session.
- À la fin de la session, un assistant détaché éphémère restaure cette copie — mais uniquement tant que le presse-papiers contient encore le texte dicté. Tout ce que vous (ou une autre application) avez copié entre-temps prime, et le presse-papiers est laissé tel quel.
- `clipboard_restore_s` règle le nombre de secondes après la fin de session auxquelles l'assistant se déclenche : `30.0` par défaut — assez longtemps pour coller le dernier bloc, assez court pour ne pas trainer. `0` ne restaure jamais : le presse-papiers conserve le texte dicté (le comportement précédent). La copie est remise à l'assistant par un pipe — jamais dans les arguments, l'environnement, un fichier ou les journaux.

Ce réglage est en TOML uniquement (pas de contrôle dans la fenêtre de paramètres). Remplacement par exécution : `DICTATE_CLIPBOARD_RESTORE_S`. Voir la [confidentialité](privacy.md#recours-au-presse-papiers) pour la déclaration complète.
