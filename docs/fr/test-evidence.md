---
lang: fr
title: "Preuves de tests"
parent: Développement
nav_order: 4
translated_from: test-evidence.md
---

# Preuves de tests

Les mesures et régressions derrière les affirmations de couverture de [Tests et plateformes](testing.md) : lignes de base CPU, sondes, vérifications matérielles et preuves de cycle de vie.

{% include page-outline.md %}

## Ligne de base de reconnaissance CPU réelle

Le job de la matrice Python 3.14 télécharge explicitement un modèle tiny.en public épinglé, vérifie chaque hash de fichier de modèle, puis exécute le marqueur de reconnaissance avec un chargement hors ligne et des gardes de sockets Python. La reconnaissance ne s'exécute que sur les jobs Linux — la politique est de tester les OS pour lesquels nous publions des releases — sans téléverser les poids/audio en tant qu'artefacts. Les téléchargements de modèles publics ne nécessitent aucun token ni compte d'inférence cloud.

Exécutez les deux mêmes étapes localement sur Linux, en utilisant un répertoire de modèle accessible en écriture :

```sh
uv run --locked python scripts/prepare-test-model.py --output PATH_TO_MODEL_DIRECTORY
uv run --locked pytest -m recognition tests/recognition/test_recognition.py --recognition-model PATH_TO_MODEL_DIRECTORY -q -s
```

La première commande utilise délibérément le réseau pour obtenir et vérifier les fichiers de modèle. La seconde exige ces fichiers locaux, bloque les connexions réseau Python et les commandes bureau, et n'utilise pas de micro. Les exécutions pytest normales excluent les tests de reconnaissance et ne téléchargent jamais de modèles. Un modèle manquant ou corrompu fait échouer une exécution de reconnaissance explicitement demandée ; il n'est pas silencieusement ignoré.

Le [registre de provenance et seuils des fixtures](https://github.com/iller7/type-as-you-speak/blob/master/tests/fixtures/audio/README.md) consigne chaque transcription de référence, l'attribution CC-BY-4.0, la conversion WAV, l'ID du corpus, les limites WER/CER par entrée et les hashes. La suite couvre trois locuteurs (6930, 121, 260), une énonciation longue de 10,9 s, une pause interne explicite (composite généré : parole + 2 s de silence + parole), deux profils de bruit déterministes au même SNR (gaussien seeded et un profil coloré 1/f), et une relecture en streaming déterministe (l'énonciation longue délivrée en blocs de 0,3 s, avec le temps de session avancé par échantillons consommés afin que la vitesse du décodeur et la surcharge de traçage ne puissent pas changer les fenêtres audio partielles ; bornée par une bande de limite de streaming dédiée parce que les mots se valident sur un contexte partiel croissant). L'horloge de session est contrôlée uniquement dans la relecture en streaming ; le temps d'inférence écoulé et la fenêtre d'inactivité de 15 secondes de la sonde réseau natif utilisent toujours le temps réel. Cette relecture vérifie la correction du streaming, tandis que le pacing micro en direct et la latence matérielle nécessitent du QA bureau. Chaque exécution d'exactitude vérifie le budget de latence (≤ 30× le temps réel — un plafond de catastrophe, pas une cible de vitesse). Les WER/CER normalisent la casse/la ponctuation et la ligne de base autorise l'homophone Concord/Concorde documenté. Le silence ne doit valider aucun texte. Le décodeur et Silero VAD sont réels ; seuls l'input, les notifications et la frontière de source audio sont contrôlés.

Lacunes connues de la suite de reconnaissance : une couverture large des accents non-US (LibriSpeech est principalement en anglais US) et l'inférence GPU (voir ci-dessous). L'isolation réseau au niveau OS est séparée. La garde réseau Python ne remplace pas un pare-feu OS ni un audit de confidentialité complet. La dictation en direct et la suite de reconnaissance utilisent des tableaux float32.

Les tests d'installation DEB et RPM exécutent `scripts/check-native-audio.py`. Il rejette les PyAV et bibliothèques de codecs groupés, puis décode un WAV stéréo synthétique depuis la mémoire et un chemin local avec le FFmpeg système. Il vérifie les échantillons de canaux exacts et le rééchantillonnage mono. [#42](https://github.com/iller7/type-as-you-speak/issues/42) suit le décodage de fichiers avec des dépendances Python non modifiées.

## Mesures de performance sous Linux

Le job Python 3.14 réutilise le modèle vérifié lors de la CI complète hebdomadaire ou manuelle. Pour activer les mesures sur une PR avec validation complète, utilisez une branche commençant par `test/benchmark-`. Les autres PR et les publications ignorent cette étape. Le résumé indique la médiane, le minimum et le maximum de trois processus distincts par scénario. Les durées ne sont soumises à aucun seuil. Une transcription hors tolérance, l’absence de texte validé ou un changement de moteur invalident la mesure.

Sous Linux, installez les dépendances graphiques avec `make setup`, installez libseccomp et préparez le modèle comme indiqué plus haut — ajoutez `--model-name small.en` pour préparer le modèle par défaut de l’application au lieu de tiny.en. Réservez `--device cuda` aux mesures distinctes sur GPU.

```sh
uv run --locked --extra gui python tests/recognition/benchmark.py --model PATH_TO_MODEL_DIRECTORY
```

- La durée de la CLI couvre un nouveau processus `status --json`. Le démarrage va de l’import du moteur à la première demande audio, chargement et préchauffage compris. Il exclut la vérification des fichiers et la préparation du microphone.
- Le délai de première validation va du début de la lecture en temps réel au premier texte accepté en mémoire. Les cycles suivent la même horloge audio que le test de précision. Le débit divise la durée audio par le temps écoulé hors attentes audio. Le pic de mémoire résidente couvre tout le processus de reconnaissance, outils de test compris.
- Au repos, la mesure couvre cinq secondes après préchauffage de l’icône Qt hors écran. Les réveils correspondent aux signaux de la boucle Qt. Le temps processeur couvre le processus de l’icône. Comparez des machines, moteurs et révisions similaires. La latence du compositeur, du microphone et du clavier exige des essais sur un vrai bureau.
- La mesure de capture va du dépôt d’un bloc synthétique complet dans le tampon au retour du lecteur. Elle compare la notification par condition à une interrogation toutes les 10 ms pour huit délais d’arrivée (2 à 9 ms). Elle chronomètre aussi le calcul du niveau sur 480 échantillons et l’assemblage de 26 blocs de 4 800 échantillons dans un tableau neuf ou réutilisé. Ces mesures excluent les écritures du fichier de niveau et l’inférence.

Les processus imposent le mode hors ligne strict, isolent la configuration et l’état et écartent les journaux et le texte reconnu. Le résumé indique les mesures, les ressources et les métadonnées publiques de l’environnement et de l’enregistrement.

### Comparer les délais de Whisper

```sh
uv run --locked --extra gui python tests/recognition/benchmark.py --model PATH_TO_MODEL_DIRECTORY --compare-whisper
```

Cette comparaison facultative remplace la mesure habituelle pour les PR avec validation complète dont la branche commence par `test/benchmark-whisper-`. La CI hebdomadaire conserve la mesure historique. Les deux profils utilisent le même modèle épinglé — tiny.en par défaut —, deux threads CPU, des blocs de 300 ms et la même horloge audio. **Fixed** reprend les réglages du test de précision. **Shipped** lit les délais de l’application dans une configuration isolée, applique le minimum de Whisper et vérifie la valeur effective auprès de la CLI. Le modèle par défaut de l’application est small.en ; passez `--model-name small.en` pour exécuter la même comparaison sur le modèle livré.

La comparaison alterne l’ordre des profils sur trois paires par enregistrement. Elle utilise les quatre enregistrements vérifiés, dont le montage avec pause, et une copie du premier extrait avec une hausse linéaire du gain de 10 % à 100 % sur les 600 premières millisecondes. La première validation inclut le silence initial. **First at EOF** compte les essais où le premier texte apparaît seulement lors de la validation finale. Comparez les médianes pour chaque enregistrement.

Chaque colonne d’erreur donne le maximum sur trois essais. Les taux d’erreur par mot et par caractère utilisent la normalisation existante. L’alignement à distance minimale distingue les suppressions et les insertions des substitutions. Une répétition est une insertion identique à une séquence immédiatement voisine. Ces différences textuelles ne permettent pas de déterminer si la capture ou la reconnaissance a omis un mot. Elles sont indicatives. Les tests de précision conservent leurs seuils.

### Mesurer la réutilisation du modèle

Sous Linux, exécutez `uv run --locked --extra gui python tests/recognition/benchmark.py --model PATH_TO_MODEL_DIRECTORY --compare-reuse`. Pour les PR avec validation complète dont la branche commence par `test/benchmark-reuse-`, cette comparaison remplace la mesure habituelle. Chacun des trois processus hors ligne lit deux fois le même enregistrement vérifié avec les délais de l’application et le modèle épinglé (tiny.en par défaut). Les deux sessions doivent respecter les seuils de précision du mode continu. Chacune utilise son propre état temporaire et son propre lecteur audio simulé.

Le démarrage à froid inclut l’import du moteur, le chargement du modèle et le préchauffage. À chaud, le processus réutilise le modèle et les bibliothèques en mémoire. Le délai avant le premier texte inclut le démarrage et la lecture en temps réel. Le gain est calculé par paire. Après une seconde de repos, le processus indique sa mémoire résidente totale et sa croissance depuis la mesure précédant l’import du moteur. Pour CUDA, ajoutez `--device cuda` sur une machine où `nvidia-smi` indique le PID du processus et sa mémoire.

La mesure exclut le lancement de la CLI, la préparation du microphone et les communications entre processus. Elle estime le gain potentiel d’un processus persistant. L’application se ferme toujours après chaque session.

## Sondes CPU Granite, Parakeet et Cohere

Choisissez **Actions → ci → Run workflow** et réglez `validation` sur `parakeet`, `granite` ou `cohere`. Utilisez l’une de ces commandes sur une branche vérifiée.

```sh
gh workflow run ci.yml --ref master -f validation=parakeet
gh workflow run ci.yml --ref master -f validation=granite
gh workflow run ci.yml --ref master -f validation=cohere
```

Utilisez ceci après avoir modifié Parakeet, Granite, Cohere, torch, torchaudio, transformers ou le client Hub. Le runner Ubuntu utilise un interpréteur Python non virtuel avec l'application sur un chemin d'import privé, comme les lanceurs natifs. Il exécute la commande CPU depuis les Paramètres avec des contraintes exportées depuis `uv.lock` et vérifie où les trois outils se sont chargés. Les tests smoke DEB et RPM réguliers vérifient la commande contre le paquet installé sans télécharger les roues optionnelles. La préparation télécharge uniquement les six fichiers épinglés de [NVIDIA Parakeet TDT 0.6B v3](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3/tree/541d1f99c6b0c3cd0b11a95167540bb8edefd82b) ou de [Granite Speech 470m](https://huggingface.co/ibm-granite/granite-speech-5.0-470m-turboctc/tree/b8e0718e5b6d70b2e079add8a07c7689c95b89f1), et les onze fichiers épinglés de [Cohere Transcribe 2 Nano](https://huggingface.co/CohereLabs/cohere-transcribe-2.0-nano/tree/d99838e261282b5198596c33d7a106ca66230ff0) (son sous-dossier `alignment_tokenizer/` compris), dans un stockage temporaire et vérifie les hashes SHA-256. Utilisez un répertoire par modèle quand vous exécutez le script de préparation localement.

La sonde Linux applique la garde réseau avant de charger le modèle. Elle vérifie les quatre enregistrements publics contre leurs limites d'erreurs de mots et de caractères existantes, vérifie que le silence ne produit aucune sortie et attend une erreur exploitable pour un modèle non mis en cache. Après avoir détecté les sockets de contrôle d’un thread et d’un processus enfant, le traceur vérifie l'inférence et 15 secondes d'inactivité. Le résumé du job inclut les versions, les durées, les taux d’erreur, le pic de mémoire résidente et l’espace disque temporaire. Aucun enregistrement, transcription, poids ou cache de dépendances n'est téléversé.

La sonde est manuelle et indépendante des gates PR et de release standards. Elle couvre la reconnaissance CPU via le chemin de validation de session. L'accélération GPU et la saisie bureau en direct nécessitent des tests séparés.

### Relevé de mesures Cohere

Premières mesures de Cohere Transcribe 2 Nano, prises le 27/12/2026 sur un hôte 16 cœurs avec une RTX 5090 32 Go, torch 2.15.0 / transformers 5.27.1 / torchaudio 2.11.1, via le chemin moteur réel (pas un appel nu au modèle) :

- CPU float32 : quatre enregistrements publics, WER 0,000 / 0,000 / 0,083 / 0,050, chaque entrée dans sa limite existante ; RTF 0,05–0,09 ; construction 1,9 s ; pic de RSS ~4 Go sur le clip le plus long, ~3,4 Go au repos. Les horodatages de mots tombent en fin d'énoncé (±0,15 s), jamais étirés sur tout le clip ; un clip silencieux de 20 s ne valide 0 mot.
- GPU bfloat16 : WER 0,000 sur l'enregistrement long avec des horodatages identiques au CPU ; 939 Mio de VRAM allouée ; 20 s de silence → 0 mot.
- Un clip de 51,6 s est découpé aux points calmes puis réassemblé avec 116 mots et des horodatages corrects — aucun plantage de l'aligneur. L'échec d'avant correctif que ceci garde : l'`AutoProcessor` de transformers 5.27.1 retombe silencieusement sur le tokenizer racine quand `alignment_tokenizer/` n'a pas de `config.json` (aucun des deux dépôts officiels n'en fournit), ce qui charge le mauvais vocabulaire — les horodatages s'étirent sur tout le clip et l'aligneur plante sur l'audio multi-morceaux. L'adaptateur charge explicitement le tokenizer du sous-dossier et échoue de façon sûre avec une erreur claire s'il manque.
- Lacune : la sonde CI n'exerce que nano. Le poids 2B (`cohere_model = "2.0"`) est livré mais sans sonde CI ; sa première preuve matériel exige une exécution manuelle `validation=cohere` plus un téléchargement local du 2B.

## Reconnaissance GPU explicite

La validation matérielle utilise la même suite d'enregistrements vérifiée par hash, les mêmes profils de bruit, le même cas de silence et les mêmes seuils d'exactitude que la ligne de base CPU. Exécutez-la manuellement sur une machine Linux avec un GPU supporté et un backend installé compatible ; la CI hébergée standard continue d'exécuter les tests CPU. Cela ne nécessite pas de runner GitHub self-hosted ni n'expose une machine personnelle aux jobs PR publics.

Préparez le modèle public une fois, puis sélectionnez explicitement le GPU :

```sh
uv run --locked python scripts/prepare-test-model.py --output PATH_TO_MODEL_DIRECTORY
uv run --locked pytest -m recognition tests/recognition/test_recognition.py --recognition-model PATH_TO_MODEL_DIRECTORY --recognition-device cuda -q -s
```

Le test demande une inférence float16 et vérifie l'appareil réel et le type de calcul du modèle CTranslate2 chargé avant la reconnaissance. Un matériel non supporté, des bibliothèques GPU manquantes, un repli CPU/précision ou toute tentative de charger un modèle de repli de session fait échouer l'exécution ; aucun n'est traité comme un skip ni comme une réussite GPU. Sans `--recognition-device cuda`, le défaut existant reste CPU int8. Un modèle CPU int8 peut rapporter son type résolu comme `int8_float32`.

Pour NVIDIA, consultez les [prérequis GPU de faster-whisper](https://github.com/SYSTRAN/faster-whisper#gpu) et le [guide matériel épinglé de CTranslate2 4.9.1](https://github.com/OpenNMT/CTranslate2/blob/v4.9.1/docs/hardware_support.md). Une carte graphique détectée ou une commande `nvidia-smi` réussie à elles seules ne prouvent pas que l'inférence fonctionne. Aucun pilote GPU, roue alternative ou bibliothèque système n'est installé par la commande de reconnaissance.

L'accélération AMD reste expérimentale et non vérifiée pour cette application. Elle nécessite un build CTranslate2 séparé avec support ROCm ; la roue CUDA/CPU PyPI normale n'établit pas le support AMD. L'amont expose à la fois NVIDIA CUDA et AMD HIP via `device="cuda"`, donc la chaîne de l'appareil rapportée ne peut pas identifier le fournisseur du GPU. Validez séparément l'origine/la version de tout build alternatif, et consignez le matériel réel avec les résultats ; ne traitez pas une réussite CPU en environnement verrouillé ordinaire comme une preuve ROCm. Voir le [support backend amont](https://github.com/OpenNMT/CTranslate2/blob/v4.9.1/docs/hardware_support.md). L'accélération GPU Apple est hors de la sélection d'appareil actuelle de cette application ; la CI hébergée actuelle exécute Ubuntu x86-64, pas Apple Silicon.

La sortie JSON consigne le backend/la précision réels, la famille d'OS, l'architecture, les versions de Python et de la bibliothèque d'inférence, la révision du modèle épinglée, les WER/CER et le temps d'inférence écoulé. Elle ne contient aucun nom d'hôte, numéro de série de GPU, audio personnel ni transcription dictée. Pour consigner une exécution matérielle, joignez ces métriques de fixture publique avec le commit testé, la distro/version, le modèle de GPU, les versions de pilote/runtime, l'origine du paquet backend et le canal d'installation ; consignez aussi les échecs. [#8](https://github.com/iller7/type-as-you-speak/issues/8) a collecté les premières de ces exécutions (CPU et NVIDIA, voie sources/environnement verrouillé) et est fermé — ses commentaires portent les preuves. Les résultats AMD et GPU empaquetés restent en attente jusqu'à ce qu'ils soient exécutés sur leur matériel respectif ; aucune validation matérielle n'est inférée des tests unitaires.

Ce harnais de reconnaissance contrôle les frontières capture/input/notification et bloque les connexions réseau Python. Il ne certifie pas la capture micro, la saisie bureau, l'application stricte du noyau Linux sur les pilotes GPU, la récupération GPU en cas de dépassement de mémoire ni les charges de travail GPU concurrentes. Ceux-ci nécessitent des exécutions séparées sur matériel cible : l'intégration bureau est suivie dans [#7](https://github.com/iller7/type-as-you-speak/issues/7), la confidentialité du mode local dans [#45](https://github.com/iller7/type-as-you-speak/issues/45), et les vérifications de pilotes GPU, de dépassement de mémoire et de contention restent des lacunes non mesurées au-delà des exécutions consignées de [#8](https://github.com/iller7/type-as-you-speak/issues/8), qui est fermé. N'ajoutez pas un seuil de vitesse GPU strict depuis une ligne de base CPU seule.

## Fedora 45 et Python 3.15

La matrice Fedora construit Fedora 45, qui utilise son Python système 3.15 et le RPM `python3-onnxruntime` plutôt qu'une roue PyPI cp315 inexistante. Le plancher d'API ONNX Runtime est 1.26 ; les paquets de roues groupées ordinaires restent verrouillés sur 1.32. Un build Fedora consigne la NEVRA de son fournisseur ONNX natif, valide l'environnement combiné et audite le fournisseur réel ainsi que sa clôture de dépendances Python installée. Il rejette une copie ONNX groupée qui masquerait le fournisseur natif déclaré.

Après une installation propre du RPM Fedora 45 et un test de Qt hors écran, la CI utilise le Python système pour tester la reconnaissance sur CPU dans une étape distincte. Elle télécharge et vérifie d’abord le modèle épinglé. Une fois le réseau externe désactivé, elle trace les tests de reconnaissance sur les enregistrements publics et 15 secondes d’inactivité. La protection hors ligne et le moteur de reconnaissance doivent provenir du RPM. Le rapport donne les nombres de tests sans publier les transcriptions. Le microphone, le bureau, le GPU et les installations Python 3.15 depuis PyPI uniquement restent à vérifier séparément.

La voie CI utilisant l'image par défaut vérifie sa version Fedora attendue, afin qu'un futur changement d'image majeure par Dependabot ne puisse pas tester ou étiqueter silencieusement une autre distro. Les bibliothèques OS natives sont maintenues par Fedora ; le scan d'avis Python n'est pas un scan de vulnérabilités OS complet.

## Diagnostics de la sonde de confidentialité

La sonde réseau natif Linux capture privément la sortie des sous-processus et n'expose que l'étape en échec, le statut de sortie/signal numérique et des comptages de reconnaissance/numéros de cas bornés. Les avertissements du tracer et les timeouts échouent toujours de manière sûre. Un numéro de cas est sa position indexée à partir de 1 dans cette collection, utilisant le même checkout et les dépendances verrouillées :

```sh
uv run --locked pytest --collect-only -q -m recognition tests/recognition/test_recognition.py
```

La collecte ne télécharge pas de modèle ni n'utilise de micro. Les rapports omettent les node IDs, paramètres, chemins, transcriptions, charges utiles d'assertion et stdout/stderr bruts. L'étape de reconnaissance autonome conserve son acceptation exactitude/latence ; la sonde tracée exécute les mêmes cas et seuils plus sa tentative de télémétrie et sa fenêtre d'inactivité de 15 secondes. Une sonde ignorée, désélectionnée, vide ou incomplète ne peut pas rapporter de succès. Une panne d'exactitude du composite de pause en ARM64 a été reproduite avec et sans traçage sous #45 ; cela n'établit pas la cause de la panne intermittente x86 précédente de la CI ni ne certifie les paquets ARM.

## Cycle de vie du téléchargement de modèle

Les tests ordinaires utilisent des instantanés temporaires et des fichiers de modèle synthétiques pour rejeter les caches incomplets, vides, en JSON corrompu ou avec liens cassés ; les téléchargements publics doivent supprimer les identifiants implicites, tandis que les dépôts personnalisés conservent l'authentification Hub configurée. Les vrais tests de sous-processus Qt sollicitent l'annulation, le timeout, l'échec de lancement, la fermeture de fenêtre et la journalisation limitée aux métadonnées sans accéder à un micro ni télécharger de modèle. La suite opt-in d'audio enregistré réutilise son modèle épinglé pour solliciter la validation CPU locale seule sous la même vérification réseau natif ; elle n'ajoute aucun téléchargement de modèle supplémentaire.

L'issue #27 consigne les vérifications d'intégration explicites de modèle public pour la reprise de cache partiel, le rejet de poids corrompus et la réparation forcée, la gestion de disque plein dans un tmpfs borné, les dépôts indisponibles, et le CPU/VAD/inférence mis en cache avec la garde du processus Linux plus le réseau du conteneur désactivé. Ces vérifications ne certifient pas le comportement réel de saisie bureau/GPU ni l'accès au compte de dépôt privé. La présence d'un cache est distincte du chargement réussi d'un modèle et de la vérification cryptographique de chaque fichier local.

## Régressions du cycle de vie bureau

La suite offscreen ordinaire couvre l'enregistrement de raccourci/la nouvelle tentative après échec d'application et la publication de la transcription finale suivie de l'arrêt avant le prochain cycle de Monitor, la réouverture de Monitor, l'expiration et l'effacement de la session suivante. Ces tests utilisent du texte synthétique et ne capturent pas l'input micro ni n'injectent de frappes. Les tests Linux libseccomp et `/proc` s'exécutent uniquement sur Linux ; le développement local sur un autre OS n'établit pas le support bureau.

Les étapes smoke DEB/RPM natives exécutent `scripts/check-autostart.py` après une installation propre. Il génère une entrée de connexion isolée utilisant l'application installée, invoque le lanceur de cette entrée avec `--version` depuis un répertoire de travail propre sans paramètres d'import Python hérités, et vérifie l'opt-out. Quand une entrée d'auto-démarrage système d'un paquet de distribution existe, la vérification contrôle cette entrée plutôt que la copie par utilisateur que setup saute, et l'opt-out reste l'entrée `Hidden=true` côté utilisateur qui la masque (#585). La suite de release ordinaire sollicite la même vérification avec la roue construite et le modèle de lanceur natif. Ces vérifications contrôlent les contrats de démarrage/import ; une vraie connexion bureau, la visibilité dans la barre système, le focus et l'acceptation GPU restent un travail séparé dans #7 et #6.