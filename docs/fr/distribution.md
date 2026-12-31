---
lang: fr
title: "Distribution"
parent: Développement
nav_order: 7
translated_from: distribution.md
---

# Distribution et provenance

GitHub Releases est la source de publication actuelle. Le publieur assemble des artefacts vérifiés à partir d'un seul commit de publication et ne scelle le brouillon qu'après la correspondance de l'inventaire envoyé. La promotion vers les canaux de gestionnaires de paquets est un travail distinct ; une recette présente dans le dépôt ou un build de conteneur réussi n'établit pas une inscription dans un registre public.

{% include page-outline.md %}

## Assets de publication et limites de canaux

| Cible | Comportement actuel du dépôt | Limite restante |
| --- | --- | --- |
| Roue Python et sdist | Construit, valide et attache à GitHub Releases | La propriété PyPI, la configuration du trusted publisher et la publication sont suivies dans [#15](https://github.com/iller7/type-as-you-speak/issues/15) / [#327](https://github.com/iller7/type-as-you-speak/issues/327) |
| Debian 12/13 et Ubuntu 24.04/26.04 | Publie quatre DEB x86-64 spécifiques à chaque distribution avec les ABI Python correspondants | L'acceptation bureau, saisie et migration reste séparée de la qualification des paquets en conteneur |
| Fedora 45 | Publie des RPM binaires x86-64 et des RPM sources avec le profil de fournisseur ONNX natif de Fedora 45 | La [qualification Copr](https://github.com/iller7/type-as-you-speak/issues/326) reconstruit séparément le même RPM source sur Fedora 44 et 45. Elle ne publie aucun paquet. |
| Arch/AUR | Compilation hors ligne sans privilèges, métadonnées, installation avec pacman et vérification à l’exécution | Le [guide](install-arch.md) décrit les dépendances de test. La soumission AUR reste suivie dans #15. |
| Flatpak/Flathub | Outillage de manifeste local et de génération des dépendances expérimental | Exclu de la publication par tag ; les exigences de soumission sandbox, bureau/runtime et par auteur humain restent [#25](https://github.com/iller7/type-as-you-speak/issues/25) / [#328](https://github.com/iller7/type-as-you-speak/issues/328) |

Le mainteneur a approuvé GitHub Releases, PyPI, AUR, Copr et Flathub comme destinations dans #16. L'approbation ne dispense pas de la propriété des canaux, des règles de registre ni de la qualification des artefacts installés. La recherche Flathub de #25 documente aussi sa politique d'auteur humain / de soumission ; ce guide ne fournit pas de manifeste de soumission et ne l'automatise pas.

Utilisez la [matrice d'environnement native](testing.md) pour sélectionner la combinaison distribution/Python exacte. Le [guide de packaging](https://github.com/iller7/type-as-you-speak/blob/master/packaging/README.md) couvre les commandes de build, la construction du wheelhouse, les sources/licences privées de l'input helper, le fournisseur natif de Fedora et la qualification de mise à niveau.

Les paquets Debian/Ubuntu incluent des outils ydotool privés compatibles ; l'installation n'active pas de services ni ne donne d'accès aux périphériques de saisie. Les poids de Whisper, Granite, Parakeet et Cohere sont des téléchargements séparés. Le [guide de licence](licensing.md) les distingue du détecteur d'activité vocale inclus.

## Les preuves livrées avec les artefacts

| Preuve | Ce qu'elle vérifie | Limite |
| --- | --- | --- |
| `SHA256SUMS` | Les empreintes SHA-256 de l'installateur, des paquets Python et natifs, et des rapports de dépendances | Une somme de contrôle seule n'identifie pas le publieur |
| Attestation de provenance du build GitHub | L'empreinte de l'artefact liée au workflow hébergé, au dépôt et au commit source | Ceci est de la provenance, pas une preuve que l'application est sans bug ni un niveau SLSA revendiqué |
| Signature de publication immuable et vérification des assets | L'identité signée de la publication et l'appartenance des octets téléchargés | N'établit pas la compatibilité bureau native |
| Un `*-dependencies.cdx.json` CycloneDX par build natif de distribution | Les distributions Python tierces auditées exactes ; Fedora 45 inclut sa fermeture Python ONNX native | Ni un inventaire complet du système/les bibliothèques natives/les modèles ni une certification de conformité de licence |

Les builds natifs auditent les versions des dépendances installées et génèrent des SBOM à partir du même inventaire. Les DEB incluent aussi leurs éléments d'audit/SBOM dans le paquet. Le publieur calcule les sommes de contrôle et atteste les sidecars avec les binaires. Les archives de source générées automatiquement par GitHub sont distinctes du sdist Python construit : utilisez l'artefact voulu et sa propre empreinte vérifiée quand vous préparez une recette en aval.

## Vérifier les artefacts téléchargés

Utilisez une GitHub CLI authentifiée à jour. Depuis un répertoire de téléchargement temporaire vide, sélectionnez un tag et vérifiez le manifeste de sommes de contrôle complet :

```sh
gh release download vX.Y.Z --repo iller7/type-as-you-speak
sha256sum --check SHA256SUMS
gh release verify vX.Y.Z --repo iller7/type-as-you-speak
gh release verify-asset vX.Y.Z ./EXACT_ASSET_FILENAME --repo iller7/type-as-you-speak
gh attestation verify ./EXACT_ASSET_FILENAME --repo iller7/type-as-you-speak --signer-workflow iller7/type-as-you-speak/.github/workflows/publish.yml --source-ref refs/tags/vX.Y.Z --source-digest FULL_SOURCE_SHA --deny-self-hosted-runners
```

`sha256sum` est disponible sur l'hôte de vérification Linux ; utilisez un vérificateur SHA-256 équivalent sur d'autres hôtes. Remplacez les espaces réservés par une publication stable réelle et un asset. Vérifiez le SHA/tag source de l'attestation ainsi que le nom du workflow ; une attestation issue d'un autre commit n'est pas la publication voulue. Le [vérificateur public automatisé](releases.md) ajoute les vérifications exactes de l'identité de la source, de l'appartenance complète des assets et de la roue installée, et évite de laisser les téléchargements de publication dans le checkout.

L'automatisation future des canaux doit consommer les inputs de publication immuable vérifiés, conserver les reçus/hash par canal et permettre des relances indépendantes. Elle ne doit pas reconstruire des octets non identifiés et les présenter comme l'asset amont vérifié. Suivez #15 pour l'état des canaux (le [guide d'installation](install.md) liste le suivi de chaque canal) et [#10](https://github.com/iller7/type-as-you-speak/issues/10) pour les droits/la source/les avis des composants ; ne déduisez pas ces approbations d'un job de paquets vert.

<a id="cleanup-model-artifact"></a>

## Artefact du modèle de nettoyage

Le modèle de nettoyage optionnel de fin de session (#455) est une récupération à l'exécution, pas un asset de publication : `tays download --cleanup` (ou le bouton **Download** de la fenêtre de paramètres) le apporte sur la machine une fois. Le téléchargement cherche d'abord un artefact CTranslate2 préconverti hébergé sur le Hub (#481) — un système épuré télécharge alors directement le format d'inférence et saute entièrement la conversion torch. Quand cet artefact n'est pas disponible — le dépôt n'existe pas encore, des fichiers manquent, ou le Hub est injoignable — le téléchargement se rabatt sur la conversion locale des poids sources : c'est le comportement d'aujourd'hui, et il reste la voie garantie. La cible de recherche est la constante `HOSTED_CT2_REPO` dans `src/type_as_you_speak/cleanup_model.py` ; le téléverser est une action du mainteneur, engagée seulement après l'enregistrement de provenance et de licence dans #10.

### Reproduire la conversion

L'artefact hébergé doit être reproductible à partir d'inputs épinglés. Chaque input est une constante de `src/type_as_you_speak/cleanup_model.py` :

| Input | Valeur |
| --- | --- |
| Dépôt source | `hemlo231/halo-dictation-cleanup-qwen2.5-0.5b` (`MODEL_REPO`) |
| Révision source | Non épinglée dans le code — la conversion suit la révision courante du dépôt. Enregistrez le SHA du commit résolu dans l'enregistrement de provenance avant le téléversement |
| Quantification | `int8_float32` (`QUANTIZATION` ; un `int8` brut laisse des résidus bfloat16 que le backend CPU ne sait pas charger — #488) |
| Fichiers copiés pour l'exécution | `tokenizer.json` (`CONVERT_COPY_FILES`) |
| Enveloppe d'invite | Rendue depuis le `chat_template.jinja` du dépôt et la constante `SYSTEM_PROMPT` verbatim, puis prouvée égale à l'encodage du tokenizer brut sur les textes de sonde |
| Chaîne d'outils | Les versions épinglées par `uv.lock` au moment de la conversion (ctranslate2, transformers, torch) ; enregistrez les versions résolues |

La conversion elle-même est la commande de l'application elle-même — il n'y a pas de script séparé à synchroniser :

1. Depuis un checkout propre, fournissez la chaîne d'outils de conversion (l'extra `[granite]` — p. ex. `uv sync --locked --extra granite` — ou les outils système de la fenêtre de paramètres) et lancez `tays download --cleanup`. Tant que le dépôt hébergé est vide, la commande prend la voie locale : elle récupère les fichiers sources épinglés, convertit en CTranslate2 `int8_float32`, rend et vérifie l'enveloppe d'invite, puis calibre sur cette machine. Une fois un artefact hébergé, la même commande le récupère à la place — pour une reconversion (p. ex. après une mise à jour de la révision source), retirez d'abord le dépôt hébergé ou appelez directement les fonctions de conversion du module.
2. Enregistrez la révision source (le SHA du commit vers lequel la conversion a résolu — visible dans le chemin du cache de modèles `models--…/snapshots/<sha>`) et les versions résolues de la chaîne d'outils dans l'enregistrement de provenance (#10).
3. Le répertoire converti (celui de `cleanup_model_dir()` du module) contient alors le contenu de l'artefact : `model.bin`, `config.json`, `tokenizer.json` et `prompt-envelope.json`. `cleanup-metadata.json` est local à la machine — les chiffres de calibration de cette machine — et ne doit pas être téléversé.
4. Téléversez ces quatre fichiers vers `HOSTED_CT2_REPO` sur le compte Hub du projet. Le téléchargement vérifie l'enveloppe téléversée contre le system prompt épinglé avant d'installer quoi que ce soit, et exécute la calibration locale dans les deux cas.

Jusqu'à ce que le téléversement ait lieu, la recherche de l'artefact hébergé ne trouve rien et chaque téléchargement prend le repli — le comportement reste inchangé.