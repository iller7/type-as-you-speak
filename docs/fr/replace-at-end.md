---
lang: fr
title: "Remplacement en fin de session"
parent: Traitement du texte
nav_order: 5
translated_from: replace-at-end.md
---

# Remplacement en fin de session

Les mots sont tapés au fil de votre parole. Quand la dictée se termine, l'application peut remplacer silencieusement le texte dicté par la version finale — celle avec la ponctuation et le nettoyage appliqués. Aucune fenêtre ne s'ouvre et aucune étape supplémentaire n'est ajoutée : le remplacement se fait là où se trouve votre curseur, et le texte déjà présent dans le document n'est jamais touché — seul le segment tapé par cette session est remplacé.

```mermaid
flowchart TD
    E["La dictée se termine"] --> M{"Texte tapé == version finale ?"}
    M -- "oui" --> N["Rien ne se passe"]
    M -- "non" --> S["Sélectionne la portion enregistrée, relit le champ"]
    S --> L{"La sélection a-t-elle atterri où prévu ?"}
    L -- "non" --> K["Rien ne change ; le texte final reste dans le panneau"]
    L -- "oui" --> T["Tape le texte final, confirme par relecture"]
```

L'application enregistre exactement ce qu'elle a tapé et le compare à la transcription finale. Quand les deux correspondent — le cas courant — rien ne se passe. Quand ils diffèrent, elle sélectionne le segment enregistré, relit le champ, et ne tape le texte final que si la sélection a atterri là où elle était attendue ; une relecture après la frappe confirme le résultat. Si la vérification ne peut pas s'exécuter — le champ n'est pas lisible, le segment est absent ou ambigu, ou l'application cible n'expose pas son texte à l'interface d'accessibilité du bureau (AT-SPI) — rien ne change et le texte final reste dans le panneau de capture, avec une notification.

Le mécanisme est une sélection vérifiée plus des frappe simple, via l'interface d'accessibilité du bureau sur un socket Unix local : ni réseau, ni presse-papiers sur ce chemin, et le même comportement sur Wayland et X11 — aucun outil réservé à X11 n'est nécessaire. Les applications qui gardent leur texte privé de l'interface d'accessibilité conservent les mots tels que tapés. Commutateur : `replace_at_end` (activé par défaut), visible dans la fenêtre de paramètres sous **Typing** (When dictation ends). Remplacement par exécution : `DICTATE_REPLACE_AT_END`.
