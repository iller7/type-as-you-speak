---
lang: fr
title: "CI"
parent: Développement
nav_order: 5
translated_from: ci.md
---

# Comment fonctionne la CI

Les vérifications de PR valident une modification proposée ; le publieur de tag qualifie le commit de publication exact. La CI application/paquets complète ne se relance pas sur les push de master ; les modifications de toolchain pertinentes ont un rafraîchissement distinct, cache seul. Cette scission des événements suit [#166](https://github.com/iller7/type-as-you-speak/issues/166) ; les issues plus anciennes qui mentionnent une matrice master complète sont antérieures à cette décision.

{% include page-outline.md %}

## Workflows et matrice des déclencheurs

Les fichiers sous [`.github/workflows/`](https://github.com/iller7/type-as-you-speak/tree/master/.github/workflows) définissent ces points d'entrée :

| Workflow | Déclenché par | Travail |
| --- | --- | --- |
| `ci.yml` | Pull requests ; déclenchement manuel ; lundi 06:23 UTC | Sélection de la validation, appel des vérifications/paquets partagés et de la doc, puis application du gate agrégé `passed` |
| `checks.yml` | `workflow_call` réutilisable depuis CI ou publish | Vérifications qualité, matrice optionnelle complète Ubuntu/Python 3.11–3.14, vérifications de reconnaissance/réseau, roue installée, gate agrégé interne |
| `packages.yml` | Appels réutilisables depuis la CI complète, publish ou le rafraîchissement de toolchain | Les PR ne planifient que Ubuntu 26.04, Fedora 45 et Arch. Les builds planifiés, manuels et de publication qualifient les quatre profils DEB. Les rafraîchissements de cache de master ne préparent que les toolchains. |
| `toolchain-cache.yml` | Push pertinent ou lancement manuel sur master | Sélectionne les profils concernés avant de planifier les tâches de cache. Un lancement manuel actualise les cinq profils sans construire ni publier de paquets. |
| `docs-build.yml` | `workflow_call` réutilisable depuis CI ou Pages | Génère les références, construit le site Jekyll verrouillé, vérifie les liens rendus et l'intégrité des locales, envoie optionnellement un artefact Pages |
| `codeql.yml` | PR visant master ; push sur master ; déclenchement manuel ; lundi 05:15 UTC | Analyses Python et Actions séparées |
| `release-please.yml` | Push sur master ; déclenchement manuel | Met à jour la PR de publication ou crée son tag/son brouillon après le merge de publication autorisé |
| `publish.yml` | Push de tags `v*` ; déclenchement manuel sur ce même tag | Vérifie l'identité de la source, exécute les vérifications/paquets complets et la qualification SRPM Copr au moment de la publication, assemble les assets, atteste, publie, vérifie les téléchargements publics |
| `pages.yml` | Chemins master pertinents ; déclenchement manuel sur master ; achèvement réussi d'un publish du même dépôt | Construit le master frais de confiance et déploie GitHub Pages |
| `labels.yml` | `pull_request_target` ouvert, synchronisé, rouvert ou modifié ; déclenchement manuel avec un numéro de PR | Les métadonnées de labels selon le type de branche et les chemins modifiés ; ne fait jamais le checkout ni l'exécution du code de PR |
| `pull-request.yml` | `pull_request` ouvert, synchronisé, rouvert ou modifié | Valide le titre Conventional Commit. Pour les contributions d'auteur humain, vérifie aussi le modèle, les références d'issue et le nom de branche. S'exécute en lecture seule sans le checkout du code de PR. |

Release Please peut pousser un commit et modifier la même PR en même temps. Chaque vérification des métadonnées sur une branche `release-please--` du dépôt peut se terminer indépendamment. Pour les autres PR, une nouvelle vérification annule la précédente. Modifier uniquement le titre ou la description ne lance pas la compilation des paquets.

Les workflows réutilisables n'ont aucun déclencheur push ou planifié indépendant. La CI manuelle déclenche par défaut la validation complète. Le choix `granite`, `parakeet` ou `cohere` pour `validation` lance la [sonde CPU correspondante](test-evidence.md#sondes-cpu-granite-parakeet-et-cohere) seule, dans un groupe de concurrence séparé. Avant toute récupération du code, la publication manuelle vérifie que le tag sélectionné correspond à la référence du workflow. Chaque job utilise directement le commit de l’événement. Le job source vérifie le tag distant et les versions des paquets avant la compilation. Voir [Publications](releases.md).

`labels.yml` dépend d'une politique explicite du dépôt : depuis le 2 décembre 2026, [GitHub bloque `pull_request_target` par défaut dans les dépôts publics](https://github.blog/changelog/2026-12-02-github-actions-will-block-pull-request-target-by-default-in-affected-public-repo/), et attribuer des labels aux pull requests depuis des forks nécessite cet événement (un jeton `pull_request` est en lecture seule).

Une politique Actions active autorise `pull_request_target` et `workflow_dispatch` pour `.github/workflows/labels.yml` (Settings → Actions → Policies). Le workflow reste limité aux métadonnées et ne fait jamais le checkout ni l'exécution du code de pull request. Si les exécutions de labels se mettent à échouer avec `startup_failure` et sans journaux, vérifiez que la politique existe toujours.

Sur les runners Ubuntu 24.04, `scripts/ci-apt.sh` utilise uniquement le fichier `ubuntu.sources` de l’image pour actualiser les index et installer les paquets. APT vérifie les signatures et réessaie jusqu’à trois fois en cas d’erreur de téléchargement temporaire. Un échec de mise à jour des index arrête le job. Seuls les tests manuels des environnements de bureau tolèrent les paquets indisponibles. Les conteneurs gèrent leurs propres sources.

## Sélection des modifications et gates de merge

**Validation des PR : le travail sélectionné doit réussir avant que la porte agrégée ne passe**

```mermaid
flowchart TD
    PR["Pull request"] --> CLASSIFY["Classer les changements<br/>scripts/ci-policy.py valide les identités événement/fusion,<br/>puis sélectionne indépendamment le travail applicatif<br/>et la validation du site"]
    CLASSIFY --> APP{"Sélection applicative"}
    CLASSIFY --> DOC{"Sélection documentation"}

    APP -->|"docs statiques connues seulement"| REDUCED["travail réduit"]
    APP -->|"autres changements ou incertains"| FULL["travail complet"]

    REDUCED --> PARALLEL
    FULL --> PARALLEL["exécuter les vérifications sélectionnées en parallèle<br/>vérifications qualité / sécurité / distribution"]
    FULL -->|"en mode complet"| MATRIX["matrice Python / reconnaissance<br/>qualification native DEB / RPM / Arch"]
    MATRIX --> PARALLEL

    DOC -->|"sources du site ou entrées générées modifiées"| SITE["générer les références,<br/>construire Jekyll et vérifier les liens"]
    DOC -->|"sélection incertaine"| SITE
    DOC -->|"changements sans rapport"| SKIP["ignorer"]

    PARALLEL --> GATE["porte passed requise<br/>rejeter le travail sélectionné échoué, annulé<br/>ou ignoré de façon inattendue"]
    SITE --> GATE
    class APP,DOC decision
```

CodeQL s'exécute séparément et est également requis pour la fusion. La CI hebdomadaire/manuelle exécute le travail complet ; les tags de release utilisent le flux de publication séparé.

[`scripts/ci-policy.py`](https://github.com/iller7/type-as-you-speak/blob/master/scripts/ci-policy.py) inspecte le merge de la PR et ses identités base/tête fournies par l'événement, y compris les deux côtés des renommages. Une modification reconnue comme documentation statique seule omet la matrice de plateformes/reconnaissance Python et les jobs de paquets natifs. Le lint qualité/sécurité, les régressions de politique et les vérifications des métadonnées de distribution s'exécutent quand même ; la validation du site suit le flag d'input docs distinct. Les chemins inconnus, les modifications de fichiers exécutables ou de symlinks, les métadonnées invalides et les erreurs de sélection déclenchent la validation complète. La décision de sélection de [#13](https://github.com/iller7/type-as-you-speak/issues/13) est délibérément conservatrice.

Le build du site attend la sélection des modifications et s'exécute quand changent les sources du site ou les inputs générés : `docs/`, les sources des paquets d'application, les inputs de configuration/icônes livrés, les scripts de documentation ou les workflows docs/Pages. Des modifications sans rapport peuvent ne pas le déclencher. Le flag `docs` est indépendant de `full` : une modification de documentation racine seule peut omettre à la fois le travail plus lourd et le build du site, tandis qu'une modification de source d'application sélectionne les deux. Les exécutions manuelles par défaut, les exécutions planifiées et la sélection ambiguë exécutent les deux par prudence.

La matrice DEB sélectionne les cibles avant que GitHub n'alloue des runners. [Les profils DEB](https://github.com/iller7/type-as-you-speak/blob/master/packaging/containers/deb-profiles.json) fournissent les images épinglées et les noms d'affichage partagés par le build et le résumé de paquets. Les rapports de build par cible expirent après un jour.

Le gate interne `checks / passed` requiert la qualité et la matrice de tests sélectionnée. Le gate externe `passed` requiert la sélection, les vérifications partagées et exactement les résultats docs/paquets sélectionnés. Un job sélectionné qui échoue, est annulé ou saute de façon inattendue fait échouer le gate. Les appels de publication laissent `full_tests` à sa valeur par défaut `true`. Voir le [périmètre de validation](testing.md) et la [matrice native](testing.md) pour les environnements et les limites des preuves.

Le dépôt requiert `passed` et CodeQL avant le merge. Une analyse manquante/en cours et les seuils d'alerte CodeQL configurés peuvent bloquer un merge même si un autre workflow est vert. Vérifiez l'onglet Checks de la PR et Security → Code scanning. Un push direct ou contournant sur master ne reçoit pas automatiquement la CI application complète ; déclenchez `ci.yml` manuellement quand cette validation est nécessaire.

## Pourquoi les actions utilisent des SHA de commit

La décision de [#176](https://github.com/iller7/type-as-you-speak/issues/176) est de conserver des épinglages complets de SHA de commit avec un commentaire de version lisible. Un tag déplacé ou compromis ne peut pas changer silencieusement le code de l'action sélectionnée. Les workflows réutilisables relatifs du même dépôt restent liés au commit de l'appelant. Gardez à jour le SHA et son commentaire de version lors de la mise à niveau d'une action externe ; [les recommandations de sécurité de GitHub](https://docs.github.com/en/actions/reference/security/secure-use#using-third-party-actions) expliquent la justification de l'épinglage immuable.

Dependabot est configuré pour des mises à jour hebdomadaires de uv, GitHub Actions, Docker et Bundler avec un cooldown de sept jours ; les mises à jour compatibles de Python et Actions/Bundler ont des groupes. Dependabot prend en charge la mise à jour à la fois du SHA épinglé et de son commentaire de version adjacent, comme [GitHub le documente](https://github.blog/changelog/2022-10-31-dependabot-now-updates-comments-in-github-actions-workflows-referencing-action-versions/). Révisez les modifications générées et leurs vérifications plutôt que de remplacer les épinglages par des tags flottants. Les mises à niveau de runtime doivent aussi requalifier la [limite de cache](caching.md).

## Identifiants, sorties et diagnostic

Les workflows ont par défaut un accès contents en lecture seule et désactivent les identifiants de checkout persistés. Les jobs individuels demandent les permissions supplémentaires dont ils ont besoin : écritures d'événements de sécurité pour CodeQL, contents/attestations/OIDC pour le publieur, ou déploiement Pages/OIDC. L'automatisation de publication utilise un jeton d'App restreint au dépôt ; l'exécution de PR n'a pas accès à son secret d'environnement. Pages reconstruit master et ne déploie pas d'artefacts de PR non fiables.

Les jobs de paquets de PR qualifient les paquets sans envoyer de gros artefacts binaires. Les artefacts de paquets manuels/de tag expirent après un jour ; les distributions de publication Python utilisent sept jours, et les artefacts Pages un jour. [#14](https://github.com/iller7/type-as-you-speak/issues/14) documente la décision de stockage. Les caches de build sont distincts de ces artefacts ; voir [Cache](caching.md).

Commencez par le job en échec plutôt que de relancer des jobs sans rapport :

```sh
gh pr checks PR_NUMBER --repo iller7/type-as-you-speak
gh run view RUN_ID --repo iller7/type-as-you-speak --log-failed
```

Résolvez les outils manquants, les téléchargements indisponibles ou les problèmes d'identifiants sans affaiblir le gate. Signalez séparément les lacunes réelles de bureau/GPU. Pour les relances de publication, utilisez la [procédure de récupération de publication](releases.md) ; une publication immuable déjà publiée nécessite un traitement différent de la CI de PR en échec.