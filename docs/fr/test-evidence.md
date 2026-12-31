---
lang: fr
title: "Preuves de tests"
parent: Développement
nav_order: 4
translated_from: test-evidence.md
has_children: true
has_toc: false
---

# Preuves de tests

Les mesures et régressions derrière les affirmations de couverture de [Tests et plateformes](testing.md) : lignes de base CPU, sondes, vérifications matérielles et preuves de cycle de vie.

Chaque piste de preuves, une page chacune :

- [Ligne de base de reconnaissance CPU réelle](evidence-cpu-baseline.md) — la ligne de base tiny.en épinglée que la matrice CPU exécute et vérifie.
- [Mesures de performance sous Linux](evidence-linux-bench.md) — le benchmark de performance hebdomadaire et comment y souscrire.
- [Sondes CPU Granite, Parakeet et Cohere](evidence-cpu-probes.md) — les sondes de validation parakeet / granite / cohere.
- [Reconnaissance GPU explicite](evidence-gpu.md) — la suite d'enregistrements vérifiée par hachage sur du matériel GPU réel.
- [Fedora 45 et Python 3.15](evidence-fedora315.md) — la construction de la matrice Fedora 45 / Python 3.15.
- [Diagnostics de la sonde de confidentialité](evidence-privacy-probe.md) — ce que la sonde réseau natif expose, et ce qu'elle garde privé.
- [Cycle de vie du téléchargement de modèle](evidence-download-lifecycle.md) — les tests du cycle de vie de téléchargement : modèles corrompus, vides et incomplets.
- [Régressions du cycle de vie bureau](evidence-desktop-lifecycle.md) — les régressions du cycle de vie bureau hors écran.

<!-- Redirect stubs: the fragments below moved to the child pages
listed above; the anchors keep older links resolving to this page. -->
<a id="sondes-cpu-granite-parakeet-et-cohere"></a>
