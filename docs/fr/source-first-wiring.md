---
lang: fr
title: "Câblage source-first"
parent: Installer depuis les sources
nav_order: 5
translated_from: source-first-wiring.md
---

# Câblage source-first

<a id="source-first-wiring"></a>

Un checkout source n'a pas besoin de retoucher manuellement les liens du bureau pour devenir l'installation faisant autorité. `tays use-checkout <path>` pointe chaque surface vers le checkout — l'entrée de démarrage automatique de la barre système, l'entrée du menu des applications, le lien `tays` de votre PATH et, sur une installation à instantané gérée, le lien d'environnement que le lanceur de l'instantané traverse — et `tays use-snapshot` revient sur le même câblage. Les deux commandes tout valident avant de changer quoi que ce soit : un répertoire venv hérité, une installation gérée incomplète ou un lanceur étranger qui bloque le chemin est refusé plutôt que déplacé.

Chaque surface indique où vit l'installation et vers quel checkout le câblage pointe : `tays status` affiche le chemin d'installation et le câblage (son instantané `--json` porte les mêmes clés pour l'applet, l'extension GNOME et la barre système), l'info-bulle de la barre système et le panneau À propos des Paramètres affichent le chemin d'installation, et le coin de l'applet KDE ajoute une étiquette source-first — en couleur d'avertissement lorsque le câblage contredit l'installation en cours. La dérive est visible avant qu'une session ne se comporte mal.

L'installeur prend le relais d'un câblage actif en l'annonçant explicitement : `./install.sh` affiche `replacing source-first wiring at <path>`, restaure les liens enregistrés et câble l'instantané frais — sans refus, sans reprise en main silencieuse. `--prune` et `--rollback` refusent par-dessus un câblage actif ; exécutez d'abord `tays use-snapshot`.
