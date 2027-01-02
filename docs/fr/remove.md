---
lang: fr
title: "Supprimer l'installation"
parent: Installation
nav_order: 6
translated_from: remove.md
---

# Supprimer l'installation

`tays uninstall` est la commande de suppression pour chaque voie d'installation — le paquet Debian/Ubuntu, le RPM Fedora, le paquet Arch, l'arbre d'installation instantané, le câblage source-first, pipx. Cette page est le contrat de suppression inter-voies : les [guides de paquetage](install.md) portent les étapes de mise à jour de votre distribution et renvoient ici pour la suppression.

{% include page-outline.md %}

## La commande de suppression

La suppression est réservée au terminal par conception — elle demande un consentement dans le terminal et s'exécute après que la dictation, le monitor et la barre système se sont arrêtés. Arrêtez la dictation, fermez le monitor et quittez la barre système d'abord, puis lancez-la depuis un terminal.

`tays uninstall` détecte la voie et chaque surface bureau que l'application a pu placer, affiche le plan exact — ce qui sera supprimé, ce qui est conservé (la configuration, le cache de modèles et l'historique des sessions par défaut) — et n'applique que les étapes que vous approuvez. Une icône de barre en cours est arrêtée dans le cadre du plan approuvé, avant que ses icônes de thème ne partent, afin que son icône et son enregistrement de barre ne survivent pas à la suppression. Refuser, ou une exécution non interactive, laisse le système inchangé ; rien n'est supprimé partiellement. Une session de dictation en cours bloque la suppression tant qu'elle n'est pas arrêtée, et l'historique des sessions se voit proposer une copie avant que l'arbre d'installation ne l'emporte, afin qu'il ne soit jamais perdu silencieusement.

## Ce qui part, ce qui reste, ce qui vous revient

- **Conservé par défaut** — la configuration, le cache de modèles et l'historique des sessions, afin qu'une réinstallation préserve vos réglages. L'historique se voit proposer une copie avant la suppression.
- **Affiché, jamais exécuté** — les étapes que l'application ne peut pas ou ne doit pas posséder : le gestionnaire de paquets de la distribution (`sudo apt remove type-as-you-speak` sur Debian/Ubuntu, `sudo dnf remove type-as-you-speak` sur Fedora, `sudo pacman -R type-as-you-speak` sur Arch) et pipx (`pipx uninstall type-as-you-speak`, ou supprimez votre venv, puis retirez les mêmes entrées bureau — la voie pipx/pip n'exige pas d'arbre d'installation).
- **Proposé sous consentement** — les modules complémentaires que l'application a installés ; voir [les modules complémentaires](#les-modules-complémentaires-que-lapplication-a-installés) ci-dessous.
- **Laissé à votre soin** — la touche Dictée. Quand le plan supprime le lanceur du PATH, il embarque un rappel : un lien créé à partir de la commande `tays keybind` nomme ce lanceur et ne fonctionne plus une fois celui-ci supprimé — retirez-le des paramètres de raccourcis de votre bureau.

Un checkout source depuis lequel vous lancez la commande est votre propre code et reste intact.

## Les modules complémentaires que l'application a installés

Les modules complémentaires optionnels vivent dans leurs propres lieux : l'applet de panneau KDE (`${XDG_DATA_HOME:-~/.local/share}/plasma/plasmoids/org.iller7.tays`) et l'extension GNOME Shell (`~/.local/share/gnome-shell/extensions/tays@iller7-github`). `tays uninstall` propose de supprimer les deux sous consentement : pour l'applet KDE, si la disposition de votre panel y fait encore référence, on vous guide pour retirer d'abord le widget du panel (clic droit sur le widget → Retirer le widget du panel) — l'application ne peut pas faire cette opération bureau à votre place ; l'extension GNOME est désactivée avant que ses fichiers ne partent. Un refus — ou une exécution non interactive — affiche les commandes exactes à la place ; les modules complémentaires que l'application n'a pas installés ne sont jamais touchés. Leurs étapes d'installation sont dans l'[intégration bureau](desktop-integration.md).

## Procédure manuelle de repli

La procédure manuelle reste la solution de repli — par exemple quand l'application elle-même est cassée — et couvre les mêmes surfaces : l'arbre d'installation, le lien PATH, les entrées bureau et les icônes, la page de manuel mise en scène, les complétions shell, les caches Qt de l'application et l'état du câblage.

```bash
# L'arbre d'installation : environnements, lanceur, liens et verrou d'installation.
rm -rf "${TAYS_HOME:-$HOME/.local/share/type-as-you-speak}"

# Le lanceur stable sur votre PATH (rm -f est sans effet s'il est absent).
rm -f "$HOME/.local/bin/tays"

# L'entrée d'autostart de la barre système et l'entrée du menu bureau.
rm -f "${XDG_CONFIG_HOME:-$HOME/.config}/autostart/type-as-you-speak-tray.desktop"
rm -f "${XDG_DATA_HOME:-$HOME/.local/share}/applications/type-as-you-speak.desktop"

# Les icônes que l'installeur a placées dans votre thème hicolor : l'icône du
# menu bureau, plus la paire grise/rouge d'état quand l'applet KDE est installée.
rm -f "${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor/scalable/apps/type-as-you-speak.svg" \
      "${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor/scalable/apps/type-as-you-speak-idle.svg" \
      "${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor/scalable/apps/type-as-you-speak-active.svg"

# La page de manuel et les complétions shell que l'installeur source a mises en scène.
rm -f "${XDG_DATA_HOME:-$HOME/.local/share}/man/man1/tays.1"
rm -f "${XDG_DATA_HOME:-$HOME/.local/share}/bash-completion/completions/tays"
rm -f "${XDG_DATA_HOME:-$HOME/.local/share}/zsh/site-functions/_tays"

# Les répertoires de cache Qt de l'application — le nom actuel et l'ancien.
# Ce sont des résidus régénérables, leur suppression est donc toujours sûre.
rm -rf "${XDG_CACHE_HOME:-$HOME/.cache}/type-as-you-speak" \
       "${XDG_CACHE_HOME:-$HOME/.cache}/tays"

# L'état du câblage source-first : sans lui, `tays` résout à nouveau vers
# l'installation instantanée (ou votre PATH) au lieu du checkout.
rm -f "${XDG_STATE_HOME:-$HOME/.local/state}/type-as-you-speak/wiring.json"
```

L'historique des sessions est le seul fichier personnel dans l'arbre par défaut : l'entreposage `history.db` vit sous `$XDG_DATA_HOME/type-as-you-speak/`, qui est la racine de l'arbre d'installation quand `TAYS_HOME` n'est pas défini. `tays uninstall` propose de le copier avant la suppression (sous `type-as-you-speak-history.db` à côté du répertoire de données) ; la procédure manuelle supprime l'arbre sans demander — copiez-le vous-même si vous voulez le garder.

## Après la suppression

`tays setup` recrée les entrées d'autostart de la barre système et du menu bureau — et l'icône du menu bureau — depuis l'environnement qui l'exécute ; il ne supprime jamais une installation. Après la suppression, n'exécutez pas `tays setup` depuis un checkout sauf si vous voulez câbler une nouvelle installation. Les caches du menu et des icônes bureau se rafraîchissent à la prochaine connexion ; `gtk-update-icon-cache -f --ignore-theme-index` sur le répertoire hicolor rafraîchit les icônes immédiatement quand cet outil est installé.
