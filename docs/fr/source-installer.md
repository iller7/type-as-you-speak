---
lang: fr
title: "Installer avec l'installeur source"
parent: Installer depuis les sources
nav_order: 3
translated_from: source-installer.md
---

# Installer avec l'installeur source

```bash
git clone https://github.com/iller7/type-as-you-speak.git
cd type-as-you-speak
./install.sh
```

L'installeur utilise votre Python 3.11–3.14 existant et ne remplace jamais le Python système ni ne télécharge un autre interprèteur. L'installeur vérifie les prérequis système, y compris uv 0.9 ou plus (affiché avec sa version) ; lorsqu'un outil manque ou est trop ancien, il affiche la commande exacte et propose de l'installer — sur un terminal, vous répondez y/N (par défaut non), et `--install-deps` donne votre consentement pour les exécutions sans surveillance. Les outils système utilisent la commande du gestionnaire de paquets de votre distribution. L'offre pour uv tient compte de la distribution : les distributions qui empaquettent uv reçoivent la commande du gestionnaire de paquets, mais les archives LTS d'Ubuntu ne l'empackettent pas — sur ces systèmes, on propose `pipx install uv` lorsque pipx existe, ou l'installation autonome officielle d'uv sinon ; les deux replis déposent uv dans `~/.local/bin`, et l'installeur ajoute ce répertoire à son propre PATH pour que l'étape de construction le voie. sudo ne pilote le gestionnaire de paquets que pour les paquets que vous approuvez, et une exécution non interactive se contente d'afficher la commande. Arrêtez la dictation avant d'installer ou de mettre à jour.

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
