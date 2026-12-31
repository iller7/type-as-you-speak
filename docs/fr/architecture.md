---
lang: fr
title: "Architecture"
parent: Développement
nav_order: 2
translated_from: architecture.md
---

# Comment ça marche

L'application Python utilise Silero VAD et PySide6. Whisper passe par faster-whisper et CTranslate2. Les adaptateurs optionnels Granite Speech, Parakeet et Cohere Transcribe chargent torch et transformers à la demande, en partageant un seul répertoire d'outils. Les installations natives gardent les [roues optionnelles](engines-and-devices.md#granite-speech) séparées par version de Python. Seuls les workers de moteur ajoutent ce répertoire à leur chemin d'import, devant les site packages ambiants. Les Paramètres vérifient les métadonnées des paquets sans importer torch.

Les décisions des [#21](https://github.com/iller7/type-as-you-speak/issues/21) et [#22](https://github.com/iller7/type-as-you-speak/issues/22) conservent cette pile ; aucune réécriture en Rust, aucune coque Electron et aucun portage Tauri n'est actuellement prévu. L'intégration bureau est spécifique à Linux. Gardez la capture, la saisie, les permissions et les chemins de plateforme explicites quand vous implémentez les portages suivis dans [#106](https://github.com/iller7/type-as-you-speak/issues/106).

{% include page-outline.md %}

## Points d'entrée Python et processus

Le paquet installable est `src/type_as_you_speak`, utilisant la disposition `src` déclarée dans `pyproject.toml`. La commande `tays` installée appelle `cli.main` ; `python -m type_as_you_speak` atteint le même analyseur via `__main__.py`. Exécutez via l'environnement éditable (`uv run tays …`) pour que les imports se résolvent vers ce checkout. Les fichiers dans `scripts/` soutiennent le développement, l'installation et les releases ; ils ne constituent pas un second paquet d'application.

**Frontières des paquets et des processus Python**

```mermaid
flowchart TD
    subgraph ENTRY["Points d'entrée → cli.main"]
        TAYS["tays"] --> CLI["cli.main<br/>analyseur de commandes partagé"]
        PYMOD["python -m type_as_you_speak"] --> CLI
    end

    subgraph DICTATION["Processus de dictation"]
        LIFE["lifecycle.py<br/>garde hors ligne, verrou de session et atténuation audio"]
        ENGINE["engine.py → session.py<br/>prépare les modèles, capture l'audio,<br/>reconnaît et valide les mots stables"]
        INPUT["typing.py / system.py<br/>aides de saisie bureau et nettoyage"]
        STATUS["status.py<br/>expose l'état d'exécution"]
        LIFE --> ENGINE --> INPUT
    end

    subgraph SETTINGS["Processus Paramètres et processus enfants"]
        GUI["gui.py — possède Qt"]
        FOCUSED["modules GUI spécialisés<br/>éditent la configuration et pilotent<br/>les commandes CLI / le JSON d'état"]
        DOWNLOAD["gui_download.py<br/>possède l'enfant de téléchargement"]
        CACHE["model_cache.py"]
        GUI --> FOCUSED
        GUI --> DOWNLOAD --> CACHE
    end

    CFG["config.py<br/>charge les préférences de chaque processus"]
    CONTRACT["Contrats partagés : fichiers de configuration, verrous,<br/>JSON d'état et cache de modèles —<br/>pas de la mémoire Python partagée"]
    APPLET["Applet Plasma"]

    CLI -->|"start / toggle"| LIFE
    FOCUSED -.->|"pilote les commandes CLI / le JSON d'état"| CLI
    APPLET -.->|"peut piloter la dictation<br/>sans la fenêtre de paramètres"| CLI
    DICTATION -.-> CONTRACT
    SETTINGS -.-> CONTRACT
```

`config.py` charge les préférences de chaque processus ; les fichiers de configuration, les verrous, le JSON d'état et le cache de modèles sont des contrats partagés, pas de la mémoire Python partagée. Le start/toggle de la CLI et l'applet Plasma peuvent piloter la dictation sans la fenêtre de paramètres.

`cli.py` analyse les commandes et les distribue aux modules propriétaires ci-dessous. `lifecycle.cmd_start` fixe la politique hors ligne, prépare l'environnement, acquiert le verrou de session et applique l'atténuation audio avant d'importer `engine`. `engine.main` installe la gestion des signaux et passe un lecteur audio à `session.run_session`. Les deux modes chargent le modèle sélectionné et le détecteur d'activité vocale avant d'ouvrir le lecteur. Un échec de préparation sort avec le code 2.

Sous Linux, Toggle applique la politique hors ligne avant les contrôles préalables. Seule la session qui détient le verrou peut démarrer le service de saisie après validation. Stop vérifie le verrou exclusif dans /proc/locks et envoie le signal via un descripteur de processus — SIGTERM pour finaliser, et le SIGUSR1 de Cancel sur le même chemin épinglé pour jeter l'audio en attente et le texte retenu de la session sans rien taper. Un ancien PID ne suffit pas pour arrêter un processus. Seule la session restaure les modifications audio enregistrées. La simulation laisse la sortie audio intacte.

Seuls les conseils de mise en place écrits par l'application et les types d'exception ont leur place dans les diagnostics de démarrage. La session coordonne la capture, la reconnaissance, les mots stables et la sortie ; elle ne possède pas la fenêtre de paramètres.

`tays toggle` lance un processus détaché `python -m type_as_you_speak start` quand il est au repos, ou demande un arrêt quand une session existe déjà. `tays monitor` (`tays gui` est un alias qui l'ouvre sur l'onglet Settings) possède la boucle d'événements Qt dans un processus séparé de la dictation. L’icône de notification et les paramètres lisent l’état de la session chaque seconde via `gui_status.py`. Un thread Qt lit les mêmes données que `tays status --json`. Les noms du matériel sont chargés séparément et restent en cache jusqu’au changement de session ou de périphérique. En cas d’échec, la recherche reprend après une minute. Le démarrage et l’arrêt passent toujours par la ligne de commande. Les téléchargements de modèles utilisent un `QProcess` possédé par Qt avec des états d'annulation et d'achèvement explicites ; ils restent hors du processus de dictation restreint. L’applet Plasma continue d’utiliser la ligne de commande et l’état au format JSON.

Le vumètre conserve uniquement l’amplitude et l’heure dans des fichiers privés sous `$XDG_STATE_HOME/type-as-you-speak` (par défaut `~/.local/state/type-as-you-speak`). Le moteur actualise `level.json` au plus quatre fois par seconde pour les clients d’état et environ 33 fois par seconde quand le moniteur affiche l’onglet Live. Le panneau Plasma ouvert demande `level.ini` lors de sa vérification d’état adaptative (#440) : toutes les deux secondes pendant qu’une session tourne, toutes les quinze secondes à l’arrêt. L’indicateur de la fenêtre contextuelle n’a de sens que pendant qu’une session tourne, donc l’intervalle étendu ne le retarde jamais. Qt lit ce fichier directement toutes les 50 ms. Un fichier vide par lecteur signale sa présence pendant cinq secondes après le dernier renouvellement. Les écritures rapides cessent donc aussi en cas de plantage. La fin de session supprime les deux fichiers de mesure.

**Plan de contrôle : comment les commandes pilotent la session**

```mermaid
sequenceDiagram
    autonumber
    actor KEY as Touche Dictée / utilisateur
    participant CLI as CLI tays
    participant PROC as Processus de dictation

    KEY->>CLI: tays toggle (ou keybind)
    alt session au repos
        CLI->>PROC: lance une session détachée
    else session en cours
        CLI->>PROC: demande un arrêt
    end

    PROC->>PROC: préparation hors ligne
    PROC->>PROC: acquiert le verrou de session
    PROC->>PROC: atténuation audio
    PROC->>PROC: moteur / session

    KEY->>CLI: tays stop (ou toggle)
    CLI->>CLI: vérifie le verrou (/proc/locks)
    CLI->>PROC: envoie le signal via un descripteur (SIGTERM pour finaliser, SIGUSR1 pour cancel)
    Note over CLI,PROC: keybind affiche la marche à suivre.<br/>Le démarrage, l'arrêt et l'annulation<br/>passent toujours par la CLI, jamais la GUI ni l'applet
```

**Comment l'état atteint l'interface : fichiers d'état et de niveau**

```mermaid
sequenceDiagram
    autonumber
    participant PROC as Processus de dictation
    participant FILES as Fichiers d'état / de niveau
    participant UI as Moniteur Qt / GUI / applet

    loop pendant que la session tourne
        PROC->>FILES: JSON d'état : disponibilité, appareil
        PROC->>FILES: level.json (≤4/s, 33/s Live)
        PROC->>FILES: level.ini (panneau Plasma)
        UI->>FILES: état ~1/s via gui_status.py
        UI->>FILES: niveau lu directement (50 ms)
    end

    PROC->>FILES: le nettoyage supprime les instantanés
```

## Lire et modifier le code source

Commencez par la commande dans `cli.build_parser`, suivez son handler, puis lisez le module ciblé et ses tests. `cli.py` et `engine.py` réexportent délibérément des noms anciens pour rester compatible avec les appelants et les tests existants ; trouver un nom là ne fait pas de la façade sa propriétaire d'implémentation.

| Si le changement affecte… | Commencez par… | Vérifiez avec… |
| --- | --- | --- |
| Un réglage, une valeur par défaut ou un remplacement | `config.py`, `config/default.toml`, puis son consommateur | `tests/core/test_config.py` ; tests GUI de sauvegarde/données quand exposé dans les paramètres |
| Le début de la parole, la latence ou le moment où les mots deviennent finaux | `audio.py`, `session.py`, `text.py` | Tests core audio/session/préparation, puis qualification de reconnaissance explicite |
| La sélection d'appareil ou la disponibilité d'un modèle | `engines.py`, `models.py`, `torch_backend.py`, `granite_asr.py`, `parakeet_asr.py`, `cohere_asr.py`, `model_cache.py`, `runtime.py` | Tests core modèle/cache ; matériel réel pour le comportement GPU |
| Démarrage/arrêt, état ou nettoyage | `lifecycle.py`, `status.py`, `system.py` | Tests plateforme d'instance unique, de démon et de rétention des journaux |
| Les interactions des Paramètres ou les téléchargements | `gui.py`, `gui_settings.py`, `gui_lifecycle.py`, `gui_settings_pages.py`, `gui_pages.py`, `gui_help.py`, `gui_data.py`, `gui_system.py`, `gui_download.py` | `tests/gui/` ; QA bureau réel pour le focus et l'accessibilité |
| Les helpers de saisie ou la confidentialité | `typing.py`, `system.py`, `privacy.py`, `offline.py` | Tests core de saisie et de confidentialité ; intégration Linux pour l'application des restrictions et la saisie |

Gardez les transformations pures de configuration/texte indépendantes de Qt et de l'accès aux appareils. Placez le traitement des sous-processus bureau, des permissions et de l'environnement derrière les frontières system/input existantes. Les imports d'inférence et la capture micro doivent rester après l'application hors ligne ; déplacer des imports peut changer cette garantie même si la commande publique est inchangée. Voir [Tests et plateformes](testing.md) pour choisir les vérifications et consigner les limites matérielles.

## Pipeline de dictation

**Une session de dictation : l'installation explicite télécharge le modèle avant le chemin de traitement hors ligne**

```mermaid
flowchart TD
    subgraph SETUP["Installation — l'accès réseau est explicite"]
        SRC["CLI ou interface de paramètres"] --> DL["téléchargement/validation du modèle"] --> CACHE["cache de modèles local"]
    end

    subgraph OFFLINE["Dictation strictement hors ligne — garde réseau du processus Linux active"]
        CAP["Capture<br/>microphone → ffmpeg → drainage audio et pré-roll"]
        REC["Reconnaissance<br/>Silero VAD + modèle faster-whisper chargé localement"]
        STAB["Stabilisation<br/>audio en attente → redécodage → portes de validation des mots"]
        OUT["Sortie<br/>stdin de ydotool → application au focus ; repli presse-papiers"]
        CAP --> REC --> STAB --> OUT
    end

    CACHE -->|"modèle chargé localement uniquement"| REC
    SURROUND["Le cycle de vie et la configuration entourent la session"] -.-> OFFLINE
    OFFLINE -.->|"JSON d'état : disponibilité et appareil résolu"| UI["Interface et applet Plasma"]
```

1. **Capture** — le micro fournit des blocs d’environ 0,3 s en mono à 16 kHz. Si la reconnaissance prend du retard et que le tampon est plein, la dictée s’arrête avec un avertissement. Vérifiez la dernière phrase et répétez les mots manquants. La lecture d’un fichier attend que de la place se libère.
2. **Écoute** — chaque bloc est noté par Silero VAD (parole contre silence).
3. **Transcription** — le moteur sélectionné décode la parole en attente environ toutes les 0,9 secondes. Whisper utilise les mots validés pour le contexte. L'adaptateur de Parakeet renvoie des mots horodatés depuis son décodage TDT. Granite renvoie une lecture sans horodatages de mots.
4. **Valider le texte stable** — Whisper utilise les horodatages de mots et `commit_lag_s` ; les mots de l'adaptateur Parakeet se valident par la même porte au niveau du mot, et ceux de Cohere aussi. Granite (sans mots) attend que la lecture précédente persiste comme préfixe d'une nouvelle lecture. Une pause ou la limite d'audio en attente peut stabiliser la lecture courante. `commit_lag_s` est borné par un plancher par moteur (Whisper et Parakeet 2,5 s, Cohere 1,5 s, Granite 0,5 s) afin qu'un retard configuré court ne puisse jamais valider des mots avant que les lectures se stabilisent ; le champ numérique des paramètres n'offre aucune valeur en dessous du plancher du moteur sélectionné.
5. **Nettoyage** — les mots séparés par un trait d'union sont recollés, la majuscule initiale après une pause en milieu de phrase est mise en minuscule, et les hallucinations de fin de parole de Whisper sont retirées avant que quoi que ce soit ne soit tapé.
6. **Saisie** — les frappes partent vers la fenêtre active via ydotool (repli presse-papiers si cela échoue). Certains énoncés sont des commandes, pas de la dictée : un segment exactement égal à une phrase de commande (correspondance intégrale, #430) envoie les frappes correspondantes via le même backend au lieu de taper du texte — voir [Commandes vocales](text-processing.md#commandes-vocales). Le hook texte utilisateur facultatif (`text_hook`, #456) réécrit ensuite le texte final de dictée dans un processus enfant hors du processus de dictée avant l'injection — refusé en mode strictement hors ligne, et tout échec du hook injecte le texte original ; voir [Hook texte](text-processing.md#hook-texte). La sortie d'arrière-plan est atténuée pendant que la session est active ; mettre duck_volume_pct à zéro utilise la coupure du son.
7. **Finalisation en fin de session** — quand la dictée se termine, une dernière passe sur le texte complet relance le nettoyeur d'hallucinations sur l'ensemble de la transcription validée : les artefacts qui traversent une limite de validation (une boucle de répétition scindée en deux commits, une phrase stock coupée en plein milieu, une répétition finale brisée à la limite) sont invisibles segment par segment mais visibles dans le texte joint, et sont retirés à ce niveau. Quand le texte finalisé diffère de ce qui a été tapé, l'application peut remplacer silencieusement le segment dicté dans le champ actif — vérifié contre le champ, limité au segment, commutateur `replace_at_end` (activé par défaut), voir [Remplacement en fin de session](text-processing.md#remplacement-en-fin-de-session).

Avant le décodage, la session rejette le silence et vérifie la durée minimale de la région détectée, puis conserve jusqu'à 400 ms d'audio déjà capturé de chaque côté, suivant la [convention de padding VAD de faster-whisper](https://github.com/SYSTRAN/faster-whisper/blob/v1.2.1/faster_whisper/vad.py). Un contexte borné évite les changements de reconnaissance dus à des découpes serrées sans ajouter de délai de capture ni d'audio synthétique. L'éligibilité de durée est vérifiée avant le padding, et la recherche de début de parole et les gardes de silence restent actives.

Quand Whisper valide le début d’une phrase et garde des mots en attente, le décodage suivant reprend jusqu’à 100 ms avant la limite estimée. Ce chevauchement protège les mots courts qui commencent avant l’horodatage indiqué. Il utilise uniquement l’audio déjà en mémoire. L’historique de confirmation avance du nombre de mots validés.

La reconnaissance utilise un GPU compatible quand il est disponible, sinon le CPU. Mesurez la latence et la contention sur le matériel cible ; les vérifications en conteneur n'établissent pas les performances temps réel.

## Trouver le module responsable

Le code de l'application vit sous [`src/type_as_you_speak/`](https://github.com/iller7/type-as-you-speak/tree/master/src/type_as_you_speak). `cli.py` et `engine.py` conservent des réexportations de compatibilité, mais leurs modules ciblés possèdent la plupart des comportements :

**Le paquet `src/type_as_you_speak`, groupé par responsabilité**

```mermaid
flowchart TD
    subgraph ENTRY["Point d'entrée et distribution"]
        MAIN["__main__.py"] --> CLI["cli.py<br/>distribution vers les modules"]
        CLI ~~~ FACADE["engine.py<br/>réexportations de compatibilité"]
    end

    subgraph CONTROL["Contrôle et cycle de vie"]
        CTL["lifecycle.py, system.py,<br/>status.py, keybind.py,<br/>autostart.py, tray.py"]
    end

    subgraph CAPREC["Capture et reconnaissance"]
        AUDIO["audio.py, file_audio.py"]
        ENGINES["torch_backend.py,<br/>granite_asr.py,<br/>parakeet_asr.py,<br/>cohere_asr.py"]
        AUDIO ~~~ ENGINES
        CORE["session.py, models.py,<br/>engines.py, runtime.py,<br/>text.py"]
        AUDIO --> CORE
        ENGINES -.-> CORE
    end

    subgraph OUTPUT["Sortie"]
        TYPE["typing.py<br/>avec les assistants system.py"]
    end

    subgraph SETUPCFG["Installation et configuration"]
        SETUPM["setup.py,<br/>model_cache.py,<br/>input_tools.py"]
        SETUPM ~~~ CFGM["config.py,<br/>settings_store.py,<br/>config/default.toml"]
    end

    subgraph SETTINGSUI["Interface et moniteur"]
        GUIF["famille gui.py :<br/>paramètres, pages,<br/>téléchargements, état"]
        GUIF ~~~ MONITOR["monitor.py,<br/>monitor_state.py"]
    end

    subgraph PRIVACY["Confidentialité et hors ligne"]
        PRIV["privacy.py, offline.py"]
    end

    CLI --> CONTROL
    CLI --> SETUPCFG
    CLI --> SETTINGSUI
    CONTROL --> CAPREC
    CONTROL --> PRIVACY
    PRIV -.->|"garde avant l'inférence<br/>et la capture"| CAPREC
    CAPREC --> OUTPUT
```

Les imports d'inférence et la capture micro restent après l'application hors ligne. Les fichiers de configuration, les verrous, le JSON d'état et le cache de modèles sont des contrats partagés entre processus, pas de la mémoire Python partagée. L'applet KDE et l'extension GNOME sont livrées en données du paquet sous `src/type_as_you_speak/data/` et installées par `tays setup` pour le bureau détecté.

| Frontière | Modules | Contrat important |
| --- | --- | --- |
| Commandes et cycle de vie du processus | `cli.py`, `lifecycle.py`, `system.py`, `status.py`, `keybind.py` | Une instance de session/paramètres, JSON d'état stable, environnement enfant sûr, journaux bornés et restauration audio |
| Capture | `audio.py` | La vidange continue et le pré-roll borné préservent le début de parole ; l'EOF préserve le dernier bloc court |
| Reconnaissance et décisions de validation | `session.py`, `models.py`, `text.py`, `runtime.py` | Chargement VAD/modèle, audio en attente, stabilité des mots et validations en append-only ; l'appareil et l'état réellement résolus sont observables |
| Sortie bureau | `typing.py` et les helpers Linux dans `system.py` | Envoyer le texte dicté via stdin, conserver le repli presse-papiers et restaurer l'état audio précédent à la sortie/en cas d'échec |
| Configuration | `config.py`, `config/default.toml` | L'environnement remplace le TOML utilisateur, puis les valeurs par défaut. Les paramètres d'exécution se chargent pour la session. |
| Persistance des paramètres | `settings_store.py` | Save vérifie les destinations en double et fait des instantanés des originaux modifiés avant d'écrire les corrections, puis le TOML. Les écritures sur place conservent les permissions et les liens existants. Les nouveaux fichiers et les copies de récupération sont réservés au propriétaire. |
| Moteurs optionnels | `torch_backend.py`, `granite_asr.py`, `parakeet_asr.py`, `cohere_asr.py` | Les paramètres vérifient les dépendances sans importer PyTorch. Les trois moteurs partagent la validation locale, le choix du périphérique et le chargement hors ligne. Chaque adaptateur conserve son décodeur. |
| Installation/cache du modèle | `setup.py`, `model_cache.py`, `granite_asr.py`, `parakeet_asr.py`, `cohere_asr.py`, `gui_download.py` | Erreurs de téléchargement partagées, vérifications de fichiers locaux et validation du chargement CPU. Les workers Qt rapportent séparément les échecs de préchargement et d'outils. La CLI les mappe vers les codes de sortie 0 et 4 respectivement. |
| Interface des paramètres | `gui_settings.py`, `gui_lifecycle.py`, `gui_settings_pages.py`, `gui_pages.py`, `gui_help.py`, `gui_download.py` | La fenêtre compose un mixin de cycle de vie et des widgets de page. Les deux fenêtres partagent les vues Aide et À propos. Les téléchargements et installations partagent le même cycle de vie Qt. Chaque tentative traite sa propre sortie et filtre les messages. |
| Affichage du niveau | `monitor_state.py`, `monitor.py` | La validation des mesures et l’historique des six dernières secondes fonctionnent sans Qt. La fenêtre pilote les minuteries et le rendu QML. |
| Confidentialité | `privacy.py`, `offline.py`, `engine.py` | Désactivations de télémétrie avant les imports d'inférence ; garde réseau du processus Linux avant l'exécution du modèle/des helpers |

Les Paramètres peuvent annuler les échecs d'écriture ordinaires entre répertoires. Des modifications concurrentes, un crash ou une coupure d'alimentation peuvent encore laisser des changements partiels. Au démarrage suivant après une interruption, cherchez les copies de récupération privées dans le [répertoire de configuration](configuration.md).

Whisper, Parakeet et Cohere comparent les mots dans l’ordre avec la lecture précédente de l’audio restant. Chaque occurrence doit correspondre et respecter le délai configuré. Une modification de la ponctuation ou de l’ordre interrompt la validation. Les différences de casse sont acceptées. Les mots validés sont retirés de la comparaison suivante. Les pauses, la fin de session et la validation forcée utilisent la lecture courante. [#120](https://github.com/iller7/type-as-you-speak/issues/120) consigne la régression de churn et [#124](https://github.com/iller7/type-as-you-speak/issues/124) les correctifs de préservation du début de parole.

## Frontières du cycle de vie et de la confidentialité

`tays start` tient un verrou de session et exécute le moteur au premier plan. `toggle` démarre une session détachée ou arrête la session existante. Le JSON d'état permet à l'interface des paramètres et à l'applet Plasma de signaler la préparation, la disponibilité et l'appareil actif réel. Traitez le verrouillage et le nettoyage comme des contrats de cycle de vie : les tests couvrent l'état périmé, les démarrages répétés et la passation arrêt/démarrage ([#115](https://github.com/iller7/type-as-you-speak/issues/115), [#136](https://github.com/iller7/type-as-you-speak/issues/136)).

La dictation strictement hors ligne applique une restriction réseau Linux irréversible et locale au processus avant l'inférence et les helpers. Les téléchargements de modèles s'exécutent séparément et restent explicites. La télémétrie reste désactivée même quand le mode strict est désactivé. Gardez la parole hors des arguments de commande et des diagnostics ; [#135](https://github.com/iller7/type-as-you-speak/issues/135) consigne le changement d'input-helper via stdin. Le [guide de confidentialité](privacy.md) possède le modèle de sécurité et ses limites.

## Disposition du dépôt

| Répertoire | Contenu |
| --- | --- |
| `src/` | Paquet Python et point d'entrée CLI `tays` |
| `tests/` | Régressions core, GUI, plateforme, confidentialité, reconnaissance, installation, release, politique CI et site |
| `config/` | Valeurs par défaut livrées et hotwords d'exemple ; pas la configuration privée de l'utilisateur |
| `data/` | Icônes d'exécution, entrée bureau et identité AppStream partagées avec l'empaquetage |
| `src/type_as_you_speak/data/applet/` et `data/gnome-extension/` | Intégrations first-party KDE Plasma QML / GNOME Shell, livrées en données du paquet et installées par `tays setup` pour le bureau détecté |
| `packaging/` | Définitions DEB/RPM/Arch/Flatpak, qualification en conteneur et build privé de l'input-helper |
| `packaging/third-party-notices/` | Textes de licence amont supplémentaires et manifeste (versions exactes, commits de release immuables, SHA256) préservés dans les paquets natifs |
| `scripts/` | Outils d'installation, d'audit de dépendances, de reconnaissance, de vérification de release, de vérification hors ligne des notices tierces et de documentation |
| `.github/` | Workflows CI/release/Pages, mises à jour de dépendances, libellés et modèles de contribution |
| `docs/` | Sources du site utilisateur et développeur ; la sortie générée reste ignorée |

[#20](https://github.com/iller7/type-as-you-speak/issues/20) maintient ces frontières de responsabilité. Déplacez ou divisez le code quand un problème de propriété concret l'exige ; aucun nouveau répertoire d'emballage ni framework n'est nécessaire pour naviguer dans l'application existante. Commencez par [Configuration des contributeurs](contributor-setup.md), puis choisissez les vérifications dans [Tests et plateformes](testing.md).

Les entrées de connexion de la barre système sélectionnent le lanceur d'installation plutôt que de présumer que l'interpréteur peut importer des modules privés des paquets natifs.

Monitor consomme la dernière transcription validée indépendamment des métadonnées du processus en direct : Stop retire l'état PID/niveau en direct, une nouvelle session efface l'état de capture précédent sous le verrou de session, et les lecteurs de transcription appliquent une durée d'affichage d'une heure avec suppression à l'accès. Voir [Confidentialité et sécurité](privacy.md) pour les limites de rétention sur disque.