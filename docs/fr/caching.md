---
lang: fr
title: "Cache"
parent: Développement
nav_order: 8
translated_from: caching.md
---

# Cache de la CI

La CI met en cache les inputs téléchargés et les toolchains de paquets, tout en gardant à jour les builds de source, les tests et la qualification des paquets installés. [`packages.yml`](https://github.com/iller7/type-as-you-speak/blob/master/.github/workflows/packages.yml) et les étapes de conteneur définissent la limite de cache native. [#178](https://github.com/iller7/type-as-you-speak/issues/178) documente le passage des couches intermédiaires complètes aux toolchains, puis aux écrivains master partagés dans [PR #171](https://github.com/iller7/type-as-you-speak/pull/171).

{% include page-outline.md %}

## Caches et artefacts distincts

| Mécanisme | Données réutilisées | Portée et durée de vie |
| --- | --- | --- |
| `setup-uv` avec `enable-cache: true` | les inputs de dépendances/build de uv pour les jobs qualité/tests partagés | géré par l'action setup épinglée ; `uv sync --locked` sélectionne quand même l'environnement |
| `ruby/setup-ruby` avec `bundler-cache: true` | l'installation verrouillée des gems de documentation | le répertoire de travail `docs/` et son Gemfile/lockfile |
| Docker `type=gha` | l'étape système/toolchain dédiée DEB/RPM | `tays-toolchain-v1-<distro>` par profil, selon l'accès aux branches GitHub et l'éviction |
| Montages de cache BuildKit APT | les archives téléchargées et les listes de paquets | montages verrouillés distincts, indexés par image/architecture, sur le builder ; ce ne sont pas des bases de données de paquets installés |
| Artefacts Actions | des binaires/SBOM qualifiés ou une sortie de site déployable | envois explicites et règles de rétention, distincts du stockage de cache |

Le job d'assemblage de publication Python désactive le cache uv. Les environnements uv natifs, les arbres de source, les sorties d'audit/test, les systèmes de qualification installés et les sorties de paquets ne sont pas exportés vers le cache de toolchain distant. Arch n'a aucun export `type=gha` dans le workflow actuel. Aucun modèle d'inférence ni aucune parole d'utilisateur ne doit se trouver dans ces caches.

## Limite de toolchain native

Les cinq profils DEB/RPM partagent des toolchains master de confiance sous `tays-toolchain-v1-<distro>`. La cible `toolchain` contient les paquets système et les outils de build, y compris un petit environnement `/tools` pour uv.

Les environnements d'application, la source, les tests, les audits, les fichiers de modèle, les systèmes de qualification installés et les sorties de paquets restent au-delà de cette cible. Docker n'exporte que la toolchain avec `mode=max` et un délai de dix minutes — la chaîne complète, pour que les restaurations ne manquent jamais une couche intermédiaire inchangée ; les envois d'artefacts d'enregistrements de build restent désactivés.

**Toolchains partagées : master de confiance écrit, les PR et les releases lisent**

```mermaid
flowchart LR
    subgraph WRITE["Écritures sur master de confiance"]
        PUSH["Push sur master<br/>actualisent les profils concernés"]
        WEEKLY["La CI hebdomadaire et les actualisations manuelles<br/>du cache reconstruisent les cinq profils"]
    end

    CACHE[("Cache partagé<br/>chaîne de compilation complète, mode=max<br/>les environnements applicatifs et les résultats des tests<br/>restent hors du cache")]

    subgraph READ["Build de PR ou de release"]
        RESTORE["Restaurer les couches master correspondantes"]
        BUILD["Construire la source courante ; exécuter des tests,<br/>audits et vérifications d'installation/mise à jour frais.<br/>Pas d'export de cache Docker."]
        RESTORE --> BUILD
    end

    PUSH --> CACHE
    WEEKLY --> CACHE
    CACHE --> RESTORE
    CACHE -.->|"cache manquant"| REBUILD["Reconstruire les outils requis"]
    REBUILD --> BUILD
```

Un cache manquant reconstruit les outils requis. Un rafraîchissement limité aux toolchains ne qualifie pas l'application ; Arch reste hors de ce cache.

| Événement | Comportement du cache | Qualification |
| --- | --- | --- |
| Pull request | Restaure les couches master correspondantes ; aucun export de cache Docker | Construit la source actuelle et exécute les tests de paquets sélectionnés, les audits et les vérifications d'installation/mise à niveau |
| Tag de publication | Restaure les couches master correspondantes ; aucun export de cache Docker | Qualifie la source de publication exacte et produit les assets de paquets |
| Push pertinent sur master | Reconstruit et exporte uniquement les profils concernés | Les changements limités aux vérifications après la construction des outils ne déclenchent aucune reconstruction |
| CI complète hebdomadaire sur master | Force des toolchains frais et les exporte avant les builds d'application | Qualification complète actuelle application/paquets, y compris Arch |
| Actualisation manuelle du cache sur master | Reconstruit les cinq profils | Aucune validation de l’application ni publication de paquets |
| CI complète manuelle sur master | Restaure/construit et exporte les toolchains ; ne force pas une reconstruction simplement parce qu'elle est manuelle | Qualification complète application/paquets |

Seuls les événements `push`, `schedule` et `workflow_dispatch` sur `refs/heads/master` peuvent exporter. Les PR et les tags sont des lecteurs. Un nom de scope ne contourne pas les règles d'accès aux branches de GitHub ; garder l'écrivain sur master permet aux PR sœurs de restaurer le cache de la branche par défaut au lieu de créer des exports de PR isolés.

Les builds de paquets s'exécutent comme des étapes `docker buildx build` simples, et buildx ignore silencieusement un import de cache `type=gha` sauf si le jeton et l'URL du service de cache sont dans son environnement ; GitHub n'injecte ces variables d'exécution que dans les actions qui les déclarent, donc chaque job de build les expose d'abord avec une étape [`crazy-max/ghaction-github-runtime`](https://github.com/crazy-max/ghaction-github-runtime) épinglée.

## Rafraîchissement et invalidation

[`toolchain-cache.yml`](https://github.com/iller7/type-as-you-speak/blob/master/.github/workflows/toolchain-cache.yml) compare le début et la fin de chaque push pertinent sur master. Une mise à jour d’image DEB ne concerne que son profil. Une modification avant `FROM toolchain AS build` actualise les profils du Dockerfile concerné. Le fichier spec de Fedora ne concerne que Fedora. Les changements limités aux étapes suivantes ne modifient pas le cache.

Les cinq profils sont actualisés si un workflow de cache, le script de sélection ou `.dockerignore` change, si la comparaison est incertaine ou si vous lancez une actualisation manuelle. Chaque distribution a sa propre file d’attente. La CI complète du lundi reconstruit toujours les cinq profils avec les mises à jour système signées.

Modifier la source ou `uv.lock` reconstruit/résout l'application contre ses inputs actuels sans exiger de rafraîchissement de toolchain. Une erreur de cache, un input de couche modifié ou une éviction reconstruit les outils nécessaires. La copie de source se produit après `FROM toolchain AS build`, donc de nouveaux builders hébergés ne peuvent pas restaurer d'anciens résultats de test/audit/installation d'application depuis le cache distant. Un rafraîchissement de cache qui passe est une preuve de préparation de toolchain, pas une qualification d'application ni une publication.

Pour une reconstruction manuelle, sélectionnez `toolchain-cache.yml` sur master :

```sh
gh workflow run toolchain-cache.yml --ref master --repo iller7/type-as-you-speak
```

## Lire le résumé des paquets

Le tableau **Toolchain cache** distingue les étapes explicitement marquées `CACHED` par BuildKit de celles qui extraient des couches existantes. Il compte les instructions `RUN` et `COPY` de la chaîne de compilation, hors image de base. **Warm** indique une réutilisation complète, **partial** une réutilisation partielle, **cold** aucune réutilisation et **forced** une reconstruction volontaire. Les journaux incomplets ne sont pas classés. Le pourcentage global **Cached** inclut les étapes de validation.

**Manifest** mesure l’import des métadonnées du cache. **Unpack** couvre la durée totale des étapes qui extraient les couches de la chaîne de compilation. **Setup** couvre les autres opérations chronométrées de cette chaîne. Les jobs qui alimentent le cache affichent **Save** dans leur propre résumé sans envoyer de rapport supplémentaire.

**Job to report** mesure le temps entre la première étape et la fin de la compilation, hors file d’attente, envoi des fichiers et nettoyage. **Output** additionne les tailles non compressées des paquets et des inventaires SBOM, même si les fichiers restent sur le runner lors d’une PR. Les durées des commandes de compilation, de mise à niveau, d’installation propre et de préparation du modèle avec reconnaissance peuvent se chevaucher. Sur Fedora, la mise à niveau et l’installation propre peuvent s’exécuter en parallèle. Les deux vérifications doivent réussir avant que la CI exporte les RPM. Un tiret indique une mesure absente ou sans objet. Comparez la même distribution et le même profil entre les exécutions.

## Comportement vérifié

[La CI finale de PR #171](https://github.com/iller7/type-as-you-speak/actions/runs/46881940426) a restauré les toolchains master sur les six profils, a exécuté une qualification fraîche et n'a exporté aucun cache Docker. Le [rafraîchissement master post-merge](https://github.com/iller7/type-as-you-speak/actions/runs/46884657954) a ensuite réussi les six voies d'écrivain ; les téléchargements de prédécesseurs, la qualification d'application, Arch et les uploads de paquets ont été omis comme prévu. Ces exécutions établissent les voies lecteur/écrivain pour les commits testés, pas une garantie de performance ni une certification bureau/GPU. [#178](https://github.com/iller7/type-as-you-speak/issues/178) conserve les preuves détaillées froid/chaud et de stockage. Les petites tailles d'index retournées par `gh cache list` ne sont pas une mesure de tous les octets de couches BuildKit conservés.

## Les montages APT sont un cache différent

Le Dockerfile DEB utilise des montages `sharing=locked` pour `/var/cache/apt/archives` et `/var/lib/apt/lists`, indexés par image épinglée et architecture. Il conserve des vérifications de métadonnées fraîches et un état séparé et propre des paquets installés. Les octets de paquets candidats locaux ne sont pas remplacés par une archive de même version provenant du cache de téléchargement. [#160](https://github.com/iller7/type-as-you-speak/issues/160) documente les sondes de régression de réutilisation, de dépôt indisponible et de candidat périmé.

Ces montages modifiables vivent sur le builder BuildKit. Un nouveau builder hébergé ne reçoit pas automatiquement leur contenu depuis un export de couche `type=gha`. Le cache de couche externe et les montages de téléchargement APT peuvent donc afficher un comportement de hits différent ; voir [la documentation du backend GHA de Docker](https://docs.docker.com/build/cache/backends/gha/).

## Diagnostiquer un cache lent ou absent

- Comparez les builds lecteurs consécutifs pour le même commit/profil. Vérifiez que les étapes de toolchain restaurées rapportent des hits réels sans erreurs `blob ... not found` ultérieures, et que les tests/audits/vérifications de cycle de vie d'application s'exécutent toujours. Les exécutions de rafraîchissement forcé reconstruisent délibérément les toolchains ; le rafraîchissement toolchain seul omet délibérément la qualification d'application.
- Vérifiez la ref du workflow ainsi que le `scope` visible. GitHub restreint l'accès au cache par branche ; un cache de merge-ref de PR est disponible pour les relances de cette PR, pas automatiquement pour master ni pour les PR sœurs. Un nom de scope ne remplace pas [les restrictions d'accès de GitHub](https://docs.github.com/en/actions/reference/workflows-and-actions/dependency-caching#restrictions-for-accessing-a-cache).
- Lisez les journaux de restauration/export de cache et l'inventaire avec `gh cache list --repo iller7/type-as-you-speak`. Les blobs manquants ou évictés ne peuvent pas être récupérés en ajoutant davantage de hashes de scope. Un nouveau scope de toolchain démarre délibérément à froid.
- Gardez les échecs de cache visibles. Ne sautez pas les tests frais, ne réutilisez pas d'anciens marqueurs de réussite, ne supprimez pas les échecs de téléchargement/d'audit, ni n'élargissez pas les permissions de jeton simplement pour obtenir un hit de cache.

L'action setup Buildx est épinglée à v4.4.1, qui utilise Node.js 24, résolvant l'avertissement d'exécution Node.js 20 suivi dans [#177](https://github.com/iller7/type-as-you-speak/issues/177). Son défaut `docker-container` et son input `driver-opts` restent pris en charge. Toute mise à niveau doit conserver le SHA complet et le commentaire de version lisible, puis requalifier le comportement froid/chaud sans réutiliser les résultats de réussite d'application. Publier un cache de registre ou changer la politique de stockage serait une décision de conception distincte, pas une réparation de documentation.