---
lang: fr
title: "Traitement du texte"
parent: Configuration
nav_order: 1
translated_from: text-processing.md
has_children: true
has_toc: false
---

# Traitement du texte

Comment un segment validé est rangé, réécrit et livré — nettoyage, substitutions, commandes vocales, hook texte, remplacement et copie en fin de session, et recours au presse-papiers.

```mermaid
flowchart TD
    S["Segment validé"] --> G["Gardes : recollage des césures, capitalisation, queues d'hallucination"]
    G --> C["Règles de nettoyage"]
    C --> R["Substitutions"]
    R --> V["Commandes vocales"]
    V --> H["Hook texte"]
    H --> O{"Injection ?"}
    O -- "oui" --> T["Frappe au curseur"]
    O -- "non" --> F["Repli presse-papiers"]
```

Le comportement de chaque étape, une page chacune :

- [Nettoyage du texte](text-cleanup.md) — la passe sans modèle qui évite les mots de remplissage et résout les autocomrections évidentes avant la frappe.
- [Substitutions](replacements.md) — la liste de => qui réécrit mots et phrases, en inline ou dans un fichier.
- [Commandes vocales](voice-commands.md) — le correspondeur opt-in qui transforme des phrases parlées en actions au lieu de texte.
- [Hook texte](text-hook.md) — le contrat stdin/stdout qui confie un segment confirmé à votre propre programme.
- [Remplacement en fin de session](replace-at-end.md) — remplacer le texte tapé par la version finale nettoyée à la fin de la session.
- [Copie en fin de session](copy-on-end.md) — copier le texte final dans le presse-papiers à la fin de la session.
- [Recours au presse-papiers](clipboard-fallback.md) — ce qui arrive à votre presse-papiers quand la frappe échoue : sauvegarde, repli collage, restauration.

<!-- Redirect stubs: the fragments below moved to the child pages
listed above; the anchors keep older links resolving to this page. -->
<a id="nettoyage-du-texte"></a>
<a id="substitutions"></a>
<a id="commandes-vocales"></a>
<a id="hook-texte"></a>
<a id="remplacement-en-fin-de-session"></a>
<a id="copie-en-fin-de-session"></a>
<a id="recours-au-presse-papiers"></a>
