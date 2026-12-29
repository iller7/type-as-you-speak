---
lang: fr
title: "Configuration"
nav_order: 5
translated_from: configuration.md
---

# Configuration

Choisissez le modèle, l'appareil et les préférences de confidentialité dans la fenêtre de paramètres ou le fichier de configuration. Les modifications s'appliquent à la session suivante.

{% include page-outline.md %}

## Modifier les paramètres

Toutes les clés sont optionnelles. Utilisez la fenêtre de paramètres ou téléchargez l'exemple depuis la [référence générée](reference.md#configuration-defaults). Si vous travaillez depuis un dépôt source, copiez son exemple :

```bash
mkdir -p ~/.config/type-as-you-speak
cp config/default.toml ~/.config/type-as-you-speak/config.toml
```

Utilisez la fenêtre de paramètres pour les options de modèle, d'appareil, de langue et de confidentialité. Définissez `strict_offline = true` pour exiger la dictation locale et télécharger les modèles séparément. Pour la terminologie et les noms propres, utilisez `hotwords` ou un fichier de hotwords (moteur whisper uniquement — les autres moteurs n'ont pas d'API de prompt dans laquelle les injecter).

Les clés inconnues de `config.toml` sont ignorées — la dictation continue avec les valeurs par défaut — mais elles ne passent plus en silence : `tays status`, `tays doctor` et le démarrage d'une session listent chacune de ce qui a été ignoré, de ce qui a le mauvais type et de ce qu'un remplacement `DICTATE_*` n'a pas pu convertir. Les avertissements nomment les clés et les positions, jamais les valeurs — ils restent donc sûrs à lire et à partager. Les fichiers de corrections bénéficient du même traitement : `tays status` et `tays doctor` signalent le nombre de lignes malformées de chaque fichier — uniquement des comptages, jamais le contenu des lignes. `tays doctor` est le rapport complet en lecture seule — bureau, outils de saisie, garde hors ligne stricte, sources de capture, cache de modèles, échelle de repli GPU, raccourci enregistré et ces avertissements — et `tays doctor --json` fournit le même aux scripts. Voir le [dépannage](troubleshooting.md).

Changer la langue Whisper sélectionne le modèle multilingue correspondant pour une position standard du curseur. Un modèle personnalisé reste sélectionné jusqu'à ce que vous bougiez le curseur. Les réglages Whisper `language` et Cohere `cohere_language` sont des manettes séparées : changer de moteur ne transporte jamais le choix d'un moteur à l'autre, et Granite et Parakeet détectent la langue eux-mêmes sans accepter d'indice.

Dans **Corrections**, utilisez des fichiers texte UTF-8 avec une entrée par ligne. Les Paramètres combinent les entrées inline avec les entrées du fichier, ignorent les commentaires commençant par `#` et gardent la première orthographe de chaque entrée. Dans les listes de règles de nettoyage et de substitutions, une phrase peut contenir `#` : seul un `#` en début de ligne y est un commentaire. Les listes de hotwords, de tails et de remplissages coupent en revanche l'entrée au premier `#` où qu'il se trouve dans la ligne — évitez `#` dans ces listes. Les virgules et les points-virgules séparent les entrées et ne peuvent pas apparaître à l'intérieur d'une entrée. L'éditeur découpe la zone de hotwords sur ces séparateurs, et une entrée du fichier de hotwords contenant une virgule est fragmentée de la même manière, car l'invite du moteur joint les entrées avec des virgules. Un fichier de corrections que le produit crée arrive pré-rempli d'un exemple de format fonctionnel : l'en-tête commenté, plus des lignes de départ à modifier ou à effacer — les zones affichent donc de vraies entrées dès le premier lancement, et le format est visible avant la première frappe. `tays setup` dote chaque fichier de corrections d'un exemple — le chemin que votre configuration nomme, ou l'emplacement naturel du fichier à côté de `config.toml` quand elle n'en nomme aucun — : un fichier absent est créé depuis l'exemple, un résidu de 0 octet est rempli (un fichier vide ne contient rien qui soit à vous ; le remplir ne détruit donc rien), et un fichier avec du contenu n'est jamais réécrit. Un enregistrement dans les Paramètres crée de même un fichier manquant depuis l'exemple. Un enregistrement qui porte vos propres entrées écrit ces entrées ; l'exemple ne remplit qu'un fichier qui serait sinon créé vide. Annuler **Browse** laisse le chemin actuel en place. **Open in editor** accepte les chemins commençant par `~/`.

Si les Paramètres ne peuvent pas charger un fichier de corrections, ils bloquent **Save** pour protéger les entrées d'origine. Vérifiez le chemin, les permissions et l'encodage, puis cliquez sur **Revert** pour recharger tous les paramètres. Revert annule les modifications non enregistrées. La dictation peut quand même utiliser les entrées inline quand un fichier est illisible.

Choisissez des fichiers différents pour les hotwords, les tails et la configuration. Les Paramètres vérifient les trois avant d'écrire. Si une écriture échoue, ils essaient de restaurer les octets d'origine et de supprimer les nouveaux fichiers. Quand la boîte de dialogue dit **No changes saved**, corrigez le problème et réessayez. Vos modifications restent dans la fenêtre.

Si les Paramètres vous demandent de vérifier un fichier, vérifiez-le avant d'enregistrer à nouveau. La boîte de dialogue liste toutes les copies de récupération nécessaires. Ces fichiers cachés `.bak` se trouvent à côté de `config.toml` et peuvent contenir des entrées privées. Restaurez le fichier affecté depuis sa copie si nécessaire, vérifiez-le, puis supprimez la copie.

![Fenêtre de paramètres montrant les contrôles de modèle, langue, appareil et hors ligne strict](../assets/settings-window.png)

Fenêtre de paramètres réelle avec la configuration par défaut, rendue sur un affichage de test hors ligne Linux. L'intégration bureau et le fonctionnement GPU n'ont pas été testés.

La [référence générée](reference.md#configuration-defaults) liste chaque option et sa valeur par défaut livrée. Téléchargez l'exemple complet depuis là plutôt que de maintenir une seconde copie des valeurs par défaut dans ce guide. La même référence liste chaque variable d'environnement `DICTATE_*` et l'option de configuration qu'elle remplace pour un seul lancement ([Variables d'environnement](reference.md#environment-variable-overrides)).

Remplacements diagnostiques, réservés aux tests et jamais partie d'une configuration : `DICTATE_DRY_RUN` exécute la chaîne sans taper, `DICTATE_WAV` remplace le microphone par un fichier WAV, et `DICTATE_REALTIME` rythme la lecture de ce fichier au rythme des blocs. Aucun n'a d'équivalent dans le fichier de configuration.

## Nettoyage du texte

`cleanup_text` active une passe locale optionnelle qui range le texte reconnu avant qu'il ne soit tapé. Les mots de remplissage parlés (`cleanup_fillers`, par défaut « um », « uh », « erm ») sont supprimés, et les autocomrections sans ambiguïté sont résolues : « the red one — I mean the blue one » garde the blue one, et « never mind ... » supprime la rétraction. Une reprise marquée par une virgule (« never mind, let's do Y instead ») est conservée — dans le doute, les deux moitiés survivent. La passe est faite de règles uniquement : ni modèle, ni réseau, et elle fonctionne avec tous les moteurs. Elle est désactivée par défaut : les mots apparaissent au fil de votre parole.

Les règles supplémentaires se trouvent dans `cleanup_rules` (inline) et `cleanup_rules_file`, une par ligne : `drop-after: <phrase>` supprime la phrase et tout ce qui suit, `keep-after: <phrase>` ne garde que ce qui la suit. Par exemple, `drop-after: the bold` transforme « let's go the bold part » en « let's go », et `keep-after: I mean` transforme « the red one, I mean the blue » en « the blue ». Les lignes commençant par `#` et les lignes vides sont ignorées ; les lignes malformées sont sautées avec un comptage, jamais leur contenu. La correspondance des remplissages est basée sur les limites de mots, donc « uh-oh » et « dumb » sont épargnés. Les corrections intégrées sont en anglais ; la liste de remplissages est à votre guise pour toute langue. Les deux agissent par segment validé. Les valeurs par défaut incluent des lignes d'exemple fonctionnelles (`drop-after: oops`, `keep-after: I mean`, `keep-after: no wait`) — des valeurs actives qui restent inertes tant que vous n'activez pas le nettoyage ; modifiez-les ou effacez-les à volonté.

La fenêtre de paramètres expose les mêmes options dans **Corrections**. Remplacements par exécution : `DICTATE_CLEANUP`, `DICTATE_CLEANUP_FILLERS`, `DICTATE_CLEANUP_RULES` (et les variantes `_FILE`). La règle par exécution `DICTATE_CLEANUP_RULES` reprend le format du fichier « une règle par ligne » (entrées séparées par des sauts de ligne) — une phrase contenant une virgule reste donc entière ; `DICTATE_CLEANUP_FILLERS` demeure une liste séparée par des virgules. Le nettoyage ne change rien à la journalisation : le journal de session reste limité aux comptages de caractères, et un segment vidé complètement par le nettoyage n'est journalisé que comme fait.

### Modèle de nettoyage (fin de session)

**Sortie de périmètre.** La passe de nettoyage par modèle est hors du périmètre du projet — la décision est consignée dans les issues du projet. La validation a confirmé le blocage : la réécriture dépend de l'application cible qui expose son texte via le bus d'accessibilité et, sur un bureau standard, la passe ne peut pas livrer le résultat dans le champ où vous avez dicté. Le réglage `cleanup_model` et le remplacement par exécution `DICTATE_CLEANUP_MODEL` sont ignorés, et la fenêtre de paramètres masque entièrement la ligne. L'implémentation reste dans la base de code.

La passe est un étage optionnel supplémentaire : à la fin d'une session, un petit modèle local réécrit une dernière fois la transcription validée — grammaire, ponctuation, capitalisation, jamais le contenu — et le remplacement en fin de session livre le texte réécrit. La frappe en direct reste inchangée : la passe s'exécute après le dernier commit. Le modèle n'est pas inclus ; il serait récupéré une fois — avec `tays download --cleanup`. Quand le projet héberge une copie préconvertie du modèle sur le Hub, le téléchargement la prend directement et saute la conversion ; sinon — et chaque fois que la copie hébergée n'est pas disponible — il récupère les poids sources (environ 1 Go) et les convertit ponctuellement vers le format d'inférence locale, ce qui nécessite la chaîne d'outils torch. Dans les deux cas, une courte passe de calibration valide le modèle sur cette machine avant son utilisation. La recette de conversion et le contenu de l'artefact hébergé sont documentés dans [Distribution](distribution.md#cleanup-model-artifact). L'inférence est entièrement locale et s'exécute dans le processus de dictée restreint ; le journal de session ne porte que des comptages de caractères et des catégories de rejet, jamais le contenu de la transcription. Anglais uniquement pour l'instant.

La passe est conservatrice par conception et sa sortie est soumise à un contrôle : une réécriture n'est adoptée que si elle passe la validation (sanité de la longueur, pas de commentaire méta du modèle, pas de phrases répétées) — sinon la transcription finalisée reste intacte. Le modèle sous-jacent peut encore omettre ou modifier un fait dans de rares cas ; quand l'exactitude compte, considérez la dictée comme un brouillon.

## Substitutions

Les hotwords orientent la reconnaissance — transcrire correctement un terme — tandis que `replacements` rectifie le texte après coup : chaque occurrence d'une phrase est écrite comme vous le préférez (orthographe, formulations préférées, jargon, noms). La table est purement locale et indépendante du moteur (comme le nettoyage, elle agit sur le texte validé), et une table vide est désactivée — aucun commutateur séparé n'est nécessaire. Chaque entrée est une substitution `de => vers` : dans la liste inline `replacements` ou dans `replacements_file`, le premier « => » sépare, les commentaires `#` et les lignes vides sont ignorés, et les lignes malformées sont sautées avec un comptage, jamais leur contenu. Par exemple, `teh => the` transforme « I saw teh cat » en « I saw the cat ». Une droite vide supprime la phrase.

La correspondance est conservatrice : insensible à la casse (la casse du texte dicte est peu fiable), basée sur les limites de mots — le même motif que les remplissages, donc « doc » ne correspond jamais à « doctor » — et la source la plus longue s'applique en premier. La sortie d'une substitution n'est jamais re-substituée : une cible contenant la source d'une autre règle (« Node.js » contenant « js ») reste telle qu'écrite. La fenêtre de paramètres expose les mêmes options dans **Corrections**.

Le pipeline texte complet, dans l'ordre : gardes (recollage des mots césurés, capitalisation, queues d'hallucination) → règles de nettoyage → substitutions → commandes vocales → hook texte → commit. Remplacements par exécution : `DICTATE_REPLACEMENTS`, `DICTATE_REPLACEMENTS_FILE`. Le remplacement par exécution `DICTATE_REPLACEMENTS` reprend le format du fichier « une substitution par ligne » (entrées séparées par des sauts de ligne) — une phrase contenant une virgule reste donc entière. Les substitutions ne changent rien à la journalisation : le journal de session reste limité aux comptages de caractères, et un segment vidé complètement par les substitutions n'est journalisé que comme fait.

## Commandes vocales

Certains énoncés ne sont pas de la dictée — ce sont des commandes d'édition. Dites « paste » ou « undo that » en tant qu'énoncé complet et l'application envoie les frappes correspondantes via le même backend d'injection au lieu de taper les mots. La table intégrée couvre les commandes courantes : new paragraph, new line, select all, copy that, cut that, paste, undo that, redo that, delete that, delete word, bold that, italic that, go to start, go to end.

La correspondance est intégrale par conception (la décision #430) : le segment reconnu doit être exactement égal à une phrase de commande — après normalisation de la casse, de la ponctuation et des espaces — donc une phrase de commande incrustée dans un énoncé ne se déclenche jamais : « I said delete that file » reste de la dictée, tout comme « please paste this into the doc ». La fonctionnalité est toujours activée : `voice_commands` est vrai par défaut et le commutateur est la voie de secours, pas l'état par défaut. Les commandes agissent sur le texte validé après le nettoyage et les substitutions et avant l'injection — indépendantes du moteur comme le reste des corrections.

Vos propres commandes vivent dans `voice_commands_file` : une ligne `phrase => touche` par ligne. Les lignes commençant par `#` et les lignes vides sont ignorées ; un `#` ailleurs dans la ligne fait partie de la phrase. `+` relie un modificateur et la touche (« ctrl+shift+v »), `,` sépare plusieurs combinaisons envoyées dans l'ordre. Les entrées s'ajoutent à la table intégrée ou remplacent une entrée intégrée de la même phrase. Les lignes malformées sont sautées avec un comptage, jamais leur contenu. Le vocabulaire intégré est fixe ; le commutateur désactive toute la fonctionnalité.

La correspondance est purement locale : aucune parole, aucun texte dicté et aucun contenu de commande ne quitte le processus, et le mode strictement hors ligne n'est pas affecté. Une commande ne valide aucun texte : elle n'atteint jamais le modèle comme invite de décodage, n'apparaît jamais dans le panneau de capture, et le journal de session ne contient que des comptages (« voice command (+4 key events) »), jamais la phrase. Si les frappes ne peuvent pas être livrées, la session conserve l'audio et réessaie — la phrase n'est jamais tapée comme texte en recours.

La fenêtre de paramètres expose le commutateur et l'entrée fichier sous **Corrections**. Remplacements par exécution : `DICTATE_VOICE_COMMANDS`, `DICTATE_VOICE_COMMANDS_FILE`.

## Hook texte

Pour tout ce que les corrections intégrées ne peuvent pas exprimer — vos propres conventions de mise en forme, un passage de glossaire, un outil externe auquel vous faites déjà confiance — il existe un **hook texte** facultatif : votre propre exécutable, réglé via `text_hook = "/chemin/vers/votre/script"`. Il est désactivé par défaut (`text_hook = ""`) et n'a pas de contrôle dans la fenêtre de paramètres dans cette première version : c'est un réglage TOML uniquement, remplacements par exécution `DICTATE_TEXT_HOOK` et `DICTATE_TEXT_HOOK_TIMEOUT_S`.

Le contrat est volontairement minimal. Pour chaque segment validé — le texte final de dictée, après les gardes, le nettoyage, les substitutions et la correspondance aux commandes vocales — l'application exécute votre exécutable comme processus enfant, écrit le texte sur son **stdin** et lit le texte réécrit sur son **stdout** (une finale de ligne est ignorée). Le chemin est le seul argument ; le texte de dictée lui-même ne voyage jamais dans les arguments, comme variable d'environnement ni dans un fichier. Le code de sortie, la durée d'exécution et la sortie de votre script sont les vôtres : un dépassement de délai, une sortie non nulle, une réponse trop volumineuse (> 64 Kio), des octets indécodables ou une réponse vide injectent tous le texte **original** — un hook cassé ne vous coûte jamais la dictée, et le segment en échec n'est jamais relancé : un script qui a expiré ne réussira pas à une nouvelle tentative, donc le segment suivant relance simplement le hook. La borne de délai est `text_hook_timeout_s` — les secondes accordées par segment validé, 30 par défaut ; une valeur qui n'est pas un nombre positif garde la valeur par défaut, car la borne ne disparaît jamais (un hook bloqué ne doit jamais bloquer l'injection). Ce que l'enfant voit : le texte sur stdin, plus une liste d'autorisation d'environnement minimale et documentée — `PATH`, `HOME`, `LANG`, toute variable de locale `LC_*` et les propres remplacements `DICTATE_TEXT_HOOK*` du hook ; le reste de l'environnement de l'application reste à l'application. Il n'est pas lancé via un shell, donc aucun profil de shell ne s'applique ; utilisez des chemins absolus pour tout ce que le script appelle lui-même.

Deux garde-fous s'appliquent. Le chemin est validé à la configuration : il doit exister et porter le bit exécutable, sinon `tays` émet un avertissement au début de session (l'avertissement nomme la clé, jamais le chemin — les chemins peuvent être privés). Et le **mode strictement hors ligne refuse le hook** (la décision #456) : le comportement réseau d'un script utilisateur est invérifiable, donc en mode strict le hook n'est jamais exécuté et le texte original est tapé. Désactiver le mode strictement hors ligne est votre choix explicite — l'application ne livre non plus aucun service cloud dans les deux cas.

Le hook voit votre texte de dictée : c'est tout l'objet, et c'est pourquoi la déclaration compte. Il s'exécute hors du processus de dictée, comme processus enfant éphémère — la même forme que l'assistant de restauration du presse-papiers — et la porte de lancement se ferme sous clé : en mode strict, la garde est déjà installée et le hook est refusé avant même de pouvoir être lancé. Rien n'est journalisé en dehors des faits : types d'exceptions, codes de sortie et comptages — jamais le texte dicté, la sortie du script ni le chemin configuré. Voir la [confidentialité](privacy.md#hook-texte-utilisateur) pour la déclaration complète.

## Remplacement en fin de session

Les mots sont tapés au fil de votre parole. Quand la dictée se termine, l'application peut remplacer silencieusement le texte dicté par la version finale — celle avec la ponctuation et le nettoyage appliqués. Aucune fenêtre ne s'ouvre et aucune étape supplémentaire n'est ajoutée : le remplacement se fait là où se trouve votre curseur, et le texte déjà présent dans le document n'est jamais touché — seul le segment tapé par cette session est remplacé.

L'application enregistre exactement ce qu'elle a tapé et le compare à la transcription finale. Quand les deux correspondent — le cas courant — rien ne se passe. Quand ils diffèrent, elle sélectionne le segment enregistré, relit le champ, et ne tape le texte final que si la sélection a atterri là où elle était attendue ; une relecture après la frappe confirme le résultat. Si la vérification ne peut pas s'exécuter — le champ n'est pas lisible, le segment est absent ou ambigu, ou l'application cible n'expose pas son texte à l'interface d'accessibilité du bureau (AT-SPI) — rien ne change et le texte final reste dans le panneau de capture, avec une notification.

Le mécanisme est une sélection vérifiée plus des frappe simple, via l'interface d'accessibilité du bureau sur un socket Unix local : ni réseau, ni presse-papiers sur ce chemin, et le même comportement sur Wayland et X11 — aucun outil réservé à X11 n'est nécessaire. Les applications qui gardent leur texte privé de l'interface d'accessibilité conservent les mots tels que tapés. Commutateur : `replace_at_end` (activé par défaut), visible dans la fenêtre de paramètres sous **Typing** (Delivery). Remplacement par exécution : `DICTATE_REPLACE_AT_END`.

## Copie en fin de session

Au choix : avec `copy_on_end` activé, la transcription finale est copiée dans le presse-papiers à la fin de la session — et elle y reste : l'assistant de restauration du presse-papiers ne s'applique pas à ce trajet, parce que vous avez demandé le texte. La copie utilise le même outil de presse-papiers du bureau que le recours, et le texte circule par un pipe — jamais dans les arguments, l'environnement, un fichier ou les journaux (comptes de caractères uniquement). Le mode strict hors ligne n'est pas affecté.

C'est la réponse de la session qui n'a rien placé : quand aucune zone de texte n'avait le focus, les mots tapés n'avaient nulle part où aller. Avec `copy_on_end` activé, le presse-papiers porte la transcription finale et la notification d'un placement raté la nomme. Avec le réglage off (par défaut), la pastille s'ouvre plutôt avec la transcription — le chemin manuel (#917), pour que la suppression de la pastille automatique par le Monitor (#834) ne l'avale pas — et le texte reste accessible depuis, jamais silencieusement absent. Le recours est la surface de livraison, pas la pastille de dictée : il ne s'ouvre qu'au placement raté, et le fermer suit les règles de fermeture habituelles de la pastille.

Visible dans la fenêtre de paramètres sous **Typing** (Delivery). Remplacement par exécution : `DICTATE_COPY_ON_END`.

## Recours au presse-papiers

Quand ydotool ne parvient pas à injecter dans la fenêtre active, le recours livre le texte dicté sur le presse-papiers : chaque bloc validé est copié et vous le collez vous-même. La notification de fin signale que le texte se trouve sur le presse-papiers. Écraser le presse-papiers touche à la confidentialité — les gestionnaires de presse-papiers en conservent un historique et d'autres applications peuvent le lire — le recours préserve donc le presse-papiers précédent :

- Avant le premier écrasement de la session, le presse-papiers courant est lu une seule fois et conservé en mémoire — uniquement lorsqu'une restauration est planifiée, et seulement pour la durée de la session.
- À la fin de la session, un assistant détaché éphémère restaure cette copie — mais uniquement tant que le presse-papiers contient encore le texte dicté. Tout ce que vous (ou une autre application) avez copié entre-temps prime, et le presse-papiers est laissé tel quel.
- `clipboard_restore_s` règle le nombre de secondes après la fin de session auxquelles l'assistant se déclenche : `30.0` par défaut — assez longtemps pour coller le dernier bloc, assez court pour ne pas trainer. `0` ne restaure jamais : le presse-papiers conserve le texte dicté (le comportement précédent). La copie est remise à l'assistant par un pipe — jamais dans les arguments, l'environnement, un fichier ou les journaux.

Ce réglage est en TOML uniquement (pas de contrôle dans la fenêtre de paramètres). Remplacement par exécution : `DICTATE_CLIPBOARD_RESTORE_S`. Voir la [confidentialité](privacy.md#recours-au-presse-papiers) pour la déclaration complète.

## Historique de transcription

Activé par défaut. Quand `transcript_history` est activé, le texte final de chaque session de dictation terminée est ajouté à une base SQLite qui vous appartient — `$XDG_DATA_HOME/type-as-you-speak/history.db` (fichier `0600`, répertoire `0700`) — avec un horodatage et le texte uniquement : jamais d'audio, jamais l'application qui a reçu le texte. Un ancien fichier JSONL en texte clair (`history.jsonl`) est importé une seule fois au premier accès ; la base est le stockage. C'est un seul fichier réservé au propriétaire que vous pouvez inspecter avec n'importe quel outil SQLite ou supprimer vous-même ; rien ne quitte la machine, la fonctionnalité est purement locale et le mode strictement hors ligne n'est pas affecté. Voir la [confidentialité](privacy.md#historique-de-transcription-facultatif) pour la déclaration complète.

`history_retention` définit la durée de conservation des entrées avant leur suppression automatique : `"off"` (tout conserver — le défaut), `"7d"` ou `"30d"`. La purge a lieu la prochaine fois que l'historique est lu ou écrit — ouverture de l'onglet History, nouvel enregistrement — jamais sur une minuterie ni depuis un processus d'arrière-plan. Une valeur inconnue conserve tout, la même direction sûre que le reste de la configuration. La fenêtre de paramètres expose les deux dans **History** ; la liste des entrées y supprime une entrée ou toutes. Remplacements par exécution : `DICTATE_TRANSCRIPT_HISTORY`, `DICTATE_HISTORY_RETENTION`.

**Map…** (à côté de **Delete all entries**) ouvre dans sa propre fenêtre un nuage de mots en lecture seule de ce dont vous parlez : les mots récurrents sont agencés bord à bord — plus un sujet revient souvent, plus il est grand — dans une palette mélangée, la forme d'un nuage de mots dense plutôt qu'un graphe (ni cercle, ni liens). C'est une carte lexicale, non sémantique : ni modèle, ni réseau, ni compréhension du sens, seulement vos mots récurrents (normalisation interne, mots vides courants et contractions filtrés). Elle examine les 200 entrées les plus récentes et affiche jusqu'à 40 sujets (la légende indique ce qui est montré), lit le même entrepôt via le même lecteur — la rétention et la purge à l'accès s'appliquent — et n'y écrit jamais : la carte est une projection, pas un second stockage, et rien n'est journalisé au sujet des entrées. Un sujet doit revenir dans au moins deux entrées, donc une mention unique ne devient jamais un sujet.

## Lecture vocale

Désactivé par défaut. Quand `speech_readback` est activé, le **dernier segment livré** à votre application est lu à voix haute après la fin de la dictée — une confirmation parlée de ce qui vient d'être capturé, pas la transcription entière. Une session que vous avez annulée, une session en dépassement ou une session qui n'a rien livré ne parle jamais, et une commande vocale (livrée comme frappes, sans texte) ne parle jamais non plus.

La voie est la pile speech-dispatcher du bureau — `spd-say` en mode pipe, la même pile locale que les lecteurs d'écran utilisent — aucune dépendance nouvelle n'est donc ajoutée, et une machine sans l'outil ne parle tout simplement pas (un avertissement au démarrage nomme la clé). Le contrat de confidentialité est celui du hook texte, appliqué à un outil local fixe : le texte ne voyage que sur le **stdin** de l'enfant — jamais dans les arguments, jamais comme variable d'environnement, jamais dans un fichier — et l'enfant est détaché et lancé sans attente, la session ne traîne donc jamais sur la synthèse. La lecture vocale se déclenche **après la restauration de l'atténuation** : elle joue à votre volume normal et ne combat jamais l'atténuation de l'audio d'arrière-plan. Les journaux ne portent que des comptages de caractères.

Le mode strictement hors ligne ne refuse pas cette fonctionnalité — l'écart délibéré par rapport au hook texte (la décision #441) : le hook exécute un code utilisateur arbitraire dont le comportement réseau est invérifiable, tandis que la lecture vocale exécute une chaîne d'outils locale fixe dont les sockets réseau sont niés par la garde de processus héritée, laissant l'IPC speech-dispatcher local. Ce réglage est en TOML uniquement (pas de contrôle dans la fenêtre de paramètres dans cette première version). Remplacement par exécution : `DICTATE_SPEECH_READBACK`. Voir la [confidentialité](privacy.md#lecture-vocale) pour la déclaration complète.

## Moteur

<img src="{{ '/assets/generated/vendor-openai.svg' | relative_url }}" width="20" height="20" alt="logo OpenAI"> Whisper — le moteur par défaut — est le modèle d'OpenAI.

`engine` sélectionne le moteur de reconnaissance : `"whisper"` (par défaut), `"cohere"` (Cohere Transcribe — extras optionnels, voir ci-dessous), `"granite"` (Granite Speech d'IBM) ou `"parakeet"` (Parakeet TDT de NVIDIA). Une valeur inconnue retombe sur `whisper`, et `DICTATE_ENGINE` la remplace pour une exécution. Le modèle de chaque moteur est un réglage séparé : `model_name` pour whisper, `granite_model` pour granite, `parakeet_model` pour parakeet, `cohere_model` pour cohere (tout dans la référence).

**Délai de validation.** La configuration fournie définit `commit_lag_s` à 1,2 seconde. Les paramètres et le moteur appliquent un minimum de 2,5 secondes pour Whisper et Parakeet, de 1,5 seconde pour Cohere et de 0,5 seconde pour Granite. Ce délai conserve les mots récents pour tenir compte du contexte. Une pause ou la fin de la session peut les valider plus tôt.

Consultez `commit_lag_s` dans `tays status --json`. Au repos, la commande indique la valeur effective pour la prochaine session. Pendant la dictée, elle affiche la valeur de la session active ou `null` si elle est indisponible. Les modifications en cours de session prennent effet au prochain lancement.

**Valeurs par défaut par moteur.** Chaque moteur possède son propre groupe de valeurs par défaut pour les réglages de session, appliqué lorsque vous n'avez pas défini la clé vous-même — une clé explicite dans la configuration (ou le remplacement d'environnement pour l'exécution) l'emporte toujours. Notez qu'une configuration initialisée par `tays setup` porte la valeur par défaut partagée explicitement (l'exemple fourni embarque la clé) : sur un tel fichier, c'est le retrait de la clé qui laisse le groupe de valeurs par défaut du moteur s'appliquer. Aujourd'hui, le groupe de Cohere espace la cadence de retranscription (`transcribe_every_s`) davantage que la valeur par défaut partagée (la mesure de #753) : au rythme partagé de 0,9 seconde, les re-décodages de Cohere divergent de façon mesurable, et c'est cet espacement qui stabilise son décodage par modèle de conversation — les tours eux-mêmes restent modestes, ce n'est donc pas un compromis de coût. Les valeurs sont définitives, établies par la mesure. Enregistrer respecte la même règle : tant que la cadence affiche la valeur par défaut du moteur et que vous n'avez pas défini la clé, un enregistrement des Paramètres laisse la clé hors de la configuration — un défaut flottant n'est jamais écrit comme un choix ; c'est le choix d'une valeur qui l'enregistre. La fenêtre de Paramètres grise de même tout contrôle que le moteur sélectionné ne peut pas honorer — les réglages de décodage réservés à Whisper, la ligne des hotwords, les threads CPU et la ligne de langue pour les moteurs qui n'acceptent aucune indication — qu'un contrôle activé ne passe jamais pour un réglage qui fonctionne.

**Chevauchement de frontière.** Après une validation complète — progression forcée ou pause — la queue de la région validée (`overlap_s`, 1,5 seconde par défaut) reste décodable, afin que le tour suivant réécoute intégralement la frontière : un mot tronqué au bord de la région y est récupéré au lieu d'être perdu. Cette réécoute est soumise à la même validation que toute autre lecture — elle est validée une fois qu'elle survit à un second décodage, et une réécoute dévoyée est retenue, jamais tapée. Moteurs sans mots uniquement (Granite) ; Whisper, Parakeet et Cohere valident avec des minuteries de mots et ne sont pas affectés. `0` désactive la rétention.

### Granite Speech

<img src="{{ '/assets/generated/vendor-ibm.svg' | relative_url }}" width="40" height="15" alt="logo IBM"> Granite Speech est le modèle de reconnaissance vocale d'IBM.

```toml
engine = "granite"
granite_model = "470m"   # la seule version publiée ; un identifiant complet propriétaire/dépôt fonctionne aussi
```

Choisissez **Install system tools** dans les Paramètres, puis **Download / verify** pour vérifier que le modèle se charge. Whisper n'a besoin d'aucun de ces paquets optionnels.

- **Installations DEB, RPM et Python système** nécessitent `uv` dans le PATH du bureau. Installez-le avec le gestionnaire de paquets de votre distribution s'il est disponible. Le bouton installe des roues binaires pour torch, transformers et torchaudio sous `$XDG_DATA_HOME/type-as-you-speak/tools/<python-tag>`. L'emplacement par défaut est `~/.local/share/type-as-you-speak/tools/` suivi d'un répertoire comme `cpython-314`. Un répertoire d'outils sert Granite, Parakeet et Cohere de la même façon — les installations antérieures au renommage continuent d'utiliser l'ancien répertoire `granite/`, donc pas de nouveau téléchargement. Aucun privilège d'administrateur ni modification du pip système n'est nécessaire pour les outils.
- **[Installer depuis les sources](install-source.md) et environnements virtuels** installent l'extra correspondant dans l'environnement de l'application avec son pip ou, à défaut, uv.

Après une mise à niveau du Python de la distribution, choisissez à nouveau **Install system tools** pour la nouvelle version de Python. Si une installation native interrompue laisse des outils qui échouent à la vérification, fermez l'application, mettez de côté le répertoire du tag Python affecté et réessayez. Gardez le cache de modèle séparé. Évitez `sudo pip` et `--break-system-packages`.

| Choix d'appareil | Ce que les Paramètres installent |
| --- | --- |
| CPU | Roues CPU depuis l'index CPU de PyTorch, environ 1,3 Go dans l'environnement mesuré |
| GPU-CUDA | torch avec support GPU, environ 5,5 Go avec dépendances. Cliquez à nouveau sur **Install system tools** après être passé d'une build CPU uniquement. |
| Auto | Roues CPU quand le scan PCI confirme qu'aucune carte NVIDIA n'est présente. Sinon il utilise la build avec support GPU. |

Le modèle supporté est Granite Speech 470m TurboCTC, environ 946 Mo. Si vous spécifiez un dépôt Hub compatible comme `granite_model = "owner/repo"`, les Paramètres conservent cet identifiant à l'enregistrement et l'utilisent pour les téléchargements. Vous pouvez [le télécharger avant d'installer les outils](install-first-run.md). Les sessions strictement hors ligne nécessitent un modèle en cache. L'adaptateur désactive les noyaux Hub avec `USE_HUB_KERNELS` pour éviter de les résoudre en ligne au chargement.

Granite détecte l'anglais, le français, l'allemand, l'espagnol, le portugais, l'italien et le japonais et fournit la ponctuation et les majuscules. Les réglages Whisper `language` et `prompt_tail_words` n'ont aucun effet sur Granite.

### Parakeet

<img src="{{ '/assets/generated/vendor-nvidia.svg' | relative_url }}" width="20" height="20" alt="logo NVIDIA"> Parakeet est le modèle de reconnaissance vocale de NVIDIA.

```toml
engine = "parakeet"
parakeet_model = "0.6b-v3"   # la seule version publiée ; un identifiant complet propriétaire/dépôt fonctionne aussi
```

L'installation est identique à celle de Granite — même bouton **Install system tools**, même répertoire d'outils partagé, même flux **Download / verify** (les deux extras portent les mêmes paquets). Le modèle supporté est Parakeet TDT 0.6B v3, environ 2,5 Go ; les fichiers `.nemo` et `.gguf` du dépôt appartiennent à d'autres runtime et ne sont pas téléchargés. Les poids sont sous [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/) — attribution requise, voir le [guide de licence](licensing.md). Les sessions strictement hors ligne nécessitent un modèle en cache, et l'adaptateur désactive les noyaux Hub avec `USE_HUB_KERNELS` comme celui de Granite.

Parakeet détecte 25 langues européennes (y compris l'anglais) et fournit une ponctuation native. Il transcrit des horodatages par mot, donc la dictation valide mot à mot comme celle de Whisper. Les réglages Whisper `language`, `hotwords` et `prompt_tail_words` n'ont aucun effet sur lui.

### Cohere Transcribe

<img src="{{ '/assets/generated/vendor-cohere.svg' | relative_url }}" width="20" height="20" alt="logo Cohere"> Cohere Transcribe est le modèle de Cohere.

```toml
engine = "cohere"
cohere_model = "2.0-nano"   # « 2.0 » est le poids plus lourd ; un identifiant complet propriétaire/dépôt fonctionne aussi
```

L'installation est identique à celle de Granite et de Parakeet — même bouton **Install system tools**, même répertoire d'outils partagé, même flux **Download / verify** (les trois extras portent les mêmes paquets). Les deux poids officiels sont Cohere Transcribe 2 Nano — environ 0,9 Go, 450M de paramètres, le défaut — et Cohere Transcribe 2, environ 4,3 Go ; les échantillons du dépôt `tests/` ne sont pas téléchargés. Les poids sont sous [Apache 2.0](https://www.apache.org/licenses/LICENSE-2.0), voir le [guide de licence](licensing.md). Les sessions strictement hors ligne nécessitent un modèle en cache, et l'adaptateur désactive les noyaux Hub avec `USE_HUB_KERNELS` comme les autres moteurs de la chaîne torch.

Cohere détecte 14 langues (anglais, français, allemand, italien, espagnol, portugais, grec, néerlandais, polonais, chinois mandarin, japonais, coréen, vietnamien et arabe) et fournit la ponctuation. Il transcrit des horodatages par mot, donc la dictation valide mot à mot comme celle de Whisper, et reste silencieux sur le silence — un clip sans parole ne valide rien. Un audio de plus de 35 secondes est découpé aux points calmes puis réassemblé transparentement, minuteries de mots comprises. `cohere_language` (défaut `"auto"`) passe l'un de ces 14 codes au décodage au lieu de détecter, ce qui évite aussi que la détection automatique ne soit la moins précise sur les clips très courts (la fiche du modèle mesure la dégradation sur les clips de moins d'environ 3 à 4 secondes) ; un code hors des 14 retombe sur la détection avec une ligne de journal. Les réglages Whisper `language`, `hotwords` et `prompt_tail_words` n'ont aucun effet sur lui — le modèle ne documente aucune interface d'invite ni de contexte, donc l'invite de queue validée est ignorée.

### Moteur résident

Désactivé par défaut. Avec `resident_engine = true`, un processus résident de longue durée (« holder ») garde le modèle du moteur au chaud entre les sessions : il charge le modèle une seule fois — préchauffage jetable compris — et sert les requêtes de décodage de chaque session via une socket Unix dans le répertoire d'état réservé au propriétaire. Une session qui trouve le holder chaud se connecte à celui-ci au lieu de charger le modèle localement ; la socket n'apparaît qu'une fois le chargement et le préchauffage terminés, donc une connexion chaude n'attend jamais un modèle à demi chargé. Un holder froid ne vous coûte jamais une session : la session charge le modèle localement exactement comme avant et, au mieux, lance un holder pour la session suivante. Un holder qui meurt en cours de session est toujours signalé à la session, mais ce qui arrive aux mots en cours dépend du moteur : whisper re-décode sur son repli CPU en processus, le même chemin qu'une panne GPU ; granite, parakeet et cohere se rétablissent par la même échelle de repli (#812) : le tour concerné sonde d'abord un holder qui aurait ressuscité et, sinon, reconstruit localement sur CPU le modèle du même moteur. La reconstruction ne passe que par le cache : une machine sans les poids en cache se dégrade en signalant que rien n'a été livré — sans jamais revendiquer un succès. L'échelle fonctionne que la fonctionnalité holder soit activée ou non — une panne de décodage simple se rétablit de la même façon — et elle n'est pas gratuite : les tours patientent le temps du chargement du modèle, et la session conserve le modèle CPU en RAM pendant toute sa durée.

Le holder se termine après `holder_idle_s` (300 secondes par défaut) sans connexion de session ouverte ni requête en cours, libérant complètement la RAM et la VRAM — sortie du processus, et non simple lâchage du modèle. Une session en cours maintient une connexion persistante pendant toute sa durée, donc la minuterie ne peut jamais se déclencher en pleine session ; la fermeture de la connexion à la fin de la session démarre le compte à rebours. Une valeur qui n'est pas un nombre positif fini retombe sur le défaut — le schéma de `text_hook_timeout_s` ; il n'existe volontairement pas de sentinelle « 0 veut dire pour toujours », car un holder oublié qui épinglerait la mémoire pour toujours est un piège. `tays stop` n'arrête pas le holder : le garder au chaud entre les sessions est la fonctionnalité.

Le coût est annoncé, jamais caché. Tant qu'il est chaud, le holder garde tout le modèle en mémoire résidente, et `tays status` indique si la fonctionnalité est activée, le pid du holder, sa mémoire résidente **mesurée** depuis `/proc` (jamais une estimation) et la borne d'inactivité. Sur GPU, les poids résidents peuvent entrer en contention avec d'autres occupants du GPU — ceux qui ont besoin de cette VRAM gardent le défaut (désactivé) ou raccourcissent la borne d'inactivité. La première session après le démarrage du holder (ou après un déchargement par inactivité) paie encore le chargement à froid ; le holder supprime le coût de chargement des sessions suivantes à l'intérieur de la fenêtre.

Linux uniquement : la fonctionnalité exige `flock`, `AF_UNIX` et la garde de processus du mode strictement hors ligne ; ailleurs la clé est ignorée avec un avertissement nommant la clé, jamais une valeur. Tout moteur enregistré est un moteur holder valide — whisper, granite, parakeet et cohere (décision du mainteneur, 2026-12-28). Le holder annonce le moteur qu'il a chargé à chaque nouvelle connexion, et une session dont le moteur diffère — un remplacement `--engine` par exécution, par exemple — charge le modèle localement à la place : une session ne rencontre jamais le holder d'un autre moteur, la garantie que donnait la v1 limitée à whisper, désormais généralisée à tous les moteurs. Le holder étant le code d'inférence de l'application, il fonctionne sous le mode strictement hors ligne : il applique la même garde de processus irréversible avant d'importer la pile d'inférence, et échoue en sécurité — se termine sans charger le modèle — si la garde ne peut pas être installée. L'audio voyage en base64 float32 via la socket ; aucun texte dicté, aucun audio et aucune valeur de configuration n'est jamais journalisé. Remplacements par exécution : `DICTATE_RESIDENT_ENGINE`, `DICTATE_HOLDER_IDLE_S`. Un changement de configuration du moteur, du modèle ou de l'appareil prend effet dans une fenêtre d'inactivité : le holder revérifie son empreinte (qui couvre la clé de modèle de chaque moteur) à chaque nouvelle connexion et se termine en cas de divergence, et désactiver la fonctionnalité se solde de la même façon — le holder expire après la dernière connexion.

## Remplacements par exécution

Remplacez les paramètres sans éditer le fichier :

```bash
DICTATE_DEVICE=cpu DICTATE_MODEL=small.en tays start
DICTATE_CPU_THREADS=4 tays start
DICTATE_INPUT=alsa_input.webcam tays start
```

Priorité : **variable d'environnement > fichier de config > valeur par défaut intégrée**.

## Périphérique d'entrée

`input_device` choisit le micro que la dictation écoute : `"default"` (la valeur intégrée) suit la source de capture par défaut du serveur audio, ou réglez-le sur un nom de source donné par `tays devices` (PulseAudio / PipeWire — les deux, puisque la capture passe par l'entrée pulse de ffmpeg). Un nom que le serveur audio ne répertorie pas reçoit un seul avertissement au démarrage de la session et retombe sur le défaut — jamais le silence. `tays devices` liste les sources et marque la source actuelle ; la fenêtre de paramètres propose la même liste sous forme de sélecteur dans **Model & device**. `DICTATE_INPUT` remplace le choix pour une exécution. La sortie de `tays devices` ne contient que des noms — elle ne touche jamais au contenu audio.

## GPU vs CPU

- **`device = "auto"`** (par défaut) : essaie le GPU avec le plus gros modèle qu'il peut contenir, puis retombe sur le CPU. Bon choix par défaut si d'autres applications (ex. un LLM) réservent une partie de la VRAM. Un repli vers le CPU arrive comme une notification bureau par session nommant la raison classée et pointant vers `tays doctor` — jamais un changement silencieux.
- **`device = "cuda"`** : force le GPU et échoue clairement si aucun n'est utilisable — pas de repli silencieux sur un CPU lent. Quand la bibliothèque d'exécution CUDA manque, le démarrage est refusé avant le début de la session, avec l'indice de correction (voir le [guide de dépannage](troubleshooting.md#runtime-gpu)).
- **`device = "rocm"`** : force le GPU AMD. Nécessite une build CTranslate2 avec support ROCm — la roue pip standard est CUDA/CPU uniquement ; voir le [guide de dépannage](troubleshooting.md#runtime-gpu) et les [preuves de tests](test-evidence.md).
- **`device = "cpu"`** : toujours le CPU (int8). Fonctionne sur n'importe quelle machine, juste plus lentement.

Choisissez un `model_name` plus petit (ex. `small.en`) pour réduire le coût GPU/CPU par tour et augmenter le taux de transcription, au prix d'une légère perte de précision. Si la précision souffre — par exemple un premier mot ou un mot en bordure de phrase ressort toujours mauvais — un modèle plus grand est la solution habituelle sur un GPU ; voir le [guide de dépannage](troubleshooting.md).

`tays doctor` indique sur quel appareil tournera une session et pourquoi ; le [guide de dépannage](troubleshooting.md#runtime-gpu) couvre une session CPU sur une machine à GPU et le correctif d'exécution consenti.
