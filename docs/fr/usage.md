---
lang: fr
title: "Utilisation de la dictation"
nav_order: 2
translated_from: usage.md
---

# Utilisation

Téléchargez d'abord votre modèle choisi avec `tays download`, `tays setup --download-model` ou le bouton Download de l'interface graphique. La dictation strictement hors ligne est activée par défaut ; voir les [contrôles de confidentialité](../privacy.md).

{% include page-outline.md %}

## Commandes

```bash
tays start     # lancer une session en direct dans le premier plan (l'audio est atténué ; Ctrl-C arrête)
tays stop      # arrêter la session en cours (valide le texte en attente, rétablit le volume)
tays toggle    # une touche : arrêter si la session tourne, sinon démarrer — LIEZ CELLE-CI à votre touche Dictée
tays status    # afficher l'état + le modèle/l'appareil utilisé + le journal récent
tays setup     # vérifier les prérequis et le socket du démon, écrire une config d'exemple
tays download  # télécharger un modèle pour la dictation hors ligne (le modèle de votre moteur configuré)
tays keybind   # afficher les étapes à copier-coller pour lier une touche Dictée à votre bureau
tays models    # lister les modèles et leur taille pour votre moteur, et votre choix actuel
tays gui       # alias : ouvre la fenêtre principale sur les pages de paramètres (extra optionnel)
tays tray      # icône de la barre système — la surface toujours présente par défaut, sur tout bureau (extra optionnel)
```

`man tays` documente la ligne de commande complète — chaque paquet installé et l'installation depuis les sources embarquent la page.

**Journée type :** liez votre touche **Dictée** Logitech (ou une touche libre quelconque) à `toggle`, puis appuyez simplement dessus, parlez, appuyez à nouveau pour arrêter. L'audio d'arrière-plan est atténué (réduit à `duck_volume_pct`) pendant que le micro est actif et réaugmenté dès la fin de la session.

## Lier la touche

Le plus simple : la ligne **Desktop → Dictation key** de la fenêtre de paramètres — cliquez dessus, appuyez sur la combinaison (au moins une touche modificatrice), puis cliquez sur **Save**. Pour supprimer une combinaison enregistrée, cliquez sur le × à l'intérieur de la zone d'enregistrement (aucune touche ne l'efface — Backspace et consort seraient enregistrés) puis enregistrez à nouveau. Sous XFCE, Sway et Hyprland, l'application applique le lien immédiatement (les écritures Sway/Hyprland sont protégées par des marqueurs dans votre fichier de configuration, donc enregistrer deux fois ne crée jamais de doublon) ; sous KDE et GNOME, elle affiche les étapes du bureau lui-même, personnalisées avec votre combinaison. La combinaison elle-même est mémorisée dans `monitor.conf`, pas dans la config du moteur.

Pas de fenêtre de paramètres sous la main ? `tays keybind` affiche les étapes exactes pour n'importe quel bureau (détection automatique de KDE/GNOME/Sway/… ; `--de <nom>` pour en choisir un).

- **OpenLogi :** l'action `KeyDictation` → _Run shell command_ → `tays toggle`.
- **KDE :** _System Settings → Keyboard → Custom Shortcuts_ → nouveau raccourci, action _Run command/URL_ → `tays toggle`.
- **N'importe quel compositeur :** pointez son raccourci vers `tays toggle` (il rétablit lui-même un environnement épuré, donc cela fonctionne aussi déclenché depuis un agent d'arrière-plan).

## Paramètres

Les pages de paramètres se trouvent dans la fenêtre Monitor — une fenêtre, un niveau de navigation. Ouvrez-les avec l'une ou l'autre commande :

```sh
tays monitor    # la fenêtre, sur l'onglet Live
tays gui        # alias : la même fenêtre, ouverte sur les pages de paramètres
```

Si une fenêtre est déjà ouverte, l'une ou l'autre commande la ramène au premier plan et bascule vers l'onglet demandé.

Les paquets publiés et l'installeur source par défaut incluent l'interface de paramètres. Pour une installation pipx/pip, incluez l'extra GUI comme indiqué dans [Installer depuis les sources](../install-source.md#alternative-pipx-or-pip).

Elle affiche un panneau de démarrage/arrêt en direct (piloté par `tays status --json` ; la barre nomme le modèle et l'appareil d'exécution exact — par exemple « ● Listening - small.en on NVIDIA GeForce RTX 5090 (CUDA) » — et n'ajoute une mention que sur un désaccord réel avec la config enregistrée : la mention de confidentialité quand la politique en cours diffère (« privacy setting changed; stop and restart to apply »), ou « (configured: … - applies to the next session) » quand l'appareil configuré n'est pas celui sur lequel la session tourne ; « auto » résout toujours l'appareil en cours d'exécution, donc cela ne compte jamais comme une dérive) et chaque option de config, sur une bande d'onglets plate — pas d'onglets dans les onglets :

- **Model & device** — les boutons radio du moteur, la ligne Tools (installation en un clic de la chaîne torch partagée), la taille du modèle + le bouton **Download**, et les boutons radio de l'appareil
- **System** — l'atténuation de l'audio d'arrière-plan, et **Desktop** (l'icône de la barre système + la touche de dictée — voir ci-dessous ; contrairement aux réglages du moteur, cela s'applique dès que vous cliquez sur Save)
- **Corrections** — Hotwords et Hallucination tails. Chaque liste a **un éditeur** (les mots/phrases réellement actifs — inline et fichier combinés, un par ligne) et **une entrée fichier** (où la liste est conservée ; pré-remplie avec l'emplacement naturel à côté de vos paramètres, et l'enregistrement crée le fichier s'il n'existe pas encore). Save écrit la liste dans exactement un seul endroit — le fichier quand un chemin est défini (la copie inline est vidée pour que la liste ne se trouve pas en deux endroits), ou les paramètres quand aucun chemin n'est défini.
- **Typing/Stability** — Typing & pacing, Decode stability
- **About** — le nom du produit, la version de l'application, un tableau de chaque commande `tays` et ce qu'elle fait — survolez ou sélectionnez une ligne pour lire la référence complète de la commande, paramètres compris — sa licence (AGPL-3.0-only), et des liens qui s'ouvrent dans votre navigateur : le dépôt, le suivi des issues et la page sponsors/dons. Pas de config, aucun accès réseau qui lui soit propre.

Détails :

- **Engine** sélectionne Whisper (par défaut), [Granite Speech](configuration.md#granite-speech) ou [Parakeet](configuration.md#parakeet). Les deux moteurs dédiés affichent leur taille supportée en texte et désactivent les contrôles propres à Whisper. Utilisez **Install system tools** pour ajouter leurs dépendances optionnelles — une chaîne partagée sert les deux. La zone de progression affiche les noms de paquets reconnus et leur taille. Si l'installation échoue, vous pouvez copier la commande pour réessayer.
- **Language** contrôle les choix de modèles Whisper. English et Auto-detect utilisent des variantes angliques uniquement quand elles existent. Les autres langues utilisent des variantes multilingues. Granite et Parakeet détectent la langue eux-mêmes.
- **Model size** sélectionne un modèle Whisper de tiny à large-v3. Les paramètres affichent les noms personnalisés séparément. Utilisez `tays models --engine <nom>` pour la liste dans le terminal.
- **Download** utilise la sélection à l'écran, même avant l'enregistrement. La progression compte les fichiers, donc un gros fichier de poids peut prendre la plus grande partie du temps. Voir [résultats de téléchargement du modèle](../install-first-run.md#download-a-model) pour la vérification et la réparation.
- **Device** est un choix par boutons radio (Auto / GPU-CUDA / GPU-ROCm(AMD) / CPU) — chaque option constructeur n'est activée que quand la _build CTranslate2 installée_ peut réellement utiliser ce GPU (la présence matérielle seule ne suffit pas : un iGPU AMD avec la build CUDA reste grisé, avec la raison dans l'info-bulle). AMD ROCm nécessite la roue ROCm de CTranslate2 (l'installation pip standard est CUDA/CPU uniquement).
- **Background audio** — « Reduce background volume to (% - 0 = mute) » (ce fait de réduire le volume est ce qu'on appelle le _ducking_) plus le temps de fondu.
- **Survolez n'importe quel champ ou son libellé** (ou **Tab** jusqu'au champ) et le panneau **Help** explique ce qu'il fait en termes simples — le panneau est la surface d'aide, donc le survol n'affiche aucune info-bulle en double. Le bouton **Help** — sur la ligne d'état partagée, à droite de **Start** — ouvre et ferme le panneau : il apparaît à côté des onglets (sous la ligne d'état, au-dessus de la ligne d'actions), redimensionnable en tirant son bord, avec retour à la ligne (les longs conseils ne sont jamais coupés), et il continue de se mettre à jour quand il est fermé, donc l'ouvrir affiche toujours ce que le curseur survole. Un **✕** dans le coin du panneau le ferme aussi ; **F1** bascule également depuis le clavier — F1 ne fait jamais partie du texte dicté, donc la dictation ne peut pas le redéclencher. Son état ouvert/fermé et sa largeur sont mémorisés.

**Save** écrit votre `config.toml` en préservant ses commentaires, et écrit les fichiers hotwords / tails quand leur contenu a été modifié ; **Revert** recharge ; **Open config file** l'ouvre dans votre éditeur. Les modifications s'appliquent à la session suivante.

## Applet de panneau (KDE Plasma)

Pour une icône de micro toujours présente dans votre panneau. L'applet est une pure commande — elle tourne dans `plasmashell` (aucun processus supplémentaire) et pilote `tays status --json` / `tays toggle` / `tays monitor` comme commandes éphémères :

- **Icône de micro grise** à l'arrêt, **rouge** pendant que la session est active.
- **Clic gauche** — une commande compacte : l'état (modèle + où elle tourne — nom du GPU, ou nom du CPU sur CPU), Start/Stop, un bouton **Monitor**, et une roue crantée Paramètres (la version de l'application est dans le coin) ; si une action échoue, la fenêtre contextuelle dit pourquoi au lieu de ne rien faire.
- **Clic droit** — Start/Stop (s'inverse avec l'état actif), Monitor, Paramètres.

**Fenêtre Monitor** — la surface de capture en direct est une fenêtre séparée et passive : `tays monitor`, ou le bouton **Monitor** de l'applet. Elle reflète la session — une forme d'onde défilante de votre activité vocale (amplitude uniquement, jamais le contenu audio) plus la transcription de ce que le moteur a validé exactement — en lisant les fichiers d'état que le moteur écrit déjà, donc elle ne vole jamais le focus clavier (le moteur tape dans la fenêtre que vous avez en focus, par exemple votre éditeur). **Copy** copie la transcription quand vous avez terminé (explicite — rien n'est copié automatiquement), et Start/Stop et Pin-on-top se trouvent sur la fenêtre elle-même. Pin-on-top est un comportement X11 : sous Wayland, le bureau possède l'empilement (il n'existe pas de requête côté client « rester au premier plan »), donc le bouton y explique plutôt le contrôle propre à votre bureau — sous KDE, clic droit sur la barre de titre et choisissez **Keep Above Others**. Elle héberge aussi les paramètres — Model & device, System, Corrections et Typing/Stability se trouvent comme onglets de premier niveau à côté de Live, un seul niveau de navigation (pas d'onglets dans les onglets), avec la barre d'état partagée au-dessus de chaque onglet et un bouton **Help** à côté de Start qui ouvre un panneau redimensionnable expliquant le champ — ou la forme d'onde, la transcription, ou les boutons de la fenêtre — que vous survolez ou atteignez avec Tab. Elle sert à dicter tout en écoutant ce qui a été entendu, ou à relire ce que vous avez dicté dans un champ. La transcription reste visible et copiable après Stop pendant une heure au maximum depuis sa dernière mise à jour, ou jusqu'au démarrage de la session suivante. Elle utilise un fichier d'état local `0600` ; Monitor supprime les données expirées quand il les lit. Si l'application est fermée, ces octets restent sur le disque jusqu'au prochain accès de Monitor ou jusqu'à ce qu'une nouvelle session les efface. C'est une commodité pour la session précédente, pas un effacement sécurisé ni un service de suppression en arrière-plan ; rien ne quitte la machine.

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

Puis clic droit sur votre panneau → **Add Widgets…** → cherchez « type-as-you-speak » → ajoutez.

**Mettre à jour l'applet :** retirez-la du panneau, relancez l'étape d'installation, rajoutez-la. Plasma garde en mémoire la version qu'il a chargée au premier accès pour toute la durée de la session — si l'applet se comporte encore mal après retirer/rajouter, c'est la session en cours qui retient l'ancien code, et une déconnexion du bureau (ou un redémarrage de `plasmashell`) est la solution unique.

## Icône de la barre système

L'icône de la barre système **freedesktop** standard est la même surface sur tout bureau — la même paire grise/rouge de micro, la même ligne d'état, les mêmes commandes rapides — mais qu'elle *apparaisse* dépend de l'hôte de barre de votre bureau ; voir la [compatibilité bureau](#compatibilité-bureau) ci-dessous. Sous KDE vous pouvez en plus placer l'[applet de panneau](#applet-de-panneau-kde-plasma) dans le panneau ; les deux peuvent coexister :

```bash
tays tray
```

- **Icône de micro grise** à l'arrêt, **rouge** pendant que la session est active — la même paire et la même ligne d'état que l'applet affiche, interrogée via `tays status --json` (la ligne est aussi l'info-bulle de l'icône).
- **Clic gauche** — la commande de dictation rapide : à l'arrêt elle **démarre la dictation et ouvre la fenêtre Monitor** ; pendant l'enregistrement elle **arrête la dictation** et laisse la fenêtre Monitor ouverte (elle conserve la transcription après la fin de la session). Un double-clic compte comme un seul clic. Il n'y a volontairement pas de fenêtre contextuelle : une app de barre système ne peut pas en dessiner une à côté de l'icône — sous Wayland, c'est le bureau, pas l'application, qui place les fenêtres — et un seul comportement sur tout bureau vaut mieux que deux. La fenêtre Monitor est la surface visuelle partout.
- **Clic droit** — Start/Stop, Monitor, Paramètres, et **Quit tray icon**.

Elle est une surface passive exactement comme l'applet : elle lit l'état que le moteur publie déjà et pilote la CLI (`tays toggle`, `tays monitor --detach`) — elle ne touche jamais au microphone ni au clavier, et une seule instance tourne à la fois (un second `tays tray` est un no-op propre).

Elle est activée par défaut (`tray_visible = true`) :

- **Les paquets et l'installeur source** installent l'entrée de démarrage automatique standard, donc l'icône est là dès la première installation.
- **`tays setup`** écrit l'entrée de démarrage automatique par utilisateur pour les installations pip/pipx.
- **La fenêtre de paramètres** a l'interrupteur (Settings → **Desktop** → « Show the system tray icon (and at login) »). C'est une surface d'interface, pas un réglage du moteur : **Save** l'applique tout de suite — démarre ou arrête l'icône — et écrit/supprime l'entrée de démarrage automatique par utilisateur (décocher la masque avec `Hidden=true`, ce qui remplace aussi l'entrée système qu'un paquet a pu installer).

Sous KDE vous pouvez préférer l'[applet](#applet-de-panneau-kde-plasma) seule — une icône dans le panneau plaçable n'importe où — et désactiver l'icône de la barre système dans la fenêtre de paramètres pour éviter une double icône. Sur un bureau sans hôte de barre du tout, `tays tray` le dit et se termine au lieu de tourner invisiblement — utilisez `tays monitor` ou liez `tays toggle`.

L'enregistreur de touche Dictée accepte une combinaison avec une modificatrice, comme `Ctrl+Shift+M`. Un enregistrement ancien non supporté à plusieurs frappes doit être remplacé. Save réessaie un lien bureau échoué après que vous avez corrigé son outil/sa configuration, y compris après avoir rouvert les Paramètres ; les raccourcis inchangés appliqués avec succès ne sont pas appliqués à nouveau.

## Compatibilité bureau

L'interface est du Qt standard sur les normes freedesktop — des fenêtres ordinaires, le protocole de barre StatusNotifierItem, la spécification XDG de démarrage automatique — sans outil spécifique à un bureau requis nulle part. Ce qui varie par bureau, c'est l'entourage de ces normes :

| Bureau | Fenêtres Monitor / Paramètres | Icône de la barre système | Touche Dictée | Démarrage automatique |
| --- | --- | --- | --- | --- |
| KDE Plasma | oui | oui — hôte de barre natif (ou l'[applet de panneau](#applet-de-panneau-kde-plasma)) | étapes guidées | oui |
| GNOME | oui | nécessite l'extension AppIndicator¹ | étapes guidées (extension Custom Shortcut) | oui |
| XFCE | oui | oui — hôte de barre natif | appliqué par l'application | oui |
| Cinnamon | oui | barre d'époque X11 uniquement² | orientation générique | oui |
| MATE | oui | barre d'époque X11 uniquement² | orientation générique | oui |
| Sway / Hyprland / autres WM | oui | via l'hôte de barre de votre bar (ex. waybar) | Sway/Hyprland : écrit par l'application ; autres : orientation générique | le mécanisme propre à votre compositeur |

¹ GNOME Shell n'affiche pas lui-même les icônes de barre : activez l'extension *AppIndicator and KStatusNotifierItem Support* (Ubuntu l'active par défaut ; la plupart des autres distributions la livrent comme paquet `gnome-shell-extension-appindicator`). La fenêtre Monitor — la surface visuelle principale — n'est pas affectée.

² L'icône de la barre système est le `QSystemTrayIcon` de Qt : sous Linux, elle parle le protocole D-Bus freedesktop **StatusNotifierItem** (les hôtes documentés de Qt incluent KDE, GNOME, Xfce et LXQt) et, pour les gestionnaires de fenêtres X11, l'ancien protocole **XEmbed**. KDE et XFCE hébergent StatusNotifierItem nativement ; les barres de Cinnamon et MATE préexistent — elles hébergent des indicateurs XEmbed/xapp d'époque X11 à la place ([linuxmint/cinnamon#9176](https://github.com/linuxmint/cinnamon/issues/9176)) — et les sessions Wayland n'ont pas de XEmbed sur lequel se rabattre (l'applet de barre de Cinnamon est X11 uniquement, [linuxmint/cinnamon#14210](https://github.com/linuxmint/cinnamon/issues/14210) ; la barre Wayland de MATE 1.28 n'affiche que des applets de style indicateur). Là où aucun hôte de barre ne répond, `tays tray` le dit et se termine avec une orientation au lieu de tourner invisiblement.

Les fenêtres ne sont affectées par rien de tout cela : la fenêtre Monitor et la fenêtre de paramètres sont des fenêtres d'application ordinaires sur n'importe quel gestionnaire de fenêtres X11 ou compositeur Wayland. Le démarrage automatique est l'entrée XDG standard (`~/.config/autostart/type-as-you-speak-tray.desktop`), que les bureaux conformes — GNOME, KDE, XFCE, Cinnamon, MATE, LXQt — exécutent à la connexion. Une chose qu'aucun bureau ne peut faire pour l'application : sous Wayland, c'est le compositeur, pas l'application, qui décide de l'empilement des fenêtres, donc il n'existe aucune requête côté client « garder au premier plan » nulle part — le bouton Pin on top de Monitor explique plutôt le contrôle propre à votre bureau (X11 est l'exception, où le drapeau fonctionne).
