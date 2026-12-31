---
lang: fr
title: "Moteurs et périphériques"
parent: Configuration
nav_order: 2
translated_from: engines-and-devices.md
---

# Moteurs et périphériques

Choisir le moteur de reconnaissance, son modèle et sa langue, l'appareil sur lequel il tourne, le micro qu'il écoute, et garder le moteur au chaud entre les sessions.

{% include page-outline.md %}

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

Choisissez **Install system tools** dans les Paramètres, puis **Verify** pour vérifier que le modèle se charge. Whisper n'a besoin d'aucun de ces paquets optionnels.

- **Installations DEB, RPM et Python système** exécutent la chaîne via `uv`. Les paquets AUR et Fedora en dépendent ; le paquet deb le recommande — une distribution qui ne le pakage pas (Ubuntu 24.04 LTS, par exemple) s'installe quand même, et l'application comble le manque : elle résout `uv` au-delà du PATH du bureau (par exemple `~/.local/bin`, où pipx l'installe), et si `uv` manque vraiment, **Install system tools** affiche la commande d'installation exacte au lieu d'échouer. Le bouton installe des roues binaires pour torch, transformers et torchaudio sous `$XDG_DATA_HOME/type-as-you-speak/tools/<python-tag>`. L'emplacement par défaut est `~/.local/share/type-as-you-speak/tools/` suivi d'un répertoire comme `cpython-314`. Un répertoire d'outils sert Granite, Parakeet et Cohere de la même façon — les installations antérieures au renommage continuent d'utiliser l'ancien répertoire `granite/`, donc pas de nouveau téléchargement. Aucun privilège d'administrateur ni modification du pip système n'est nécessaire pour les outils.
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

L'installation est identique à celle de Granite — même bouton **Install system tools**, même répertoire d'outils partagé, même flux en deux étapes **Download** → **Verify** (les deux extras portent les mêmes paquets). Le modèle supporté est Parakeet TDT 0.6B v3, environ 2,5 Go ; les fichiers `.nemo` et `.gguf` du dépôt appartiennent à d'autres runtime et ne sont pas téléchargés. Les poids sont sous [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/) — attribution requise, voir le [guide de licence](licensing.md). Les sessions strictement hors ligne nécessitent un modèle en cache, et l'adaptateur désactive les noyaux Hub avec `USE_HUB_KERNELS` comme celui de Granite.

Parakeet détecte 25 langues européennes (y compris l'anglais) et fournit une ponctuation native. Il transcrit des horodatages par mot, donc la dictation valide mot à mot comme celle de Whisper. Les réglages Whisper `language`, `hotwords` et `prompt_tail_words` n'ont aucun effet sur lui.

### Cohere Transcribe

<img src="{{ '/assets/generated/vendor-cohere.svg' | relative_url }}" width="20" height="20" alt="logo Cohere"> Cohere Transcribe est le modèle de Cohere.

```toml
engine = "cohere"
cohere_model = "2.0-nano"   # « 2.0 » est le poids plus lourd ; un identifiant complet propriétaire/dépôt fonctionne aussi
```

L'installation est identique à celle de Granite et de Parakeet — même bouton **Install system tools**, même répertoire d'outils partagé, même flux en deux étapes **Download** → **Verify** (les trois extras portent les mêmes paquets). Les deux poids officiels sont Cohere Transcribe 2 Nano — environ 0,9 Go, 450M de paramètres, le défaut — et Cohere Transcribe 2, environ 4,3 Go ; les échantillons du dépôt `tests/` ne sont pas téléchargés. Les poids sont sous [Apache 2.0](https://www.apache.org/licenses/LICENSE-2.0), voir le [guide de licence](licensing.md). Les sessions strictement hors ligne nécessitent un modèle en cache, et l'adaptateur désactive les noyaux Hub avec `USE_HUB_KERNELS` comme les autres moteurs de la chaîne torch.

Cohere détecte 14 langues (anglais, français, allemand, italien, espagnol, portugais, grec, néerlandais, polonais, chinois mandarin, japonais, coréen, vietnamien et arabe) et fournit la ponctuation. Il transcrit des horodatages par mot, donc la dictation valide mot à mot comme celle de Whisper, et reste silencieux sur le silence — un clip sans parole ne valide rien. Un audio de plus de 35 secondes est découpé aux points calmes puis réassemblé transparentement, minuteries de mots comprises. `cohere_language` (défaut `"auto"`) passe l'un de ces 14 codes au décodage au lieu de détecter, ce qui évite aussi que la détection automatique ne soit la moins précise sur les clips très courts (la fiche du modèle mesure la dégradation sur les clips de moins d'environ 3 à 4 secondes) ; un code hors des 14 retombe sur la détection avec une ligne de journal. Les réglages Whisper `language`, `hotwords` et `prompt_tail_words` n'ont aucun effet sur lui — le modèle ne documente aucune interface d'invite ni de contexte, donc l'invite de queue validée est ignorée.

### Moteur résident

Désactivé par défaut. Avec `resident_engine = true`, un processus résident de longue durée (« holder ») garde le modèle du moteur au chaud entre les sessions : il charge le modèle une seule fois — préchauffage jetable compris — et sert les requêtes de décodage de chaque session via une socket Unix dans le répertoire d'état réservé au propriétaire. Une session qui trouve le holder chaud se connecte à celui-ci au lieu de charger le modèle localement ; la socket n'apparaît qu'une fois le chargement et le préchauffage terminés, donc une connexion chaude n'attend jamais un modèle à demi chargé. Un holder froid ne vous coûte jamais une session : la session charge le modèle localement exactement comme avant et, au mieux, lance un holder pour la session suivante. Un holder qui meurt en cours de session est toujours signalé à la session, mais ce qui arrive aux mots en cours dépend du moteur : whisper re-décode sur son repli CPU en processus, le même chemin qu'une panne GPU ; granite, parakeet et cohere se rétablissent par la même échelle de repli (#812) : le tour concerné sonde d'abord un holder qui aurait ressuscité et, sinon, reconstruit localement sur CPU le modèle du même moteur. La reconstruction ne passe que par le cache : une machine sans les poids en cache se dégrade en signalant que rien n'a été livré — sans jamais revendiquer un succès. L'échelle fonctionne que la fonctionnalité holder soit activée ou non — une panne de décodage simple se rétablit de la même façon — et elle n'est pas gratuite : les tours patientent le temps du chargement du modèle, et la session conserve le modèle CPU en RAM pendant toute sa durée.

Le holder se termine après `holder_idle_s` (300 secondes par défaut) sans connexion de session ouverte ni requête en cours, libérant complètement la RAM et la VRAM — sortie du processus, et non simple lâchage du modèle. Une session en cours maintient une connexion persistante pendant toute sa durée, donc la minuterie ne peut jamais se déclencher en pleine session ; la fermeture de la connexion à la fin de la session démarre le compte à rebours. Une valeur qui n'est pas un nombre positif fini retombe sur le défaut — le schéma de `text_hook_timeout_s` ; il n'existe volontairement pas de sentinelle « 0 veut dire pour toujours », car un holder oublié qui épinglerait la mémoire pour toujours est un piège. `tays stop` n'arrête pas le holder : le garder au chaud entre les sessions est la fonctionnalité.

Le coût est annoncé, jamais caché. Tant qu'il est chaud, le holder garde tout le modèle en mémoire résidente, et `tays status` indique si la fonctionnalité est activée, le pid du holder, sa mémoire résidente **mesurée** depuis `/proc` (jamais une estimation) et la borne d'inactivité. Sur GPU, les poids résidents peuvent entrer en contention avec d'autres occupants du GPU — ceux qui ont besoin de cette VRAM gardent le défaut (désactivé) ou raccourcissent la borne d'inactivité. La première session après le démarrage du holder (ou après un déchargement par inactivité) paie encore le chargement à froid ; le holder supprime le coût de chargement des sessions suivantes à l'intérieur de la fenêtre.

Linux uniquement : la fonctionnalité exige `flock`, `AF_UNIX` et la garde de processus du mode strictement hors ligne ; ailleurs la clé est ignorée avec un avertissement nommant la clé, jamais une valeur. Tout moteur enregistré est un moteur holder valide — whisper, granite, parakeet et cohere (décision du mainteneur, 2026-12-28). Le holder annonce le moteur qu'il a chargé à chaque nouvelle connexion, et une session dont le moteur diffère — un remplacement `--engine` par exécution, par exemple — charge le modèle localement à la place : une session ne rencontre jamais le holder d'un autre moteur, la garantie que donnait la v1 limitée à whisper, désormais généralisée à tous les moteurs. Le holder étant le code d'inférence de l'application, il fonctionne sous le mode strictement hors ligne : il applique la même garde de processus irréversible avant d'importer la pile d'inférence, et échoue en sécurité — se termine sans charger le modèle — si la garde ne peut pas être installée. L'audio voyage en base64 float32 via la socket ; aucun texte dicté, aucun audio et aucune valeur de configuration n'est jamais journalisé. Remplacements par exécution : `DICTATE_RESIDENT_ENGINE`, `DICTATE_HOLDER_IDLE_S`. Un changement de configuration du moteur, du modèle ou de l'appareil prend effet dans une fenêtre d'inactivité : le holder revérifie son empreinte (qui couvre la clé de modèle de chaque moteur) à chaque nouvelle connexion et se termine en cas de divergence, et désactiver la fonctionnalité se solde de la même façon — le holder expire après la dernière connexion.

## Périphérique d'entrée

`input_device` choisit le micro que la dictation écoute : `"default"` (la valeur intégrée) suit la source de capture par défaut du serveur audio, ou réglez-le sur un nom de source donné par `tays devices` (PulseAudio / PipeWire — les deux, puisque la capture passe par l'entrée pulse de ffmpeg). Un nom que le serveur audio ne répertorie pas reçoit un seul avertissement au démarrage de la session et retombe sur le défaut — jamais le silence. `tays devices` liste les sources et marque la source actuelle ; la fenêtre de paramètres propose la même liste sous forme de sélecteur dans **Model & device**. `DICTATE_INPUT` remplace le choix pour une exécution. La sortie de `tays devices` ne contient que des noms — elle ne touche jamais au contenu audio.

## GPU vs CPU

- **`device = "auto"`** (par défaut) : essaie le GPU avec le plus gros modèle qu'il peut contenir, puis retombe sur le CPU. Bon choix par défaut si d'autres applications (ex. un LLM) réservent une partie de la VRAM. Un repli vers le CPU arrive comme une notification bureau par session nommant la raison classée et pointant vers `tays doctor` — jamais un changement silencieux.
- **`device = "cuda"`** : force le GPU et échoue clairement si aucun n'est utilisable — pas de repli silencieux sur un CPU lent. Quand la bibliothèque d'exécution CUDA manque, le démarrage est refusé avant le début de la session, avec l'indice de correction (voir le [guide de dépannage](troubleshooting.md#runtime-gpu)).
- **`device = "rocm"`** : force le GPU AMD. Nécessite une build CTranslate2 avec support ROCm — la roue pip standard est CUDA/CPU uniquement ; voir le [guide de dépannage](troubleshooting.md#runtime-gpu) et les [preuves de tests](test-evidence.md).
- **`device = "cpu"`** : toujours le CPU (int8). Fonctionne sur n'importe quelle machine, juste plus lentement.

Choisissez un `model_name` plus petit (ex. `small.en`) pour réduire le coût GPU/CPU par tour et augmenter le taux de transcription, au prix d'une légère perte de précision. Si la précision souffre — par exemple un premier mot ou un mot en bordure de phrase ressort toujours mauvais — un modèle plus grand est la solution habituelle sur un GPU ; voir le [guide de dépannage](troubleshooting.md).

`tays doctor` indique sur quel appareil tournera une session et pourquoi ; le [guide de dépannage](troubleshooting.md#runtime-gpu) couvre une session CPU sur une machine à GPU et le correctif d'exécution consenti.
