---
lang: fr
title: "Reconnaissance GPU explicite"
parent: Preuves de tests
nav_order: 4
translated_from: evidence-gpu.md
---

# Reconnaissance GPU explicite

La validation matérielle utilise la même suite d'enregistrements vérifiée par hash, les mêmes profils de bruit, le même cas de silence et les mêmes seuils d'exactitude que la ligne de base CPU. Exécutez-la manuellement sur une machine Linux avec un GPU supporté et un backend installé compatible ; la CI hébergée standard continue d'exécuter les tests CPU. Cela ne nécessite pas de runner GitHub self-hosted ni n'expose une machine personnelle aux jobs PR publics.

Préparez le modèle public une fois, puis sélectionnez explicitement le GPU :

```sh
uv run --locked python scripts/prepare-test-model.py --output PATH_TO_MODEL_DIRECTORY
uv run --locked pytest -m recognition tests/recognition/test_recognition.py --recognition-model PATH_TO_MODEL_DIRECTORY --recognition-device cuda -q -s
```

Le test demande une inférence float16 et vérifie l'appareil réel et le type de calcul du modèle CTranslate2 chargé avant la reconnaissance. Un matériel non supporté, des bibliothèques GPU manquantes, un repli CPU/précision ou toute tentative de charger un modèle de repli de session fait échouer l'exécution ; aucun n'est traité comme un skip ni comme une réussite GPU. Sans `--recognition-device cuda`, le défaut existant reste CPU int8. Un modèle CPU int8 peut rapporter son type résolu comme `int8_float32`.

Pour NVIDIA, consultez les [prérequis GPU de faster-whisper](https://github.com/SYSTRAN/faster-whisper#gpu) et le [guide matériel épinglé de CTranslate2 4.9.1](https://github.com/OpenNMT/CTranslate2/blob/v4.9.1/docs/hardware_support.md). Une carte graphique détectée ou une commande `nvidia-smi` réussie à elles seules ne prouvent pas que l'inférence fonctionne. Aucun pilote GPU, roue alternative ou bibliothèque système n'est installé par la commande de reconnaissance.

L'accélération AMD reste expérimentale et non vérifiée pour cette application. Elle nécessite un build CTranslate2 séparé avec support ROCm ; la roue CUDA/CPU PyPI normale n'établit pas le support AMD. L'amont expose à la fois NVIDIA CUDA et AMD HIP via `device="cuda"`, donc la chaîne de l'appareil rapportée ne peut pas identifier le fournisseur du GPU. Validez séparément l'origine/la version de tout build alternatif, et consignez le matériel réel avec les résultats ; ne traitez pas une réussite CPU en environnement verrouillé ordinaire comme une preuve ROCm. Voir le [support backend amont](https://github.com/OpenNMT/CTranslate2/blob/v4.9.1/docs/hardware_support.md). L'accélération GPU Apple est hors de la sélection d'appareil actuelle de cette application ; la CI hébergée actuelle exécute Ubuntu x86-64, pas Apple Silicon.

La sortie JSON consigne le backend/la précision réels, la famille d'OS, l'architecture, les versions de Python et de la bibliothèque d'inférence, la révision du modèle épinglée, les WER/CER et le temps d'inférence écoulé. Elle ne contient aucun nom d'hôte, numéro de série de GPU, audio personnel ni transcription dictée. Pour consigner une exécution matérielle, joignez ces métriques de fixture publique avec le commit testé, la distro/version, le modèle de GPU, les versions de pilote/runtime, l'origine du paquet backend et le canal d'installation ; consignez aussi les échecs. [#8](https://github.com/iller7/type-as-you-speak/issues/8) a collecté les premières de ces exécutions (CPU et NVIDIA, voie sources/environnement verrouillé) et est fermé — ses commentaires portent les preuves. Les résultats AMD et GPU empaquetés restent en attente jusqu'à ce qu'ils soient exécutés sur leur matériel respectif ; aucune validation matérielle n'est inférée des tests unitaires.

Ce harnais de reconnaissance contrôle les frontières capture/input/notification et bloque les connexions réseau Python. Il ne certifie pas la capture micro, la saisie bureau, l'application stricte du noyau Linux sur les pilotes GPU, la récupération GPU en cas de dépassement de mémoire ni les charges de travail GPU concurrentes. Ceux-ci nécessitent des exécutions séparées sur matériel cible : l'intégration bureau est suivie dans [#7](https://github.com/iller7/type-as-you-speak/issues/7), la confidentialité du mode local dans [#45](https://github.com/iller7/type-as-you-speak/issues/45), et les vérifications de pilotes GPU, de dépassement de mémoire et de contention restent des lacunes non mesurées au-delà des exécutions consignées de [#8](https://github.com/iller7/type-as-you-speak/issues/8), qui est fermé. N'ajoutez pas un seuil de vitesse GPU strict depuis une ligne de base CPU seule.
