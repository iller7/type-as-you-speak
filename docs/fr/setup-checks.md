---
lang: fr
title: "Choisir les vérifications pour le changement"
parent: Configuration des contributeurs
nav_order: 4
translated_from: setup-checks.md
---

# Choisir les vérifications pour le changement

| Commande | But |
| --- | --- |
| `uv run --locked pytest tests/core/test_config.py` | Exemple d'exécution de régression ciblée ; choisissez le module de test pour votre changement |
| `uv run --locked pytest` | Suite rapide ; les cas de reconnaissance sont exclus par défaut |
| `uv run --locked mypy` | Vérification incrémentale des types sur les modules vérifiés ; aussi comprise dans `make check` |
| `make check` | Lint Python/workflow/shell, tests rapides, métadonnées de release et cohérence du fichier de verrouillage |
| `make build` | Build de la roue/sdist et validation des métadonnées Twine |
| `uv run --locked python scripts/check-dist.py` | Vérifications smoke du contenu de la distribution et de la roue installée après le build |
| `make audit` | Audit de sécurité de dépendances explicite avec réseau |
| `make package-deb` / `make package-rpm` | Builds de conteneurs natifs ; lisez le guide d'empaquetage pour la qualification complète des prédécesseurs |

La vérification mypy est une progression incrémentale (#435) : la liste des modules vérifiés vit dans `pyproject.toml`, chaque module vérifié doit rester sans erreur, et la liste grandit module par module — un `# type: ignore[code]` ciblé exige sa raison commentée sur la ligne, jamais un ignore global.

Un miroir local optionnel des vérifications de `make lint` est disponible par clone : `uv run --locked pre-commit install` installe les hooks définis dans `.pre-commit-config.yaml`, qui vérifient les changements indexés avec les mêmes outils que `make check` exécute — Ruff, mypy et Zizmor du groupe de développement verrouillé, plus `actionlint` et ShellCheck depuis le `PATH`. Exécutez-les à la demande avec `uv run --locked pre-commit run --all-files` ; `make check` reste la vérification locale complète.

Les hooks réutilisent délibérément l'environnement de développement synchronisé plutôt que des environnements pre-commit isolés, pour que leurs versions ne dérivent pas de `uv.lock` ni des épingles de la CI ; le compromis est le prérequis habituel de `make setup` plus les outils système, partagé avec `make check`.

Une `uv sync` explicite qui n'inclut pas les extras du moteur retire la chaîne de moteur installée précédemment du venv — la synchronisation précise d'uv élimine les paquets hors du lock et des extras demandés. Si la dictation signale ensuite des outils de moteur manquants après une telle synchronisation, réinstallez la chaîne avec `uv sync --locked --extra gui --extra granite` (ou `--extra parakeet` / `--extra cohere`), ou utilisez le bouton **Install system tools** de l'interface.

Utilisez [Tests et plateformes](testing.md) pour ce qui est testé, et [Preuves de tests](test-evidence.md) pour les commandes de reconnaissance avec modèle épinglé, la sonde réseau natif Linux et les lignes de base. Les vérifications de paquets en conteneur couvrent plus que `make check`, mais aucune des deux ne certifie le micro, le focus, les permissions ni le comportement GPU. Les détails d'empaquetage natif vivent dans le [guide d'empaquetage](https://github.com/iller7/type-as-you-speak/blob/master/packaging/README.md).
