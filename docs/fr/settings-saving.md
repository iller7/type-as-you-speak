---
lang: fr
title: "Enregistrement"
parent: Fenêtre de paramètres
nav_order: 4
translated_from: settings-saving.md
---

# Enregistrement

Les paramètres s'enregistrent tout seuls — il n'y a plus de bouton Save à presser (#1026). Une modification de champ attend une courte pause (environ une seconde), se valide, puis s'écrit : votre `config.toml` en préservant ses commentaires, et les fichiers de hotwords / tails / nettoyage quand leur contenu a été modifié. 

La barre d'état partagée nomme l'état (#1035) — « All changes saved » quand tout est sur le disque, « Unsaved changes » tant qu'une modification attend son écriture, « Not saved » quand une écriture est bloquée (un fichier de corrections illisible, par exemple — corrigez le chemin et le changement suivant s'enregistre). L'état confirmé a une durée de vie (#1049) : « All changes saved » apparaît quelques secondes puis s'efface en fondu, tandis que les états en attente et bloqués restent visibles — ce sont les signaux que la barre porte. Une modification qui revient à sa valeur enregistrée avant la pause n'écrit rien.

La fenêtre surveille aussi `config.toml` lui-même : quand une modification a lieu hors de la fenêtre, les champs se rechargent si aucune de vos modifications n'est en attente ; s'il y en a une, c'est un véritable conflit et la fenêtre demande s'il faut garder vos modifications (elles écrasent le fichier) ou recharger depuis le disque (elles sont supprimées). Les écritures de la fenêtre elle-même ne posent jamais cette question.

Un `config.toml` impossible à analyser dans son ensemble n'est pas une impasse : la fenêtre récupère les lignes qu'elle peut lire et les applique, et pour chaque réglage illisible un encadré d'avertissement apparaît à côté du réglage concerné, indiquant ce que la configuration spécifie, quelles sont les valeurs valides et à quelle ligne se trouve le problème. La vue suit la ligne : un encadré qui apparaît est fait défiler jusqu'à l'écran, pour ne jamais rester hors champ là où vous avez fait défiler. 

Une valeur qui s'analyse mais ne nomme rien que l'application puisse respecter — un moteur ou un appareil inconnu — déclenche elle aussi un encadré, au lieu d'une reprise silencieuse. Une valeur qui s'analyse mais se situe en dehors de ce que son contrôle peut représenter — un nombre de threads CPU au-delà de la plage du champ, un thème absent de la liste, une taille de modèle hors de l'ensemble que le moteur lui-même publie (les deux poids de Cohere, un pour Granite et un pour Parakeet ; un identifiant Hub complet owner/repo reste ouvert pour les trois, et le nom de modèle de Whisper n'appartient pas à cette famille, car tout nom de modèle faster-whisper du Hub est légitime et le chemin Download/Verify signale celui qui n'existe pas) — déclenche le même encadré à côté du contrôle concerné, et l'enregistrement ne réécrit jamais la valeur bornée du contrôle par-dessus celle du fichier : l'encadré est le signal, et la valeur du fichier survit tant que vous ne la changez pas. 

Deux autres cas sont signalés par le même encadré, par le flux qui les découvre, car le fichier à lui seul ne peut pas y répondre : un nom de périphérique d'entrée que le serveur audio ne connaît plus apparaît à côté du sélecteur dès que la liste des sources arrive, nommant les sources existantes et le repli (la session retombe sur le défaut) ; un code de langue hors de la matrice du moteur actif apparaît à côté de la ligne de langue, nommant les codes que cette matrice contient — chaque moteur garde sa propre langue, donc le code d'un moteur n'est jamais jugé selon la matrice d'un autre. Le choix d'une source réelle ou d'un code dans la matrice fait disparaître la ligne — et votre propre modification de n'importe quel contrôle que l'encadré nomme aussi : la ligne se redérive du choix et disparaît dès que la valeur redevient représentable. 

Toute modification (ou l'enregistrement) sauvegarde une fois le fichier endommagé puis écrit par-dessus — la sauvegarde permet de récupérer l'original manuellement. Les encadrés disparaissent lorsque le fichier redevient analysable.

Ce qui reste sur la ligne : **Reset to defaults…** (qui sauvegarde d'abord le fichier actuel) et **Open config file** (qui l'ouvre dans votre éditeur). Les modifications s'appliquent à la session suivante. Tous les deux portent la même apparence conçue que la ligne Live et la pastille — un seul langage visuel pour toute commande d'action en relief de la fenêtre, dans les deux schémas et tous les états (survol, focus, coché, enfoncé, désactivé) ; les glyphes inline de la ligne conservent leur forme inline plate (#992).

Le fichier de configuration lui-même — chemins, moteurs et remplacements par exécution — est documenté dans [Configuration](configuration.md).
