---
lang: fr
title: "Dépannage"
nav_order: 7
translated_from: troubleshooting.md
---

# Dépannage

Trouvez le symptôme ci-dessous, puis vérifiez l'état de la session avant de modifier la configuration ou les permissions.

{% include page-outline.md %}

## Saisie et reconnaissance

- **Rien ne s'écrit, mais j'entends une notification « The text is on the clipboard »** — ydotool a échoué à injecter, le texte attend donc sur le presse-papiers pour que vous le colliez. Vérifiez le socket du démon configuré et les permissions `/dev/uinput` à la portée étroite ; voir [SECURITY.md](https://github.com/iller7/type-as-you-speak/blob/master/SECURITY.md). `tays setup` propose un correctif guidé pour les deux : il affiche chaque commande et, avec votre accord, applique la règle udev à portée étroite et le démon utilisateur. Les installations depuis les sources peuvent utiliser le service de la distribution ; les paquets Debian/Ubuntu incluent aussi des outils de saisie privés. Votre presse-papiers précédent est restauré automatiquement un court instant plus tard — voir la [configuration](configuration.md#recours-au-presse-papiers). Utilisez un éditeur de texte jetable pour tester la saisie.
- **Des touches sont omises ou doublées** — augmentez encore `type_ms` (par défaut `10`), par exemple à `15`–`20`.
- **Les mots continuent de changer / la ponctuation est fausse** — augmentez légèrement `commit_lag_s` pour qu'il y ait plus de contexte quand un mot est finalisé. Whisper et Parakeet maintiennent un minimum de 2,5 s (des retards courts font osciller le minutage de leurs mots — doublons et mots omis) ; Granite peut descendre jusqu'à 0,5 s. Le champ rotatif des paramètres n'offre aucune valeur sous le plancher du moteur sélectionné, et une session ramène un retard court écrit à la main à ce plancher.
- **Un mot en fin de bloc validé disparaît (moteurs sans mots)** — une validation forcée ou une pause peut tronquer un mot au bord de la région. `overlap_s` (par défaut `1,5`) garde cette queue décodable afin que le tour suivant réécoute la frontière et récupère le mot, sous validation de survie comme toute autre lecture. Si un mot de frontière disparaît encore, augmentez `overlap_s` ; `0` désactive la rétention.
- **Le premier mot (ou un mot en bordure de phrase) ressort mauvais** — utilisez un modèle plus grand : définissez `model_name = "medium.en"` dans les paramètres. #150 a été résolu ainsi sur la machine de la personne qui a signalé : un « the » prononcé à voix basse au début d'une phrase en direct continuait de sortir en « a » sous `small.en`, et `medium.en` l'a arrêté ; sur un GPU rapide le coût par tour reste faible. Sur une machine en CPU uniquement, gardez `small.en` ou plus petit pour une vitesse utilisable.
- **Il tape une phrase de fermeture que je n'ai pas dite** — la garde de preuve vocale supprime tout mot décodé que la VAD n'entend pas, en milieu de flux comme en fin, qu'une phrase inventée sur une pause ou une respiration ne soit pas tapée. Si elle passe quand même, ajoutez la phrase (en minuscules) à `hallucination_tails` ; pour l'attribution, activez `log_decoded_text` pour une dictée de preuve (le journal actif étiquette alors le texte de chaque décodage par chemin, `main` contre `tail-recovery`) puis désactivez-le ensuite — les diagnostics normaux portent des compteurs de caractères, jamais le texte dicté.

## Runtime GPU

- **`libcublas.so.12 is not found`** — le backend d'inférence ne trouve pas les bibliothèques d'exécution NVIDIA requises. Une carte GPU détectée ne prouve rien ici : le backend charge ces bibliothèques à son premier décodage, pas au chargement du modèle — la panne peut donc survenir en pleine session. `tays doctor` signale le contrôle dans l'échelle de repli GPU, vous pouvez donc le vérifier avant de dicter. Les remèdes dépendent de la voie d'installation : le profil `--cuda` de l'installateur depuis les sources verrouillé embarque les bibliothèques et son lanceur généré les place sur le chemin du chargeur ; sur un dépôt de développement, un seul `uv sync --locked --extra cuda` fait de même ; un paquet CUDA de la distribution fournissant `libcublas.so.12` au chargeur système fonctionne aussi. Ne supposez pas que la mise à niveau de faster-whisper seul fournit ces bibliothèques.

## Commandes et journaux

- **Quelque chose semble bizarre mais je ne sais pas quoi** — lancez `tays doctor` : un rapport en lecture seule sur la session bureau, le client ydotool et son démon, les notifications, la garde hors ligne stricte, les sources de capture, le cache de modèles, l'échelle de repli GPU et son contrôle de bibliothèque d'exécution CUDA, le raccourci enregistré et les avertissements de configuration (paramètres inconnus, types erronés, remplacements échoués). Il n'écrit rien, et n'affiche jamais d'audio, de hotwords, d'identifiants ni de chemins privés au-delà de votre propre fichier de configuration — vous pouvez le partager ou le coller. `tays status` affiche les mêmes avertissements de configuration ; `tays doctor --json` fournit le même rapport aux scripts.
- **`tays: command not found`** — `~/.local/bin` n'est pas dans votre PATH ; relancez `./install.sh`, qui recrée le lien et vous rappelle d'ajouter le répertoire à votre profil de shell.
- **Où est le journal ?** — `tays logs` vous l'affiche (`--follow` suit les nouvelles lignes, `--lines N` choisit le nombre de lignes affichées) ; le fichier lui-même se trouve dans `~/.local/state/type-as-you-speak/live.log`. Le journal est privé par construction — aucun texte brut du backend, aucune parole, aucun hotword — donc le lire n'ajoute aucune exposition.

## Verrous de session et mises à niveau

Fermez la fenêtre de paramètres et arrêtez la dictation avant de mettre à niveau ou de rétrograder l'application. Les anciennes versions utilisent des fichiers PID comme verrous ; les versions actuelles conservent des fichiers persistants `live.lock` et `gui.lock`, ainsi que des métadonnées d'état amovibles.

Ne supprimez pas les fichiers de verrou pour résoudre un avertissement d'instance en cours : le noyau libère la propriété quand le processus se termine, y compris après une termination forcée. Les métadonnées PID périmées sont remplacées au prochain démarrage réussi ; les requêtes d'état les laissent intactes pour éviter toute course avec une nouvelle session.