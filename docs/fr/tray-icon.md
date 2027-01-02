---
lang: fr
title: "Icône de la barre système"
parent: Intégration bureau
nav_order: 5
translated_from: tray-icon.md
---

# Icône de la barre système

L'**icône de la barre système** freedesktop standard est la même surface sur chaque bureau — la même paire grise/rouge de micros, la même ligne d'état, les mêmes commandes rapides — mais qu'elle *apparaisse* dépend de l'hôte de barre système de votre bureau ; voir [Compatibilité par bureau](desktop-compatibility.md#desktop-compatibility) ci-dessous. Sous KDE, vous pouvez aussi placer l'[applet de panneau](panel-applet.md#panel-applet-kde-plasma), et sous GNOME Shell l'[extension de panneau](panel-extension.md#panel-extension-gnome-shell), dans le panneau ; l'une comme l'autre peut coexister avec la barre système :

```bash
tays tray
```

- **Icône de micro grise** à l'arrêt, **rouge** pendant que la session est en direct — la même paire et la même ligne d'état que l'applet affiche, lue chaque seconde en interne via `gui_status.py` (les mêmes données que `tays status --json` ; la ligne est aussi l'info-bulle de l'icône, qui porte la version de l'application et l'indication du câblage source-first lorsqu'il est actif).
- **Clic gauche** — la commande de dictée rapide : à l'arrêt, elle **démarre la dictation et ouvre la fenêtre Monitor** ; pendant l'enregistrement, elle **arrête la dictation** et laisse la fenêtre Monitor ouverte (elle conserve la transcription après la fin de la session). Un double-clic compte comme un seul clic. Il n'y a volontairement pas de fenêtre contextuelle : une appli de barre système ne peut pas en dessiner une placée à côté de l'icône — sous Wayland, c'est le bureau, pas l'application, qui place les fenêtres — et un seul comportement sur chaque bureau vaut mieux que deux. La fenêtre Monitor est la surface visuelle partout.
- **Clic droit** — Start/Stop, Cancel dictation (seulement pendant qu'une session tourne — elle jette la session là où Stop la finalise), Monitor, Settings et **Quit tray icon**.

C'est une surface passive exactement comme l'applet : elle lit l'état que le moteur publie déjà et pilote la CLI (`tays toggle`, `tays cancel`, `tays monitor --detach`) — elle ne touche jamais le micro ni le clavier, et une seule instance tourne à la fois (un second `tays tray` est un no-op propre).

Elle est activée par défaut (`tray_visible = true`) :

- **Paquets et installateur de sources** installent l'entrée d'auto-démarrage standard, donc l'icône est présente dès la première installation.
- **`tays setup`** écrit l'entrée d'auto-démarrage par utilisateur pour les installations pip/pipx. Si une entrée système d'un paquet de distribution existe déjà (le répertoire d'auto-démarrage système, ou une entrée de menu sous `XDG_DATA_DIRS`), setup saute la copie par utilisateur au lieu de la masquer, et indique ce qu'il a sauté et pourquoi (#585).
- **La fenêtre de paramètres** a l'interrupteur (Settings → **Desktop** → "Show the system tray icon (and at login)"). C'est une surface d'interface, pas un réglage du moteur : le changement s'applique aussitôt — démarre ou arrête l'icône — et écrit/supprime l'entrée d'auto-démarrage par utilisateur (décocher la masque avec `Hidden=true`, ce qui masque aussi l'entrée système qu'un paquet a pu installer).

La barre système cède la place à l'add-on de panneau automatiquement : lorsque l'[extension de panneau](panel-extension.md#panel-extension-gnome-shell) GNOME Shell est activée, ou que l'[applet](panel-applet.md#panel-applet-kde-plasma) KDE est placé dans le panneau, `tays tray` se termine avant de dessiner son icône, afin que le panneau affiche une seule icône et non deux — aucun interrupteur dans les paramètres n'est nécessaire. Sur un bureau sans hôte de barre système du tout, `tays tray` le dit et se termine au lieu de tourner invisiblement — utilisez `tays monitor` ou liez `tays toggle`.
