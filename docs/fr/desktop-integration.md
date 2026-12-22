---
lang: fr
title: "Intégration bureau"
nav_order: 4
translated_from: desktop-integration.md
---

# Intégration bureau

Les surfaces bureau de l'application — la fenêtre Monitor, l'applet de panneau KDE, l'extension de panneau GNOME Shell et l'icône de la barre système — et ce qui varie par bureau.

{% include page-outline.md %}

## Fenêtre Monitor

La surface de capture en direct est une fenêtre distincte et passive : `tays monitor`, ou le bouton Monitor de l'applet ou de la barre système. Elle reflète la session — une forme d'onde défilante de votre activité vocale (amplitude seulement, jamais le contenu audio) plus la transcription exacte de ce que le moteur a validé — en lisant les fichiers d'état que le moteur écrit déjà, donc elle ne capte jamais le focus clavier (le moteur écrit dans la fenêtre que vous avez mise au focus, par ex. votre éditeur).

Monitor actualise la forme d’onde et la transcription dès que l’onglet Live redevient visible. Changer d’onglet, réduire ou masquer la fenêtre suspend ces mises à jour et efface le texte de la vue masquée. Monitor continue de vérifier l’âge du fichier pour gérer son expiration. Les commandes de session restent disponibles dans tous les onglets.

**Copy** récupère la transcription quand vous avez terminé (explicite — rien n'est copié automatiquement) ; Start/Stop, Cancel et Pin-on-top se trouvent dans la fenêtre elle-même — le bouton Cancel n'est activé que pendant qu'une session tourne, et jette la session (rien n'est tapé) là où Stop la finalise. Pin-on-top est un comportement X11 : sous Wayland, le bureau possède l'empilement (il n'existe pas de requête "stay on top" côté client), donc le bouton explique plutôt le contrôle propre à votre bureau — sous KDE, faites un clic droit sur la barre de titre et choisissez **Keep Above Others**.

La fenêtre héberge aussi les paramètres — les onglets, le panneau Help et **Save** sont documentés dans [Fenêtre de paramètres](settings-window.md) — avec la barre d'état partagée au-dessus de chaque onglet. Elle sert à dicter tout en regardant ce qu'il a entendu, ou à revoir ce que vous avez dicté dans un champ.

La transcription reste visible et copiable après Stop pendant jusqu'à une heure à compter de sa dernière mise à jour, ou jusqu'au démarrage de la session suivante. Elle utilise un fichier d'état local `0600` ; Monitor supprime les données expirées quand il les lit. Si l'application est fermée, ces octets restent sur le disque jusqu'au prochain accès de Monitor ou jusqu'à ce qu'une nouvelle session les efface. C'est une commodité pour la dernière session, pas un effacement sécurisé ni un service de suppression en arrière-plan ; rien ne quitte la machine.

<a id="review-mode"></a>

## Mode revue

Avec le [mode revue](configuration.md#mode-revue), une session terminée ouvre la fenêtre de revue au-dessus — le texte retenu, modifiable, avec **Insert** et **Cancel**. Ce qu'Insert peut faire dépend des règles de focus du bureau, et la fenêtre indique laquelle s'applique avant que vous vous engagiez :

- **X11 — n'importe quel gestionnaire de fenêtres, sessions KDE et GNOME en X11 inclus** — au mieux : quand l'outil `xdotool` est installé (facultatif — l'application n'ajoute aucune dépendance), la session enregistre la fenêtre où vous dictiez à sa fin, et Insert remet cette fenêtre au focus et tape le texte exactement une fois. Sans `xdotool`, ou quand la remise au focus échoue (la fenêtre a disparu, ou le serveur d'affichage refuse la requête), Insert se dégrade vers le presse-papiers plutôt que de taper dans une fenêtre au focus inconnue. Une limite est inhérente à la remise au focus X11 et reste au mieux : si la fenêtre enregistrée a disparu et que son identifiant a été réutilisé par une autre fenêtre, la remise au focus « réussit » — rien ne peut les distinguer — et le texte y atterrit.
- **Wayland — KDE Plasma, GNOME, Sway, Hyprland et autres compositeurs** — le compositeur possède le focus et l'empilement, et il n'existe pas de requête générique de remise au focus côté client (la même frontière qui fait de Pin-on-top un contrôle côté bureau ci-dessus). Insert copie donc le texte dans le presse-papiers : mettez la fenêtre cible au focus et collez (Ctrl+V). C'est le comportement documenté sur chaque bureau Wayland, pas un état d'échec.
- **Cancel** jette le texte retenu ; rien n'est tapé ni confirmé nulle part tant que vous ne choisissez pas. Une session en cours dispose de la même annulation avant même que la fenêtre de revue ne s'ouvre : `tays cancel` (offerte par le menu de la barre système, l'applet, l'extension et la barre d'état pendant qu'une session tourne) jette le tampon retenu de la session avec cette même sémantique.

<a id="panel-applet-kde-plasma"></a>

## Applet de panneau (KDE Plasma)

Pour une icône de micro toujours présente dans votre panneau. L'applet est un pur contrôle — elle tourne dans `plasmashell` (aucun processus supplémentaire) et pilote `tays status --json` / `tays toggle` / `tays cancel` / `tays monitor` comme commandes éphémères :

- **Icône de micro grise** à l'arrêt, **rouge** pendant que la session est en direct.
- **Clic gauche** — une commande compacte : l'état (le modèle + où il tourne — nom du GPU, ou nom du CPU sur CPU), Start/Stop plus **Cancel** pendant que la session est en direct, un bouton **Monitor** et une roue dentée Settings (la version de l'application est dans le coin) ; si une action échoue, la fenêtre contextuelle dit pourquoi au lieu de ne rien faire.
- **Clic droit** — Start/Stop (s'inverse selon l'état en direct), Cancel dictation (seulement pendant qu'une session tourne — elle jette la session là où Stop la finalise), Monitor, Settings.

Installez-la (nécessite l'application installée comme ci-dessus — l'applet trouve `tays` dans vos emplacements habituels ; les icônes de micro vont dans votre thème d'icônes, là où Plasma cherche les icônes d'applet) :

```bash
cd type-as-you-speak
./install.sh --applet
# ou, manuellement :
#   mkdir -p ~/.local/share/icons/hicolor/scalable/apps
#   cp src/type_as_you_speak/icons/type-as-you-speak-idle.svg ~/.local/share/icons/hicolor/scalable/apps/
#   cp src/type_as_you_speak/icons/type-as-you-speak-active.svg ~/.local/share/icons/hicolor/scalable/apps/
#   cp -r applet ~/.local/share/plasma/plasmoids/org.iller7.tays
```

Ensuite, faites un clic droit sur votre panneau → **Add Widgets…** → cherchez "type-as-you-speak" → ajoutez.

**Mettre l'applet à jour :** retirez-la du panneau, relancez l'étape d'installation, rajoutez-la. Plasma garde en mémoire la version qu'il a chargée la première fois pendant toute la durée de la session — si l'applet se comporte toujours mal après retrait/ajout, c'est la session en cours elle-même qui retient l'ancien code, et une déconnexion du bureau (ou un redémarrage de `plasmashell`) est le correctif à appliquer une seule fois.

<a id="panel-extension-gnome-shell"></a>

## Extension de panneau (GNOME Shell)

L'équivalent GNOME Shell de l'[applet de panneau](#panel-applet-kde-plasma) : une icône de micro toujours présente dans la barre supérieure. L'extension est un pur contrôle — elle tourne dans `gnome-shell` (aucun processus supplémentaire) et pilote `tays status --json` / `tays toggle` / `tays cancel` / `tays monitor` comme commandes éphémères :

- **Icône de micro grise** à l'arrêt, **rouge** pendant que la session est en direct.
- **Clic** — le menu affiche l'état (le modèle + où il tourne — nom du GPU, ou nom du CPU sur CPU), un indicateur de niveau vocal en direct pendant que la session est en direct, Start/Stop, Cancel dictation (seulement pendant que la session est en direct), **Monitor** et **Settings** ; si une action échoue, le menu dit pourquoi au lieu de ne rien faire.
- **Sans l'application installée** — le menu affiche "● Not installed" et une seule entrée **Install type-as-you-speak…** qui ouvre la [page d'installation](install.md) dans votre navigateur. Start/Stop, **Monitor** et **Settings** reprennent leur place dès que l'application est installée — aucune déconnexion nécessaire ; le panneau se revérifie de lui-même.

L'indicateur lit le fichier de niveau local que le moteur publie pendant qu'une session est en direct ; rien ne quitte la machine. L'extension déclare la prise en charge de GNOME Shell 45 à 51 dans ses métadonnées.

Installez-la (nécessite l'application installée comme ci-dessus — l'extension trouve `tays` dans vos emplacements habituels) :

```bash
cd type-as-you-speak
./install.sh --gnome-extension
# ou, manuellement :
#   mkdir -p ~/.local/share/gnome-shell/extensions
#   cp -r gnome-extension ~/.local/share/gnome-shell/extensions/tays@iller7-github
#   gnome-extensions enable tays@iller7-github
```

Le bouton apparaît dans la barre supérieure aussitôt ; sinon, déconnectez-vous et reconnectez-vous (le shell met la liste des extensions en cache).

**Mettre l'extension à jour :** relancez l'étape d'installation — elle remplace les fichiers et réactive l'extension. Si le bouton du panneau se comporte toujours mal après cela, c'est le shell en cours qui retient l'ancien code, et une déconnexion du bureau est le correctif à appliquer une seule fois.

## Icône de la barre système

L'**icône de la barre système** freedesktop standard est la même surface sur chaque bureau — la même paire grise/rouge de micros, la même ligne d'état, les mêmes commandes rapides — mais qu'elle *apparaisse* dépend de l'hôte de barre système de votre bureau ; voir [Compatibilité par bureau](#desktop-compatibility) ci-dessous. Sous KDE, vous pouvez aussi placer l'[applet de panneau](#panel-applet-kde-plasma), et sous GNOME Shell l'[extension de panneau](#panel-extension-gnome-shell), dans le panneau ; l'une comme l'autre peut coexister avec la barre système :

```bash
tays tray
```

- **Icône de micro grise** à l'arrêt, **rouge** pendant que la session est en direct — la même paire et la même ligne d'état que l'applet affiche, lue chaque seconde en interne via `gui_status.py` (les mêmes données que `tays status --json` ; la ligne est aussi l'info-bulle de l'icône).
- **Clic gauche** — la commande de dictée rapide : à l'arrêt, elle **démarre la dictation et ouvre la fenêtre Monitor** ; pendant l'enregistrement, elle **arrête la dictation** et laisse la fenêtre Monitor ouverte (elle conserve la transcription après la fin de la session). Un double-clic compte comme un seul clic. Il n'y a volontairement pas de fenêtre contextuelle : une appli de barre système ne peut pas en dessiner une placée à côté de l'icône — sous Wayland, c'est le bureau, pas l'application, qui place les fenêtres — et un seul comportement sur chaque bureau vaut mieux que deux. La fenêtre Monitor est la surface visuelle partout.
- **Clic droit** — Start/Stop, Cancel dictation (seulement pendant qu'une session tourne — elle jette la session là où Stop la finalise), Monitor, Settings et **Quit tray icon**.

C'est une surface passive exactement comme l'applet : elle lit l'état que le moteur publie déjà et pilote la CLI (`tays toggle`, `tays cancel`, `tays monitor --detach`) — elle ne touche jamais le micro ni le clavier, et une seule instance tourne à la fois (un second `tays tray` est un no-op propre).

Elle est activée par défaut (`tray_visible = true`) :

- **Paquets et installateur de sources** installent l'entrée d'auto-démarrage standard, donc l'icône est présente dès la première installation.
- **`tays setup`** écrit l'entrée d'auto-démarrage par utilisateur pour les installations pip/pipx.
- **La fenêtre de paramètres** a l'interrupteur (Settings → **Desktop** → "Show the system tray icon (and at login)"). C'est une surface d'interface, pas un réglage du moteur : **Save** l'applique aussitôt — démarre ou arrête l'icône — et écrit/supprime l'entrée d'auto-démarrage par utilisateur (décocher la masque avec `Hidden=true`, ce qui masque aussi l'entrée système qu'un paquet a pu installer).

Sous KDE, vous préférez peut-être l'[applet](#panel-applet-kde-plasma) seule — une icône dans le panneau plaçable n'importe où — et désactivez l'icône de la barre système dans la fenêtre de paramètres pour éviter une double icône. Sous GNOME Shell, l'[extension de panneau](#panel-extension-gnome-shell) est l'équivalent dans le panneau. Sur un bureau sans hôte de barre système du tout, `tays tray` le dit et se termine au lieu de tourner invisiblement — utilisez `tays monitor` ou liez `tays toggle`.

<a id="desktop-compatibility"></a>

## Compatibilité par bureau

La GUI est du Qt pur sur les standards freedesktop — des fenêtres ordinaires, le protocole de barre système StatusNotifierItem, la spécification XDG d'auto-démarrage — sans outil spécifique à un bureau requis nulle part. Ce qui varie par bureau, c'est l'habillage autour de ces standards :

| Bureau | Fenêtres Monitor / Settings | Icône de la barre système | Touche de dictée | Auto-démarrage à la connexion |
| --- | --- | --- | --- | --- |
| KDE Plasma | oui | oui — hôte de barre système natif (ou l'[applet de panneau](#panel-applet-kde-plasma)) | étapes guidées | oui |
| GNOME | oui | nécessite l'extension AppIndicator¹ (ou l'[extension de panneau](#panel-extension-gnome-shell)) | étapes guidées (extension Custom Shortcut) | oui |
| XFCE | oui | oui — hôte de barre système natif | appliqué par l'application | oui |
| Cinnamon | oui | barre système de l'ère X11 seulement² | orientation générique | oui |
| MATE | oui | barre système de l'ère X11 seulement² | orientation générique | oui |
| Sway / Hyprland / autres WM | oui | via l'hôte de barre de votre barre (ex. waybar) | Sway/Hyprland : écrit par l'application ; autres : orientation générique | le mécanisme propre à votre compositeur |

¹ GNOME Shell ne rend pas lui-même les icônes de barre système : activez l'extension *AppIndicator and KStatusNotifierItem Support* (Ubuntu l'active par défaut ; la plupart des autres distributions la livrent comme paquet `gnome-shell-extension-appindicator`). La fenêtre Monitor — la surface visuelle principale — n'est pas affectée.

² L'icône de la barre système est le `QSystemTrayIcon` de Qt : sous Linux, elle parle le protocole D-Bus **StatusNotifierItem** de freedesktop (les hôtes documentés par Qt incluent KDE, GNOME, Xfce et LXQt) et, pour les gestionnaires de fenêtres X11, le plus ancien protocole **XEmbed**. KDE et XFCE hébergent StatusNotifierItem nativement ; les barres de Cinnamon et MATE sont antérieures — elles hébergent à la place des indicateurs XEmbed/xapp de l'ère X11 ([linuxmint/cinnamon#9176](https://github.com/linuxmint/cinnamon/issues/9176)) — et les sessions Wayland n'ont pas de XEmbed vers quoi retomber (l'applet de barre de Cinnamon est X11 uniquement, [linuxmint/cinnamon#14210](https://github.com/linuxmint/cinnamon/issues/14210) ; la barre Wayland de MATE 1.28 n'affiche que des applets de style indicateur). Là où aucun hôte de barre système ne répond, `tays tray` le dit et se termine avec une orientation au lieu de tourner invisiblement.

Les fenêtres ne sont pas affectées par rien de tout ceci : les fenêtres Monitor et Settings sont des fenêtres d'application ordinaires sur n'importe quel gestionnaire de fenêtres X11 ou compositeur Wayland. L'auto-démarrage à la connexion est l'entrée XDG standard (`~/.config/autostart/type-as-you-speak-tray.desktop`), que les bureaux conformes — GNOME, KDE, XFCE, Cinnamon, MATE, LXQt — exécutent à la connexion. Une chose qu'aucun bureau ne peut faire pour l'application : sous Wayland, c'est le compositeur, pas l'application, décide de l'empilement des fenêtres, donc il n'existe aucune requête "keep above" côté client nulle part — le bouton Pin on top de Monitor explique plutôt le contrôle propre à votre bureau (X11 est l'exception, où le drapeau fonctionne).