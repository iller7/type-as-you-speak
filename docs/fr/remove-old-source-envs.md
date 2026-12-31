---
lang: fr
title: "Supprimer les anciens environnements source"
parent: Installer depuis les sources
nav_order: 7
translated_from: remove-old-source-envs.md
---

# Supprimer les anciens environnements source

Les environnements source vivent sous `${TAYS_HOME:-~/.local/share/type-as-you-speak}/environments`. Arrêtez la dictation, fermez le monitor et quittez la barre système. Depuis le checkout, utilisez le même `TAYS_HOME` que l'installation d'origine. Le nettoyage fonctionne hors ligne sans uv.

```bash
./install.sh --prune          # prévisualisation seulement
./install.sh --prune --apply  # revérifier et supprimer définitivement les environnements admissibles
```

L'installeur conserve les environnements actif et de retour en arrière et exige que les deux liens soient valides. Terminez d'abord toute mise à jour ou tout retour en arrière interrompu. Le nettoyage ignore les sessions d'application en cours, les répertoires montés, les installations héritées et les instantanés créés avant que l'installeur ne commence à les marquer. Il laisse la configuration et le cache de modèles standard intacts.

Gardez vos fichiers personnels hors des répertoires d'environnement. Le nettoyage supprime le répertoire admissible entier, y compris les fichiers que vous avez ajoutés. Fermez d'abord tout shell ou autre outil utilisant ces environnements, car seules les commandes de l'application tiennent le verrou de nettoyage.
