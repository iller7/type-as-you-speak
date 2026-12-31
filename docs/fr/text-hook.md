---
lang: fr
title: "Hook texte"
parent: Traitement du texte
nav_order: 4
translated_from: text-hook.md
---

# Hook texte

Pour tout ce que les corrections intégrées ne peuvent pas exprimer — vos propres conventions de mise en forme, un passage de glossaire, un outil externe auquel vous faites déjà confiance — il existe un **hook texte** facultatif : votre propre exécutable, réglé via `text_hook = "/chemin/vers/votre/script"`. Il est désactivé par défaut (`text_hook = ""`) et n'a pas de contrôle dans la fenêtre de paramètres dans cette première version : c'est un réglage TOML uniquement, remplacements par exécution `DICTATE_TEXT_HOOK` et `DICTATE_TEXT_HOOK_TIMEOUT_S`.

Le contrat est volontairement minimal. Pour chaque segment validé — le texte final de dictée, après les gardes, le nettoyage, les substitutions et la correspondance aux commandes vocales — l'application exécute votre exécutable comme processus enfant, écrit le texte sur son **stdin** et lit le texte réécrit sur son **stdout** (une finale de ligne est ignorée). Le chemin est le seul argument ; le texte de dictée lui-même ne voyage jamais dans les arguments, comme variable d'environnement ni dans un fichier. Le code de sortie, la durée d'exécution et la sortie de votre script sont les vôtres : un dépassement de délai, une sortie non nulle, une réponse trop volumineuse (> 64 Kio), des octets indécodables ou une réponse vide injectent tous le texte **original** — un hook cassé ne vous coûte jamais la dictée, et le segment en échec n'est jamais relancé : un script qui a expiré ne réussira pas à une nouvelle tentative, donc le segment suivant relance simplement le hook. La borne de délai est `text_hook_timeout_s` — les secondes accordées par segment validé, 30 par défaut ; une valeur qui n'est pas un nombre positif garde la valeur par défaut, car la borne ne disparaît jamais (un hook bloqué ne doit jamais bloquer l'injection). Ce que l'enfant voit : le texte sur stdin, plus une liste d'autorisation d'environnement minimale et documentée — `PATH`, `HOME`, `LANG`, toute variable de locale `LC_*` et les propres remplacements `DICTATE_TEXT_HOOK*` du hook ; le reste de l'environnement de l'application reste à l'application. Il n'est pas lancé via un shell, donc aucun profil de shell ne s'applique ; utilisez des chemins absolus pour tout ce que le script appelle lui-même.

```mermaid
sequenceDiagram
    participant A as App
    participant H as Votre script
    A->>H: lance l'enfant, le segment sur stdin
    alt à temps et sortie 0
        H-->>A: texte réécrit sur stdout
    else délai dépassé, sortie non nulle, trop volumineux, indécodable ou vide
        A->>A: injecte le texte original à la place
    end
```

Deux garde-fous s'appliquent. Le chemin est validé à la configuration : il doit exister et porter le bit exécutable, sinon `tays` émet un avertissement au début de session (l'avertissement nomme la clé, jamais le chemin — les chemins peuvent être privés). Et le **mode strictement hors ligne refuse le hook** (la décision #456) : le comportement réseau d'un script utilisateur est invérifiable, donc en mode strict le hook n'est jamais exécuté et le texte original est tapé. Désactiver le mode strictement hors ligne est votre choix explicite — l'application ne livre non plus aucun service cloud dans les deux cas.

Le hook voit votre texte de dictée : c'est tout l'objet, et c'est pourquoi la déclaration compte. Il s'exécute hors du processus de dictée, comme processus enfant éphémère — la même forme que l'assistant de restauration du presse-papiers — et la porte de lancement se ferme sous clé : en mode strict, la garde est déjà installée et le hook est refusé avant même de pouvoir être lancé. Rien n'est journalisé en dehors des faits : types d'exceptions, codes de sortie et comptages — jamais le texte dicté, la sortie du script ni le chemin configuré. Voir la [confidentialité](privacy.md#hook-texte-utilisateur) pour la déclaration complète.
