---
lang: fr
title: "Lire et modifier le code source"
parent: Architecture
nav_order: 2
translated_from: reading-source.md
---

# Lire et modifier le code source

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
