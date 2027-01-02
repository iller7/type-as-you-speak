---
lang: fr
title: "Compatibilité par bureau"
parent: Intégration bureau
nav_order: 6
translated_from: desktop-compatibility.md
---

# Compatibilité par bureau

<a id="desktop-compatibility"></a>

La GUI est du Qt pur sur les standards freedesktop — des fenêtres ordinaires, le protocole de barre système StatusNotifierItem, la spécification XDG d'auto-démarrage — sans outil spécifique à un bureau requis nulle part. Ce qui varie par bureau, c'est l'habillage autour de ces standards :

| Bureau | Fenêtres Monitor / Settings | Icône de la barre système | Touche de dictée | Auto-démarrage à la connexion |
| --- | --- | --- | --- | --- |
| KDE Plasma | oui | oui — hôte de barre système natif (ou l'[applet de panneau](panel-applet.md#panel-applet-kde-plasma)) | étapes guidées | oui |
| GNOME | oui | nécessite l'extension AppIndicator¹ (ou l'[extension de panneau](panel-extension.md#panel-extension-gnome-shell)) | étapes guidées (extension Custom Shortcut) | oui |
| XFCE | oui | oui — hôte de barre système natif | appliqué par l'application | oui |
| Cinnamon | oui | barre système de l'ère X11 seulement² | orientation générique | oui |
| MATE | oui | barre système de l'ère X11 seulement² | orientation générique | oui |
| Sway / Hyprland / autres WM | oui | via l'hôte de barre de votre barre (ex. waybar) | Sway/Hyprland : écrit par l'application ; autres : orientation générique | le mécanisme propre à votre compositeur |

¹ GNOME Shell ne rend pas lui-même les icônes de barre système : activez l'extension *AppIndicator and KStatusNotifierItem Support* (Ubuntu l'active par défaut ; la plupart des autres distributions la livrent comme paquet `gnome-shell-extension-appindicator`). La fenêtre Monitor — la surface visuelle principale — n'est pas affectée.

² L'icône de la barre système est le `QSystemTrayIcon` de Qt : sous Linux, elle parle le protocole D-Bus **StatusNotifierItem** de freedesktop (les hôtes documentés par Qt incluent KDE, GNOME, Xfce et LXQt) et, pour les gestionnaires de fenêtres X11, le plus ancien protocole **XEmbed**. KDE et XFCE hébergent StatusNotifierItem nativement ; les barres de Cinnamon et MATE sont antérieures — elles hébergent à la place des indicateurs XEmbed/xapp de l'ère X11 ([linuxmint/cinnamon#9176](https://github.com/linuxmint/cinnamon/issues/9176)) — et les sessions Wayland n'ont pas de XEmbed vers quoi retomber (l'applet de barre de Cinnamon est X11 uniquement, [linuxmint/cinnamon#14210](https://github.com/linuxmint/cinnamon/issues/14210) ; la barre Wayland de MATE 1.28 n'affiche que des applets de style indicateur). Là où aucun hôte de barre système ne répond, `tays tray` le dit et se termine avec une orientation au lieu de tourner invisiblement. La barre système installe la paire gris/rouge dans le thème d'icônes de l'utilisateur au démarrage, afin que les hôtes qui rendent par nom de thème affichent l'icône réelle et la permutent en place, même sur une vérification fraîche ou après qu'une désinstallation a vidé le thème.

Les fenêtres ne sont pas affectées par rien de tout ceci : les fenêtres Monitor et Settings sont des fenêtres d'application ordinaires sur n'importe quel gestionnaire de fenêtres X11 ou compositeur Wayland. L'auto-démarrage à la connexion est l'entrée XDG standard (`~/.config/autostart/type-as-you-speak-tray.desktop`), que les bureaux conformes — GNOME, KDE, XFCE, Cinnamon, MATE, LXQt — exécutent à la connexion. Une chose qu'aucun bureau ne peut faire pour l'application : sous Wayland, c'est le compositeur, pas l'application, décide de l'empilement des fenêtres, donc il n'existe aucune requête "keep above" côté client nulle part — le bouton Pin on top de Monitor explique plutôt le contrôle propre à votre bureau (X11 est l'exception, où le drapeau fonctionne) ; sous KDE Plasma, le bouton est masqué entièrement et la case à cocher des Paramètres porte le chemin du bureau (#1029).
