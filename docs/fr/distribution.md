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
| Roue Python et sdist | Construit, valide et attache à GitHub Releases | La propriété PyPI, la configuration du trusted publisher et la publication sont suivies dans [#15](https://github.com/iller7/type-as-you-speak/issues/15) / [#16](https://github.com/iller7/type-as-you-speak/issues/16) |
| Debian 12/13 et Ubuntu 24.04/26.04 | Publie quatre DEB x86-64 spécifiques à chaque distribution avec les ABI Python correspondants | L'acceptation bureau, saisie et migration reste séparée de la qualification des paquets en conteneur |
| Fedora 45 | Publie des RPM binaires x86-64 et des RPM sources avec le profil de fournisseur ONNX natif de Fedora 45 | La [qualification Copr](https://github.com/iller7/type-as-you-speak/issues/326) reconstruit séparément le même RPM source sur Fedora 44 et 45. Elle ne publie aucun paquet. |
| Arch/AUR | Compilation hors ligne sans privilèges, métadonnées, installation avec pacman et vérification à l’exécution | Le [guide](install-arch.md) décrit les dépendances de test. La soumission AUR reste suivie dans #15. |
| Flatpak/Flathub | Outillage de manifeste local et de génération des dépendances expérimental | Exclu de la publication par tag ; les exigences de soumission sandbox, bureau/runtime et par auteur humain restent [#25](https://github.com/iller7/type-as-you-speak/issues/25) |

Le mainteneur a approuvé GitHub Releases, PyPI, AUR, Copr et Flathub comme destinations dans #16. L'approbation ne dispense pas de la propriété des canaux, des règles de registre ni de la qualification des artefacts installés. La recherche Flathub de #25 documente aussi sa politique d'auteur humain / de soumission ; ce guide ne fournit pas de manifeste de soumission et ne l'automatise pas.

Utilisez la [matrice d'environnement native](testing.md) pour sélectionner la combinaison distribution/Python exacte. Le [guide de packaging](https://github.com/iller7/type-as-you-speak/blob/master/packaging/README.md) couvre les commandes de build, la construction du wheelhouse, les sources/licences privées de l'input helper, le fournisseur natif de Fedora et la qualification de mise à niveau.

Les paquets Debian/Ubuntu incluent des outils ydotool privés compatibles ; l'installation n'active pas de services ni ne donne d'accès aux périphériques de saisie. Les poids de Whisper, Granite et Parakeet sont des téléchargements séparés. Le [guide de licence](licensing.md) les distingue du détecteur d'activité vocale inclus.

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

L'automatisation future des canaux doit consommer les inputs de publication immuable vérifiés, conserver les reçus/hash par canal et permettre des relances indépendantes. Elle ne doit pas reconstruire des octets non identifiés et les présenter comme l'asset amont vérifié. Suivez #15/#16 pour l'état des canaux et [#10](https://github.com/iller7/type-as-you-speak/issues/10) pour les droits/la source/les avis des composants ; ne déduisez pas ces approbations d'un job de paquets vert.