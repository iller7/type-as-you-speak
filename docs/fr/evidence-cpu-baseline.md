---
lang: fr
title: "Ligne de base de reconnaissance CPU réelle"
parent: Preuves de tests
nav_order: 1
translated_from: evidence-cpu-baseline.md
---

# Ligne de base de reconnaissance CPU réelle

Le job de la matrice Python 3.14 télécharge explicitement un modèle tiny.en public épinglé, vérifie chaque hash de fichier de modèle, puis exécute le marqueur de reconnaissance avec un chargement hors ligne et des gardes de sockets Python. La reconnaissance ne s'exécute que sur les jobs Linux — la politique est de tester les OS pour lesquels nous publions des releases — sans téléverser les poids/audio en tant qu'artefacts. Les téléchargements de modèles publics ne nécessitent aucun token ni compte d'inférence cloud.

Exécutez les deux mêmes étapes localement sur Linux, en utilisant un répertoire de modèle accessible en écriture :

```sh
uv run --locked python scripts/prepare-test-model.py --output PATH_TO_MODEL_DIRECTORY
uv run --locked pytest -m recognition tests/recognition/test_recognition.py --recognition-model PATH_TO_MODEL_DIRECTORY -q -s
```

La première commande utilise délibérément le réseau pour obtenir et vérifier les fichiers de modèle. La seconde exige ces fichiers locaux, bloque les connexions réseau Python et les commandes bureau, et n'utilise pas de micro. Les exécutions pytest normales excluent les tests de reconnaissance et ne téléchargent jamais de modèles. Un modèle manquant ou corrompu fait échouer une exécution de reconnaissance explicitement demandée ; il n'est pas silencieusement ignoré.

Le [registre de provenance et seuils des fixtures](https://github.com/iller7/type-as-you-speak/blob/master/tests/fixtures/audio/README.md) consigne chaque transcription de référence, l'attribution CC-BY-4.0, la conversion WAV, l'ID du corpus, les limites WER/CER par entrée et les hashes. La suite couvre trois locuteurs (6930, 121, 260), une énonciation longue de 10,9 s, une pause interne explicite (composite généré : parole + 2 s de silence + parole), deux profils de bruit déterministes au même SNR (gaussien seeded et un profil coloré 1/f), et une relecture en streaming déterministe (l'énonciation longue délivrée en blocs de 0,3 s, avec le temps de session avancé par échantillons consommés afin que la vitesse du décodeur et la surcharge de traçage ne puissent pas changer les fenêtres audio partielles ; bornée par une bande de limite de streaming dédiée parce que les mots se valident sur un contexte partiel croissant). L'horloge de session est contrôlée uniquement dans la relecture en streaming ; le temps d'inférence écoulé et la fenêtre d'inactivité de 15 secondes de la sonde réseau natif utilisent toujours le temps réel. Cette relecture vérifie la correction du streaming, tandis que le pacing micro en direct et la latence matérielle nécessitent du QA bureau. Chaque exécution d'exactitude vérifie le budget de latence (≤ 30× le temps réel — un plafond de catastrophe, pas une cible de vitesse). Les WER/CER normalisent la casse/la ponctuation et la ligne de base autorise l'homophone Concord/Concorde documenté. Le silence ne doit valider aucun texte. Le décodeur et Silero VAD sont réels ; seuls l'input, les notifications et la frontière de source audio sont contrôlés.

Lacunes connues de la suite de reconnaissance : une couverture large des accents non-US (LibriSpeech est principalement en anglais US) et l'inférence GPU (voir ci-dessous). L'isolation réseau au niveau OS est séparée. La garde réseau Python ne remplace pas un pare-feu OS ni un audit de confidentialité complet. La dictation en direct et la suite de reconnaissance utilisent des tableaux float32.

Les tests d'installation DEB et RPM exécutent `scripts/check-native-audio.py`. Il rejette les PyAV et bibliothèques de codecs groupés, puis décode un WAV stéréo synthétique depuis la mémoire et un chemin local avec le FFmpeg système. Il vérifie les échantillons de canaux exacts et le rééchantillonnage mono. [#42](https://github.com/iller7/type-as-you-speak/issues/42) suit le décodage de fichiers avec des dépendances Python non modifiées.
