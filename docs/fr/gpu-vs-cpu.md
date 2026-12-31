---
lang: fr
title: "GPU vs CPU"
parent: Moteurs et périphériques
nav_order: 3
translated_from: gpu-vs-cpu.md
---

# GPU vs CPU

- **`device = "auto"`** (par défaut) : essaie le GPU avec le plus gros modèle qu'il peut contenir, puis retombe sur le CPU. Bon choix par défaut si d'autres applications (ex. un LLM) réservent une partie de la VRAM. Un repli vers le CPU arrive comme une notification bureau par session nommant la raison classée et pointant vers `tays doctor` — jamais un changement silencieux.
- **`device = "cuda"`** : force le GPU et échoue clairement si aucun n'est utilisable — pas de repli silencieux sur un CPU lent. Quand la bibliothèque d'exécution CUDA manque, le démarrage est refusé avant le début de la session, avec l'indice de correction (voir le [guide de dépannage](troubleshooting.md#runtime-gpu)).
- **`device = "rocm"`** : force le GPU AMD. Nécessite une build CTranslate2 avec support ROCm — la roue pip standard est CUDA/CPU uniquement ; voir le [guide de dépannage](troubleshooting.md#runtime-gpu) et les [preuves de tests](test-evidence.md).
- **`device = "cpu"`** : toujours le CPU (int8). Fonctionne sur n'importe quelle machine, juste plus lentement.

Choisissez un `model_name` plus petit (ex. `small.en`) pour réduire le coût GPU/CPU par tour et augmenter le taux de transcription, au prix d'une légère perte de précision. Si la précision souffre — par exemple un premier mot ou un mot en bordure de phrase ressort toujours mauvais — un modèle plus grand est la solution habituelle sur un GPU ; voir le [guide de dépannage](troubleshooting.md).

`tays doctor` indique sur quel appareil tournera une session et pourquoi ; le [guide de dépannage](troubleshooting.md#runtime-gpu) couvre une session CPU sur une machine à GPU et le correctif d'exécution consenti.
