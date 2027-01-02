---
lang: fr
title: "Parcours : l'installation PyPI"
parent: Installation
nav_order: 8
translated_from: install-pypi-walkthrough.md
---

# Parcours : l'installation PyPI

Un parcours étape par étape du chemin du nouvel utilisateur sur une machine propre, pour vérifier l'installation [PyPI](install-pypi.md) de bout en bout. Chaque étape indique ce qu'il faut lancer et ce que vous devriez voir ; un écart est un défaut à signaler, pas à contourner. Lancez les étapes dans l'ordre sur une machine qui n'a jamais eu `tays` installée.

## 1. Installer le paquet

```bash
pip install "tays[gui]"
tays --version
```

Attendez-vous à ce que pip résolve et installe `tays` avec son extra `[gui]` sans erreur, et que `tays --version` affiche la version installée (`tays Dictation X.Y.Z`). Si la commande est introuvable, le répertoire des scripts de l'installation n'est pas dans votre `PATH`.

## 2. Vérifier l'environnement

```bash
tays status
tays setup
```

Attendez-vous à ce que `tays status` signale l'état de l'installation et du moteur ; que `tays setup` liste ce qui manque et propose la correction d'entrée sous consentement, en affichant chaque commande avant de l'exécuter. Rien n'est accordé ni modifié en silence. Voir [Prérequis](requirements.md) pour la liste complète des composants.

## 3. Premier lancement et intégration bureau

Ouvrez l'application — l'entrée de la barre système apparaît à votre prochaine connexion, ou lancez `tays gui` maintenant.

Attendez-vous à ce que la fenêtre Monitor s'ouvre sur l'onglet Settings, et que son onglet System signale l'état de la saisie. L'icône de la barre système ne s'affiche que lorsqu'un hôte StatusNotifier est sur le bus de session ; sans lui elle apparaît comme un espace réservé. Voir [Premier lancement et modèles](install-first-run.md).

## 4. Télécharger et vérifier un modèle

Dans la fenêtre de paramètres, choisissez un moteur et un modèle, appuyez sur **Download**, puis **Verify** — ou lancez `tays download` pour la configuration enregistrée.

Attendez-vous à ce que le modèle se télécharge et se valide localement sur CPU, et que la ligne du modèle affiche l'état validé. Le traitement strictement hors ligne reste activé pendant tout le processus ; le téléchargement est la seule étape réseau.

## 5. Démarrer la dictée

Appuyez sur **Start** (ou liez le raccourci et utilisez-le depuis votre application au focus).

Attendez-vous à ce que le microphone s'ouvre, que la parole soit saisie dans la fenêtre au focus, et que la ligne d'état confirme la session. L'arrêt vide la phrase finale. Voir [Utilisation de la dictation](usage.md).

## 6. Supprimer l'installation

```bash
tays uninstall
```

Attendez-vous à ce que `tays uninstall` détecte la voie, affiche le plan exact et les commandes pour les étapes qui ne sont pas les siennes, et supprime l'installation avec votre consentement. Voir [Supprimer l'installation](remove.md).
