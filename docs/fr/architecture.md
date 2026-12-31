---
lang: fr
title: "Architecture"
parent: Développement
nav_order: 2
translated_from: architecture.md
has_children: true
has_toc: false
---

# Comment ça marche

L'application Python utilise Silero VAD et PySide6. Whisper passe par faster-whisper et CTranslate2. Les adaptateurs optionnels Granite Speech, Parakeet et Cohere Transcribe chargent torch et transformers à la demande, en partageant un seul répertoire d'outils. Les installations natives gardent les [roues optionnelles](engine.md#granite-speech) séparées par version de Python. Seuls les workers de moteur ajoutent ce répertoire à leur chemin d'import, devant les site packages ambiants. Les Paramètres vérifient les métadonnées des paquets sans importer torch.

Les décisions des [#21](https://github.com/iller7/type-as-you-speak/issues/21) et [#22](https://github.com/iller7/type-as-you-speak/issues/22) conservent cette pile ; aucune réécriture en Rust, aucune coque Electron et aucun portage Tauri n'est actuellement prévu. L'intégration bureau est spécifique à Linux. Gardez la capture, la saisie, les permissions et les chemins de plateforme explicites quand vous implémentez les portages suivis dans [#106](https://github.com/iller7/type-as-you-speak/issues/106).

Chaque partie de la machine, une page chacune :

- [Points d'entrée Python et processus](entry-points.md) — la disposition src installable, les commandes d'entrée et le processus que chacune lance.
- [Lire et modifier le code source](reading-source.md) — par où commencer la lecture : l'analyseur de la CLI, son gestionnaire, le module ciblé et ses tests.
- [Pipeline de dictation](dictation-pipeline.md) — le chemin d'une session, de l'audio au texte confirmé, et la configuration qui le précède.
- [Trouver le module responsable](responsible-module.md) — la carte du symptôme au module sous `src/type_as_you_speak`.
- [Frontières du cycle de vie et de la confidentialité](privacy-boundaries.md) — le verrou de session, ce qui tourne en détaché et les frontières de confidentialité de chaque processus.
- [Disposition du dépôt](repo-layout.md) — le tableau des répertoires : ce qui vit où dans le dépôt.

<!-- Redirect stubs: the fragments below moved to the child pages
listed above; the anchors keep older links resolving to this page. -->
<a id="lire-et-modifier-le-code-source"></a>
<a id="pipeline-de-dictation"></a>
<a id="trouver-le-module-responsable"></a>
