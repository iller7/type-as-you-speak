---
lang: fr
title: "Configuration des contributeurs"
parent: Développement
nav_order: 1
translated_from: contributor-setup.md
---

# Configuration des contributeurs

Utilisez un checkout éditable pour développer l'application. Le `install.sh` destiné aux utilisateurs crée une installation verrouillée, non éditable, avec activation progressive et retour arrière ; mettre à jour par pull son checkout source ne met pas à jour cette copie installée. Lancé depuis un clone, `install.sh` installe les sources de ce checkout ; la voie en une étape `curl` installe quant à elle la dernière release publiée — [Installer depuis les sources](install-source.md) compare les voies. Voir [installation](install.md) et [issue #18](https://github.com/iller7/type-as-you-speak/issues/18) pour ce flux séparé.

{% include page-outline.md %}

## Outils et machines supportées

Développez avec Python 3.14 et uv 0.9 ou ultérieur — la CI épingle une version spécifique et actuelle de uv pour la reproductibilité, donc un uv local différent mais récent convient. Les environnements standard basés sur des roues supportent Python 3.11–3.14. Les paquets Fedora 45 utilisent Python 3.15 avec l'ONNX Runtime natif de la distro ; cette exception ne rend pas supporté un `uv sync` Python 3.15 normal. Le fichier de verrouillage épingle les dépendances Python résolues et les outils de build.

Installez Git et Make, ainsi que `actionlint` et ShellCheck pour `make check`. La CI épingle actionlint 1.7.12 ; les commandes de lint utilisent aussi Ruff, mypy et Zizmor du groupe de développement verrouillé. Les builds de paquets natifs nécessitent Docker avec Buildx et une exécution Linux x86-64. 

Les builds de documentation nécessitent séparément Ruby et Bundler sur le `PATH` — les épingles reproductibles sont Ruby 3.3.14 (`docs/.ruby-version`) et Bundler 4.1.1 (`docs/Gemfile.lock`), et le job CI de documentation installe le même Ruby avec `ruby/setup-ruby`. `tays setup` depuis ce dépôt vérifie l'outil de documentation et propose une installation consentie des paquets de la distribution (chaque commande est affichée d'abord ; refuser ne change rien) — la même offre que les correctifs de saisie et de GPU. `.ruby-version` consigne l'épingle, mais tous les gestionnaires de versions ne la lisent pas automatiquement — confirmez la version sélectionnée avec `ruby --version` avant de construire.

Le développement et la vérification ciblent Linux. La dictation bureau dépend des facilités audio, de saisie et d'isolation des processus de Linux ; des vérifications portables peuvent réussir ailleurs avec des skips Linux uniquement, mais cela n'établit pas de support bureau sur d'autres systèmes d'exploitation. macOS et Windows sont hors périmètre avant la v1 ; voir la [matrice des plateformes](testing.md).

## Créer l'environnement de développement

```sh
git clone https://github.com/iller7/type-as-you-speak.git
cd type-as-you-speak
uv sync --locked --python 3.14 --extra gui
uv run --locked tays --help
uv run --locked tays --version
```

`make setup` exécute `uv sync --locked --extra gui` avec l'interpréteur sélectionné. 

Si le venv porte déjà la famille runtime GPU cu12 verrouillée — installée par `tays setup --fix-gpu` ou une synchronisation `--extra cuda` explicite — `make setup` la détecte et synchronise aussi avec `--extra cuda`, pour qu'une synchronisation ultérieure ne retire jamais un runtime déjà installé (#855). La même détection préserve aussi une chaîne de moteur installée : si le venv porte la chaîne de moteur ajoutée par une installation antérieure par une voie produit (le bouton **Install system tools** de l'interface ou une synchronisation extra explicite), `make setup` la détecte et synchronise avec l'extra de moteur correspondant, pour qu'une synchronisation ultérieure ne retire jamais un moteur déjà installé (#859). Si la chaîne est absente ou partiellement installée, rien ne change — la voie d'installation du produit est relancée. Si la famille runtime est absente ou partiellement installée, la commande reste exactement la synchronisation légère d'avant : la détection n'installe rien de nouveau, et une famille partielle n'est jamais préservée — le correctif consenti est relancé pour réinstaller et re-prouver la famille complète. 

uv installe le projet en mode éditable et inclut le groupe de dépendances `dev` par défaut ; l'extra `gui` ajoute PySide6 et le support d'édition TOML. Aucun compte LLM cloud ni audio privé n'est requis. 

Exécutez ensuite `uv run --locked tays setup` une fois : `make setup` ne synchronise que l'environnement, et la seconde étape est celle qui diagnostique les outils système et écrit les entrées bureau (démarrage du plateau et entrée du menu d'applications) pour ce dépôt, plus l'addon de panneau du bureau détecté (applet KDE ou extension GNOME ; `--no-addons` s'en dispense). Il détecte aussi le GPU : sur une machine avec une carte NVIDIA mais sans runtime CUDA, il propose le correctif consenti — chaque commande est affichée avant de s'exécuter et rien n'est installé avant votre accord ; refusez et la dictation continue sur le CPU. Dans un dépôt source, il vérifie aussi l'outil de build de documentation (Ruby et Bundler pour `make docs`) et propose la même installation consentie lorsqu'ils manquent. `tays doctor` indique sur quel appareil tournera une session et pourquoi. 

`uv run --locked tays setup` écrit aussi le lanceur stable `~/.local/bin/tays` pointant vers le venv de ce dépôt — le même chemin que `./install.sh` écrit — de sorte que `tays` fonctionne ensuite et que l'addon de panneau et la touche de raccourci se résolvent par son intermédiaire. Utilisez `uv run --locked tays …` pour garantir ce dépôt quand une autre installation est présente.

Utilisez `uv run --locked` pour que les commandes s'exécutent contre ce checkout plutôt que contre un `tays` installé séparément. Gardez `uv.lock` commité. Un rafraîchissement de dépendances délibéré utilise `uv lock --upgrade`, suivi de tests appropriés, d'audits de dépendances et de vérifications de paquets ; ne modifiez pas le fichier de verrouillage à la main.

## Exécuter l'application sur Linux

Suivez les [exigences système](install-source.md) pour ffmpeg, `pactl`, un accès de saisie ydotool/client-daemon compatible, les outils de presse-papiers, les notifications et libseccomp. `tays setup` diagnostique les outils et crée une configuration d'exemple ; avec votre accord, il peut installer les paquets système manquants (pile de saisie, runtime GPU, outil de documentation), mais il n'accorde pas les permissions d'appareil.

```sh
uv run --locked tays setup
uv run --locked tays download
uv run --locked tays start
```

La commande de téléchargement récupère le modèle sélectionné par votre configuration — `small.en` par défaut, le même modèle que `tays setup` signale comme manquant —, accède délibérément au service public de modèles et valide le modèle local. Aucun remplacement d'environnement n'est nécessaire : le traitement strictement hors ligne et le choix automatique du périphérique sont déjà les valeurs par défaut de la configuration ; ne passez un nom de modèle à `tays download` que pour récupérer un modèle supplémentaire sans changer la sélection. 

La commande de démarrage capture ensuite votre micro et tape dans la fenêtre active : utilisez un éditeur de texte jetable et des phrases de test synthétiques. Arrêtez avec Ctrl+C. Le traitement strictement hors ligne reste activé ; gardez-le activé pendant le développement du chemin de dictation. Voir [Confidentialité et sécurité](privacy.md) pour la garde du processus et [configuration](configuration.md) pour la précédence des remplacements et l'emplacement des fichiers.

Pour inspecter l'interface des paramètres, exécutez `uv run --locked tays gui` (un alias qui ouvre la fenêtre Monitor sur l'onglet Settings). Utilisez les tests GUI pour les vérifications automatisées ; ne laissez pas les tests ordinaires capturer un micro ni envoyer de la saisie au bureau. 

L'environnement de développement ne fournit pas les bibliothèques d'exécution CUDA : une machine avec un GPU NVIDIA démarre donc la dictation sur CPU (int8) — le premier chargement lent est ce repli, pas un blocage. L'offre de `tays setup` ci-dessus est la voie produit ; l'alternative sans surveillance est un seul `uv sync --locked --extra gui --extra cuda`, après quoi `tays` s'exécute comme documenté ci-dessus. La validation matérielle réelle est décrite dans [reconnaissance GPU explicite](test-evidence.md).

## Choisir les vérifications pour le changement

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

## Exécuter la suite de tests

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

## Construire et prévisualiser la documentation

Depuis la racine du dépôt, avec l'outil de documentation disponible sur le `PATH` (`tays setup` le vérifie et propose de l'installer) :

```sh
make docs
make docs-serve
```

`make docs` génère l'aide CLI, les valeurs par défaut de configuration et les assets publics depuis la source, installe le bundle Ruby verrouillé, construit Jekyll avec un front matter strict et vérifie les liens locaux/fragments/ressources rendus. La première installation du bundle Ruby nécessite un accès réseau. La génération de documentation nécessite Python 3.11+ mais aucune dépendance ML, aucun téléchargement de modèle ni identifiant GitHub. `make docs-serve` démarre une prévisualisation incrémentale à `http://127.0.0.1:4000/type-as-you-speak/` ; arrêtez-la avec Ctrl+C et exécutez `make docs` à nouveau pour la vérification de liens.

Modifiez le Markdown sous `docs/`. Réglez `parent: Developing` et un `nav_order` unique pour un guide développeur. Les fichiers générés `_site/`, `_includes/generated/`, `_data/build.json` et `assets/generated/` sont ignorés : modifiez leurs entrées sources plutôt que de commiter des copies générées. Le générateur de référence utilise localement l'URL de la dernière release ; la CI fournit les métadonnées de release publiques. Le site utilise Jekyll 4.4.1 et Just the Docs 0.12.0, sans polices distantes ni analytics de site ([#19](https://github.com/iller7/type-as-you-speak/issues/19), [#31](https://github.com/iller7/type-as-you-speak/issues/31)).

## Proposer un changement

Lisez [CONTRIBUTING.md](https://github.com/iller7/type-as-you-speak/blob/master/CONTRIBUTING.md) et [AGENTS.md](https://github.com/iller7/type-as-you-speak/blob/master/AGENTS.md). Utilisez une branche liée à une issue telle que `docs/developer-setup` ou `fix/session-readiness` ; les préfixes de branche pilotent les libellés. Décrivez les tests, les lacunes restantes, la compatibilité, la confidentialité et le retour arrière dans le modèle de PR. Listez les liens partiels (`Part of #123`) avant les lignes de fermeture (`Closes #456`), un par ligne. Gardez la prose avec un retour à la ligne naturel dans la source, y compris les messages de commit et de squash.

Le mainteneur autorise séparément les merges et les releases. Utilisez un titre de PR Conventional Commit et un squash-merge après le passage des vérifications requises ; ne contournez pas les protections ni ne vous auto-approuvez. Voir [Publications](releases.md) pour ce qu'un merge publie et ne publie pas.