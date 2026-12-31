---
lang: fr
title: "Points d'entrée Python et processus"
parent: Architecture
nav_order: 1
translated_from: entry-points.md
---

# Points d'entrée Python et processus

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
