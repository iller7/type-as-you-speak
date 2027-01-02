---
lang: fr
title: "Les onglets"
parent: Fenêtre de paramètres
nav_order: 1
translated_from: settings-tabs.md
---

# Les onglets

Au-dessus des paramètres se trouve la barre d'état partagée. Elle nomme le modèle et l'appareil d'exécution exact — par ex. "● Listening - small.en on NVIDIA GeForce RTX 5090 (CUDA)" — porte l'état de sauvegarde à côté (#1035), et n'ajoute une queue que sur un véritable désaccord avec la configuration enregistrée : la queue de confidentialité quand la politique active diffère ("privacy setting changed; stop and restart to apply"), ou "(configured: … - applies to the next session)" quand l'appareil configuré n'est pas celui sur lequel la session tourne. "auto" se résout toujours à l'appareil en cours d'exécution, donc cela ne compte jamais comme une dérive. 

Start/Stop se trouvent sur la ligne d'actions globale sous chaque onglet (#991, inversant le placement de l'onglet Live de #682 — la commande est accessible où que l'utilisateur se trouve, y compris pendant le parcours de premier lancement) ; le groupe de gauche de la ligne est le contexte de l'onglet — Reset et Open config des pages de paramètres ici, le Copy/Clear/Pin de l'onglet Live là-bas (l'état de sauvegarde se trouve dans la barre d'état partagée au-dessus, #1035) — et sa zone de droite toujours présente porte Show Pill, puis Start/Stop tout à droite (#993). 

#1031 dégage la ligne : Cancel en est parti — jeter la session (audio en attente et texte retenu, rien n'est tapé, là où Stop la finalise) reste possible depuis la ligne de la pastille et `tays cancel`.

Toutes les options de configuration se trouvent dans une seule bande d'onglets plate — pas d'onglets dans les onglets :

- **History** — l'historique de transcription, activé par défaut :
  - la case qui conserve le texte final de chaque session dans une base SQLite qui vous appartient (jamais d'audio, rien ne quitte la machine), le choix de conservation (tout garder / 7 jours / 30 jours) et la liste des entrées — présentées de la plus récente à la plus ancienne, chaque ligne en trois colonnes : le texte de l'entrée limité à deux lignes, le jour (Aujourd'hui, Hier ou la date), et les deux commandes de la ligne, décollée par un peu de marge et un fin filet ; survoler une ligne affiche sa transcription complète et son horodatage dans le panneau Help.
  - Un filtre au-dessus de la liste recherche dans toute la base, pas seulement la page courante, et des commandes de page ‹ › apparaissent en dessous lorsque les résultats dépassent une page.
  - Les commandes de la ligne copient (◇) ou suppriment (✕) une entrée, ou **Delete all entries** (désactivé tant que le fichier est vide) ; **Map…** ouvre un nuage de mots en lecture seule de vos sujets récurrents.
  - La liste et ses commandes agissent immédiatement sur le fichier ; la case et la conservation s'enregistrent d'elles-mêmes comme tous les autres réglages.

  ![L'onglet History : la case qui conserve l'historique, le sélecteur de conservation sur Keep everything, et le panneau des entrées enregistrées avec son filtre, Map… et Delete all entries — vide avant la première dictée](../assets/tab-history.png)

- **Model & device** — les boutons radio du moteur, la ligne Tools (installation en un clic de la chaîne torch partagée), la taille du modèle avec les boutons en deux étapes **Download** / **Verify** (Verify grisée tant que les fichiers ne sont pas complets, Download grisée avec une coche une fois terminée), les boutons radio de l'appareil et le sélecteur de périphérique d'entrée.
- **System** —
  - **Desktop** (l'icône de la barre système, l'apparence — System Default, le look conçu qui suit le bureau, ou un thème : Light et Dark d'abord puis le reste par ordre alphabétique, chaque entrée de thème affichant un petit échantillon de couleurs de sa propre palette (l'entrée par défaut suit le bureau et affiche le même échantillon de couleurs, construit à partir de la palette qu'elle résout ; là où la lecture du schéma de couleurs de Qt ne porte pas celle du bureau, le rapport du portail du bureau décide ; une fenêtre ouverte avant que le portail ait répondu se ré-resout dès l'arrivée de la première réponse, afin de ne jamais rester figée dans le mauvais schéma) ; sélectionner une entrée l'applique aussitôt — y compris le retour à System Default, qui restyle toutes les surfaces en un seul emit même là où la lecture de retour de la plateforme reste collante — et le choix s'enregistre de lui-même — et la touche de dictée ; uniquement sous KDE, **Keep the window above others** (#1029) — là, le bouton Pin-on-top du Monitor est masqué, et cocher cette case enregistre ce choix et restitue les étapes côté bureau dans le panneau Help (l'élément de menu de la barre de titre, ou une règle de fenêtre persistante) ; contrairement aux réglages du moteur, elle n'attend jamais la session suivante)
  - l'atténuation de l'audio d'arrière-plan en dessous
  - **Typing input** — le rapport des prérequis du premier lancement : à la première ouverture, il vérifie la pile de saisie et les autres prérequis dont la première dictation a besoin (le même rapport que `tays setup` affiche), nomme ce qui manque avec le remède de chaque prérequis, et quand la pile de saisie est incomplète propose **Fix input stack…** — sa boîte de consentement affiche chaque commande avant de l'exécuter et n'applique que ce que vous approuvez ; un refus laisse le système exactement tel quel, la dictation restant sur son repli presse-papiers
  - **Diagnostics** — l'interrupteur « Write diagnostic logs » et le bouton **Submit bug report**, qui enregistre vos diagnostics et ouvre le formulaire d'issue GitHub prérempli avec votre environnement — vous décrivez le problème et collez vos diagnostics sur place, et les étapes finales qui suivent — le collage est la seule étape à faire à la main — s'élèvent en encadré mis en évidence, pour ne pas se perdre dans la page.
- **Corrections** —
  - la ligne de téléchargement du modèle de nettoyage, en tête de l'onglet (nom du modèle et état du cache, **Download** et une case d'activation qui reste grisée tant que la passe de fin de session est temporairement désactivée — une future version pourra ramener la passe ; le téléchargement ne coche jamais la case lui-même ; un enregistrement écrit `cleanup_model`). Lorsque le cache de modèles ne peut pas être localisé — un profil distribué sans la chaîne de téléchargement — la ligne se dégrade honnêtement : elle affiche l'état du cache comme indisponible et **Download** reste désactivé.
  - Puis Hotwords, Hallucination tails, la passe de nettoyage du texte (liste de remplissages + règles d'autocomrection supplémentaires) et la liste de substitutions (`de => vers`, une par ligne), même traitement.
  - Chaque liste a **un éditeur** (les mots/phrases qui sont réellement en vigueur — entrées inline et du fichier combinées, une par ligne) et **une entrée de fichier** (où la liste est conservée ; elle est pré-remplie avec l'emplacement naturel à côté de vos paramètres, et enregistrer crée le fichier s'il n'existe pas encore). Un enregistrement écrit la liste dans exactement un seul endroit — le fichier quand un chemin est défini (la copie inline est vidée pour que la liste ne soit pas en deux endroits), ou les paramètres quand aucun chemin n'est défini.
  - Les règles de nettoyage et les substitutions sont une par ligne — une virgule dans une phrase est du contenu, pas un séparateur.
  - Les commandes vocales se trouvent aussi sur cet onglet : le commutateur du correspondeur (désactivé par défaut — opt-in) et l'entrée du fichier de commandes ; les commandes utilisateur vivent dans le fichier uniquement, il n'y a pas d'éditeur inline. Voir [configuration](voice-commands.md).

  ![L'onglet Corrections : la zone hotwords et son champ de fichier, la liste des hallucination tails et son champ de fichier, la case de nettoyage et la zone des remplissages](../assets/tab-corrections.png)

- **Typing/Stability** — Typing & pacing, When dictation ends (remplacer le texte tapé par la version finale ; copier le texte final dans le presse-papiers), Decode stability.

  ![L'onglet Typing/Stability : les champs de vitesse de frappe, de latence de commit, de cadence de transcription et d'arrêt après silence, les cases de remplacement en fin de dictée et de copie dans le presse-papiers, et les champs de stabilité de décodage](../assets/tab-typing_stability.png)

- **About** — le nom du produit, la version de l'application, un tableau de chaque commande `tays` et ce qu'elle fait — survolez ou sélectionnez une ligne pour lire la référence complète de la commande, paramètres compris — sa licence (AGPL-3.0-only), et des liens qui s'ouvrent dans votre navigateur, chacun portant son emblème : le dépôt, le suivi d'issues et une ligne de dons (GitHub Sponsors et Ko-fi) — survolez un lien pour en lire l'explication dans le panneau Help, précédée de son emblème, et survolez l'une des lignes de texte de la page (la version, la divulgation d'installation, la description, la licence, le mainteneur) pour en lire la signification de la même façon. Pas de configuration, pas de réseau propre.
