---
lang: fr
title: "Confidentialité et sécurité"
nav_order: 8
translated_from: privacy.md
has_children: true
has_toc: false
---

# Confidentialité et accès réseau

Ce guide décrit le checkout source actuel. Téléchargez les binaires depuis [la dernière version publiée](https://github.com/iller7/type-as-you-speak/releases/latest) ; les modifications de source non publiées peuvent différer. L'acceptation bureau/GPU reste en cours.

Ce que chaque surface fait de votre texte, de votre audio et de la machine, une page chacune :

- [Dictation strictement hors ligne](strict-offline.md) — la règle par défaut : aucun chemin réseau pour la dictée, et la garde de processus qui l'impose.
- [Historique de transcription](transcript-history.md) — l'historique local qui vous appartient, et comment le désactiver.
- [Recours au presse-papiers](privacy-clipboard-fallback.md) — ce que le recours au presse-papiers préserve et restaure.
- [Hook texte utilisateur](user-text-hook.md) — la seule fonctionnalité qui confie volontairement votre texte à votre propre programme.
- [Lecture vocale](speech-readback.md) — la lecture vocale optionnelle du dernier segment délivré.
- [Contrôles de télémétrie](telemetry-controls.md) — les contrôles imposés avant les imports d'inférence.
- [Vérification et diagnostics](verification-diagnostics.md) — comment les promesses de confidentialité sont vérifiées : sondes strace et actifs épinglés.
- [Site de documentation](documentation-website.md) — l'empreinte du site de doc lui-même : ni cookies, ni analyse.

<!-- Redirect stubs: the fragments below moved to the child pages
listed above; the anchors keep older links resolving to this page. -->
<a id="dictation-strictement-hors-ligne"></a>
<a id="historique-de-transcription"></a>
<a id="recours-au-presse-papiers"></a>
<a id="hook-texte-utilisateur"></a>
<a id="lecture-vocale"></a>
