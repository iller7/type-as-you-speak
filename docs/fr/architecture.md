---
lang: fr
title: "Architecture"
parent: Développement
nav_order: 2
translated_from: architecture.md
---

# Comment ça marche

L'application Python utilise Silero VAD et PySide6. Whisper passe par faster-whisper et CTranslate2. Les adaptateurs optionnels Granite Speech et Parakeet chargent torch et transformers à la demande, en partageant un seul répertoire d'outils. Les installations natives gardent les [roues optionnelles](configuration.md) séparées par version de Python. Seuls les workers de moteur ajoutent ce répertoire à leur chemin d'import, devant les site packages ambiants. Les Paramètres vérifient les métadonnées des paquets sans importer torch.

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

Sous Linux, Toggle applique la politique hors ligne avant les contrôles préalables. Seule la session qui détient le verrou peut démarrer le service de saisie après validation. Stop vérifie le verrou exclusif dans /proc/locks et envoie le signal via un descripteur de processus. Un ancien PID ne suffit pas pour arrêter un processus. Seule la session restaure les modifications audio enregistrées. La simulation laisse la sortie audio intacte.

Seuls les conseils de mise en place écrits par l'application et les types d'exception ont leur place dans les diagnostics de démarrage. La session coordonne la capture, la reconnaissance, les mots stables et la sortie ; elle ne possède pas la fenêtre de paramètres.

`tays toggle` lance un processus détaché `python -m type_as_you_speak start` quand il est au repos, ou demande un arrêt quand une session existe déjà. `tays monitor` (`tays gui` est un alias qui l'ouvre sur l'onglet Settings) possède la boucle d'événements Qt dans un processus séparé de la dictation. L’icône de notification et les paramètres lisent l’état de la session chaque seconde via `gui_status.py`. Un thread Qt lit les mêmes données que `tays status --json`. Les noms du matériel sont chargés séparément et restent en cache jusqu’au changement de session ou de périphérique. En cas d’échec, la recherche reprend après une minute. Le démarrage et l’arrêt passent toujours par la ligne de commande. Les téléchargements de modèles utilisent un `QProcess` possédé par Qt avec des états d'annulation et d'achèvement explicites ; ils restent hors du processus de dictation restreint. L’applet Plasma continue d’utiliser la ligne de commande et l’état au format JSON.

Le vumètre conserve uniquement l’amplitude et l’heure dans des fichiers privés sous `$XDG_STATE_HOME/type-as-you-speak` (par défaut `~/.local/state/type-as-you-speak`). Le moteur actualise `level.json` au plus quatre fois par seconde pour les clients d’état et environ 33 fois par seconde quand le moniteur affiche l’onglet Live. Le panneau Plasma ouvert demande `level.ini` lors de sa vérification d’état toutes les deux secondes. Qt lit ce fichier directement toutes les 50 ms. Un fichier vide par lecteur signale sa présence pendant cinq secondes après le dernier renouvellement. Les écritures rapides cessent donc aussi en cas de plantage. La fin de session supprime les deux fichiers de mesure.

**Plan de contrôle : comment les commandes pilotent la session et comment l'état atteint l'interface**

```mermaid
sequenceDiagram
    autonumber
    actor KEY as Touche Dictée / utilisateur
    participant CLI as CLI tays
    participant PROC as Processus de dictation
    participant LOCK as Verrou de session
    participant FILES as Fichiers d'état et de niveau
    participant UI as Moniteur Qt / GUI / icône / applet

    Note over CLI: tays toggle : au repos → lance une session start détachée,<br/>en cours → demande un arrêt. tays monitor (gui est un alias) possède<br/>un processus Qt séparé. Tray, keybind, status, setup, download<br/>et models sont ponctuels ou en lecture seule.

    KEY->>CLI: tays toggle (tays keybind affiche les étapes)
    alt session au repos
        CLI->>PROC: lance une session start détachée
    else session en cours
        CLI->>PROC: demande un arrêt (suivez le chemin tays stop ci-dessous)
    end

    Note over PROC: tays start exécute la session au premier plan
    PROC->>PROC: politique hors ligne → préparation de l'environnement
    PROC->>LOCK: acquiert le verrou de session
    PROC->>PROC: atténuation audio
    PROC->>PROC: moteur / session (voir le pipeline de dictation)

    loop pendant que la session tourne
        PROC->>FILES: JSON d'état — disponibilité et appareil résolu
        PROC->>FILES: level.json — au plus 4/s, environ 33/s quand le moniteur affiche Live
        PROC->>FILES: level.ini — le panneau Plasma ouvert
        UI->>FILES: état environ une fois par seconde via gui_status.py — un thread Qt reflète tays status --json
        UI->>FILES: niveau lu directement toutes les 50 ms par le moniteur Qt
        Note over FILES: un fichier vide par lecteur expire après cinq secondes sans renouvellement, donc un lecteur planté ne peut pas maintenir les écritures rapides
    end

    KEY->>CLI: tays stop (ou toggle en cours)
    CLI->>LOCK: vérifie le verrou exclusif dans /proc/locks
    CLI->>PROC: envoie le signal via un descripteur de processus — un ancien PID ne suffit pas à l'arrêter
    PROC->>FILES: la fin de session supprime les deux instantanés de niveau
    Note over CLI,UI: le démarrage et l'arrêt passent toujours par la CLI. La fenêtre de paramètres et l'applet ne pilotent jamais directement la dictée
```

## Lire et modifier le code source

Commencez par la commande dans `cli.build_parser`, suivez son handler, puis lisez le module ciblé et ses tests. `cli.py` et `engine.py` réexportent délibérément des noms anciens pour rester compatible avec les appelants et les tests existants ; trouver un nom là ne fait pas de la façade sa propriétaire d'implémentation.

| Si le changement affecte… | Commencez par… | Vérifiez avec… |
| --- | --- | --- |
| Un réglage, une valeur par défaut ou un remplacement | `config.py`, `config/default.toml`, puis son consommateur | `tests/core/test_config.py` ; tests GUI de sauvegarde/données quand exposé dans les paramètres |
| Le début de la parole, la latence ou le moment où les mots deviennent finaux | `audio.py`, `session.py`, `text.py` | Tests core audio/session/préparation, puis qualification de reconnaissance explicite |
| La sélection d'appareil ou la disponibilité d'un modèle | `engines.py`, `models.py`, `torch_backend.py`, `granite_asr.py`, `parakeet_asr.py`, `model_cache.py`, `runtime.py` | Tests core modèle/cache ; matériel réel pour le comportement GPU |
| Démarrage/arrêt, état ou nettoyage | `lifecycle.py`, `status.py`, `system.py` | Tests plateforme d'instance unique, de démon et de rétention des journaux |
| Les interactions des Paramètres ou les téléchargements | `gui.py`, `gui_settings.py`, `gui_pages.py`, `gui_help.py`, `gui_data.py`, `gui_system.py`, `gui_download.py` | `tests/gui/` ; QA bureau réel pour le focus et l'accessibilité |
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
4. **Valider le texte stable** — Whisper utilise les horodatages de mots et `commit_lag_s` ; les mots de l'adaptateur Parakeet se valident par la même porte au niveau du mot. Granite (sans mots) attend que la lecture précédente persiste comme préfixe d'une nouvelle lecture. Une pause ou la limite d'audio en attente peut stabiliser la lecture courante. `commit_lag_s` est borné par un plancher par moteur (Whisper et Parakeet 2,5 s, Granite 0,5 s) afin qu'un retard configuré court ne puisse jamais valider des mots avant que les lectures se stabilisent ; le champ numérique des paramètres n'offre aucune valeur en dessous du plancher du moteur sélectionné.
5. **Nettoyage** — les mots séparés par un trait d'union sont recollés, la majuscule initiale après une pause en milieu de phrase est mise en minuscule, et les hallucinations de fin de parole de Whisper sont retirées avant que quoi que ce soit ne soit tapé.
6. **Saisie** — les frappes partent vers la fenêtre active via ydotool (repli presse-papiers si cela échoue). La sortie d'arrière-plan est atténuée pendant que la session est active ; mettre duck_volume_pct à zéro utilise la coupure du son.

Avant le décodage, la session rejette le silence et vérifie la durée minimale de la région détectée, puis conserve jusqu'à 400 ms d'audio déjà capturé de chaque côté, suivant la [convention de padding VAD de faster-whisper](https://github.com/SYSTRAN/faster-whisper/blob/v1.2.1/faster_whisper/vad.py). Un contexte borné évite les changements de reconnaissance dus à des découpes serrées sans ajouter de délai de capture ni d'audio synthétique. L'éligibilité de durée est vérifiée avant le padding, et la recherche de début de parole et les gardes de silence restent actives.

Quand Whisper valide le début d’une phrase et garde des mots en attente, le décodage suivant reprend jusqu’à 100 ms avant la limite estimée. Ce chevauchement protège les mots courts qui commencent avant l’horodatage indiqué. Il utilise uniquement l’audio déjà en mémoire. L’historique de confirmation avance du nombre de mots validés.

La reconnaissance utilise un GPU compatible quand il est disponible, sinon le CPU. Mesurez la latence et la contention sur le matériel cible ; les vérifications en conteneur n'établissent pas les performances temps réel.

## Trouver le module responsable

Le code de l'application vit sous [`src/type_as_you_speak/`](https://github.com/iller7/type-as-you-speak/tree/master/src/type_as_you_speak). `cli.py` et `engine.py` conservent des réexportations de compatibilité, mais leurs modules ciblés possèdent la plupart des comportements :

**Le paquet `src/type_as_you_speak`, groupé par responsabilité**

```mermaid
flowchart TD
    subgraph ENTRY["Point d'entrée et distribution"]
        MAIN["__main__.py"] --> CLI["cli.py<br/>analyse les commandes tays et les distribue<br/>aux modules propriétaires ci-dessous"]
        FACADE["engine.py<br/>réexportations de compatibilité<br/>pour les appelants existants"]
    end

    subgraph CONTROL["Contrôle et cycle de vie"]
        CTL["lifecycle.py, system.py, status.py,<br/>keybind.py, autostart.py, tray.py<br/>verrou d'instance unique, démarrage/arrêt/toggle,<br/>contrat JSON d'état, conseils de touche de dictée,<br/>présence de l'icône et de l'auto-démarrage, restauration audio"]
    end

    subgraph CAPREC["Capture et reconnaissance"]
        AUDIO["audio.py, file_audio.py<br/>fournissent des blocs audio bornés"]
        CORE["session.py, models.py, engines.py,<br/>runtime.py, text.py<br/>VAD, décodage et validation des mots stables"]
        ENGINES["torch_backend.py, granite_asr.py,<br/>parakeet_asr.py<br/>adaptent les moteurs optionnels"]
        AUDIO --> CORE
        ENGINES -.-> CORE
    end

    subgraph OUTPUT["Sortie"]
        TYPE["typing.py avec les assistants Linux de system.py<br/>stdin de ydotool, repli presse-papiers,<br/>signalant honnêtement tapé vs copié"]
    end

    subgraph SETUPCFG["Installation et configuration"]
        SETUPM["setup.py, model_cache.py, input_tools.py<br/>vérification des prérequis et téléchargements<br/>de modèles explicites et validés"]
        CFGM["config.py, settings_store.py,<br/>config/default.toml<br/>résolvent et enregistrent les paramètres"]
    end

    subgraph SETTINGSUI["Interface de paramètres et moniteur"]
        GUIF["famille gui.py : gui_settings.py, gui_pages.py,<br/>gui_download.py, gui_status.py, …<br/>fenêtre de paramètres Qt et téléchargements"]
        MONITOR["monitor.py, monitor_state.py<br/>affichage du niveau, indépendant de Qt"]
    end

    subgraph PRIVACY["Confidentialité et application hors ligne"]
        PRIV["privacy.py, offline.py<br/>désactivent la télémétrie des dépendances et installent<br/>la garde réseau locale au processus"]
    end

    CLI --> CONTROL
    CLI --> SETUPCFG
    CLI --> SETTINGSUI
    PRIV -.->|"garde avant les imports d'inférence<br/>et la capture micro"| CAPREC
    CAPREC --> OUTPUT
```

Les imports d'inférence et la capture micro restent après l'application hors ligne. Les fichiers de configuration, les verrous, le JSON d'état et le cache de modèles sont des contrats partagés entre processus, pas de la mémoire Python partagée. `applet/` et `gnome-extension/` sont des intégrations first-party installées séparément, hors de ce paquet.

| Frontière | Modules | Contrat important |
| --- | --- | --- |
| Commandes et cycle de vie du processus | `cli.py`, `lifecycle.py`, `system.py`, `status.py`, `keybind.py` | Une instance de session/paramètres, JSON d'état stable, environnement enfant sûr, journaux bornés et restauration audio |
| Capture | `audio.py` | La vidange continue et le pré-roll borné préservent le début de parole ; l'EOF préserve le dernier bloc court |
| Reconnaissance et décisions de validation | `session.py`, `models.py`, `text.py`, `runtime.py` | Chargement VAD/modèle, audio en attente, stabilité des mots et validations en append-only ; l'appareil et l'état réellement résolus sont observables |
| Sortie bureau | `typing.py` et les helpers Linux dans `system.py` | Envoyer le texte dicté via stdin, conserver le repli presse-papiers et restaurer l'état audio précédent à la sortie/en cas d'échec |
| Configuration | `config.py`, `config/default.toml` | L'environnement remplace le TOML utilisateur, puis les valeurs par défaut. Les paramètres d'exécution se chargent pour la session. |
| Persistance des paramètres | `settings_store.py` | Save vérifie les destinations en double et fait des instantanés des originaux modifiés avant d'écrire les corrections, puis le TOML. Les écritures sur place conservent les permissions et les liens existants. Les nouveaux fichiers et les copies de récupération sont réservés au propriétaire. |
| Moteurs optionnels | `torch_backend.py`, `granite_asr.py`, `parakeet_asr.py` | Les paramètres vérifient les dépendances sans importer PyTorch. Les deux moteurs partagent la validation locale, le choix du périphérique et le chargement hors ligne. Chaque adaptateur conserve son décodeur. |
| Installation/cache du modèle | `setup.py`, `model_cache.py`, `granite_asr.py`, `parakeet_asr.py`, `gui_download.py` | Erreurs de téléchargement partagées, vérifications de fichiers locaux et validation du chargement CPU. Les workers Qt rapportent séparément les échecs de préchargement et d'outils. La CLI les mappe vers les codes de sortie 0 et 4 respectivement. |
| Interface des paramètres | `gui_settings.py`, `gui_pages.py`, `gui_help.py`, `gui_download.py` | Les deux fenêtres partagent les vues Aide et À propos. Les téléchargements et installations partagent le même cycle de vie Qt. Chaque tentative traite sa propre sortie et filtre les messages. |
| Affichage du niveau | `monitor_state.py`, `monitor.py` | La validation des mesures et l’historique des six dernières secondes fonctionnent sans Qt. La fenêtre pilote les minuteries et le rendu QML. |
| Confidentialité | `privacy.py`, `offline.py`, `engine.py` | Désactivations de télémétrie avant les imports d'inférence ; garde réseau du processus Linux avant l'exécution du modèle/des helpers |

Les Paramètres peuvent annuler les échecs d'écriture ordinaires entre répertoires. Des modifications concurrentes, un crash ou une coupure d'alimentation peuvent encore laisser des changements partiels. Au démarrage suivant après une interruption, cherchez les copies de récupération privées dans le [répertoire de configuration](configuration.md).

Whisper et Parakeet comparent les mots dans l’ordre avec la lecture précédente de l’audio restant. Chaque occurrence doit correspondre et respecter le délai configuré. Une modification de la ponctuation ou de l’ordre interrompt la validation. Les différences de casse sont acceptées. Les mots validés sont retirés de la comparaison suivante. Les pauses, la fin de session et la validation forcée utilisent la lecture courante. [#120](https://github.com/iller7/type-as-you-speak/issues/120) consigne la régression de churn et [#124](https://github.com/iller7/type-as-you-speak/issues/124) les correctifs de préservation du début de parole.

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
| `applet/` | Intégration QML KDE Plasma first-party installée séparément, utilisant le JSON d'état |
| `packaging/` | Définitions DEB/RPM/Arch/Flatpak, qualification en conteneur et build privé de l'input-helper |
| `packaging/third-party-notices/` | Textes de licence amont supplémentaires et manifeste (versions exactes, commits de release immuables, SHA256) préservés dans les paquets natifs |
| `scripts/` | Outils d'installation, d'audit de dépendances, de reconnaissance, de vérification de release, de vérification hors ligne des notices tierces et de documentation |
| `.github/` | Workflows CI/release/Pages, mises à jour de dépendances, libellés et modèles de contribution |
| `docs/` | Sources du site utilisateur et développeur ; la sortie générée reste ignorée |

[#20](https://github.com/iller7/type-as-you-speak/issues/20) maintient ces frontières de responsabilité. Déplacez ou divisez le code quand un problème de propriété concret l'exige ; aucun nouveau répertoire d'emballage ni framework n'est nécessaire pour naviguer dans l'application existante. Commencez par [Configuration des contributeurs](contributor-setup.md), puis choisissez les vérifications dans [Tests et plateformes](testing.md).

Les entrées de connexion de la barre système sélectionnent le lanceur d'installation plutôt que de présumer que l'interpréteur peut importer des modules privés des paquets natifs.

Monitor consomme la dernière transcription validée indépendamment des métadonnées du processus en direct : Stop retire l'état PID/niveau en direct, une nouvelle session efface l'état de capture précédent sous le verrou de session, et les lecteurs de transcription appliquent une durée d'affichage d'une heure avec suppression à l'accès. Voir [Confidentialité et sécurité](privacy.md) pour les limites de rétention sur disque.