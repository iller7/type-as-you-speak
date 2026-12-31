---
lang: fr
title: "Ce que fait chaque réglage"
parent: Fenêtre de paramètres
nav_order: 2
translated_from: settings-reference.md
---

# Ce que fait chaque réglage

- **Engine**
  - sélectionne Whisper (par défaut), [Granite Speech](engine.md#granite-speech), [Parakeet](engine.md#parakeet) ou [Cohere Transcribe](engine.md#cohere-transcribe).
  - Chaque moteur possède sa propre ligne, avec une courte ligne de compromis à côté de son nom (ce que ça coûte, ce que ça donne) et le logo de son fournisseur — OpenAI pour Whisper, Cohere, IBM pour Granite Speech, NVIDIA pour Parakeet. Les moteurs dédiés grisent tout contrôle qu'ils ne peuvent pas honorer — un registre d'applicabilité unique ([configuration](engine.md), valeurs par défaut par moteur) décide desquels — et la cadence de retranscription affiche la valeur par défaut du moteur sélectionné tant que vous ne l'avez pas réglée vous-même.
  - Granite et Parakeet affichent leur taille supportée en texte, et Cohere affiche un curseur de taille à la place. Utilisez **Install system tools** pour ajouter leurs dépendances optionnelles — une chaîne partagée sert les trois.
  - La zone de progression affiche les noms de paquets reconnus et leur taille. Si l'installation échoue, vous pouvez copier la commande pour réessayer.
- **Language** est la matrice du moteur actif, et chaque moteur garde son propre choix. Whisper reçoit tous les codes : English et Auto-detect utilisent les variantes anglaises uniquement quand elles existent, les autres langues utilisent les variantes multilingues. Cohere propose Auto-detect (son défaut) plus les 14 codes que son API accepte — passer un code évite aussi que la détection automatique ne soit la moins précise sur les clips très courts. Granite et Parakeet n'acceptent aucun indice de langue, donc leur ligne n'affiche que Auto-detect, grisée.
- **Model size** sélectionne un modèle Whisper de tiny à large-v3 ; Cohere a son propre curseur entre le poids 450M nano et le 2B. La ligne sous le curseur nomme la sélection actuelle, sa taille de téléchargement et si elle est en cache local. Les paramètres affichent les noms personnalisés séparément — la ligne prend l'apparence des encadrés d'orientation et dit que Download utilisera le nom tel quel, qu'une faute de frappe est donc visible avant le téléchargement raté. Utilisez `tays models --engine <name>` pour la liste dans le terminal.
- **Download** utilise la sélection à l'écran, même avant d'enregistrer. La progression compte les fichiers, donc un gros fichier de poids peut prendre la plus grande partie du temps. Voir [les résultats de téléchargement du modèle](install-first-run.md) pour la vérification et la réparation.
- **Device** est un choix de bouton radio (Auto / GPU-CUDA / GPU-ROCm(AMD) / CPU) — chaque option de fournisseur n'est activée que quand la _build de CTranslate2 installée_ peut réellement utiliser ce GPU (la présence du matériel ne suffit pas : une iGPU AMD avec la build CUDA reste grisée, avec la raison dans l'info-bulle). AMD ROCm nécessite la roue ROCm de CTranslate2 (l'installation pip standard est CUDA/CPU uniquement).
- **Input device** choisit la source de capture que la dictation écoute : « default » suit la source par défaut du serveur audio, ou choisissez une source nommée — la même liste que `tays devices` affiche, énumérée en arrière-plan pour que la fenêtre ne se bloque jamais sur le serveur audio. Le choix survit à un redémarrage ; un nom que le serveur audio ne connaît plus reste visible (le prochain démarrage de session l'avertit et retombe sur le défaut). Voir [configuration](engines-and-devices.md).
- **Background audio** — Choisissez le volume réduit (0 coupe le son) et la durée du fondu. L’application laisse les sorties déjà muettes en l’état et ne modifie pas le volume au-delà de 150 % pendant les fondus. Elle enregistre le nom de la sortie initiale, le volume ou la mise en sourdine et l’identifiant du processus dans un fichier privé `duck.json`. Si vous changez de sortie, elle laisse la nouvelle sortie intacte. En cas d’échec, elle conserve le fichier et réessaie au prochain démarrage. Elle supprime le fichier après la restauration.
