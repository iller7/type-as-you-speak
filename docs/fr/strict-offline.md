---
lang: fr
title: "Dictation strictement hors ligne"
parent: Confidentialité et sécurité
nav_order: 1
translated_from: strict-offline.md
---

# Dictation strictement hors ligne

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
