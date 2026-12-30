---
lang: fr
title: "Installer depuis les sources"
parent: Installation
nav_order: 4
translated_from: install-source.md
---

# Installer depuis les sources

Utilisez cette voie si vous voulez une installation depuis les sources et pouvez gérer ses prérequis système. Pour un paquet de distribution publié, revenez à [Installation](install.md). Ces instructions suivent le checkout courant ; le comportement de la release installée peut différer.

Trois voies partagent cette page ; choisissez celle qui correspond à ce que vous voulez :

| Vous voulez | Voie | Ce qui est installé |
| --- | --- | --- |
| Développer ou modifier le code | `make setup` / `uv sync` — [configuration des contributeurs](contributor-setup.md) | le checkout éditable |
| Exécuter la dernière version des sources | `./install.sh` depuis votre clone | un instantané verrouillé et non éditable des sources de ce checkout |
| Exécuter la dernière release stable | la voie en une étape `curl … \| bash` ci-dessous | le tag de la dernière release publiée — aucun checkout nécessaire |

**Le même script, deux sources.** `install.sh` installe ce qui se trouve à côté de lui : lancé depuis un checkout, il installe les sources de ce checkout ; passé à Bash depuis l'URL ci-dessous (sans checkout), il télécharge et installe la dernière release publiée. L'URL nomme la release précisément pour cette raison.

{% include page-outline.md %}

## Prérequis

| Quoi                                                | Pourquoi                                           | Installer                                               |
| --------------------------------------------------- | -------------------------------------------------- | ------------------------------------------------------- |
| **Wayland ou X11** (KDE, GNOME, Niri, Hyprland, …)  | les frappes sont injectées dans la fenêtre au focus | votre compositeur / gestionnaire de fenêtres — les deux fonctionnent |
| **GPU NVIDIA** _(optionnel, recommandé)_            | transcription rapide, faible empreinte CPU         | votre pilote — sinon elle tourne sur CPU (plus lent)    |
| **Python**                                          | le moteur                                          | Un interprèteur Python 3.11–3.14 existant               |
| **ffmpeg**                                          | capture du micro                                   | `apt install ffmpeg` / `dnf install ffmpeg-free`        |
| **PulseAudio/PipeWire** (`pactl`)                   | atténuer le volume de la sortie pendant que le micro est actif | `apt install pulseaudio-utils` / `dnf install pulseaudio-utils` |
| **ydotool compatible** + son démon                  | taper dans la fenêtre au focus                     | `dnf install ydotool` sur Fedora ; sur Debian/Ubuntu, voir la vérification de compatibilité ci-dessous |
| **Presse-papiers** (`wl-copy` sur Wayland, `xclip` sur X11) | repli presse-papiers si la frappe échoue   | `apt install wl-clipboard` / `apt install xclip`        |
| **libnotify** (`notify-send`)                       | notifications bureau                               | généralement présent                                    |

Exécutez `tays setup` pour vérifier le client de saisie et le démon séparément. Le client doit annoncer `--file`, `--escape`, `--key-delay` et `--key-hold`. La dictation fait passer la parole par stdin avec des barres obliques littérales.

La vérification du démon se connecte à `YDOTOOL_SOCKET` ou au socket par défaut de la session sans envoyer de frappes. Un socket accessible ne prouve pas que la frappe fonctionne dans votre session bureau.

[Le client de Debian 12](https://packages.debian.org/bookworm/ydotool) est trop ancien. Debian 13 propose [ydotool dans trixie-backports](https://packages.debian.org/trixie-backports/ydotool). [Les paquets Debian et Ubuntu](install-deb.md) incluent des outils de saisie privés. Sur les autres distributions, vérifiez le client et le démon disponibles avant d'activer un service utilisateur. Après avoir installé ces outils sur une nouvelle distribution, exécutez `tays setup` pour les vérifier. La configuration propose aussi le correctif sous consentement pour le reste de la pile de saisie — la règle udev `/dev/uinput` à portée étroite et le démon utilisateur — en affichant chaque commande d'abord et sans rien changer que vous refusiez.

## Installation en une étape

```bash
curl -fsSL https://github.com/iller7/type-as-you-speak/releases/latest/download/install.sh | bash
```

Avec le programme d’installation mis à jour, la commande ci-dessus installe toujours la dernière version publiée, même depuis un dépôt local. Pour installer vos modifications locales, lancez `./install.sh` depuis le dépôt. La commande télécharge et exécute du code depuis GitHub sans vérifier elle-même l’attestation de la version.

## Installer avec l'installeur source

```bash
git clone https://github.com/iller7/type-as-you-speak.git
cd type-as-you-speak
./install.sh
```

L'installeur utilise votre Python 3.11–3.14 existant et ne remplace jamais le Python système ni ne télécharge un autre interprèteur. L'installeur vérifie les prérequis système, y compris uv 0.9 ou plus (affiché avec sa version) ; lorsqu'un outil manque ou est trop ancien, il affiche la commande exacte — la commande du gestionnaire de paquets de votre distribution pour les outils système, `pipx install uv` pour uv — et propose de l'installer — sur un terminal, vous répondez y/N (par défaut non), et `--install-deps` donne votre consentement pour les exécutions sans surveillance. sudo ne pilote le gestionnaire de paquets que pour les paquets que vous approuvez, et une exécution non interactive se contente d'afficher la commande. Arrêtez la dictation avant d'installer ou de mettre à jour.

L'installation ordinaire utilise `uv.lock` et installe un instantané de l'application avec son GUI dans un nouvel environnement privé. La construction, la cohérence des dépendances et les vérifications CLI doivent réussir avant que l'environnement actif ne change. Éditer ou faire pull le checkout laisse alors l'instantané installé inchangé. Les contributeurs qui veulent du code éditable doivent utiliser `make setup` ; voir [CONTRIBUTING.md](https://github.com/iller7/type-as-you-speak/blob/master/CONTRIBUTING.md).

Le profil par défaut détecte un pilote NVIDIA et sélectionne les bibliothèques d'exécution CUDA 12/cuDNN 9 verrouillées sur Linux x86-64 ; les autres machines utilisent les dépendances CPU. Choisissez `./install.sh --cpu` pour ignorer ces gros téléchargements ou `./install.sh --cuda` pour les demander explicitement.

Le lanceur fournit leurs chemins de bibliothèques avant de démarrer Python, comme [faster-whisper l'exige](https://github.com/SYSTRAN/faster-whisper#gpu). Installer les roues d'exécution n'est pas une certification matérielle : une carte détectée ne prouve rien tant que l'inférence réelle n'est pas mesurée sur cette machine. Les premières exécutions CPU et NVIDIA consignées se trouvent dans [#8](https://github.com/iller7/type-as-you-speak/issues/8), désormais fermé ; [Preuves de tests](test-evidence.md) décrit ce qui a été mesuré et quelles lacunes matérielles subsistent. Aucun modèle n'est téléchargé automatiquement.

Utilisez `--no-daemon` pour laisser la configuration du démon à vos soins, `--install-deps` pour installer les paquets système manquants sans invite, et `--applet` / `--gnome-extension` pour forcer un addon de panneau précis. L'installeur installe par défaut l'addon du bureau détecté (le widget KDE sous Plasma, l'extension GNOME Shell sous GNOME) — la même étape que `tays setup` ; `tays setup --no-addons` s'en dispense. Quand le socket du démon est inaccessible, l'installeur propose le même correctif de saisie sous consentement (moins l'étape des paquets déjà proposée), en affichant chaque commande avant de demander.

L’installation depuis les sources réserve `~/.local/bin/tays`. Si un autre programme occupe cet emplacement, l’installation s’arrête avant de modifier l’environnement actif. Vérifiez le chemin avec `ls -ld ~/.local/bin/tays` et résolvez le conflit avant de réessayer. Si vous personnalisez `TAYS_HOME`, utilisez le même chemin absolu à chaque exécution.

Le programme d’installation utilise `XDG_CONFIG_HOME` et `XDG_DATA_HOME` pour les réglages et les entrées du bureau. Par défaut, l’icône de la barre système apparaît à la connexion. Avec `tray_visible = false`, la mise à jour désactive aussi une entrée de démarrage existante. Le menu des applications ouvre toujours le moniteur. Avec pipx ou pip, exécutez `tays setup` pour créer ces entrées.

La configuration déjà présente est préservée ; la nouvelle configuration d'exemple est privée. [Les voies de paquets publiés](install.md) ont leurs propres chemins de build vérifié et de cycle de vie. L'installation depuis les sources Fedora 45 avec Python 3.15 reste hors de ce profil ; utilisez son RPM natif.

### Outils optionnels du moteur

L'installeur source crée un environnement privé sans pip. **Install system tools** utilise `uv pip install` avec l'interprèteur et la version exacts de l'application. L'application résout `uv` au-delà du PATH du bureau — y compris `~/.local/bin`, où pipx et l'installeur d'Astral le placent — donc un `uv` installé mais invisible fonctionne ; si `uv` manque vraiment, le bouton affiche la commande d'installation exacte au lieu d'un cul-de-sac. Évitez `sudo` et le Python système.

Les outils optionnels (Granite, Parakeet et Cohere partagent une même chaîne) sont installés à la demande, en dehors de la synchronisation verrouillée initiale. Une mise à niveau depuis les sources crée un environnement frais, vérifiez donc à nouveau **Install system tools** après la mise à niveau. Le [cache de modèles](install-first-run.md) est séparé.

Une `uv sync` explicite ultérieure qui omet ces extras retire la chaîne installée de l'environnement (la synchronisation précise d'uv élimine les paquets hors du lock et des extras demandés) ; réinstallez-les avec **Install system tools** ou `uv sync --locked --extra gui --extra granite` (de même `--extra parakeet` / `--extra cohere`).

## Alternative : pipx ou pip

```bash
pipx install "tays[gui] @ git+https://github.com/iller7/type-as-you-speak.git"
# ou, dans votre propre venv :
python3 -m venv .venv
. .venv/bin/activate
python -m pip install "tays[gui] @ git+https://github.com/iller7/type-as-you-speak.git"
```

Ces exemples incluent l'extra de l'interface de paramètres. La voie venv exige d'activer cet environnement dans chaque nouveau terminal pour utiliser `tays`. Vous avez encore besoin des prérequis système ci-dessus (surtout **ydotool + son démon**) — `pip` ne peut pas les mettre en place, mais `tays setup` propose ensuite le correctif de saisie sous consentement ; la vérification de l'installation/mise à jour depuis les sources reste dans [#18](https://github.com/iller7/type-as-you-speak/issues/18).

## Premier lancement

Poursuivez avec [Premier lancement et modèles](install-first-run.md) pour la configuration, les permissions de saisie et le téléchargement explicite du modèle.

<a id="source-first-wiring"></a>

## Câblage source-first

Un checkout source n'a pas besoin de retoucher manuellement les liens du bureau pour devenir l'installation faisant autorité. `tays use-checkout <path>` pointe chaque surface vers le checkout — l'entrée de démarrage automatique de la barre système, l'entrée du menu des applications, le lien `tays` de votre PATH et, sur une installation à instantané gérée, le lien d'environnement que le lanceur de l'instantané traverse — et `tays use-snapshot` revient sur le même câblage. Les deux commandes tout valident avant de changer quoi que ce soit : un répertoire venv hérité, une installation gérée incomplète ou un lanceur étranger qui bloque le chemin est refusé plutôt que déplacé.

Chaque surface indique où vit l'installation et vers quel checkout le câblage pointe : `tays status` affiche le chemin d'installation et le câblage (son instantané `--json` porte les mêmes clés pour l'applet, l'extension GNOME et la barre système), l'info-bulle de la barre système et le panneau À propos des Paramètres affichent le chemin d'installation, et le coin de l'applet KDE ajoute une étiquette source-first — en couleur d'avertissement lorsque le câblage contredit l'installation en cours. La dérive est visible avant qu'une session ne se comporte mal.

L'installeur prend le relais d'un câblage actif en l'annonçant explicitement : `./install.sh` affiche `replacing source-first wiring at <path>`, restaure les liens enregistrés et câble l'instantané frais — sans refus, sans reprise en main silencieuse. `--prune` et `--rollback` refusent par-dessus un câblage actif ; exécutez d'abord `tays use-snapshot`.

## Mise à jour et retour en arrière

Pour une installation source ordinaire, arrêtez la dictation et mettez à jour le checkout et l'instantané installé ensemble :

```bash
cd type-as-you-speak
git pull
./install.sh --cpu  # ou conservez votre profil auto/CUDA d'origine
```

Un téléchargement de dépendance, une divergence de lock, une erreur de build ou de validation CLI laisse l'environnement actif en place. Dès qu'une mise à jour réussie a conservé un prédécesseur, `./install.sh --rollback` le restaure sans uv ni accès réseau. Arrêtez d'abord la dictation.

Les configurations et les caches de modèles ne sont pas versionnés ni restaurés ; examinez les conseils de migration avant d'exécuter une application plus ancienne. Un environnement éditable hérité conservé dépend toujours de son checkout d'origine, il ne peut donc pas restaurer du code source historique.

Si l'installeur s'arrête brutalement pendant l'activation, relancez la même commande depuis le checkout. L'installeur vérifie la bascule en attente sous son verrou d'installation avant de commencer une autre mise à jour ou un autre retour en arrière. Si vous faisiez un retour en arrière, relancez `./install.sh --rollback` pour terminer la bascule interrompue. Une fois le retour en arrière terminé, le relancer délibérément échange les deux versions. Une copie autonome de `install.sh` a besoin du réseau pour récupérer d'abord le checkout.

Gardez `.previous-venv.pending` et les répertoires d'environnement intacts pendant la récupération. L'installeur accepte un `TAYS_HOME` symbolique mais attend le répertoire `environments` et ses cibles gérées à l'intérieur de cette racine. Si la récupération signale un état manquant ou ambigu, préservez le répertoire pour inspection. La récupération couvre l'interruption de processus. Elle ne peut pas garantir la récupération après une coupure d'alimentation ou des dégâts système de fichiers.

Pour les contributeurs, `make setup` crée l'environnement de développement éditable. Après avoir pullé des changements, relancez-le pour synchroniser le lock.

## Supprimer les anciens environnements source

Les environnements source vivent sous `${TAYS_HOME:-~/.local/share/type-as-you-speak}/environments`. Arrêtez la dictation, fermez le monitor et quittez la barre système. Depuis le checkout, utilisez le même `TAYS_HOME` que l'installation d'origine. Le nettoyage fonctionne hors ligne sans uv.

```bash
./install.sh --prune          # prévisualisation seulement
./install.sh --prune --apply  # revérifier et supprimer définitivement les environnements admissibles
```

L'installeur conserve les environnements actif et de retour en arrière et exige que les deux liens soient valides. Terminez d'abord toute mise à jour ou tout retour en arrière interrompu. Le nettoyage ignore les sessions d'application en cours, les répertoires montés, les installations héritées et les instantanés créés avant que l'installeur ne commence à les marquer. Il laisse la configuration et le cache de modèles standard intacts.

Gardez vos fichiers personnels hors des répertoires d'environnement. Le nettoyage supprime le répertoire admissible entier, y compris les fichiers que vous avez ajoutés. Fermez d'abord tout shell ou autre outil utilisant ces environnements, car seules les commandes de l'application tiennent le verrou de nettoyage.

<a id="remove-the-installation"></a>

## Supprimer l'installation

`tays uninstall` est la commande de suppression pour chaque voie d'installation — l'arbre d'installation instantané, le câblage source-first, le paquet de la distribution, pipx. Elle détecte la voie et chaque surface bureau que l'application a pu placer, affiche le plan exact — ce qui sera supprimé, ce qui est conservé (la configuration, le cache de modèles et l'historique des sessions par défaut) — et n'applique que les étapes que vous approuvez. Refuser, ou une exécution non interactive, laisse le système inchangé ; rien n'est supprimé partiellement. Une session de dictation en cours bloque la suppression tant qu'elle n'est pas arrêtée, et l'historique des sessions se voit proposer une copie avant que l'arbre d'installation ne l'emporte, afin qu'il ne soit jamais perdu silencieusement.

Les étapes que l'application ne peut pas ou ne doit pas posséder — le gestionnaire de paquets de la distribution, pipx — sont affichées sous forme de commandes exactes et jamais exécutées. Les modules complémentaires que l'application a installés (l'applet de panneau KDE, l'extension GNOME Shell) font au contraire l'objet d'une suppression sous consentement : consentie, ils rejoignent le plan — l'extension GNOME est désactivée avant que ses fichiers ne partent — et un refus (ou une exécution non interactive) garde les commandes affichées. Quand le plan supprime le lanceur du PATH, il embarque aussi un rappel concernant la touche Dictée : un lien créé à partir de la commande affichée par `tays keybind` nomme ce lanceur et ne fonctionne plus une fois celui-ci supprimé — retirez-le des paramètres de raccourcis de votre bureau. Un checkout source depuis lequel vous lancez la commande est votre propre code et reste intact.

Arrêtez la dictation, fermez le monitor et quittez la barre système d'abord. La procédure manuelle ci-dessous reste la solution de repli — par exemple quand l'application elle-même est cassée — et couvre les mêmes surfaces : l'arbre d'installation, le lien PATH, les entrées bureau et les icônes, la page de manuel mise en scène, les complétions shell et l'état du câblage.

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

# L'état du câblage source-first : sans lui, `tays` résout à nouveau vers
# l'installation instantanée (ou votre PATH) au lieu du checkout.
rm -f "${XDG_STATE_HOME:-$HOME/.local/state}/type-as-you-speak/wiring.json"
```

L'historique des sessions est le seul fichier personnel dans l'arbre par défaut : l'entreposage `history.db` vit sous `$XDG_DATA_HOME/type-as-you-speak/`, qui est la racine de l'arbre d'installation quand `TAYS_HOME` n'est pas défini. `tays uninstall` propose de le copier avant la suppression (sous `type-as-you-speak-history.db` à côté du répertoire de données) ; la procédure manuelle supprime l'arbre sans demander — copiez-le vous-même si vous voulez le garder.

Les modules complémentaires optionnels vivent dans leurs propres lieux : l'applet de panneau KDE (`${XDG_DATA_HOME:-~/.local/share}/plasma/plasmoids/org.iller7.tays`) et l'extension GNOME Shell (`~/.local/share/gnome-shell/extensions/tays@iller7-github`). `tays uninstall` propose de supprimer les deux sous consentement : pour l'applet KDE, si la disposition de votre panel y fait encore référence, on vous guide pour retirer d'abord le widget du panel (clic droit sur le widget → Retirer le widget du panel) — l'application ne peut pas faire cette opération bureau à votre place ; l'extension GNOME est désactivée avant que ses fichiers ne partent. Un refus — ou une exécution non interactive — affiche les commandes exactes à la place ; les modules complémentaires que l'application n'a pas installés ne sont jamais touchés. Leurs étapes d'installation sont dans l'[intégration bureau](desktop-integration.md). La voie pipx/pip n'exige pas d'arbre d'installation : `pipx uninstall type-as-you-speak`, ou supprimez votre venv, puis retirez les mêmes entrées bureau.

`tays setup` recrée les entrées d'autostart de la barre système et du menu bureau — et l'icône du menu bureau — depuis l'environnement qui l'exécute ; il ne supprime jamais une installation. Après la suppression, n'exécutez pas `tays setup` depuis un checkout sauf si vous voulez câbler une nouvelle installation. Les caches du menu et des icônes bureau se rafraîchissent à la prochaine connexion ; `gtk-update-icon-cache -f --ignore-theme-index` sur le répertoire hicolor rafraîchit les icônes immédiatement quand cet outil est installé.

## Construire des paquets de distribution

Utilisez les cibles conteneur du [guide de paquetage](https://github.com/iller7/type-as-you-speak/blob/master/packaging/README.md) pour construire le checkout courant pour une distribution correspondante. Elles fournissent les outils de build et évitent de mélanger les ABI Python. Publier dans un canal de gestionnaire de paquets est séparé de la construction de sa recette.