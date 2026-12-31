---
lang: fr
title: "Recours au presse-papiers"
parent: Confidentialité et sécurité
nav_order: 3
translated_from: privacy-clipboard-fallback.md
---

# Recours au presse-papiers

Quand ydotool est indisponible, le texte dicté est livré sur le presse-papiers au lieu d'être tapé. Le presse-papiers est une surface sensible du point de vue de la confidentialité : les gestionnaires de presse-papiers conservent l'historique de tout ce qui y passe, et d'autres applications peuvent le lire. Le recours traite donc le texte dicté comme quelque chose à rendre, pas à garder :

- Le presse-papiers précédent est lu une seule fois, avant le premier écrasement de la session, et uniquement lorsqu'une restauration est planifiée (`clipboard_restore_s` > 0). La copie vit dans la mémoire de la session pendant toute sa durée — jamais écrite sur le disque.
- À la fin de la session, la copie est remise à un assistant de restauration détaché éphémère par un pipe — jamais dans les arguments, l'environnement, un fichier ou les journaux. Les journaux portent uniquement des types d'exception, jamais le contenu du presse-papiers.
- L'assistant ne restaure la copie que tant que le presse-papiers contient encore le texte dicté ; tout ce que l'utilisateur (ou une autre application) a copié entre-temps prime. Il se déclenche `clipboard_restore_s` secondes (30 par défaut) après la fin de la session ; `0` désactive la restauration et le texte dicté reste sur le presse-papiers, comme avant.
- L'assistant hérite de la garde strictement hors ligne et ne touche jamais au réseau. Rien sur ce chemin ne quitte la machine.
