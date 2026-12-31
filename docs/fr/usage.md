---
lang: fr
title: "Utilisation de la dictation"
nav_order: 2
has_children: true
translated_from: usage.md
---

# Utilisation

Téléchargez d'abord votre modèle choisi avec `tays download`, `tays setup --download-model` ou le bouton Download de l'interface graphique. La dictation strictement hors ligne est activée par défaut ; voir les [contrôles de confidentialité](privacy.md).

{% include page-outline.md %}

![L'onglet Live du Monitor — la forme d'onde à barres arrondies d'une session terminée et la transcription qu'elle a validée, avec la ligne d'actions globale en dessous](../assets/monitor-live.png)

## Commandes

```bash
tays start        # lancer une session en direct dans le premier plan (l'audio est atténué ; Ctrl-C arrête)
tays stop         # arrêter la session en cours (valide le texte en attente, rétablit le volume)
tays cancel       # annuler la session en cours (jette l'audio en attente et le texte retenu ; ne tape rien)
tays toggle       # une touche : arrêter si la session tourne, sinon démarrer — LIEZ CELLE-CI à votre touche Dictée
tays status       # afficher l'état, le modèle et le périphérique actifs sans le contenu du journal ; code de sortie 0 que la session tourne ou soit arrêtée — l'état est le rapport, pas un échec
tays logs         # lire le journal de session borné — privé par construction ; --follow suit les nouvelles lignes, --lines N choisit le nombre de lignes affichées
tays setup        # vérifier les prérequis et le socket du démon, écrire une config d'exemple
tays download     # télécharger un modèle pour la dictation hors ligne (le modèle de votre moteur configuré ; --cleanup télécharge le modèle de nettoyage optionnel de fin de session)
tays keybind      # afficher les étapes à copier-coller pour lier une touche Dictée à votre bureau (--push-to-talk : la paire optionnelle de maintien pour parler)
tays models       # lister les modèles et leur taille pour votre moteur, et votre choix actuel
tays use-checkout # rendre un checkout source faisant autorité pour chaque surface bureau (démarrage automatique de la barre système, entrée du menu applications, tays du PATH, lien venv)
tays use-snapshot # défaire le câblage source-first et revenir à l'instantané installé
tays devices      # lister les sources de capture que la dictation peut lire, et votre choix actuel
tays doctor       # rapport de préparation en lecture seule : bureau, outils, audio, modèle, raccourci, avertissements de configuration (--json pour les scripts)
tays debug        # jeu de données diagnostique complet en lecture seule pour traquer les erreurs — répertoire d'état, bureau, doctor+status en entier, config vs disque vs journal, inventaire de signatures du journal, caches (--decode ajoute un décodage réel)
tays bug-report   # enregistrez vos diagnostics et ouvrez le formulaire d'issue GitHub prérempli avec votre environnement — décrivez le problème et collez vos diagnostics sur place (--output PATH)
tays gui          # alias : ouvre la fenêtre principale sur les pages de paramètres (extra optionnel)
tays monitor      # ouvrir la fenêtre principale — les onglets Monitor et Paramètres (extra optionnel)
tays pill         # afficher la pastille flottante de dictée dans sa propre fenêtre — indépendante du Monitor (extra optionnel)
tays tray         # icône de la barre système — la surface toujours présente par défaut, sur tout bureau (extra optionnel)
tays uninstall    # supprimer cette installation — détecter la voie, afficher le plan, n'appliquer que ce que vous approuvez
```

`man tays` documente la ligne de commande complète — chaque paquet installé et l'installation depuis les sources embarquent la page. `tays use-checkout` et `tays use-snapshot` forment la paire de câblage source-first : ils rendent un checkout faisant autorité pour chaque surface bureau, puis reviennent en arrière — documenté dans [Installer depuis les sources](install-source.md#source-first-wiring). `tays uninstall` est le jumeau de suppression de `tays setup` pour chaque voie d'installation : il détecte la voie, affiche le plan exact — ce qui part, ce qui est conservé — et ne supprime que ce que vous approuvez — documenté dans [Supprimer l'installation](remove.md).

**Journée type :** liez votre touche **Dictée** Logitech (ou une touche libre quelconque) à `toggle`, puis appuyez simplement dessus, parlez, appuyez à nouveau pour arrêter. L'audio d'arrière-plan est atténué (réduit à `duck_volume_pct`) pendant que le micro est actif et réaugmenté dès la fin de la session.

## Complétion shell (optionnelle)

Le dépôt fournit des scripts de complétion statiques pour bash et zsh dans `completions/` : ils proposent chaque sous-commande et chaque drapeau que la ligne de commande déclare, et la suite de tests les garde alignés sur l'analyseur — une nouvelle commande ou un nouveau drapeau ne peut pas être livré sans être listé. Chaque voie d'installation les achemine : les paquets deb, RPM et AUR placent les scripts dans les répertoires de complétion standards de la distribution, et l'installation depuis les sources les place sous `$XDG_DATA_HOME` (`bash-completion/completions/tays` et `zsh/site-functions/_tays`).

La complétion reste optionnelle — rien ne s'exécute tant que votre shell n'est pas configuré pour l'utiliser :

- **bash :** rien à faire sur un bureau typique — bash-completion est activé par défaut et lit à la fois le répertoire système et `~/.local/share/bash-completion/completions`. Sans installation, depuis une copie du dépôt, chargez `completions/tays.bash` depuis votre `~/.bashrc`, par exemple `source /chemin/vers/type-as-you-speak/completions/tays.bash`.
- **zsh :** le répertoire de complétion doit être sur `$fpath` avant la ligne `compinit` de `~/.zshrc`. Les installations par paquet placent `_tays` là où le zsh de votre distribution regarde déjà, donc la configuration standard de complétion zsh le prend en charge. L'installation depuis les sources place le script dans `$XDG_DATA_HOME/zsh/site-functions`, qui n'est pas sur `$fpath` par défaut — ajoutez-y `fpath=("$XDG_DATA_HOME/zsh/site-functions" $fpath)`. Sans installation, depuis une copie du dépôt, copiez `completions/_tays` dans un répertoire de votre `$fpath` (par exemple `~/.zsh/completions`) de la même façon.

## Lier la touche

Le plus simple : la ligne **Desktop → Dictation key** de la fenêtre de paramètres — cliquez dessus, appuyez sur la combinaison (au moins une touche modificatrice), et le changement s'enregistre de lui-même. Sur XFCE, Sway et Hyprland l'application applique le lien immédiatement (les écritures Sway/Hyprland sont protégées par des marqueurs dans votre fichier de configuration, donc enregistrer deux fois ne crée jamais de doublon) ; sous KDE et GNOME, elle affiche les étapes du bureau lui-même, personnalisées avec votre combinaison. La combinaison elle-même est mémorisée dans `monitor.conf`, pas dans la config du moteur.

Pour supprimer une combinaison enregistrée, cliquez sur le × à l'intérieur de la zone d'enregistrement (aucune touche ne l'efface — Backspace et consort seraient enregistrés) et l'enregistrement vide s'enregistre de lui-même. L'enregistreur de touche Dictée accepte une combinaison avec une modificatrice, comme `Ctrl+Shift+M` ; un enregistrement ancien non supporté à plusieurs frappes doit être remplacé. Un enregistrement réessaie un lien bureau échoué après que vous avez corrigé son outil/sa configuration, y compris après avoir rouvert les Paramètres ; les raccourcis inchangés appliqués avec succès ne sont pas appliqués à nouveau.

Pas de fenêtre de paramètres sous la main ? `tays keybind` affiche les étapes exactes pour n'importe quel bureau (détection automatique de KDE/GNOME/Sway/… ; `--de <nom>` pour en choisir un).

`tays keybind` ne vous laisse pas avec un chemin inexistant : il résout la commande vers un lanceur qui existe (un `tays` présent dans votre `PATH`, le lanceur installé `~/.local/bin/tays` ou le lanceur de votre environnement de développement sur la voie des contributeurs) et, lorsqu'aucun lanceur n'existe encore, il le dit clairement et indique la voie d'installation — le même raccourci fonctionnera sans changement dès que l'installateur aura créé le lanceur.

- **OpenLogi :** l'action `KeyDictation` → _Run shell command_ → `tays toggle`.
- **KDE :** _System Settings → Keyboard → Custom Shortcuts_ → nouveau raccourci, action _Run command/URL_ → `tays toggle`.
- **N'importe quel compositeur :** pointez son raccourci vers `tays toggle` (il rétablit lui-même un environnement épuré, donc cela fonctionne aussi déclenché depuis un agent d'arrière-plan).

## Push-to-talk (optionnel)

Le toggle reste l'interaction par défaut. Si vous préférez le maintien pour parler — maintenir la touche enfoncée pour parler, la relâcher pour arrêter — liez la paire de commandes `tays start` (à la pression) et `tays stop` (au relâchement). `tays keybind --push-to-talk` affiche les étapes exactes pour votre bureau :

- **Sway et Hyprland** peuvent exprimer la paire : leurs configurations peuvent lier une commande à l'événement de *relâchement* d'une touche (`bindsym --release` ; le `bindr` d'Hyprland). Réserve côté Sway : si une autre touche est pressée pendant le maintien, le lien de relâchement peut ne pas se déclencher — `tays stop` (ou `tays toggle`) arrête alors la session.
- **Les raccourcis run-command de KDE, GNOME, XFCE et des environnements génériques** ne se déclenchent qu'à la pression de la touche — aucun événement de relâchement n'est transmis — la paire ne peut donc pas être exprimée là ; le toggle reste le mode. Sur X11, une capture de touches côté application pourrait exprimer le maintien pour parler ; cette application ne capture pas elle-même les touches.

La paire réutilise les commandes existantes et hérite donc de leurs garanties : le verrou d'instance unique refuse une session en double (un `tays start` pendant qu'une session tourne signale la session en cours au lieu d'en démarrer une seconde, et sort toujours avec le code 0 — `start` est idempotent, donc les scripts distinguent « déjà en cours » par le message, pas par le code de sortie), et les notifications bureau portent le flux : « Preparing dictation… » quand la session démarre, « Dictation ready » quand le modèle peut vous entendre — le signal pour commencer à parler — et « Stopped. » quand elle se termine. Si la préparation du modèle échoue, le flux ne tombe pas dans le silence : une notification d'échec (« Dictation session failed to prepare ») porte la cause diagnostiquée, et le journal de session consigne les détails. La même promesse couvre les décès en dehors de la préparation : un crash de session, un refus du garde hors-ligne strict ou une source audio qui s'arrête avant toute parole — chacun notifie avec la catégorie diagnostiquée ou le diagnostic de la source, et le journal de session consigne les détails. Un échec de session offre aussi le parcours de rapport (#970) : sous le diagnostic, un pointeur rédigé par le produit nomme les deux surfaces de dépôt — Settings → System → **Submit bug report**, ou `tays bug-report` — pour qu'une session cassée produise quand même un rapport exploitable.

## Où vivent le reste

Les pages de paramètres ont leur propre guide : [Fenêtre de paramètres](settings-window.md) — les onglets, le panneau Help et le fonctionnement de la sauvegarde. La fenêtre Monitor, l'applet de panneau KDE, l'icône de la barre système et le tableau de compatibilité par bureau vivent dans [Intégration bureau](desktop-integration.md).

<a id="settings"></a>
<a id="panel-applet-kde-plasma"></a>
<a id="tray-icon"></a>
<a id="desktop-compatibility"></a>