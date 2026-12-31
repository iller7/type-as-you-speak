---
lang: fr
title: "Mesures de performance sous Linux"
parent: Preuves de tests
nav_order: 2
translated_from: evidence-linux-bench.md
---

# Mesures de performance sous Linux

Le job Python 3.14 réutilise le modèle vérifié lors de la CI complète hebdomadaire ou manuelle. Pour activer les mesures sur une PR avec validation complète, utilisez une branche commençant par `test/benchmark-`. Les autres PR et les publications ignorent cette étape. Le résumé indique la médiane, le minimum et le maximum de trois processus distincts par scénario. Les durées ne sont soumises à aucun seuil. Une transcription hors tolérance, l’absence de texte validé ou un changement de moteur invalident la mesure.

Sous Linux, installez les dépendances graphiques avec `make setup`, installez libseccomp et préparez le modèle comme indiqué plus haut — ajoutez `--model-name small.en` pour préparer le modèle par défaut de l’application au lieu de tiny.en. Réservez `--device cuda` aux mesures distinctes sur GPU.

```sh
uv run --locked --extra gui python tests/recognition/benchmark.py --model PATH_TO_MODEL_DIRECTORY
```

- La durée de la CLI couvre un nouveau processus `status --json`. Le démarrage va de l’import du moteur à la première demande audio, chargement et préchauffage compris. Il exclut la vérification des fichiers et la préparation du microphone.
- Le délai de première validation va du début de la lecture en temps réel au premier texte accepté en mémoire. Les cycles suivent la même horloge audio que le test de précision. Le débit divise la durée audio par le temps écoulé hors attentes audio. Le pic de mémoire résidente couvre tout le processus de reconnaissance, outils de test compris.
- Au repos, la mesure couvre cinq secondes après préchauffage de l’icône Qt hors écran. Les réveils correspondent aux signaux de la boucle Qt. Le temps processeur couvre le processus de l’icône. Comparez des machines, moteurs et révisions similaires. La latence du compositeur, du microphone et du clavier exige des essais sur un vrai bureau.
- La mesure de capture va du dépôt d’un bloc synthétique complet dans le tampon au retour du lecteur. Elle compare la notification par condition à une interrogation toutes les 10 ms pour huit délais d’arrivée (2 à 9 ms). Elle chronomètre aussi le calcul du niveau sur 480 échantillons et l’assemblage de 26 blocs de 4 800 échantillons dans un tableau neuf ou réutilisé. Ces mesures excluent les écritures du fichier de niveau et l’inférence.

Les processus imposent le mode hors ligne strict, isolent la configuration et l’état et écartent les journaux et le texte reconnu. Le résumé indique les mesures, les ressources et les métadonnées publiques de l’environnement et de l’enregistrement.

### Comparer les délais de Whisper

```sh
uv run --locked --extra gui python tests/recognition/benchmark.py --model PATH_TO_MODEL_DIRECTORY --compare-whisper
```

Cette comparaison facultative remplace la mesure habituelle pour les PR avec validation complète dont la branche commence par `test/benchmark-whisper-`. La CI hebdomadaire conserve la mesure historique. Les deux profils utilisent le même modèle épinglé — tiny.en par défaut —, deux threads CPU, des blocs de 300 ms et la même horloge audio. **Fixed** reprend les réglages du test de précision. **Shipped** lit les délais de l’application dans une configuration isolée, applique le minimum de Whisper et vérifie la valeur effective auprès de la CLI. Le modèle par défaut de l’application est small.en ; passez `--model-name small.en` pour exécuter la même comparaison sur le modèle livré.

La comparaison alterne l’ordre des profils sur trois paires par enregistrement. Elle utilise les quatre enregistrements vérifiés, dont le montage avec pause, et une copie du premier extrait avec une hausse linéaire du gain de 10 % à 100 % sur les 600 premières millisecondes. La première validation inclut le silence initial. **First at EOF** compte les essais où le premier texte apparaît seulement lors de la validation finale. Comparez les médianes pour chaque enregistrement.

Chaque colonne d’erreur donne le maximum sur trois essais. Les taux d’erreur par mot et par caractère utilisent la normalisation existante. L’alignement à distance minimale distingue les suppressions et les insertions des substitutions. Une répétition est une insertion identique à une séquence immédiatement voisine. Ces différences textuelles ne permettent pas de déterminer si la capture ou la reconnaissance a omis un mot. Elles sont indicatives. Les tests de précision conservent leurs seuils.

### Mesurer la réutilisation du modèle

Sous Linux, exécutez `uv run --locked --extra gui python tests/recognition/benchmark.py --model PATH_TO_MODEL_DIRECTORY --compare-reuse`. Pour les PR avec validation complète dont la branche commence par `test/benchmark-reuse-`, cette comparaison remplace la mesure habituelle. Chacun des trois processus hors ligne lit deux fois le même enregistrement vérifié avec les délais de l’application et le modèle épinglé (tiny.en par défaut). Les deux sessions doivent respecter les seuils de précision du mode continu. Chacune utilise son propre état temporaire et son propre lecteur audio simulé.

Le démarrage à froid inclut l’import du moteur, le chargement du modèle et le préchauffage. À chaud, le processus réutilise le modèle et les bibliothèques en mémoire. Le délai avant le premier texte inclut le démarrage et la lecture en temps réel. Le gain est calculé par paire. Après une seconde de repos, le processus indique sa mémoire résidente totale et sa croissance depuis la mesure précédant l’import du moteur. Pour CUDA, ajoutez `--device cuda` sur une machine où `nvidia-smi` indique le PID du processus et sa mémoire.

La mesure exclut le lancement de la CLI, la préparation du microphone et les communications entre processus. Elle estime le gain potentiel d’un processus persistant. L’application se ferme toujours après chaque session.
