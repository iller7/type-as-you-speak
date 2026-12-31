---
lang: fr
title: "Contrôles de télémétrie"
parent: Confidentialité et sécurité
nav_order: 6
translated_from: telemetry-controls.md
---

# Contrôles de télémétrie

L'application les applique avant les imports d'inférence, y compris dans les enfants de setup/téléchargement de modèle et l'outil public de préparation des modèles de test :

| Dépendance | Contrôle et périmètre examiné |
| --- | --- |
| ONNX Runtime (1.32 verrouillée ; Fedora natif 1.26) | `ORT_DISABLE_TELEMETRY=1` avant l'import, plus l'opt-out d'événements de l'API avant la construction du modèle/de la VAD. Le réglage précoce empêche l'initialisation de 1DS ; l'API couvre en plus les événements hérités Windows. |
| Hugging Face Hub 1.16.1 | `HF_HUB_DISABLE_TELEMETRY=1` et `DO_NOT_TRACK=1` ; ceux-ci suppriment son composant de télémétrie sans désactiver les téléchargements explicites de modèles. |
| Téléchargeur hf-xet natif 1.8.0 | L'opt-out du Hub s'applique aussi ; `HF_XET_TELEMETRY_ENABLED=0` est défini explicitement. |
| HTTPX/httpcore/anyio et la prise en charge HTTP/TLS | Utilisés pour les transferts Hub explicites, pas une intégration d'analytique séparée. Les requêtes de téléchargement dévoilent toujours des métadonnées de connexion ; désactiver la télémétrie ne rend pas les téléchargements anonymes. |
| faster-whisper, CTranslate2, tokenizers, NumPy et PyAV (installations Python) | La dictation en direct transmet les échantillons directement au modèle. L'assistant fichier DEB et RPM envoie l'audio local au FFmpeg système par un pipe, restreint les protocoles d'entrée aux pipes et désactive les rapports FFmpeg. |
| PySide6 Essentials / Qt | L'application n'intègre ni Qt Insight, ni un téléverseur de plantages, ni un SDK d'analytique. Les téléchargements de modèles de la GUI ont la même politique de télémétrie. Les liens de documentation demandés par l'utilisateur s'ouvrent dans votre navigateur, qui a ses propres réglages de confidentialité. |

Ces opt-outs priment sur les valeurs héritées activant la télémétrie et restent appliqués quand le mode strict est désactivé. L'aide et la version de la CLI ne chargent pas les bibliothèques d'inférence. Importer l'application dans un processus qui a déjà initialisé des dépendances ne peut pas annuler l'activité antérieure ; utilisez le point d'entrée `tays` normal dans un processus frais. Voir la [documentation de confidentialité d'ONNX](https://github.com/microsoft/onnxruntime/blob/main/docs/Privacy.md), les [contrôles du Hub](https://huggingface.co/docs/huggingface_hub/package_reference/environment_variables#hfhubdisabletelemetry) et la [télémétrie Xet](https://huggingface.co/docs/hub/main/en/xet/telemetry).
