---
lang: fr
title: "Frontières du cycle de vie et de la confidentialité"
parent: Architecture
nav_order: 5
translated_from: privacy-boundaries.md
---

# Frontières du cycle de vie et de la confidentialité

`tays start` tient un verrou de session et exécute le moteur au premier plan. `toggle` démarre une session détachée ou arrête la session existante. Le JSON d'état permet à l'interface des paramètres et à l'applet Plasma de signaler la préparation, la disponibilité et l'appareil actif réel. Traitez le verrouillage et le nettoyage comme des contrats de cycle de vie : les tests couvrent l'état périmé, les démarrages répétés et la passation arrêt/démarrage ([#115](https://github.com/iller7/type-as-you-speak/issues/115), [#136](https://github.com/iller7/type-as-you-speak/issues/136)).

La dictation strictement hors ligne applique une restriction réseau Linux irréversible et locale au processus avant l'inférence et les helpers. Les téléchargements de modèles s'exécutent séparément et restent explicites. La télémétrie reste désactivée même quand le mode strict est désactivé. Gardez la parole hors des arguments de commande et des diagnostics ; [#135](https://github.com/iller7/type-as-you-speak/issues/135) consigne le changement d'input-helper via stdin. Le [guide de confidentialité](privacy.md) possède le modèle de sécurité et ses limites.
