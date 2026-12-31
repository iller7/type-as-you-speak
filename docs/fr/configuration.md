---
lang: fr
title: "Configuration"
nav_order: 5
has_children: true
translated_from: configuration.md
---

# Configuration

Choisissez le modèle, l'appareil et les préférences de confidentialité dans la fenêtre de paramètres ou le fichier de configuration. Les modifications s'appliquent à la session suivante.

{% include page-outline.md %}

## Dans cette section

- [Traitement du texte](text-processing.md) — nettoyage, substitutions, commandes vocales, hook texte, et la livraison du texte de la session.
- [Moteurs et périphériques](engines-and-devices.md) — les moteurs de reconnaissance et leurs modèles, l'appareil, le micro, et le moteur résident.
- [Historique et lecture vocale](history-and-feedback.md) — l'historique de transcription et la lecture vocale.

## Modifier les paramètres

Toutes les clés sont optionnelles. Utilisez la fenêtre de paramètres ou téléchargez l'exemple depuis la [référence générée](reference.md#configuration-defaults). Si vous travaillez depuis un dépôt source, copiez son exemple :

```bash
mkdir -p ~/.config/type-as-you-speak
cp config/default.toml ~/.config/type-as-you-speak/config.toml
```

Utilisez la fenêtre de paramètres pour les options de modèle, d'appareil, de langue et de confidentialité. Définissez `strict_offline = true` pour exiger la dictation locale et télécharger les modèles séparément. Pour la terminologie et les noms propres, utilisez `hotwords` ou un fichier de hotwords (moteur whisper uniquement — les autres moteurs n'ont pas d'API de prompt dans laquelle les injecter).

Les clés inconnues de `config.toml` sont ignorées — la dictation continue avec les valeurs par défaut — mais elles ne passent plus en silence : `tays status`, `tays doctor` et le démarrage d'une session listent chacune de ce qui a été ignoré, de ce qui a le mauvais type et de ce qu'un remplacement `DICTATE_*` n'a pas pu convertir. Les avertissements nomment les clés et les positions, jamais les valeurs — ils restent donc sûrs à lire et à partager. Les fichiers de corrections bénéficient du même traitement : `tays status` et `tays doctor` signalent le nombre de lignes malformées de chaque fichier — uniquement des comptages, jamais le contenu des lignes. `tays doctor` est le rapport complet en lecture seule — bureau, outils de saisie, garde hors ligne stricte, sources de capture, cache de modèles, échelle de repli GPU, raccourci enregistré et ces avertissements — et `tays doctor --json` fournit le même aux scripts. Voir le [dépannage](troubleshooting.md).

Changer la langue Whisper sélectionne le modèle correspondant pour une position standard du curseur : Auto-detect — le défaut — et toute langue sauf l'anglais sélectionnent le jumeau multilingue ; l'anglais explicite sélectionne la variante réservée à l'anglais. Un modèle personnalisé reste sélectionné jusqu'à ce que vous bougiez le curseur. Les réglages Whisper `language` et Cohere `cohere_language` sont des manettes séparées : changer de moteur ne transporte jamais le choix d'un moteur à l'autre, et Granite et Parakeet détectent la langue eux-mêmes sans accepter d'indice.

Dans **Corrections**, utilisez des fichiers texte UTF-8 avec une entrée par ligne. Les Paramètres combinent les entrées inline avec les entrées du fichier, ignorent les commentaires commençant par `#` et gardent la première orthographe de chaque entrée. Dans les listes de règles de nettoyage et de substitutions, une phrase peut contenir `#` : seul un `#` en début de ligne y est un commentaire. Les listes de hotwords, de tails et de remplissages coupent en revanche l'entrée au premier `#` où qu'il se trouve dans la ligne — évitez `#` dans ces listes. Les virgules et les points-virgules séparent les entrées et ne peuvent pas apparaître à l'intérieur d'une entrée. L'éditeur découpe la zone de hotwords sur ces séparateurs, et une entrée du fichier de hotwords contenant une virgule est fragmentée de la même manière, car l'invite du moteur joint les entrées avec des virgules. Un fichier de corrections que le produit crée arrive pré-rempli d'un exemple de format fonctionnel : l'en-tête commenté, plus des lignes de départ à modifier ou à effacer — les zones affichent donc de vraies entrées dès le premier lancement, et le format est visible avant la première frappe. `tays setup` dote chaque fichier de corrections d'un exemple — le chemin que votre configuration nomme, ou l'emplacement naturel du fichier à côté de `config.toml` quand elle n'en nomme aucun — : un fichier absent est créé depuis l'exemple, un résidu de 0 octet est rempli (un fichier vide ne contient rien qui soit à vous ; le remplir ne détruit donc rien), et un fichier avec du contenu n'est jamais réécrit. Un enregistrement dans les Paramètres crée de même un fichier manquant depuis l'exemple. Un enregistrement qui porte vos propres entrées écrit ces entrées ; l'exemple ne remplit qu'un fichier qui serait sinon créé vide. Annuler **Browse** laisse le chemin actuel en place. **Open in editor** accepte les chemins commençant par `~/`.

Si les Paramètres ne peuvent pas lire un fichier de corrections, la sauvegarde automatique est bloquée pour protéger les entrées d'origine : l'étiquette de la ligne affiche **Not saved** et rien n'est écrit. Vérifiez le chemin, les permissions et l'encodage — le changement suivant s'enregistre dès que le fichier se lit. La dictation peut quand même utiliser les entrées inline quand un fichier est illisible.

Choisissez des fichiers différents pour les hotwords, les tails et la configuration. Les Paramètres vérifient les trois avant d'écrire. Si une écriture échoue, ils essaient de restaurer les octets d'origine et de supprimer les nouveaux fichiers. L'étiquette de la ligne reste honnête — **Unsaved changes** — et la ligne d'état nomme le problème ; corrigez-le et le changement suivant réessaie. Vos modifications restent dans la fenêtre.

Si les Paramètres vous demandent de vérifier un fichier, vérifiez-le avant d'enregistrer à nouveau. La boîte de dialogue liste toutes les copies de récupération nécessaires. Ces fichiers cachés `.bak` se trouvent à côté de `config.toml` et peuvent contenir des entrées privées. Restaurez le fichier affecté depuis sa copie si nécessaire, vérifiez-le, puis supprimez la copie.

![Fenêtre de paramètres montrant les contrôles de modèle, langue, appareil et hors ligne strict](../assets/settings-window.png)

Fenêtre de paramètres réelle avec la configuration par défaut, rendue sur un affichage de test hors ligne Linux. L'intégration bureau et le fonctionnement GPU n'ont pas été testés.

La [référence générée](reference.md#configuration-defaults) liste chaque option et sa valeur par défaut livrée. Téléchargez l'exemple complet depuis là plutôt que de maintenir une seconde copie des valeurs par défaut dans ce guide. La même référence liste chaque variable d'environnement `DICTATE_*` et l'option de configuration qu'elle remplace pour un seul lancement ([Variables d'environnement](reference.md#environment-variable-overrides)).

Remplacements diagnostiques, réservés aux tests et jamais partie d'une configuration : `DICTATE_DRY_RUN` exécute la chaîne sans taper, `DICTATE_WAV` remplace le microphone par un fichier WAV, et `DICTATE_REALTIME` rythme la lecture de ce fichier au rythme des blocs. Aucun n'a d'équivalent dans le fichier de configuration.

## Journaux de diagnostic

Activé par défaut. Le produit écrit une même famille de lignes de diagnostic — les lignes `[live]` de la session, les lignes du cycle de vie système, la sortie horodatée des enfants de la barre de tâches, de la surveillance et de la pastille, les messages de catégorie de Qt et les lignes de résultat de téléchargement du modèle — dans les fichiers de journal bornés du répertoire d'état (`tays logs` les lit). Le contrat de contenu est le même dans tous les modes : les diagnostics nomment des clés et des états, jamais des valeurs — ni dictée, ni mots-clés, ni identifiants, ni contenu de fichiers.

Le répertoire d'état contient aussi le protocole d'état de session — `live.json`, `level.json`, `transcript.json` — qui n'est pas du diagnostic : `transcript.json` porte la transcription validée de la session courante pour que le Monitor, la pastille et `tays status` puissent l'afficher. Il est réservé au propriétaire (0600 dans le répertoire d'état 0700) et limité à la session la plus récente — une nouvelle session l'efface, et le Monitor le supprime dès qu'il a une heure, lors de l'accès (ce n'est pas un effacement sécurisé) ; la déclaration de [confidentialité](privacy.md) couvre la rétention. La dictée atteint ces surfaces d'affichage par conception ; elle ne remonte jamais la famille de journaux de diagnostic que cet interrupteur gouverne — la seule exception est `log_decoded_text` activable ci-dessous.

La case **Write diagnostic logs** de l'onglet **System** (clé de configuration `diagnostics`) est l'interrupteur principal. Désactivé, aucune ligne de diagnostic n'est écrite nulle part : les fichiers restent vides et un problème ne laisse alors aucune trace à diagnostiquer — voilà le compromis, et non un gain de confidentialité, puisque le contrat ci-dessus rend déjà les journaux exempts de contenu ; l'interrupteur échange la diagnosabilité contre zéro sortie. Les notifications, la pastille, la barre de tâches et la fenêtre de surveillance ne sont pas affectés. Chaque processus lit l'interrupteur au démarrage : enregistrez, puis arrêtez et redémarrez la dictée (ainsi que la barre de tâches ou la surveillance) pour appliquer. Les clés de diagnostic (`debug_head`, `log_decoded_text`) remontent la même famille — elles ont besoin de cet interrupteur activé pour afficher quoi que ce soit. Remplacement par exécution : `DICTATE_DIAGNOSTICS`.

## Remplacements par exécution

Remplacez les paramètres sans éditer le fichier :

```bash
DICTATE_DEVICE=cpu DICTATE_MODEL=small.en tays start
DICTATE_CPU_THREADS=4 tays start
DICTATE_INPUT=alsa_input.webcam tays start
```

Priorité : **variable d'environnement > fichier de config > valeur par défaut intégrée**.
