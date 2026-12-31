---
lang: fr
title: "Intégration bureau"
parent: Utilisation de la dictation
nav_order: 2
translated_from: desktop-integration.md
---

# Intégration bureau

Les surfaces bureau de l'application — la fenêtre Monitor, la pastille flottante, l'applet de panneau KDE, l'extension de panneau GNOME Shell et l'icône de la barre système — et ce qui varie par bureau.

{% include page-outline.md %}

## Pastille flottante

Activez-la avec `pill_mode` dans la configuration (désactivée par défaut) — la case à cocher **Show the floating dictation pill** sous Paramètres → Desktop en est la face visible (#1046) : la case et la pastille ne se contredisent jamais visiblement — cochée, la pastille est affichée ; la cocher l'ouvre aussitôt, et la décocher la masque. La pastille est sa propre fenêtre : démarrer une dictée l'ouvre quand le réglage est activé, sauf si l'onglet Live du Monitor est déjà ouvert — les deux afficheraient la même surface deux fois, le bouton Show Pill du Monitor restant le chemin manuel — et elle reste affichée entre les dictées. Pour la fermer, utilisez sa ✕ (clic droit puis Quitter fait pareil) : la fermeture demande s'il faut la masquer juste cette fois ou la désactiver. Juste cette fois est la seule exception délibérée du lien — la pastille est masquée tandis que la case reste cochée, et la dictée suivante la rouvre. Désactiver efface le réglage — pour revoir la pastille, réactivez « Show the floating dictation pill » dans les Paramètres (ou appuyez sur Show Pill). Le Monitor porte aussi la commande en face — le bouton **Show Pill** de sa ligne d'actions globale (présente sur chaque onglet, #993) est la main immédiate de l'interrupteur : afficher ouvre la pastille et coche le réglage, et le bouton devient **Hide Pill** tant que la pastille est affichée — masquer met fin à la pastille et décoche le réglage (sa position est enregistrée, comme à chaque fermeture). `tays pill` l'ouvre manuellement depuis le terminal et laisse le réglage activé. Compacte, elle s'accroche à un bord de l'écran et porte les décorations de fenêtre propres au bureau : la barre de titre déplace la fenêtre — sous Wayland, c'est le compositeur qui déplace les fenêtres, la pastille n'a donc pas de glisser côté client — et elle affiche la phase de la session (inactif, préparation, prêt, écoute, traitement — prêt signifie que le modèle est chargé et que la session attend que vous parliez), la même forme d'onde en direct que le Monitor dessine, la transcription complète (pas seulement la dernière ligne), et une ligne d'actions : Copy (le losange ◇) et Clear en tête, et Cancel et Start/Stop à l'extrémité droite de la ligne, Start/Stop tout à droite — le même placement des commandes de session que la ligne d'actions globale du Monitor (#991) — et Start pressable à l'inactif pour démarrer une dictée depuis la pastille — jusqu'aux glyphes : les deux lignes sont stylées à partir d'une seule table partagée et placent leurs commandes de session via un seul utilitaire partagé, donc un changement à l'une ne peut pas laisser l'autre en retard. Un double-clic sur la forme d'onde ou la ligne d'état bascule la dictation. À la fermeture, la pastille s'accroche au bord le plus proche et mémorise le bord et le décalage pour la prochaine fois sous X11 ; sous Wayland, le compositeur place la fenêtre, aucun placement n'est donc stocké — épinglez-la plutôt avec une règle de fenêtre du compositeur. La pastille ne lit que les fichiers d'état locaux que le moteur écrit déjà.

![La pastille flottante dans sa fenêtre décorée par le bureau — la forme d'onde en direct, la transcription complète et sa ligne d'actions : Copy et Clear en tête, Cancel et Start/Stop à l'extrémité droite](../assets/pill.png)

**Empilement sous Wayland.** Sous Wayland, la pastille ne peut pas rester au-dessus des autres fenêtres : les protocoles Wayland ne comportent aucune requête "stay on top" côté client — c'est entièrement le compositeur qui décide de l'empilement. Sous X11, elle reste au premier plan. L'application n'offre volontairement aucun commutateur pour cela : seul le bureau peut décider. Pour épingler la pastille sous KDE Plasma, utilisez une règle de fenêtre : System Settings → Window Management → Window Rules → **New...**, associez la règle à la pastille (Detect Window Properties, ou une correspondance par titre de fenêtre "Dictation pill"), puis dans **Arrangement & Access** réglez **Keep above** sur **Force**. Les autres compositeurs proposant des règles par fenêtre fonctionnent de la même façon.

## Fenêtre Monitor

La surface de capture en direct est une fenêtre distincte et passive : `tays monitor`, ou le bouton Monitor de l'applet ou de la barre système. Elle reflète la session — une forme d'onde défilante de votre activité vocale (amplitude seulement, jamais le contenu audio) plus la transcription exacte de ce que le moteur a validé — en lisant les fichiers d'état que le moteur écrit déjà, donc elle ne capte jamais le focus clavier (le moteur écrit dans la fenêtre que vous avez mise au focus, par ex. votre éditeur).

Monitor actualise la forme d’onde et la transcription dès que l’onglet Live redevient visible. Changer d’onglet, réduire ou masquer la fenêtre suspend ces mises à jour et efface le texte de la vue masquée. Monitor continue de vérifier l’âge du fichier pour gérer son expiration. La ligne d'actions unifiée est présente sur chaque onglet (#991/#993, inversant le placement de l'onglet Live de #682) : son groupe de gauche est le contexte de l'onglet — Copy, Clear et Pin-on-top sur l'onglet Live, Reset et Open config sur les pages de paramètres — et sa zone de droite est toujours présente : Show Pill, puis Start/Stop tout à droite (#686 ; #1031 dégage la ligne — le bouton Cancel en est parti, et jeter la session reste possible depuis la ligne de la pastille et `tays cancel`). Sous KDE Plasma, la ligne Live porte Copy et Clear à la place (#1029) : c'est le bureau qui épinglera la fenêtre, et la case à cocher **Keep the window above others** (Paramètres → Desktop) enregistre ce choix et restitue les étapes dans le panneau Help. La carte de l'onglet Live ne porte elle-même aucune ligne d'actions (dérive de #671 acceptée — le langage d'UI de la fenêtre l'emporte sur la parité carte-pastille pour la ligne d'actions), et la barre d'état partagée au-dessus de chaque onglet porte la ligne d'état, l'état de sauvegarde (#1035) et le bouton Help.

**Copy** récupère la transcription quand vous avez terminé (explicite — rien n'est copié automatiquement) ; **Clear** efface la transcription affichée à la main, et l'aperçu de la pastille s'efface avec elle — toutes les surfaces en direct lisent le même fichier d'état. Sur l'onglet Live, ces deux commandes et Pin-on-top (#686) ouvrent le groupe contextuel de la ligne à gauche ; le bouton Show/Hide de la pastille — un ◎, le mot portant l'état : Show tant que la pastille est fermée, Hide tant qu'elle est affichée — rejoint la zone toujours présente de droite, à côté de Start/Stop (Start/Stop tout à droite, #991/#993). Chaque commande porte son glyphe en tant qu'icône de bouton réelle, centrée avec son mot (#688) : le losange de copie garde l'accent du schéma, Clear, le bouton de la pastille et Pin-on-top portent l'encre du texte, et Start/Stop prend la couleur de son état — l'accent du schéma pour Start, son ambre pour Stop. Toute commande d'action en relief de la fenêtre porte un seul langage visuel (#992) — la ligne Live, la famille des paramètres et la pastille partagent une seule apparence conçue à partir des jetons du thème : les deux schémas, tous les états (survol, focus, coché, enfoncé, désactivé). Les glyphes inline de la ligne (les ◇/✕ de l'Historique, le paginateur ‹ ›) conservent leur forme inline plate — ce sont des glyphes de ligne, pas des commandes en relief. Cancel — que la ligne dégagée du Monitor ne porte plus (#1031) — vit sur la ligne de la pastille et dans `tays cancel` : activé seulement pendant qu'une session tourne, il jette la session (rien n'est tapé) là où Stop la finalise. Un double-clic sur la forme d'onde ou la ligne d'état bascule la dictation, comme sur la pastille. Pin-on-top est un comportement X11 : sous Wayland, le bureau possède l'empilement (il n'existe pas de requête "stay on top" côté client), donc le bouton explique plutôt le contrôle propre à votre bureau. Sous KDE Plasma, le bouton a disparu de la ligne (#1029) : c'est le bureau qui épinglera la fenêtre — clic droit sur la barre de titre et **Keep Above Others**, ou une règle de fenêtre persistante — et la case à cocher **Keep the window above others** (Paramètres → Desktop) enregistre le choix et restitue les deux chemins dans le panneau Help.

La fenêtre héberge aussi les paramètres — les onglets, le panneau Help et le fonctionnement de la sauvegarde sont documentés dans [Fenêtre de paramètres](settings-window.md) — avec la barre d'état partagée au-dessus de chaque onglet. Elle porte une largeur minimale fixe, mesurée à partir du contenu de chaque onglet avec le panneau Help ouvert : elle ne rétrécit jamais sous un seuil utilisable, et changer d'onglet ne la redimensionne jamais (#1023/#1037). Elle sert à dicter tout en regardant ce qu'il a entendu, ou à revoir ce que vous avez dicté dans un champ.

La transcription reste visible et copiable après Stop pendant jusqu'à une heure à compter de sa dernière mise à jour, ou jusqu'au démarrage de la session suivante. Elle utilise un fichier d'état local `0600` ; Monitor supprime les données expirées quand il les lit. Si l'application est fermée, ces octets restent sur le disque jusqu'au prochain accès de Monitor ou jusqu'à ce qu'une nouvelle session les efface. C'est une commodité pour la dernière session, pas un effacement sécurisé ni un service de suppression en arrière-plan ; rien ne quitte la machine.

<a id="panel-applet-kde-plasma"></a>

## Applet de panneau (KDE Plasma)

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

<a id="panel-extension-gnome-shell"></a>

## Extension de panneau (GNOME Shell)

L'équivalent GNOME Shell de l'[applet de panneau](#panel-applet-kde-plasma) : une icône de micro toujours présente dans la barre supérieure. L'extension est un pur contrôle — elle tourne dans `gnome-shell` (aucun processus supplémentaire) et pilote `tays status --json` / `tays toggle` / `tays cancel` / `tays monitor` comme commandes éphémères :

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

## Icône de la barre système

L'**icône de la barre système** freedesktop standard est la même surface sur chaque bureau — la même paire grise/rouge de micros, la même ligne d'état, les mêmes commandes rapides — mais qu'elle *apparaisse* dépend de l'hôte de barre système de votre bureau ; voir [Compatibilité par bureau](#desktop-compatibility) ci-dessous. Sous KDE, vous pouvez aussi placer l'[applet de panneau](#panel-applet-kde-plasma), et sous GNOME Shell l'[extension de panneau](#panel-extension-gnome-shell), dans le panneau ; l'une comme l'autre peut coexister avec la barre système :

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

Les fenêtres ne sont pas affectées par rien de tout ceci : les fenêtres Monitor et Settings sont des fenêtres d'application ordinaires sur n'importe quel gestionnaire de fenêtres X11 ou compositeur Wayland. L'auto-démarrage à la connexion est l'entrée XDG standard (`~/.config/autostart/type-as-you-speak-tray.desktop`), que les bureaux conformes — GNOME, KDE, XFCE, Cinnamon, MATE, LXQt — exécutent à la connexion. Une chose qu'aucun bureau ne peut faire pour l'application : sous Wayland, c'est le compositeur, pas l'application, décide de l'empilement des fenêtres, donc il n'existe aucune requête "keep above" côté client nulle part — le bouton Pin on top de Monitor explique plutôt le contrôle propre à votre bureau (X11 est l'exception, où le drapeau fonctionne) ; sous KDE Plasma, le bouton est masqué entièrement et la case à cocher des Paramètres porte le chemin du bureau (#1029).