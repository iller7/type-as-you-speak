---
lang: fr
title: "Licence"
nav_order: 10
translated_from: licensing.md
---

# Licence et options commerciales

La source first-party publique actuelle est **AGPL-3.0-only**, c'est-à-dire la licence GNU Affero General Public License version 3. La version est fixée explicitement ; une exception commerciale ou un changement de licence future exige une décision distincte. [LICENSE](https://github.com/iller7/type-as-you-speak/blob/master/LICENSE) contient les termes officiels non modifiés.

{% include page-outline.md %}

AGPL autorise l'activité commerciale. Elle exige le code source correspondant et les avis applicables quand vous transmettez un logiciel couvert, et une offre de source aux utilisateurs interagissant à distance avec une version modifiée via un réseau, là où la section 13 s'applique. Elle autorise les fourches concurrentes conformes et les modifications locales privées ; elle n'accorde pas d'exclusivité au mainteneur. Voir l'[explication de la GNU](https://www.gnu.org/licenses/why-affero-gpl.html).

Pour des autorisations différentes, voir les [demandes de licence commerciale](https://github.com/iller7/type-as-you-speak/blob/master/COMMERCIAL.md). Un accord alternatif ne peut couvrir que les droits que le titulaire du droit d'auteur contrôle. Aucun contrat commercial, concession de droits de contributeur, édition payante ou service cloud n'est créé par la publication de cette page.

## Ce que contient une installation

| Élément | D'où il vient |
| --- | --- |
| Application et applet | AGPL-3.0-only sauf indication explicite. Les métadonnées descriptives AppStream sont en CC0-1.0. |
| Assistants micro et de saisie | Les DEB livrent une build privée de ydotool avec sa licence AGPL en amont, sa source et sa provenance dans `/usr/share/doc/type-as-you-speak/ydotool/`. |
| Builds DEB et RPM | La [build native](https://github.com/iller7/type-as-you-speak/blob/master/packaging/README.md#native-audio-dependencies) utilise le FFmpeg de la distribution et omet PyAV, x264 et x265 des dépendances privées. Les paquets v0.10.0 publiés contiennent encore ces bibliothèques. |
| Installations Python | Installer faster-whisper non modifié peut entraîner une roue PyAV séparée contenant FFmpeg, x264 et x265. La roue de l'application ne porte que les avis de ces bibliothèques. |
| Détection d'activité vocale | faster-whisper inclut un modèle [Silero VAD](https://github.com/snakers4/silero-vad/blob/fba061dc5559f696e62171e9a0741782b0fdc23c/LICENSE) adapté sous les termes MIT de l'équipe Silero. |
| Modèles de reconnaissance | Les poids de Whisper, Granite, Parakeet et Cohere se téléchargent séparément. Les révisions Whisper tiny.en et small.en testées ([tiny.en](https://huggingface.co/Systran/faster-whisper-tiny.en/tree/0d3d19a32d3338f10357c0889762bd8d64bbdeba) et [small.en](https://huggingface.co/Systran/faster-whisper-small.en/tree/d1d751a5f8271d482d14ca55d9e2deeebbae577f)) déclarent toutes deux MIT, [Granite Speech 470M](https://huggingface.co/ibm-granite/granite-speech-5.0-470m-turboctc/tree/b8e0718e5b6d70b2e079add8a07c7689c95b89f1) déclare Apache-2.0, [Parakeet TDT 0.6B v3](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3) de NVIDIA est sous licence [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) — attribution requise quand les poids ou leur sortie sont réutilisés ; la fiche du modèle documente les termes — et les poids [Cohere Transcribe 2 Nano](https://huggingface.co/CohereLabs/cohere-transcribe-2.0-nano/tree/d99838e261282b5198596c33d7a106ca66230ff0) et [Cohere Transcribe 2](https://huggingface.co/CohereLabs/cohere-transcribe-2.0) de Cohere déclarent Apache-2.0. Vérifiez la révision spécifique pour les autres modèles. |
| Marques des fournisseurs | Les logos des moteurs livrés dans le paquet (OpenAI, NVIDIA, IBM, Cohere) identifient de façon descriptive le fournisseur de chaque moteur — ils indiquent de qui est le modèle d'un moteur. Ces noms et logos sont des marques de leurs propriétaires respectifs ; leur présence n'implique aucune approbation ni aucune affiliation et ne concède aucun droit de marque. |
| Couleurs des thèmes sélectionnés | Les valeurs de couleur de chaque thème sélectionné sont adaptées de sa propre palette publiée, licence vérifiée thème par thème : Dracula depuis dracula/dracula-theme (MIT) ; Snazzy et Gruvbox Dark depuis leurs confs kitty-themes, dont les en-têtes consignent les concessions (MIT, Connor Holyday ; MIT/X11, morhetz — les fichiers conf appartiennent à la [collection kitty-themes](https://github.com/dexpota/kitty-themes), MIT, copyright (c) 2019 Fabrizio Destro) ; One Dark valeur par valeur depuis la palette publiée du thème de syntaxe Atom atom/one-dark-syntax (MIT) ; Ayu Mirage et Ayu Light depuis les palettes publiées du projet ayu (dempfi/ayu, MIT). Monokai, Tomorrow, Tango Light et One Light ne sont pas livrés : leurs amonts ne portent aucune concession permissive vérifiable (les valeurs de One Light proviennent d'un conf kitty sans concession consignée, et la source Atom vérifiée publie des teintes différentes). Les palettes Light et Dark épinglées par la documentation reprennent le CSS du site de documentation elle-même et ne proviennent d'aucune des précédentes. |
| Outils optionnels | Granite, Parakeet et Cohere installent PyTorch, torchaudio et Transformers séparément — un répertoire d'outils partagé sert les trois moteurs. Ces paquets, leurs dépendances et les bibliothèques NVIDIA optionnelles conservent leurs propres termes. |
| Enregistrements de test | L'archive source inclut des [enregistrements LibriSpeech et un extrait dérivé](https://github.com/iller7/type-as-you-speak/tree/master/tests/fixtures/audio) sous [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Le guide des fixtures crédite les auteurs et documente les modifications. |
| Médias de démonstration | Le GIF de démonstration du README et les captures d'écran AppStream de `docs/assets/` sont des captures de l'interface du produit. La forme d'onde du GIF est une enveloppe de niveau synthétique et sa transcription une phrase d'exemple générique ; aucun son, discours ni texte issu d'un utilisateur n'apparaît dans la démonstration. Les captures montrent uniquement le contenu de la fenêtre — l'habillage du bureau (barre de titre, boutons de fenêtre) est dessiné par l'environnement de bureau et diffère selon celui-ci ; il n'est donc délibérément pas représenté. Une barre de titre compositée avait autrefois mal rendu l'apparence livrée ; elle a été supprimée. |

## Avant de redistribuer

Commencez par les [avis du paquet et références de source](https://github.com/iller7/type-as-you-speak/tree/master/packaging/third-party-notices) et la page [Distribution](distribution.md). Vérifiez les fichiers réels que vous comptez distribuer, y compris les bibliothèques dans les roues. Une simple liste de dépendances Python omet ces fichiers.

Examinez les [exigences de build et de source de FFmpeg](https://ffmpeg.org/legal.html), les [obligations Qt](https://www.qt.io/development/open-source-lgpl-obligations), les avis et le code source correspondant pour les binaires exacts. L'[issue #10](https://github.com/iller7/type-as-you-speak/issues/10) suit le travail restant.

## Contributions et droits commerciaux

Le projet accepte les contributions sous la licence publique : les contributions sont versées à la communauté sous AGPL-3.0-only (licence entrante = licence sortante), le projet n'exige aucun contrat de licence de contributeur et le droit d'auteur d'une contribution reste à son contributeur. Le projet ne revendique aucun droit de re-licencier les contributions. Avant d'inclure du code externe sous des termes différents, obtenez les autorisations écrites nécessaires auprès des titulaires de droits ou excluez ce code. Une signature de commit ou un crédit de contributeur seul n'établit pas ces autorisations. L'[issue #10](https://github.com/iller7/type-as-you-speak/issues/10) suit l'audit des droits restants (composants, modèles, contributeurs).