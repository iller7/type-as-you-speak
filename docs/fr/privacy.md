---
lang: fr
title: "Confidentialité et sécurité"
nav_order: 8
translated_from: privacy.md
---

# Confidentialité et accès réseau

Ce guide décrit le checkout source actuel. Téléchargez les binaires depuis [la dernière version publiée](https://github.com/iller7/type-as-you-speak/releases/latest) ; les modifications de source non publiées peuvent différer. L'acceptation bureau/GPU reste en cours.

{% include page-outline.md %}

## Dictation strictement hors ligne

**La dictation strictement hors ligne est activée par défaut.** Dans la GUI, utilisez Settings → **Strict offline dictation**, enregistrez, puis arrêtez et relancez la dictation. Le panneau d'état affiche la protection de la session active séparément de votre préférence enregistrée. Une session plus ancienne sans statut de protection est affichée comme inconnue ; relancez-la.

Téléchargez le modèle sélectionné avec le bouton **Download** de la GUI, `tays download` ou `tays setup --download-model` avant de dicter. `tays download tiny.en` télécharge un modèle particulier ; cela ne change pas votre modèle sélectionné. Les processus de setup/téléchargement peuvent contacter des services d'hébergement en amont, exposant des métadonnées de connexion ordinaires comme votre adresse IP. Ils n'envoient pas votre dictée. L'accès au téléchargement de modèles reste disponible quand le mode strict est sélectionné.

Les vérifications de disponibilité du cache ne font aucune requête réseau. Les téléchargements explicites de modèles publics standards depuis le setup ou la GUI utilisent des requêtes anonymes, sans transférer de jeton Hub enregistré ; les dépôts Hub personnalisés conservent l'authentification configurée du client Hub. Les téléchargements de modèles ne contiennent aucune dictée.

La GUI écarte le stdout/stderr des processus enfants et n'enregistre qu'un résultat/code de sortie fixe dans un journal borné réservé au propriétaire ; les journaux plus anciens peuvent encore contenir la sortie brute du téléchargeur. L'annulation, le délai d'expiration et la fermeture de la fenêtre arrêtent le processus de téléchargement géré.

La dictation stricte n'utilise que des fichiers de modèle en cache/locaux, y compris les replis GPU et CPU. Les modèles sont initialisés avant la capture micro. Si un modèle manque, ou si la protection réseau Linux ne peut pas être installée, la dictation s'arrête avec une erreur. Elle ne rétrograde jamais silencieusement vers une session en ligne. Les valeurs invalides de `strict_offline` maintiennent le mode strict ; `DICTATE_STRICT_OFFLINE` est un remplacement explicite par processus. La GUI affiche ce remplacement et désactive la case à cocher tant qu'il est présent ; enregistrer d'autres paramètres n'écrase pas la préférence de confidentialité enregistrée.

Linux applique un filtre seccomp local au processus avant de démarrer les assistants de session ou d'importer le code d'inférence. Seules les sockets de domaine Unix sont autorisées, préservant l'IPC audio/saisie/bureau local. Les autres familles de sockets et io_uring sont bloquées ; la restriction couvre les fils d'exécution existants et les processus enfants hérités. Les sockets non-Unix hérités et les descripteurs io_uring font échouer le démarrage. Cela nécessite `libseccomp2` sur Debian/Ubuntu ou `libseccomp` sur Fedora/Arch ; les paquets DEB/RPM natifs le déclarent. Aucun accès root ni modification du pare-feu système n'est nécessaire.

**La dictation stricte applique la confidentialité avant le premier import d'inférence**

```mermaid
flowchart TD
    BOOT["Démarrage du processus de dictation"] --> TEL["Retraits de télémétrie<br/>privacy.configure_environment() définit les remplacements ORT, Hub, Xet<br/>et DO_NOT_TRACK avant les imports d'inférence ;<br/>les événements ONNX sont désactivés via son API.<br/>Appliqué même quand le mode strict est désactivé."]
    TEL --> STRICT{"strict_offline activé ?<br/>(strict est le défaut)"}
    STRICT -->|"oui"| GUARD["offline.enforce() installe un filtre<br/>seccomp local au processus avant<br/>les assistants de session ou les imports d'inférence"]
    GUARD --> SOCK["Seules les sockets de domaine Unix sont autorisées ;<br/>les autres familles de sockets et io_uring sont bloquées ;<br/>les descripteurs non-Unix/io_uring hérités font échouer le démarrage"]
    STRICT -->|"non"| MODEL
    SOCK --> MODEL{"Modèle disponible depuis<br/>des fichiers en cache/locaux ?"}
    MODEL -->|"oui"| INIT["Les modèles sont initialisés à partir de fichiers<br/>en cache/locaux avant la capture micro"]
    MODEL -->|"non"| ERR["Arrêt de la dictation avec une erreur —<br/>jamais une rétrogradation silencieuse en ligne"]
    INIT --> DICTATE["La capture micro commence ; la dictée reste<br/>dans le processus restreint"]

    subgraph DOWNLOADS["Exception explicite : les téléchargements"]
        CMD["tays setup --download-model, tays download<br/>ou le bouton Download de la GUI"] --> DL["Le setup et les téléchargements de modèles peuvent utiliser le réseau —<br/>anonymement pour les modèles publics standards, sans dictée —<br/>dans un processus séparé, hors du processus<br/>de dictation restreint"]
    end
    class STRICT,MODEL decision
```

La restriction couvre le processus de dictée et ses enfants. Les services bureau existants, les pilotes privilégiés, le système d'exploitation et les applications recevant le texte saisi restent des frontières de confiance distinctes. L'IPC Unix autorisé pourrait être utilisé par du code volontairement hostile pour demander à un autre service d'effectuer des connexions ; ceci n'est pas une sandbox anti-logiciels. Les ports bureau macOS et Windows sont hors périmètre avant la v1.

Désactiver le mode strict permet de nouveau la récupération automatique de modèles ; cela n'active pas un service de transcription dans le cloud ni la télémétrie. Aucun service de dictation cloud n'existe aujourd'hui. Les futures fonctionnalités cloud devront être rejetées en mode strict et exiger leur propre acceptation explicite sinon.

## Historique de transcription (facultatif)

Le texte dicté est conservé dans l'historique local par défaut (désactivez-le dans l'onglet History des paramètres). Quand `transcript_history` est activé, le texte final de chaque session de dictation terminée est ajouté à une base SQLite qui vous appartient, dans `$XDG_DATA_HOME/type-as-you-speak/history.db` (fichier `0600`, répertoire `0700`) : un horodatage et le texte, rien d'autre — jamais d'audio, jamais l'application qui a reçu le texte, et rien ne quitte votre machine. Un ancien fichier JSONL en texte clair est importé une seule fois au premier accès. L'onglet History des paramètres liste les entrées, supprime une entrée ou toutes, et définit une période de conservation automatique (aucune / 7 jours / 30 jours) ; la purge a lieu la prochaine fois que l'historique est lu ou écrit — sans minuterie, sans processus d'arrière-plan. La fonctionnalité est activée par défaut, purement locale, et le mode strictement hors ligne n'est pas affecté.

## Recours au presse-papiers

Quand ydotool est indisponible, le texte dicté est livré sur le presse-papiers au lieu d'être tapé. Le presse-papiers est une surface sensible du point de vue de la confidentialité : les gestionnaires de presse-papiers conservent l'historique de tout ce qui y passe, et d'autres applications peuvent le lire. Le recours traite donc le texte dicté comme quelque chose à rendre, pas à garder :

- Le presse-papiers précédent est lu une seule fois, avant le premier écrasement de la session, et uniquement lorsqu'une restauration est planifiée (`clipboard_restore_s` > 0). La copie vit dans la mémoire de la session pendant toute sa durée — jamais écrite sur le disque.
- À la fin de la session, la copie est remise à un assistant de restauration détaché éphémère par un pipe — jamais dans les arguments, l'environnement, un fichier ou les journaux. Les journaux portent uniquement des types d'exception, jamais le contenu du presse-papiers.
- L'assistant ne restaure la copie que tant que le presse-papiers contient encore le texte dicté ; tout ce que l'utilisateur (ou une autre application) a copié entre-temps prime. Il se déclenche `clipboard_restore_s` secondes (30 par défaut) après la fin de la session ; `0` désactive la restauration et le texte dicté reste sur le presse-papiers, comme avant.
- L'assistant hérite de la garde strictement hors ligne et ne touche jamais au réseau. Rien sur ce chemin ne quitte la machine.

## Hook texte utilisateur

Le hook texte facultatif (`text_hook`, désactivé par défaut) est la seule fonctionnalité qui confie délibérément votre texte de dictée à un programme de votre choix : le hook est votre propre exécutable, et réécrire le texte est son métier. Ce que l'application garantit autour de lui :

- **Processus enfant séparé, hors du processus de dictée restreint.** Le hook s'exécute comme un enfant éphémère du processus de dictée — la même forme que l'assistant de restauration du presse-papiers — et la porte de lancement se ferme sous clé avant son exécution : en mode strict, la garde est installée au début de session et le hook est refusé à la place (bullet suivant). Le texte de dictée ne voyage que sur le pipe stdin de l'enfant : jamais dans les arguments, jamais comme variable d'environnement, jamais dans un fichier. La réponse revient sur stdout. Ce que l'enfant hérite : une liste d'autorisation d'environnement minimale et documentée — `PATH`, `HOME`, `LANG`, toute variable de locale `LC_*` et les propres remplacements `DICTATE_TEXT_HOOK*` du hook ; le reste de l'environnement de l'application reste à l'application. Il n'est pas lancé via un shell, donc aucun profil de shell ne s'applique ; utilisez des chemins absolus pour tout ce que le script appelle lui-même.
- **Refusé en mode strictement hors ligne** (la décision #456). Le comportement réseau d'un script utilisateur est invérifiable, donc le mode strict n'exécute jamais le hook : le texte original est tapé à la place. Désactiver le mode strictement hors ligne est un choix explicite de l'utilisateur — et cela n'ajoute aucun service cloud : l'application n'en livre aucun. Le code du hook est une frontière de confiance que l'application ne peut pas contrôler ; c'est précisément pourquoi il est refusé là où l'accès réseau est nié.
- **Jamais au prix de votre dictée.** Un dépassement de délai, une sortie non nulle, une réponse trop volumineuse ou indécodable, ou une réponse vide injectent le texte original, et un segment en dépassement de délai n'est jamais relancé. La borne de délai est configurable (`text_hook_timeout_s`, 30 par défaut) ; une valeur qui n'est pas un nombre positif garde la valeur par défaut, car la borne ne disparaît jamais. Le chemin est validé à la configuration (existe + bit exécutable), et un avertissement nomme la clé — jamais le chemin.
- **Des faits seuls dans les journaux.** Types d'exceptions, codes de sortie et comptages — jamais le texte dicté, la sortie du hook ni le chemin configuré. Les tests de régression verrouillent ce contrat, y compris le refus en mode strictement hors ligne.

## Lecture vocale

La lecture vocale facultative (`speech_readback`, désactivée par défaut) prononce le **dernier segment livré** d'une session après la fin de la dictée — une confirmation de ce qui a été capturé, pas la transcription entière. Ce que l'application garantit autour de lui :

- **Voix locale seule, sur un pipe stdin.** Le texte est remis à la pile speech-dispatcher du bureau (`spd-say` en mode pipe) sur le stdin de l'enfant — jamais dans les arguments, jamais comme variable d'environnement, jamais dans un fichier. L'enfant est détaché et lancé sans attente ; rien n'est journalisé en dehors d'un comptage de caractères. Une machine sans `spd-say` ne parle tout simplement pas.
- **S'exécute en mode strictement hors ligne — l'écart délibéré par rapport au hook texte.** Le hook exécute un code utilisateur arbitraire et est refusé en mode strict ; la lecture vocale exécute une chaîne d'outils locale fixe : la garde de processus héritée nie les sockets réseau de l'enfant, la synthèse réseau est donc structurellement impossible, tandis que l'IPC speech-dispatcher local reste. Désactiver le mode strictement hors ligne n'ajoute aucun service cloud : l'application n'en livre aucun.
- **Ne combat jamais votre audio.** La lecture vocale se déclenche après la restauration complète de l'atténuation, à votre volume normal, et uniquement sur le chemin livré : une session annulée ou silencieuse ne parle jamais.

## Contrôles de télémétrie

L'application les applique avant les imports d'inférence, y compris dans les enfants de setup/téléchargement de modèle et l'outil public de préparation des modèles de test :

| Dépendance | Contrôle et périmètre examiné |
| --- | --- |
| ONNX Runtime (1.32 verrouillée ; Fedora natif 1.26) | `ORT_DISABLE_TELEMETRY=1` avant l'import, plus l'opt-out d'événements de l'API avant la construction du modèle/de la VAD. Le réglage précoce empêche l'initialisation de 1DS ; l'API couvre en plus les événements hérités Windows. |
| Hugging Face Hub 1.16.1 | `HF_HUB_DISABLE_TELEMETRY=1` et `DO_NOT_TRACK=1` ; ceux-ci suppriment son composant de télémétrie sans désactiver les téléchargements explicites de modèles. |
| Téléchargeur hf-xet natif 1.8.0 | L'opt-out du Hub s'applique aussi ; `HF_XET_TELEMETRY_ENABLED=0` est défini explicitement. |
| HTTPX/httpcore/anyio et la prise en charge HTTP/TLS | Utilisés pour les transferts Hub explicites, pas une intégration d'analytique séparée. Les requêtes de téléchargement dévoilent toujours des métadonnées de connexion ; désactiver la télémétrie ne rend pas les téléchargements anonymes. |
| faster-whisper, CTranslate2, tokenizers, NumPy et PyAV (installations Python) | La dictation en direct transmet les échantillons directement au modèle. L'assistant fichier DEB et RPM envoie l'audio local au FFmpeg système par un pipe, restreint les protocoles d'entrée aux pipes et désactive les rapports FFmpeg. |
| PySide6 Essentials / Qt | L'application n'intègre ni Qt Insight, ni un téléverseur de plantages, ni un SDK d'analytique. Les téléchargements de modèles de la GUI ont la même politique de télémétrie. Les liens de documentation demandés par l'utilisateur s'ouvrent dans votre navigateur, qui a ses propres réglages de confidentialité. |

Ces opt-outs priment sur les valeurs héritées activant la télémétrie et restent appliqués quand le mode strict est désactivé. L'aide et la version de la CLI ne chargent pas les bibliothèques d'inférence. Importer l'application dans un processus qui a déjà initialisé des dépendances ne peut pas annuler l'activité antérieure ; utilisez le point d'entrée `tays` normal dans un processus frais. Voir la [documentation de confidentialité d'ONNX](https://github.com/microsoft/onnxruntime/blob/main/docs/Privacy.md), les [contrôles du Hub](https://huggingface.co/docs/huggingface_hub/package_reference/environment_variables#hfhubdisabletelemetry) et la [télémétrie Xet](https://huggingface.co/docs/hub/main/en/xet/telemetry).

## Vérification et diagnostics

La CI Linux utilise `strace` pendant la vraie reconnaissance/VAD avec des ressources publiques épinglées, y compris un appel de télémétrie Hub délibéré et une fenêtre d'inactivité de 15 secondes. Un contrôle positif doit d'abord observer des sockets dans un fil d'exécution et un processus enfant. Tout syscall réseau, avertissement du traceur, contrôle manquant ou échec de sonde fait échouer la vérification ; les arguments de trace sont bruts et les fichiers temporaires sont supprimés. Il s'agit d'une vérification de régression pour la configuration exercée, pas d'une preuve concernant toute future exécution, modèle, appareil ou plateforme. La vérification plus large des builds natifs, du bureau et du GPU reste suivie dans l'[issue #45](https://github.com/iller7/type-as-you-speak/issues/45).

Les échecs de sonde distinguent les phases de contrôle positif/inférence, le statut de sortie ou de signal, les diagnostics du traceur et les délais d'expiration. Les rapports de reconnaissance ne contiennent que des comptages bornés, des numéros de cas dans l'ordre de collection et les phases de setup/appel/teardown ; la sortie brute des sous-processus, les charges des assertions, les chemins et les transcriptions restent supprimés. Même si le sous-processus se termine avec succès, le traceur exige un seul rapport complet. Un rapport absent ou en double, une suite vide, un échec ou un test ignoré ou désélectionné font échouer la vérification. Les seuils de précision et la fenêtre d'inactivité de 15 secondes sont inchangés. Voir le [guide des preuves de tests](test-evidence.md) pour faire correspondre un numéro de cas à la suite publique.

Monitor ne conserve que la transcription de la session la plus récente dans un fichier d'état `0600` réservé au propriétaire, pour Copy après Stop. Une nouvelle session l'efface avant le début de l'inférence ; Monitor cesse de l'afficher et supprime le fichier quand sa dernière mise à jour a au moins une heure. Le nettoyage à l'expiration se fait à l'accès : si l'application est fermée, des octets peuvent rester sur le disque jusqu'à la prochaine lecture de Monitor ou au démarrage d'une session. Les sauvegardes et la récupération du système de fichiers échappent à cette politique de nettoyage ; ceci n'est pas un effacement sécurisé.

Les diagnostics normaux contiennent le modèle/l'appareil, le minutage et des comptages de caractères, plutôt que le texte dicté. Revoir les journaux existants avant de les partager, surtout les journaux des anciennes versions. La capture audio et la saisie traversent des frontières de confiance locales : la dictation va à l'application qui a le focus, et les assistants de saisie doivent être restreints à votre utilisateur. Voir la [documentation de sécurité](https://github.com/iller7/type-as-you-speak/blob/master/SECURITY.md).

Le remplacement en fin de session (`replace_at_end`, activé par défaut) lit en plus le texte du champ ayant le focus via l'interface d'accessibilité du bureau (AT-SPI) sur le bus Unix de session — IPC local uniquement, jamais le réseau — pour localiser le segment dicté et vérifier le remplacement. La relecture reste dans le processus de dictée : elle n'est pas journalisée, pas écrite sur le disque et n'est envoyée nulle part. Si le champ ne peut pas être lu ou vérifié, rien n'est remplacé et le texte final reste dans le panneau de capture. Le mode hors-ligne strict n'est pas affecté : AT-SPI est de l'IPC Unix, que le garde-processus autorise.

L’application classe les erreurs des moteurs sans copier les messages d’exception dans les diagnostics. Un plantage de session non géré consigne en plus dans le journal privé une empreinte sans contenu — le type d’exception et la position dans le code de ses frames, jamais le texte des messages ni les arguments. La commande `tays status` lit les métadonnées de la session en cours sans afficher le journal. Les champs de `tays status --json` restent inchangés.

Des programmes et bibliothèques tiers peuvent écrire directement dans `live.log`, `tray.log` et `monitor.log`. L’application ne peut pas filtrer ces écritures. Gardez ces fichiers privés et vérifiez chaque extrait avant de le partager. `model-download.log` consigne un résultat prédéfini et un code de sortie.

Les tests de régression épinglent le contrat de session limité aux comptages de caractères, les chargeurs de hotwords/tails/nettoyage/substitutions/commandes vocales silencieux et lisibles, la charge utile stdin seule et la journalisation factuelle du hook texte utilisateur, et un balayage de sentinelle de bout en bout à travers `live.log` et le stderr de session.

## Site de documentation

Le site de documentation n'utilise aucun cookie, aucune analytique ni aucun identifiant de suivi. Choisir le mode clair ou sombre n'enregistre qu'une préférence `tays-theme` dans le stockage local de ce navigateur ; elle n'est pas envoyée comme cookie ni comme événement d'analytique. Si le stockage est indisponible, le site suit la préférence de couleur de votre système. La recherche utilise un index local, avec des polices système et des scripts/styles hébergés par le site plutôt que des services tiers.