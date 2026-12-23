---
lang: fr
title: "Publications"
parent: Développement
nav_order: 6
translated_from: releases.md
---

# Flux de publication

Le mainteneur décide quand publier en mergant la PR de publication générée. La CI qualifie la source sélectionnée et publie des assets GitHub Release immuables. Un merge de PR de fonctionnalité seul ne publie pas de version d'application.

{% include page-outline.md %}

## La publication en un coup d'œil

**Deux décisions humaines de fusion séparent une fonctionnalité d'une release immuable**

```mermaid
flowchart LR
    subgraph MERGE["Fusion vers master"]
        direction TB
        F1["PR de fonctionnalité<br/>vérifications,<br/>fusion autorisée"]
        F2["PR de release<br/>versions + notes ;<br/>décision humaine"]
        F1 --> F2
    end
    subgraph DRAFT["Tag et brouillon"]
        direction TB
        F3["Fusion de la PR<br/>→ tag et brouillon<br/>créés"]
        F4["Qualifier la source :<br/>vérifications,<br/>paquets, artefacts"]
        F3 --> F4
    end
    subgraph PUBLISH["Publier et vérifier"]
        direction TB
        F5["Sceller la release :<br/>sommes, signés,<br/>publication"]
        F6["Vérifier les octets ;<br/>Pages reconstruit<br/>master"]
        F5 --> F6
    end
    MERGE --> DRAFT --> PUBLISH
    class F2 decision
```

Une vérification publique échouée laisse la release publiée. Relancez la vérification échouée pour les erreurs transitoires ; publiez un nouveau correctif pour un artefact défectueux confirmé.

## De la PR de fonctionnalité à la version candidate

Utilisez des titres de PR Conventional Commit. Le dépôt utilise des squash merges, si bien que le titre/le corps du squash stocké devient l'input de release-please. Révisez le message de merge réel, préservez le retour à la ligne naturel des paragraphes et conservez les trailers de co-auteur.

[#74](https://github.com/iller7/type-as-you-speak/issues/74) documente la décision d'historique linéaire ; sa formulation historique sur l'auto-merge a depuis été remplacée. L'auto-merge est désactivé : un humain autorise chaque merge, sans auto-approbation ni contournement de protection.

Sur les push de master, `release-please.yml` met à jour une PR de publication au fur et à mesure que le travail publiable s'accumule. Sa stratégie de publication Python dérive la version et le changelog des Conventional Commits. [`release-please-config.json`](https://github.com/iller7/type-as-you-speak/blob/master/release-please-config.json) met aussi à jour le spec Fedora, le modèle AUR, les métadonnées AppStream, les métadonnées de l'applet, les métadonnées de l'extension GNOME et la version du projet éditable dans `uv.lock` ; la stratégie Python met à jour les fichiers de version du projet/des paquets. N'inventez pas manuellement de notes de publication, de numéros de version ou de tags dans le cadre d'une modification de fonctionnalité normale.

L'entrée AppStream la plus récente pointe vers les notes générées pour son tag de publication GitHub exact. Gardez le marqueur de version et de date sur la publication et le marqueur de version sur son URL de détails. `scripts/check-release.py` rejette un lien périmé ou une description statique sur l'entrée mobile. Les descriptions historiques restent avec leurs versions d'origine.

Gardez la PR de publication ouverte tout en travaillant sur le backlog d'issues. Attendez que le mainteneur demande une publication par lot. Le merge est la décision de publication ; release-please crée alors un brouillon et force la création de son tag stable pour que l'événement de tag puisse déclencher la publication. La ligne `Signed-off-by` configurée pour les commits de publication automatisés est une attribution DCO, pas une signature cryptographique de commit.

## Qualification, publication et vérification publique

[`publish.yml`](https://github.com/iller7/type-as-you-speak/blob/master/.github/workflows/publish.yml) sérialise les exécutions pour chaque tag et n'annule pas une publication en cours :

| Étape | Résultat requis |
| --- | --- |
| `source` | `verify-release-tag.sh` fait correspondre le tag stable distant, le commit en checkout, le SHA du workflow et la ref du tag ; `check-release.py` fait correspondre les versions des paquets au tag et recoupe la liste AUR `depends` avec les dépendances d’exécution déclarées |
| `checks` et `packages` | Vérifications partagées complètes Python/sécurité/reconnaissance et qualification native build/installation/audit/cycle de vie pour cette source |
| `copr` | Reconstruit le sdist candidate en SRPM sous les deux profils Fedora — la même qualification que le job Copr de PR filtré par chemins ; une qualification rouge bloque `build` |
| `build` | Assemble les distributions Python et les artefacts natifs ; valide les versions, les architectures, l'inventaire complet des assets et la roue installée |
| `publish` | Produit et vérifie `SHA256SUMS`, atteste les assets, envoie l'inventaire complet à un brouillon, compare les tailles/empreintes distantes et ne scelle qu'après succès |
| `verify` | Télécharge la publication immuable publique, vérifie sa signature, ses sommes de contrôle, l'appartenance des assets et la provenance workflow/source, puis soumet la roue installée à un smoke test |

La qualification SRPM Copr est un gate bloquant au moment de la publication : `build` nécessite le job `copr`, donc une qualification rouge bloque `publish`. Les vérifications requises de GitHub étant inconditionnelles, le rebuild de `copr.yml` au moment de la PR reste filtré par chemins et non requis — élargir son déclencheur ajouterait la reconstruction du conteneur à chaque PR ; le gate au moment de la publication est ce qui empêche un profil Copr défectueux d'être publié. Les deux déclencheurs de publication (push de tag et déclenchement manuel sur ce tag) l'exécutent, en parallèle des jobs `checks`/`packages`, afin que le chemin critique de la publication grandisse le moins possible. Une PR ne peut pas prouver pleinement un gate limité aux tags ; la preuve complète vient de la prochaine vraie exécution de publication. Les publications étant réservées aux humains, aucun tag jetable n'est créé pour l'exercer.

Les voies natives sélectionnent un prédécesseur stable vérifié strictement plus ancien que le candidat pour les vérifications de mise à niveau. Voir [Tests et plateformes](testing.md) et le [guide de packaging](https://github.com/iller7/type-as-you-speak/blob/master/packaging/README.md#native-upgrade-qualification). La qualification ne certifie pas le fonctionnement réel sur bureau/GPU ; complétez les vérifications manuelles pour les environnements affectés avant de revendiquer cette couverture.

Le publieur s'exécute dans l'environnement `release` restreint aux tags. Seul son job de publication demande des écritures contents/attestation/OIDC. La vérification publique utilise des permissions en lecture seule. `pages.yml` réagit à un publish réussi car publier avec `GITHUB_TOKEN` ne déclenche pas d'événement de publication en aval normal. Pages reconstruit un master frais ; il ne réutilise pas de code/artefacts de publication ou de PR pour le déploiement.

[#134](https://github.com/iller7/type-as-you-speak/issues/134) documente le flux renforcé et le jalon de publication/vérification publique réussie de v0.6.1. Les textes d'issues plus anciens et les publications antérieures précèdent certaines de ces vérifications. Voir [Distribution](distribution.md) pour les types d'assets et les canaux de gestionnaires de paquets distincts.

## Identifiants de l'automatisation de publication

`release-please` utilise la GitHub App restreinte au dépôt quand `RELEASE_PLEASE_APP_CLIENT_ID` est configuré. Son jeton d'installation temporaire ne demande l'écriture Contents et Pull requests que pour ce dépôt, et l'action le révoque après usage. Cela permet aux événements de PR et de tag générés de déclencher les workflows en aval.

Le workflow conserve un fallback legacy `RELEASE_PLEASE_TOKEN` uniquement quand l'App n'est pas configurée ; une App configurée qui échoue l'authentification arrête le job. Le propriétaire a retiré l'ancien PAT lors de la migration vérifiée dans #134.

Pour une nouvelle installation, le propriétaire enregistre une GitHub App privée, l'installe uniquement sur `iller7/type-as-you-speak`, accorde les permissions Contents et Pull requests en lecture/écriture sur le dépôt, et désactive les webhooks. Aucun flux OAuth, aucune permission utilisateur ni aucun abonnement n'est requis. Configurez `release-automation` pour master uniquement, sans reviewers ni minutier d'attente, et `release` pour les tags `v*`. Ces politiques d'environnement n'ajoutent pas une autre approbation humaine de publication.

Envoyez la clé privée de l'App directement depuis son fichier téléchargé vers le secret d'environnement, puis définissez le Client ID public. Ne mettez pas de clés privées ou de jetons dans le chat, le code source ou le texte d'issue :

```sh
gh secret set RELEASE_PLEASE_APP_PRIVATE_KEY --repo iller7/type-as-you-speak --env release-automation < /absolute/path/to/downloaded-app-key.pem
gh variable set RELEASE_PLEASE_APP_CLIENT_ID --repo iller7/type-as-you-speak --body 'THE_APP_CLIENT_ID'
```

Pour la rotation de clé, générez une clé privée de remplacement sur l'App existante et ne mettez à jour que le secret d'environnement. Vérifiez la création de jetons, release-please et le nettoyage avant de retirer l'ancienne clé. L'installation de l'App et le Client ID restent les mêmes ; les changer équivaut à remplacer l'App, pas à une rotation de clé. Confirmez les vérifications en aval, le tag et la publication de la prochaine version autorisée. Les contributeurs ordinaires n'ont pas besoin d'identifiants de publication pour exécuter des tests ou construire la documentation.

## Récupérer une exécution en échec

Vérifiez l'étape en échec avant de relancer :

```sh
gh run view RUN_ID --repo iller7/type-as-you-speak --log-failed
```

- **Avant publication :** un brouillon partiel peut être repris avec des artefacts vérifiés de la même source de publication. `publish-release.sh` rejette les publications déjà publiées ou inconnues, les sources qui ne correspondent pas et les assets distants inattendus. Il remplace les assets de brouillon correspondants, vérifie l'inventaire distant complet, puis publie. Ne modifiez pas une publication immuable pour répéter ce chemin.
- **Après publication :** un échec de vérification/de téléchargement laisse la publication immuable publiée. Pour une erreur de service transitoire, utilisez `gh run rerun RUN_ID --failed --repo iller7/type-as-you-speak` pour relancer uniquement les jobs en échec. Relancer tout le publieur contre une publication publiée n'est pas une réparation. Un artefact défectueux confirmé nécessite une nouvelle publication corrective.
- **Le tag existe mais la publication n'a jamais démarré :** après approbation, déclenchez `publish.yml` sur ce même tag, avec le même input `tag` : `gh workflow run publish.yml --ref vX.Y.Z -f tag=vX.Y.Z --repo iller7/type-as-you-speak`. Un déclenchement sur master ou un autre tag échoue avant les builds car la provenance identifierait autrement la mauvaise source.
- **La PR de publication doit être rafraîchie :** déclenchez `release-please.yml` sur master. Un dépassement de version exceptionnel utilise une entrée `release-as` temporaire dans la configuration de release-please ; retirez-la après usage car elle continue d'épingler les publications suivantes. Le workflow n'a aucun input de déclenchement de dépassement de version supporté.

Pour une vérification publique en lecture seule depuis le checkout de la publication correspondante :

```sh
python3 scripts/verify-published-release.py vX.Y.Z FULL_SOURCE_SHA --repo iller7/type-as-you-speak
```

Cela nécessite une GitHub CLI authentifiée à jour et un accès réseau ; la vérification télécharge les assets temporairement, contrôle l'identité/la source attendues de `publish.yml`, exécute l'aide/la version de la roue sans télécharger de dépendances et nettoie. Elle n'utilise pas de microphone et ne certifie pas le comportement bureau. Ne remplacez jamais les octets d'une publication publiée ni ne déplacez un tag publié pour corriger une erreur.