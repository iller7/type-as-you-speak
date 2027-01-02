---
lang: fr
title: "Commandes vocales"
parent: Traitement du texte
nav_order: 3
translated_from: voice-commands.md
---

# Commandes vocales

Certains énoncés ne sont pas de la dictée — ce sont des commandes d'édition. Dites « paste » ou « undo that » en tant qu'énoncé complet et l'application envoie les frappes correspondantes via le même backend d'injection au lieu de taper les mots. La table intégrée couvre les commandes courantes : new paragraph, new line, select all, copy that, cut that, paste, undo that, redo that, delete that, delete word, bold that, italic that, go to start, go to end.

La correspondance est intégrale par conception (la décision #430) : le segment reconnu doit être exactement égal à une phrase de commande — après normalisation de la casse, de la ponctuation et des espaces — donc une phrase de commande incrustée dans un énoncé ne se déclenche jamais : « I said delete that file » reste de la dictée, tout comme « please paste this into the doc ». La fonctionnalité est opt-in : `voice_commands` est faux par défaut — la tranche #430 était livrée activée dans la v0.12.0 et la v0.13.0, mais l'évaluation sur bureau a jugé la correspondance de phrase exacte pénible : le commutateur sert à l'activer. Les commandes agissent sur le texte validé après le nettoyage et les substitutions et avant l'injection — indépendantes du moteur comme le reste des corrections.

```mermaid
flowchart TD
    U["Énoncé reconnu"] --> N["Normalisation : casse, ponctuation, espaces"]
    N --> E{"Égale une phrase de commande ?"}
    E -- "non" --> D["Dictée : les mots sont tapés"]
    E -- "oui" --> K["La combinaison de touches est envoyée à la place"]
    K --> X{"Frappes délivrées ?"}
    X -- "non" --> R["L'audio est gardé et l'essai répété ; la phrase n'est jamais tapée"]
```

Vos propres commandes vivent dans `voice_commands_file` : une ligne `phrase => touche` par ligne. Les lignes commençant par `#` et les lignes vides sont ignorées ; un `#` ailleurs dans la ligne fait partie de la phrase. `+` relie un modificateur et la touche (« ctrl+shift+v »), `,` sépare plusieurs combinaisons envoyées dans l'ordre. Les entrées s'ajoutent à la table intégrée ou remplacent une entrée intégrée de la même phrase. Les lignes malformées sont sautées avec un comptage, jamais leur contenu. Le vocabulaire intégré est fixe ; le commutateur active ou désactive toute la fonctionnalité.

La correspondance est purement locale : aucune parole, aucun texte dicté et aucun contenu de commande ne quitte le processus, et le mode strictement hors ligne n'est pas affecté. Une commande ne valide aucun texte : elle n'atteint jamais le modèle comme invite de décodage, n'apparaît jamais dans le panneau de capture, et le journal de session ne contient que des comptages (« voice command (+4 key events) »), jamais la phrase. Si les frappes ne peuvent pas être livrées, la session conserve l'audio et réessaie — la phrase n'est jamais tapée comme texte en recours.

La fenêtre de paramètres expose le commutateur et l'entrée fichier sous **Corrections**. Remplacements par exécution : `DICTATE_VOICE_COMMANDS`, `DICTATE_VOICE_COMMANDS_FILE`.
