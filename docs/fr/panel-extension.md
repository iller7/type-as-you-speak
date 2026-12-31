---
lang: fr
title: "Extension de panneau (GNOME Shell)"
parent: Intégration bureau
nav_order: 4
translated_from: panel-extension.md
---

# Extension de panneau (GNOME Shell)

<a id="panel-extension-gnome-shell"></a>

L'équivalent GNOME Shell de l'[applet de panneau](panel-applet.md#panel-applet-kde-plasma) : une icône de micro toujours présente dans la barre supérieure. L'extension est un pur contrôle — elle tourne dans `gnome-shell` (aucun processus supplémentaire) et pilote `tays status --json` / `tays toggle` / `tays cancel` / `tays monitor` comme commandes éphémères :

- **Icône de micro grise** à l'arrêt, **rouge** pendant que la session est en direct.
- **Clic** — le menu affiche l'état (le modèle + où il tourne — nom du GPU, ou nom du CPU sur CPU — plus l'indication du câblage source-first lorsqu'il est actif), un indicateur de niveau vocal en direct pendant que la session est en direct, Start/Stop, Cancel dictation (seulement pendant que la session est en direct), **Monitor** et **Settings** ; si une action échoue, le menu dit pourquoi au lieu de ne rien faire.
- **Sans l'application installée** — le menu affiche "● Not installed" et une seule entrée **Install tays Dictation…** qui ouvre la [page d'installation](install.md) dans votre navigateur. Start/Stop, **Monitor** et **Settings** reprennent leur place dès que l'application est installée — aucune déconnexion nécessaire ; le panneau se revérifie de lui-même.

La vérification d'état est adaptative (#440) : toutes les deux secondes pendant qu'une session tourne, toutes les quinze secondes à l'arrêt. Une action émise depuis le menu actualise immédiatement l'état ; seules les modifications survenues ailleurs (par exemple une session arrêtée depuis un autre terminal) attendent la prochaine vérification.

L'indicateur lit le fichier de niveau local que le moteur publie pendant qu'une session est en direct ; rien ne quitte la machine. L'extension déclare la prise en charge de GNOME Shell 45 à 51 dans ses métadonnées.

`tays setup` l'installe et l'active automatiquement sous GNOME, détecté de la même façon ; `./install.sh` fait de même, et `--gnome-extension` force l'extension. Pour ne pas l'installer au setup, utilisez `tays setup --no-addons`. L'extension trouve `tays` dans vos emplacements habituels :

```bash
tays setup   # installe et active l'extension
# ou, manuellement (depuis un dépôt) :
#   mkdir -p ~/.local/share/gnome-shell/extensions
#   cp -r src/type_as_you_speak/data/gnome-extension ~/.local/share/gnome-shell/extensions/tays@iller7-github
#   gnome-extensions enable tays@iller7-github
```

Le bouton apparaît dans la barre supérieure aussitôt ; sinon, déconnectez-vous et reconnectez-vous (le shell met la liste des extensions en cache).

**Mettre l'extension à jour :** relancez l'étape d'installation — elle remplace les fichiers et réactive l'extension. Si le bouton du panneau se comporte toujours mal après cela, c'est le shell en cours qui retient l'ancien code, et une déconnexion du bureau est le correctif à appliquer une seule fois.

**Retirer l'extension :** désactivez-la d'abord (`gnome-extensions disable tays@iller7-github`), puis `rm -rf ~/.local/share/gnome-shell/extensions/tays@iller7-github`. `tays uninstall` affiche ces commandes exactes mais ne les exécute jamais — l'extension est hors de ce que l'application supprime elle-même.
