---
lang: fr
title: "Exécuter l'application sur Linux"
parent: Configuration des contributeurs
nav_order: 3
translated_from: setup-run.md
---

# Exécuter l'application sur Linux

Suivez les [exigences système](install-source.md) pour ffmpeg, `pactl`, un accès de saisie ydotool/client-daemon compatible, les outils de presse-papiers, les notifications et libseccomp. `tays setup` diagnostique les outils et crée une configuration d'exemple ; avec votre accord, il peut installer les paquets système manquants (pile de saisie, runtime GPU, outil de documentation), mais il n'accorde pas les permissions d'appareil.

```sh
uv run --locked tays setup
uv run --locked tays download
uv run --locked tays start
```

La commande de téléchargement récupère le modèle sélectionné par votre configuration — `small.en` par défaut, le même modèle que `tays setup` signale comme manquant —, accède délibérément au service public de modèles et valide le modèle local. Aucun remplacement d'environnement n'est nécessaire : le traitement strictement hors ligne et le choix automatique du périphérique sont déjà les valeurs par défaut de la configuration ; ne passez un nom de modèle à `tays download` que pour récupérer un modèle supplémentaire sans changer la sélection. 

La commande de démarrage capture ensuite votre micro et tape dans la fenêtre active : utilisez un éditeur de texte jetable et des phrases de test synthétiques. Arrêtez avec Ctrl+C. Le traitement strictement hors ligne reste activé ; gardez-le activé pendant le développement du chemin de dictation. Voir [Confidentialité et sécurité](privacy.md) pour la garde du processus et [configuration](configuration.md) pour la précédence des remplacements et l'emplacement des fichiers.

Pour inspecter l'interface des paramètres, exécutez `uv run --locked tays gui` (un alias qui ouvre la fenêtre Monitor sur l'onglet Settings). Utilisez les tests GUI pour les vérifications automatisées ; ne laissez pas les tests ordinaires capturer un micro ni envoyer de la saisie au bureau. 

L'environnement de développement ne fournit pas les bibliothèques d'exécution CUDA : une machine avec un GPU NVIDIA démarre donc la dictation sur CPU (int8) — le premier chargement lent est ce repli, pas un blocage. L'offre de `tays setup` ci-dessus est la voie produit ; l'alternative sans surveillance est un seul `uv sync --locked --extra gui --extra cuda`, après quoi `tays` s'exécute comme documenté ci-dessus. La validation matérielle réelle est décrite dans [reconnaissance GPU explicite](test-evidence.md).
