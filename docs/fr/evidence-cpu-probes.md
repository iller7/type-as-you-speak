---
lang: fr
title: "Sondes CPU Granite, Parakeet et Cohere"
parent: Preuves de tests
nav_order: 3
translated_from: evidence-cpu-probes.md
---

# Sondes CPU Granite, Parakeet et Cohere

Choisissez **Actions → ci → Run workflow** et réglez `validation` sur `parakeet`, `granite` ou `cohere`. Utilisez l’une de ces commandes sur une branche vérifiée.

```sh
gh workflow run ci.yml --ref master -f validation=parakeet
gh workflow run ci.yml --ref master -f validation=granite
gh workflow run ci.yml --ref master -f validation=cohere
```

Utilisez ceci après avoir modifié Parakeet, Granite, Cohere, torch, torchaudio, transformers ou le client Hub. Le runner Ubuntu utilise un interpréteur Python non virtuel avec l'application sur un chemin d'import privé, comme les lanceurs natifs. Il exécute la commande CPU depuis les Paramètres avec des contraintes exportées depuis `uv.lock` et vérifie où les trois outils se sont chargés. Les tests smoke DEB et RPM réguliers vérifient la commande contre le paquet installé sans télécharger les roues optionnelles. La préparation télécharge uniquement les six fichiers épinglés de [NVIDIA Parakeet TDT 0.6B v3](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3/tree/541d1f99c6b0c3cd0b11a95167540bb8edefd82b) ou de [Granite Speech 470m](https://huggingface.co/ibm-granite/granite-speech-5.0-470m-turboctc/tree/b8e0718e5b6d70b2e079add8a07c7689c95b89f1), et les onze fichiers épinglés de [Cohere Transcribe 2 Nano](https://huggingface.co/CohereLabs/cohere-transcribe-2.0-nano/tree/d99838e261282b5198596c33d7a106ca66230ff0) (son sous-dossier `alignment_tokenizer/` compris), dans un stockage temporaire et vérifie les hashes SHA-256. Utilisez un répertoire par modèle quand vous exécutez le script de préparation localement.

La sonde Linux applique la garde réseau avant de charger le modèle. Elle vérifie les quatre enregistrements publics contre leurs limites d'erreurs de mots et de caractères existantes, vérifie que le silence ne produit aucune sortie et attend une erreur exploitable pour un modèle non mis en cache. Après avoir détecté les sockets de contrôle d’un thread et d’un processus enfant, le traceur vérifie l'inférence et 15 secondes d'inactivité. Le résumé du job inclut les versions, les durées, les taux d’erreur, le pic de mémoire résidente et l’espace disque temporaire. Aucun enregistrement, transcription, poids ou cache de dépendances n'est téléversé.

La sonde est manuelle et indépendante des gates PR et de release standards. Elle couvre la reconnaissance CPU via le chemin de validation de session. L'accélération GPU et la saisie bureau en direct nécessitent des tests séparés.

### Relevé de mesures Cohere

Premières mesures de Cohere Transcribe 2 Nano, prises le 27/12/2026 sur un hôte 16 cœurs avec une RTX 5090 32 Go, torch 2.15.0 / transformers 5.27.1 / torchaudio 2.11.1, via le chemin moteur réel (pas un appel nu au modèle) :

- CPU float32 : quatre enregistrements publics, WER 0,000 / 0,000 / 0,083 / 0,050, chaque entrée dans sa limite existante ; RTF 0,05–0,09 ; construction 1,9 s ; pic de RSS ~4 Go sur le clip le plus long, ~3,4 Go au repos. Les horodatages de mots tombent en fin d'énoncé (±0,15 s), jamais étirés sur tout le clip ; un clip silencieux de 20 s ne valide 0 mot.
- GPU bfloat16 : WER 0,000 sur l'enregistrement long avec des horodatages identiques au CPU ; 939 Mio de VRAM allouée ; 20 s de silence → 0 mot.
- Un clip de 51,6 s est découpé aux points calmes puis réassemblé avec 116 mots et des horodatages corrects — aucun plantage de l'aligneur. L'échec d'avant correctif que ceci garde : l'`AutoProcessor` de transformers 5.27.1 retombe silencieusement sur le tokenizer racine quand `alignment_tokenizer/` n'a pas de `config.json` (aucun des deux dépôts officiels n'en fournit), ce qui charge le mauvais vocabulaire — les horodatages s'étirent sur tout le clip et l'aligneur plante sur l'audio multi-morceaux. L'adaptateur charge explicitement le tokenizer du sous-dossier et échoue de façon sûre avec une erreur claire s'il manque.
- Lacune : la sonde CI n'exerce que nano. Le poids 2B (`cohere_model = "2.0"`) est livré mais sans sonde CI ; sa première preuve matériel exige une exécution manuelle `validation=cohere` plus un téléchargement local du 2B.
