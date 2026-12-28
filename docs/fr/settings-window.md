---
lang: fr
title: "Fenêtre de paramètres"
nav_order: 3
translated_from: settings-window.md
---

# Fenêtre de paramètres

Les pages de paramètres vivent dans la fenêtre Monitor — une seule fenêtre, un seul niveau de navigation. Ouvrez-les avec l'une ou l'autre :

```sh
tays monitor    # la fenêtre, sur l'onglet Live
tays gui        # alias : la même fenêtre, ouverte sur les pages de paramètres
```

Si une fenêtre est déjà ouverte, l'une ou l'autre commande la met au premier plan et bascule vers l'onglet demandé.

Les paquets publiés et l'installateur de sources par défaut incluent l'interface de paramètres. Pour une installation pipx/pip, incluez l'extra GUI comme indiqué dans [Installer depuis les sources](install-source.md).

{% include page-outline.md %}

## Les onglets

Au-dessus des paramètres se trouve la barre d'état partagée. Elle nomme le modèle et l'appareil d'exécution exact — par ex. "● Listening - small.en on NVIDIA GeForce RTX 5090 (CUDA)" — et n'ajoute une queue que sur un véritable désaccord avec la configuration enregistrée : la queue de confidentialité quand la politique active diffère ("privacy setting changed; stop and restart to apply"), ou "(configured: … - applies to the next session)" quand l'appareil configuré n'est pas celui sur lequel la session tourne. "auto" se résout toujours à l'appareil en cours d'exécution, donc cela ne compte jamais comme une dérive. Start/Stop et Cancel se trouvent dans la ligne d'actions de l'onglet Live (#682), en miroir de la pastille flottante — Cancel n'est activé que pendant qu'une session tourne ; il jette la session (audio en attente et texte retenu, rien n'est tapé) là où Stop la finalise.

Toutes les options de configuration se trouvent dans une seule bande d'onglets plate — pas d'onglets dans les onglets :

- **History** — l'historique de transcription facultatif : la case qui conserve le texte final de chaque session dans une base SQLite qui vous appartient (jamais d'audio, rien ne quitte la machine), le choix de conservation (tout garder / 7 jours / 30 jours) et la liste des entrées — présentées de la plus récente à la plus ancienne, chaque ligne en trois colonnes : le texte de l'entrée limité à deux lignes, le jour (Aujourd'hui, Hier ou la date), et les deux commandes de la ligne, décollée par un peu de marge et un fin filet ; survoler une ligne affiche sa transcription complète et son horodatage dans le panneau Help. Un filtre au-dessus de la liste recherche dans toute la base, pas seulement la page courante, et des commandes de page ‹ › apparaissent en dessous lorsque les résultats dépassent une page. Les commandes de la ligne copient (◇) ou suppriment (✕) une entrée, ou **Delete all entries** (désactivé tant que le fichier est vide). La liste et ses commandes agissent immédiatement sur le fichier ; la case et la conservation passent par **Save** comme tous les autres réglages.
- **Model & device** — les boutons radio du moteur, la ligne Tools (installation en un clic de la chaîne torch partagée), la taille du modèle + le bouton **Download**, les boutons radio de l'appareil et le sélecteur de périphérique d'entrée.
- **System** — l'atténuation de l'audio d'arrière-plan, et **Desktop** (l'icône de la barre système + la touche de dictée ; contrairement aux réglages du moteur, elle s'applique dès que vous cliquez sur **Save**).
- **Corrections** — la ligne de téléchargement du modèle de nettoyage, en tête de l'onglet (nom du modèle et état du cache, **Download** et une case d'activation qui reste grisée tant que la passe de fin de session est temporairement désactivée — une future version pourra ramener la passe ; le téléchargement ne coche jamais la case lui-même ; Save écrit `cleanup_model`). Lorsque le cache de modèles ne peut pas être localisé — un profil distribué sans la chaîne de téléchargement — la ligne se dégrade honnêtement : elle affiche l'état du cache comme indisponible et **Download** reste désactivé. Puis Hotwords, Hallucination tails, la passe optionnelle de nettoyage du texte (liste de remplissages + règles d'autocomrection supplémentaires) et la liste de substitutions (`de => vers`, une par ligne), même traitement. Chaque liste a **un éditeur** (les mots/phrases qui sont réellement en vigueur — entrées inline et du fichier combinées, une par ligne) et **une entrée de fichier** (où la liste est conservée ; elle est pré-remplie avec l'emplacement naturel à côté de vos paramètres, et enregistrer crée le fichier s'il n'existe pas encore). Save écrit la liste dans exactement un seul endroit — le fichier quand un chemin est défini (la copie inline est vidée pour que la liste ne soit pas en deux endroits), ou les paramètres quand aucun chemin n'est défini. Les règles de nettoyage et les substitutions sont une par ligne — une virgule dans une phrase est du contenu, pas un séparateur. Les commandes vocales se trouvent aussi sur cet onglet : le commutateur du correspondeur toujours activé (activé par défaut — la voie de secours, pas l'état par défaut) et l'entrée du fichier de commandes ; les commandes utilisateur vivent dans le fichier uniquement, il n'y a pas d'éditeur inline. Voir [configuration](configuration.md#commandes-vocales).
- **Typing/Stability** — Typing & pacing, Delivery (remplacer le texte tapé par la version finale quand la dictée se termine), Decode stability.
- **About** — le nom du produit, la version de l'application, un tableau de chaque commande `tays` et ce qu'elle fait — survolez ou sélectionnez une ligne pour lire la référence complète de la commande, paramètres compris — sa licence (AGPL-3.0-only), et des liens qui s'ouvrent dans votre navigateur : le dépôt, le suivi d'issues et la page des sponsors/dons. Pas de configuration, pas de réseau propre.

## Ce que fait chaque réglage

- **Engine** sélectionne Whisper (par défaut), [Granite Speech](configuration.md), [Parakeet](configuration.md) ou [Cohere Transcribe](configuration.md). Chaque moteur possède sa propre ligne, avec une courte ligne de compromis à côté de son nom (ce que ça coûte, ce que ça donne). Les moteurs dédiés désactivent les contrôles réservés à Whisper ; Granite et Parakeet affichent leur taille supportée en texte, et Cohere affiche un curseur de taille à la place. Utilisez **Install system tools** pour ajouter leurs dépendances optionnelles — une chaîne partagée sert les trois. La zone de progression affiche les noms de paquets reconnus et leur taille. Si l'installation échoue, vous pouvez copier la commande pour réessayer.
- **Language** est la matrice du moteur actif, et chaque moteur garde son propre choix. Whisper reçoit tous les codes : English et Auto-detect utilisent les variantes anglaises uniquement quand elles existent, les autres langues utilisent les variantes multilingues. Cohere propose Auto-detect (son défaut) plus les 14 codes que son API accepte — passer un code évite aussi que la détection automatique ne soit la moins précise sur les clips très courts. Granite et Parakeet n'acceptent aucun indice de langue, donc leur ligne n'affiche que Auto-detect, grisée.
- **Model size** sélectionne un modèle Whisper de tiny à large-v3 ; Cohere a son propre curseur entre le poids 450M nano et le 2B. La ligne sous le curseur nomme la sélection actuelle, sa taille de téléchargement et si elle est en cache local. Les paramètres affichent les noms personnalisés séparément. Utilisez `tays models --engine <name>` pour la liste dans le terminal.
- **Download** utilise la sélection à l'écran, même avant d'enregistrer. La progression compte les fichiers, donc un gros fichier de poids peut prendre la plus grande partie du temps. Voir [les résultats de téléchargement du modèle](install-first-run.md) pour la vérification et la réparation.
- **Device** est un choix de bouton radio (Auto / GPU-CUDA / GPU-ROCm(AMD) / CPU) — chaque option de fournisseur n'est activée que quand la _build de CTranslate2 installée_ peut réellement utiliser ce GPU (la présence du matériel ne suffit pas : une iGPU AMD avec la build CUDA reste grisée, avec la raison dans l'info-bulle). AMD ROCm nécessite la roue ROCm de CTranslate2 (l'installation pip standard est CUDA/CPU uniquement).
- **Input device** choisit la source de capture que la dictation écoute : « default » suit la source par défaut du serveur audio, ou choisissez une source nommée — la même liste que `tays devices` affiche, énumérée en arrière-plan pour que la fenêtre ne se bloque jamais sur le serveur audio. Le choix survit à un redémarrage ; un nom que le serveur audio ne connaît plus reste visible (le prochain démarrage de session l'avertit et retombe sur le défaut). Voir [configuration](configuration.md).
- **Background audio** — Choisissez le volume réduit (0 coupe le son) et la durée du fondu. L’application laisse les sorties déjà muettes en l’état et ne modifie pas le volume au-delà de 150 % pendant les fondus. Elle enregistre le nom de la sortie initiale, le volume ou la mise en sourdine et l’identifiant du processus dans un fichier privé `duck.json`. Si vous changez de sortie, elle laisse la nouvelle sortie intacte. En cas d’échec, elle conserve le fichier et réessaie au prochain démarrage. Elle supprime le fichier après la restauration.

## Le panneau Help

Survolez n'importe quel champ ou son étiquette (ou allez au champ avec **Tab**) et le panneau **Help** explique ce qu'il fait dans un anglais clair — le panneau est la surface d'aide, le survol n'affiche donc aucune info-bulle en double. Le bouton **Help** — en bout de la ligne d'état partagée — ouvre et ferme le panneau : il apparaît à côté des onglets (sous la ligne d'état, au-dessus de la ligne d'actions), redimensionnable en faisant glisser son bord, avec retour à la ligne (les conseils longs ne sont jamais tronqués), et il continue de se mettre à jour quand il est fermé, donc l'ouvrir affiche toujours ce sur quoi se trouve le curseur. Un **✕** dans le coin du panneau la ferme aussi ; **F1** la bascule également depuis le clavier — F1 ne fait jamais partie du texte dicté, donc la dictation ne peut pas la redéclencher. Son état ouvert/fermé et sa largeur sont mémorisés.

## Enregistrement

**Save** écrit votre `config.toml` en préservant ses commentaires, et écrit les fichiers de hotwords / tails / nettoyage quand leur contenu a été modifié ; **Revert** recharge ; **Open config file** l'ouvre dans votre éditeur. Les modifications s'appliquent à la session suivante.

Le fichier de configuration lui-même — chemins, moteurs et remplacements par exécution — est documenté dans [Configuration](configuration.md).