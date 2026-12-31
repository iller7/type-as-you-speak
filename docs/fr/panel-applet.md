---
lang: fr
title: "Applet de panneau (KDE Plasma)"
parent: Intégration bureau
nav_order: 3
translated_from: panel-applet.md
---

# Applet de panneau (KDE Plasma)

<a id="panel-applet-kde-plasma"></a>

Pour une icône de micro toujours présente dans votre panneau. L'applet est un pur contrôle — elle tourne dans `plasmashell` (aucun processus supplémentaire) et pilote `tays status --json` / `tays toggle` / `tays cancel` / `tays monitor` comme commandes éphémères :

- **Icône de micro grise** à l'arrêt, **rouge** pendant que la session est en direct.
- **Clic gauche** — une commande compacte : l'état (le modèle + où il tourne — nom du GPU, ou nom du CPU sur CPU), Start/Stop plus **Cancel** pendant que la session est en direct, un bouton **Monitor** et une roue dentée Settings (la version de l'application est dans le coin — à côté d'une étiquette source-first lorsqu'un checkout est câblé, en couleur d'avertissement lorsque le câblage contredit l'installation en cours ; voir [câblage source-first](install-source.md#source-first-wiring)) ; si une action échoue, la fenêtre contextuelle dit pourquoi au lieu de ne rien faire.
- **Clic droit** — Start/Stop (s'inverse selon l'état en direct), Cancel dictation (seulement pendant qu'une session tourne — elle jette la session là où Stop la finalise), Monitor, Settings.

La vérification d'état est adaptative (#440) : toutes les deux secondes pendant qu'une session tourne, toutes les quinze secondes à l'arrêt. Une action émise depuis l'applet actualise immédiatement l'état ; seules les modifications survenues ailleurs (par exemple une session arrêtée depuis un autre terminal) attendent la prochaine vérification.

`tays setup` l'installe automatiquement sous KDE Plasma — le bureau est détecté depuis `XDG_CURRENT_DESKTOP` / `XDG_SESSION_DESKTOP`, en repli sur la présence de `plasmashell` — avec le démarrage du plateau et l'entrée du menu d'applications. Les sources de l'applet sont livrées avec le paquet, donc cela fonctionne depuis pipx, les paquets de distribution et les dépôts ; `./install.sh` fait de même, et `--applet` force l'applet même quand la détection dit autre chose. Pour ne pas l'installer au setup, utilisez `tays setup --no-addons`. L'applet trouve `tays` dans vos emplacements habituels, et les icônes de micro vont dans votre thème d'icônes, là où Plasma cherche les icônes d'applet :

```bash
tays setup   # installe l'applet (avec le démarrage du plateau et l'entrée du menu)
# ou, manuellement (depuis un dépôt) :
#   mkdir -p ~/.local/share/icons/hicolor/scalable/apps
#   cp src/type_as_you_speak/icons/type-as-you-speak-idle.svg ~/.local/share/icons/hicolor/scalable/apps/
#   cp src/type_as_you_speak/icons/type-as-you-speak-active.svg ~/.local/share/icons/hicolor/scalable/apps/
#   cp -r src/type_as_you_speak/data/applet ~/.local/share/plasma/plasmoids/org.iller7.tays
```

Ensuite, faites un clic droit sur votre panneau → **Add Widgets…** → cherchez "type-as-you-speak" → ajoutez.

**Mettre l'applet à jour :** retirez-la du panneau, relancez l'étape d'installation, rajoutez-la. Plasma garde en mémoire la version qu'il a chargée la première fois pendant toute la durée de la session — si l'applet se comporte toujours mal après retrait/ajout, c'est la session en cours elle-même qui retient l'ancien code, et une déconnexion du bureau (ou un redémarrage de `plasmashell`) est le correctif à appliquer une seule fois.

**Retirer l'applet :** retirez d'abord le widget du panel, puis `rm -rf "${XDG_DATA_HOME:-~/.local/share}/plasma/plasmoids/org.iller7.tays"`. `tays uninstall` affiche ces commandes exactes mais ne les exécute jamais — l'applet est hors de ce que l'application supprime elle-même.
