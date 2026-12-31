---
lang: fr
title: "Hook texte utilisateur"
parent: Confidentialité et sécurité
nav_order: 4
translated_from: user-text-hook.md
---

# Hook texte utilisateur

Le hook texte facultatif (`text_hook`, désactivé par défaut) est la seule fonctionnalité qui confie délibérément votre texte de dictée à un programme de votre choix : le hook est votre propre exécutable, et réécrire le texte est son métier. Ce que l'application garantit autour de lui :

- **Processus enfant séparé, hors du processus de dictée restreint.** Le hook s'exécute comme un enfant éphémère du processus de dictée — la même forme que l'assistant de restauration du presse-papiers — et la porte de lancement se ferme sous clé avant son exécution : en mode strict, la garde est installée au début de session et le hook est refusé à la place (bullet suivant). Le texte de dictée ne voyage que sur le pipe stdin de l'enfant : jamais dans les arguments, jamais comme variable d'environnement, jamais dans un fichier. La réponse revient sur stdout. Ce que l'enfant hérite : une liste d'autorisation d'environnement minimale et documentée — `PATH`, `HOME`, `LANG`, toute variable de locale `LC_*` et les propres remplacements `DICTATE_TEXT_HOOK*` du hook ; le reste de l'environnement de l'application reste à l'application. Il n'est pas lancé via un shell, donc aucun profil de shell ne s'applique ; utilisez des chemins absolus pour tout ce que le script appelle lui-même.
- **Refusé en mode strictement hors ligne** (la décision #456). Le comportement réseau d'un script utilisateur est invérifiable, donc le mode strict n'exécute jamais le hook : le texte original est tapé à la place. Désactiver le mode strictement hors ligne est un choix explicite de l'utilisateur — et cela n'ajoute aucun service cloud : l'application n'en livre aucun. Le code du hook est une frontière de confiance que l'application ne peut pas contrôler ; c'est précisément pourquoi il est refusé là où l'accès réseau est nié.
- **Jamais au prix de votre dictée.** Un dépassement de délai, une sortie non nulle, une réponse trop volumineuse ou indécodable, ou une réponse vide injectent le texte original, et un segment en dépassement de délai n'est jamais relancé. La borne de délai est configurable (`text_hook_timeout_s`, 30 par défaut) ; une valeur qui n'est pas un nombre positif garde la valeur par défaut, car la borne ne disparaît jamais. Le chemin est validé à la configuration (existe + bit exécutable), et un avertissement nomme la clé — jamais le chemin.
- **Des faits seuls dans les journaux.** Types d'exceptions, codes de sortie et comptages — jamais le texte dicté, la sortie du hook ni le chemin configuré. Les tests de régression verrouillent ce contrat, y compris le refus en mode strictement hors ligne.
