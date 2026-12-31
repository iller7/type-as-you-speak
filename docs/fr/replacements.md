---
lang: fr
title: "Substitutions"
parent: Traitement du texte
nav_order: 2
translated_from: replacements.md
---

# Substitutions

Les hotwords orientent la reconnaissance — transcrire correctement un terme — tandis que `replacements` rectifie le texte après coup : chaque occurrence d'une phrase est écrite comme vous le préférez (orthographe, formulations préférées, jargon, noms). La table est purement locale et indépendante du moteur (comme le nettoyage, elle agit sur le texte validé), et une table vide est désactivée — aucun commutateur séparé n'est nécessaire. Chaque entrée est une substitution `de => vers` : dans la liste inline `replacements` ou dans `replacements_file`, le premier « => » sépare, les commentaires `#` et les lignes vides sont ignorés, et les lignes malformées sont sautées avec un comptage, jamais leur contenu. Par exemple, `teh => the` transforme « I saw teh cat » en « I saw the cat ». Une droite vide supprime la phrase.

La correspondance est conservatrice : insensible à la casse (la casse du texte dicte est peu fiable), basée sur les limites de mots — le même motif que les remplissages, donc « doc » ne correspond jamais à « doctor » — et la source la plus longue s'applique en premier. La sortie d'une substitution n'est jamais re-substituée : une cible contenant la source d'une autre règle (« Node.js » contenant « js ») reste telle qu'écrite. La fenêtre de paramètres expose les mêmes options dans **Corrections**.

Le pipeline texte complet, dans l'ordre : gardes (recollage des mots césurés, capitalisation, queues d'hallucination) → règles de nettoyage → substitutions → commandes vocales → hook texte → commit. Remplacements par exécution : `DICTATE_REPLACEMENTS`, `DICTATE_REPLACEMENTS_FILE`. Le remplacement par exécution `DICTATE_REPLACEMENTS` reprend le format du fichier « une substitution par ligne » (entrées séparées par des sauts de ligne) — une phrase contenant une virgule reste donc entière. Les substitutions ne changent rien à la journalisation : le journal de session reste limité aux comptages de caractères, et un segment vidé complètement par les substitutions n'est journalisé que comme fait.
