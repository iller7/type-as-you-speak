---
lang: fr
title: "Outils et machines supportées"
parent: Configuration des contributeurs
nav_order: 1
translated_from: setup-tools.md
---

# Outils et machines supportées

Développez avec Python 3.14 et uv 0.9 ou ultérieur — la CI épingle une version spécifique et actuelle de uv pour la reproductibilité, donc un uv local différent mais récent convient. Les environnements standard basés sur des roues supportent Python 3.11–3.14. Les paquets Fedora 45 utilisent Python 3.15 avec l'ONNX Runtime natif de la distro ; cette exception ne rend pas supporté un `uv sync` Python 3.15 normal. Le fichier de verrouillage épingle les dépendances Python résolues et les outils de build.

Installez Git et Make, ainsi que `actionlint` et ShellCheck pour `make check`. La CI épingle actionlint 1.7.12 ; les commandes de lint utilisent aussi Ruff, mypy et Zizmor du groupe de développement verrouillé. Les builds de paquets natifs nécessitent Docker avec Buildx et une exécution Linux x86-64. 

Les builds de documentation nécessitent séparément Ruby, Bundler et les en-têtes de développement de ruby sur le `PATH` — les gems natifs du build de documentation compilent contre `ruby.h`, les paquets d'exécution seuls ne suffisent donc pas. Les épingles reproductibles sont Ruby 3.3.14 (`docs/.ruby-version`) et Bundler 4.1.1 (`docs/Gemfile.lock`), et le job CI de documentation installe le même Ruby avec `ruby/setup-ruby`. `tays setup` depuis ce dépôt vérifie l'outil de documentation et propose une installation consentie des paquets de la distribution (chaque commande est affichée d'abord ; refuser ne change rien) — la même offre que les correctifs de saisie et de GPU. `.ruby-version` consigne l'épingle, mais tous les gestionnaires de versions ne la lisent pas automatiquement — confirmez la version sélectionnée avec `ruby --version` avant de construire.

Le développement et la vérification ciblent Linux. La dictation bureau dépend des facilités audio, de saisie et d'isolation des processus de Linux ; des vérifications portables peuvent réussir ailleurs avec des skips Linux uniquement, mais cela n'établit pas de support bureau sur d'autres systèmes d'exploitation. macOS et Windows sont hors périmètre avant la v1 ; voir la [matrice des plateformes](testing.md).
