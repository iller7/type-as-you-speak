---
lang: fr
title: "Exécuter la suite de tests"
parent: Configuration des contributeurs
nav_order: 5
translated_from: setup-tests.md
---

# Exécuter la suite de tests

```sh
uv sync --locked --extra gui
uv run --locked pytest
```

Une exécution complète de la suite laisse plusieurs gigaoctets de scratch sous `/tmp` : les tests d'installation depuis les sources construisent de vrais environnements virtuels, et le test individuel le plus lourd en construit trois. pytest garde par défaut les répertoires scratch des trois dernières exécutions (`tmp_path_retention_count`), donc les exécutions répétées multiplient l'empreinte. Sur les machines où `/tmp` est un petit tmpfs basé sur la RAM, celui-ci peut remplir le système de fichiers et faire échouer des tests non liés avec `No space left on device` — un artefact de pression disque, pas un défaut de code. 

Supprimez `/tmp/pytest-of-<user>` entre les exécutions, ou passez `--basetemp` pointant vers un répertoire sur disque (pytest supprime ce répertoire quand il existe, ne le pointez donc pas vers quoi que ce soit de précieux).

`make test` et le job hébergé Python 3.14 appliquent le plancher de couverture de branches dans `pyproject.toml`. Gardez le plancher en dessous ou au niveau des résultats reproductibles entre les environnements de développement supportés et augmentez-le quand la couverture s'améliore. Python 3.11 à 3.13 exécutent les mêmes tests sans mesurer la couverture et installent une roue construite directement à partir du dépôt. Python 3.14 installe une roue construite à partir de l’archive source.

Le job Python 3.14 génère le résumé de couverture — le chiffre global et le verdict du plancher — directement depuis son propre rapport JSON ; le détail par module se trouve dans l'artefact HTML (#775). GitHub conserve les rapports JSON et HTML de Python 3.14 pendant sept jours. Pour inspecter le même résumé localement, exécutez `uv run --locked pytest --cov=type_as_you_speak --cov-report=json` puis `uv run --locked python scripts/coverage-summary.py coverage.json`.

Utilisez `make check` pour les vérifications locales complètes de code/workflow. Aucun compte LLM cloud local n'est requis.

`make check` exécute aussi le vérificateur hors ligne des notices supplémentaires (`scripts/check-third-party-notices.py`), qui rejette les textes de licence amont manquants, corrompus ou dérivés de version, ainsi que les hashes du manifeste, sans rien télécharger. Les vérifications de paquets natifs vérifient aussi le hash du modèle Silero VAD groupé. Les vérifications de distribution comparent les déclarations de licence et les octets des notices dans les deux archives Python avec le checkout. Voir le [README des notices](https://github.com/iller7/type-as-you-speak/tree/master/packaging/third-party-notices) pour la disposition du manifeste et la revue de mise à niveau.

Les tests sollicitent le vrai code de configuration et de session. Les frontières de décodeur, de source audio, d'horloge, de notification et de commande OS sont contrôlées là où une exécution réelle téléchargerait des modèles, exigerait du matériel ou enverrait de la saisie au bureau. Les tableaux d'échantillons synthétiques testent le flux de contrôle, pas l'exactitude de la parole. Les tests rapides ne doivent pas utiliser de micro, lancer d'outils de saisie, télécharger de modèles ni consommer de l'audio privé. Les nouvelles fixtures d'inférence nécessitent une provenance vérifiée, des réglages de modèle épinglés et des tolérances d'exactitude/latence documentées.

Exécutez `uv run --locked pytest tests/gui tests/privacy --cov=type_as_you_speak --cov-report=term-missing --cov-fail-under=0` pour un rapport de couverture ciblé. Les tests offscreen des Paramètres utilisent des fichiers temporaires, une détection GPU simulée et des substituts aux boîtes de dialogue natives, au presse-papiers et aux éditeurs externes. Ils sollicitent la récupération après erreurs de lecture, la sélection de modèle, l'annulation et le traitement des journaux de téléchargement. Les tests Save injectent des échecs sur chaque fichier, vérifient la restauration octet par octet et vérifient ce que rapporte la boîte de dialogue quand la récupération ou le nettoyage échoue aussi. Seule la suite complète applique le plancher de couverture du projet.
