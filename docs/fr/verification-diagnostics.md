---
lang: fr
title: "Vérification et diagnostics"
parent: Confidentialité et sécurité
nav_order: 7
translated_from: verification-diagnostics.md
---

# Vérification et diagnostics

La CI Linux utilise `strace` pendant la vraie reconnaissance/VAD avec des ressources publiques épinglées, y compris un appel de télémétrie Hub délibéré et une fenêtre d'inactivité de 15 secondes. Un contrôle positif doit d'abord observer des sockets dans un fil d'exécution et un processus enfant. Tout syscall réseau, avertissement du traceur, contrôle manquant ou échec de sonde fait échouer la vérification ; les arguments de trace sont bruts et les fichiers temporaires sont supprimés. Il s'agit d'une vérification de régression pour la configuration exercée, pas d'une preuve concernant toute future exécution, modèle, appareil ou plateforme. La vérification plus large des builds natifs, du bureau et du GPU reste suivie dans l'[issue #45](https://github.com/iller7/type-as-you-speak/issues/45).

Les échecs de sonde distinguent les phases de contrôle positif/inférence, le statut de sortie ou de signal, les diagnostics du traceur et les délais d'expiration. Les rapports de reconnaissance ne contiennent que des comptages bornés, des numéros de cas dans l'ordre de collection et les phases de setup/appel/teardown ; la sortie brute des sous-processus, les charges des assertions, les chemins et les transcriptions restent supprimés. Même si le sous-processus se termine avec succès, le traceur exige un seul rapport complet. Un rapport absent ou en double, une suite vide, un échec ou un test ignoré ou désélectionné font échouer la vérification. Les seuils de précision et la fenêtre d'inactivité de 15 secondes sont inchangés. Voir le [guide des preuves de tests](test-evidence.md) pour faire correspondre un numéro de cas à la suite publique.

Monitor ne conserve que la transcription de la session la plus récente dans un fichier d'état `0600` réservé au propriétaire, pour Copy après Stop. Une nouvelle session l'efface avant le début de l'inférence ; Monitor cesse de l'afficher et supprime le fichier quand sa dernière mise à jour a au moins une heure. Le nettoyage à l'expiration se fait à l'accès : si l'application est fermée, des octets peuvent rester sur le disque jusqu'à la prochaine lecture de Monitor ou au démarrage d'une session. Les sauvegardes et la récupération du système de fichiers échappent à cette politique de nettoyage ; ceci n'est pas un effacement sécurisé.

Les diagnostics normaux contiennent le modèle/l'appareil, le minutage et des comptages de caractères, plutôt que le texte dicté. Revoir les journaux existants avant de les partager, surtout les journaux des anciennes versions. La capture audio et la saisie traversent des frontières de confiance locales : la dictation va à l'application qui a le focus, et les assistants de saisie doivent être restreints à votre utilisateur. Voir la [documentation de sécurité](https://github.com/iller7/type-as-you-speak/blob/master/SECURITY.md).

Le remplacement en fin de session (`replace_at_end`, activé par défaut) lit en plus le texte du champ ayant le focus via l'interface d'accessibilité du bureau (AT-SPI) sur le bus Unix de session — IPC local uniquement, jamais le réseau — pour localiser le segment dicté et vérifier le remplacement. La relecture reste dans le processus de dictée : elle n'est pas journalisée, pas écrite sur le disque et n'est envoyée nulle part. Si le champ ne peut pas être lu ou vérifié, rien n'est remplacé et le texte final reste dans le panneau de capture. Le mode hors-ligne strict n'est pas affecté : AT-SPI est de l'IPC Unix, que le garde-processus autorise.

L’application classe les erreurs des moteurs sans copier les messages d’exception dans les diagnostics. Un plantage de session non géré consigne en plus dans le journal privé une empreinte sans contenu — le type d’exception et la position dans le code de ses frames, jamais le texte des messages ni les arguments. La commande `tays status` lit les métadonnées de la session en cours sans afficher le journal. Les champs de `tays status --json` restent inchangés.

Des programmes et bibliothèques tiers peuvent écrire directement dans `live.log`, `tray.log` et `monitor.log`. L’application ne peut pas filtrer ces écritures. Gardez ces fichiers privés et vérifiez chaque extrait avant de le partager. `model-download.log` consigne un résultat prédéfini et un code de sortie.

Les tests de régression épinglent le contrat de session limité aux comptages de caractères, les chargeurs de hotwords/tails/nettoyage/substitutions/commandes vocales silencieux et lisibles, la charge utile stdin seule et la journalisation factuelle du hook texte utilisateur, et un balayage de sentinelle de bout en bout à travers `live.log` et le stderr de session.
