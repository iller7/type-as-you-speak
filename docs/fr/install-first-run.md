---
lang: fr
title: "Premier lancement et modèles"
parent: Installation
nav_order: 5
nav_next: /fr/usage.html
translated_from: install-first-run.md
---

# Premier lancement et modèles

Après avoir installé un [paquet Debian/Ubuntu](install-deb.md), un [RPM Fedora](install-fedora.md) ou un [instantané depuis les sources](install-source.md), vérifiez l'intégration bureau et téléchargez un modèle avant de démarrer la dictation.

Rien ne se lance tout seul après l'installation — c'est voulu : l'installation n'accorde pas les permissions des périphériques de saisie et n'active pas en silence le démon. L'icône de la barre système s'enregistre comme entrée de connexion — les paquets l'installent au niveau système ; l'installeur source écrit une entrée par utilisateur pendant l'installation — et elle apparaîtra à votre prochaine connexion. Sous GNOME, l'icône ne s'affiche qu'une fois un hôte StatusNotifier présent sur le bus de session — installez une extension de type AppIndicator si votre GNOME n'en a aucune ; sans hôte, l'icône apparaît comme un espace réservé cassé. Pour démarrer l'application maintenant, ouvrez **tays Dictation** depuis le menu des applications, ou lancez `tays gui`, un alias qui ouvre la fenêtre Monitor sur l'onglet Settings ; `tays tray` démarre l'icône seule.

{% include page-outline.md %}

## Vérifiez votre configuration

```sh
tays setup
tays status
```

La configuration signale les prérequis manquants ; elle n'accorde pas en silence les permissions des périphériques de saisie. Lorsque la pile de saisie est incomplète, la configuration propose le correctif guidé — la règle udev `/dev/uinput` à portée étroite, les paquets manquants éventuels et le démon utilisateur — en affichant chaque commande avant de l'exécuter et en n'appliquant que ce que vous approuvez ; `tays setup --fix-input` constitue un consentement explicite pour les exécutions sans surveillance. 

L'application porte le même chemin guidé, pour l'utilisateur qui choisit l'interface graphique : l'onglet **System** de la fenêtre de paramètres contient une section **Typing input** — à la première ouverture, elle signale ce qui manque, les mêmes prérequis chacun avec son remède, et quand la pile de saisie est incomplète elle propose **Fix input stack…**, dont la boîte de consentement affiche chaque commande avant de l'exécuter et n'applique que ce que vous approuvez. 

Les deux extrémités sont des chemins guidés équivalents — aucune étape du premier lancement n'existe d'un seul côté — donc le parcours uniquement bureau n'a besoin d'aucun terminal : ouvrez l'application, corrigez la pile là si elle est proposée, téléchargez le modèle, appuyez sur **Start**. Un refus laisse le système inchangé et la dictation sur son repli presse-papiers. 

Il vous faut un bureau Wayland ou X11, la capture du microphone via ffmpeg, les outils PulseAudio/PipeWire, un client/démon ydotool compatible, les outils de repli presse-papiers et les notifications bureau. Suivez les étapes signalées et le [guide de dépannage](troubleshooting.md) pour votre bureau. Les [prérequis source](install-source.md) listent ces composants individuellement. La configuration réécrit aussi l'entrée de menu bureau qui ouvre la fenêtre Monitor — la façon de démarrer l'application quand l'icône de la barre système est désactivée ou indisponible.

La dictation strictement hors ligne est activée par défaut. Les installations depuis les sources nécessitent `libseccomp2` (Debian/Ubuntu) ou `libseccomp` (Fedora/Arch) ; la garde de processus Linux doit être disponible avant la capture du microphone. Les téléchargements de modèles se font séparément ; voir les [contrôles de confidentialité](privacy.md).

## Télécharger un modèle

Avant votre première session strictement hors ligne, sélectionnez le moteur et le modèle dans les Paramètres et appuyez sur **Download**. La ligne du modèle est un plan en deux étapes — **Download**, puis **Verify**, grisée tant que les fichiers ne sont pas complets. Dans un terminal, utilisez `tays download` pour la configuration sauvegardée ou `tays setup --download-model` pour inclure la configuration. Le Hub reprend les transferts compatibles et respecte `HF_HUB_CACHE`, `HF_HOME` et `XDG_CACHE_HOME`.

| Résultat | Que faire |
| --- | --- |
| Validé | Le modèle s'est chargé localement sur CPU. Démarrez la dictation pour vérifier votre appareil choisi. |
| Fichiers du modèle téléchargés, vérification des fichiers seulement | Choisissez **Install system tools**, puis **Verify**. Voir [l'installation des outils par type de paquet](engine.md#granite-speech) si uv est manquant. |
| Les outils du moteur n'ont pas pu se charger | Réparez les dépendances optionnelles dans l'environnement qui exécute l'application, puis relancez la vérification. Retélécharger les poids ne répare pas un runtime cassé. |

L'interface offre **Cancel download** pendant qu'un transfert ou une validation s'exécute ; fermer les paramètres arrête aussi son processus enfant. Les reprises ordinaires laissent le Hub reprendre les fichiers partiels compatibles après une annulation ou une interruption ; la réparation forcée peut redémarrer le transfert complet. Les téléchargements de l'interface expirent après une heure, et les échecs laissent la dictation hors ligne. 

Une étiquette « en cache » signifie que l'instantané local a passé les vérifications de base de fichiers et de métadonnées. L'application charge le modèle avant d'ouvrir le microphone. Les modèles en cache restent disponibles pour **Verify** — la vérification permanente ; une fois les fichiers complets, **Download** grisée avec une coche. 

Une vérification seule (un modèle déjà en cache — sans réparation) ne prétend jamais à un téléchargement : la ligne en cours d'exécution affiche *Verifying*, et le résultat — l'étiquette du modèle et la barre d'état — affiche *Verified*, pour que le bouton ait toujours un résultat lisible. Un échec porte la couleur d'erreur du thème sur le texte de la ligne du modèle plutôt que le traitement d'invocation — la ligne d'invocation indique qu'une action est nécessaire, la couleur d'erreur indique que quelque chose a mal tourné.

Si les fichiers sont incomplets ou si vous soupçonnez une corruption du cache, utilisez **Repair download** ou `tays download --engine whisper tiny.en --force` (remplacez `tiny.en` par votre modèle). La réparation télécharge délibérément des fichiers Hub frais et peut transférer à nouveau le modèle entier. Les répertoires de modèles locaux sont validés sans accès réseau et ne sont jamais écrasés par la réparation ; remplacez les fichiers locaux invalides depuis une source de confiance. Libérez de l'espace disque du cache et relancez après une erreur de disque plein. Aucun fichier de cache n'est supprimé automatiquement. Le répertoire de commit d'un instantané identifie sa révision en amont ; examinez la fiche du modèle en amont et sa licence de poids séparée, comme décrit dans [la portée de la licence](licensing.md).

## Démarrer la dictation

Ouvrez les paramètres avec `tays gui` — un alias qui ouvre la fenêtre Monitor sur l'onglet Settings — pour choisir un modèle, puis suivez [Utilisation de la dictation](usage.md) pour lier le raccourci et vérifier la saisie de votre application au focus. 

Une règle guide tous les moteurs : la fenêtre pointe vers le bouton qui règle ce qui bloque Start — le bouton **Install system tools** sous un moteur à chaîne torch dont les outils manquent, sinon le bouton **Download** quand le modèle n'est pas en cache. Elle passe à l'onglet Model quand il n'est pas déjà ouvert et fait clignoter une fois le bouton cible, pour que l'étape requise soit impossible à manquer. 

Le clignotement attire l'attention ; deux autres couches communiquent. 

Une ligne surlignée s'élève à côté de la commande pointée — la même invocation accompagne **Install system tools** que **Download** — expliquant l'étape avec des mots et suivant chaque choix : le moteur, le modèle et la langue, et ce qui est devenu prêt depuis. Le registre de la ligne suit la machine : un utilisateur existant — quiconque a déjà des modèles en cache — lit la ligne simple et actionnable qui nomme le modèle et l'action, tandis qu'un nouvel utilisateur lit le langage pédagogique, dont l'argument est la note propre au modèle sélectionné. 

Et le panneau Help s'ouvre avec un guide d'étapes — « Step 1 of 3 — Get your model » — qui avance avec vous : une fois le modèle validé — ou votre propre choix portant la sélection vers un modèle déjà en cache — il passe à « Step 2 of 3 — Press Start », puis « Step 3 of 3 — Bind a shortcut » après la première session ; fermer le panneau met fin au guide — un Start refusé, ou le choix d'un moteur qui bloque Start, le relance. 

Après une validation réussie, la ligne passe au langage d'achèvement — une avance par vérification seule affiche *Model verified*, le langage ne prétendant jamais à un téléchargement qui n'a pas eu lieu —, le **Start** global (visible sur tous les onglets) clignote en place, et la barre d'état dit la même chose. L'affirmation ne survit jamais au choix qui l'a méritée : la ligne, la barre d'état et le guide d'étapes se redérivent tous de la sélection actuelle, de sorte qu'un autre moteur, modèle ou langue efface une ligne *verified* ou *download done* qui ne s'applique pas, et qu'un choix qui bloque à nouveau fait reculer le guide vers le modèle. 

Appuyer sur **Start** avant que le moteur soit prêt est refusé avec la raison — pas de modèle en cache sous hors ligne strict, ou les outils optionnels du moteur manquants — dans la barre d'état (sous le nom de l'application, « Dictation: … ») et une notification bureau, avant que le volume ou le microphone ne soit touché ; le refus guide avec la même règle, donc l'avertissement et la solution arrivent ensemble. Téléchargez le modèle ou installez les outils d'abord, comme ci-dessus. 

L'inférence CPU est disponible sans GPU NVIDIA. Installer les bibliothèques d'exécution GPU ou passer un build conteneur n'établit pas l'accélération GPU ; voir [la vérification matérielle explicite](test-evidence.md).

## Étape suivante

Pour les mises à jour et la suppression d'installation, revenez au guide de votre voie [Debian/Ubuntu](install-deb.md), [Fedora](install-fedora.md) ou [source](install-source.md).

Votre étape suivante : [Utilisation de la dictation](usage.md) — liez le raccourci de dictation et vérifiez la saisie de votre application au focus.