---
lang: fr
title: "Trouver le module responsable"
parent: Architecture
nav_order: 4
translated_from: responsible-module.md
---

# Trouver le module responsable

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
