---
lang: fr
title: "Cycle de vie du téléchargement de modèle"
parent: Preuves de tests
nav_order: 7
translated_from: evidence-download-lifecycle.md
---

# Cycle de vie du téléchargement de modèle

Les tests ordinaires utilisent des instantanés temporaires et des fichiers de modèle synthétiques pour rejeter les caches incomplets, vides, en JSON corrompu ou avec liens cassés ; les téléchargements publics doivent supprimer les identifiants implicites, tandis que les dépôts personnalisés conservent l'authentification Hub configurée. Les vrais tests de sous-processus Qt sollicitent l'annulation, le timeout, l'échec de lancement, la fermeture de fenêtre et la journalisation limitée aux métadonnées sans accéder à un micro ni télécharger de modèle. La suite opt-in d'audio enregistré réutilise son modèle épinglé pour solliciter la validation CPU locale seule sous la même vérification réseau natif ; elle n'ajoute aucun téléchargement de modèle supplémentaire.

L'issue #27 consigne les vérifications d'intégration explicites de modèle public pour la reprise de cache partiel, le rejet de poids corrompus et la réparation forcée, la gestion de disque plein dans un tmpfs borné, les dépôts indisponibles, et le CPU/VAD/inférence mis en cache avec la garde du processus Linux plus le réseau du conteneur désactivé. Ces vérifications ne certifient pas le comportement réel de saisie bureau/GPU ni l'accès au compte de dépôt privé. La présence d'un cache est distincte du chargement réussi d'un modèle et de la vérification cryptographique de chaque fichier local.
