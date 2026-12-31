---
lang: fr
title: "Pipeline de dictation"
parent: Architecture
nav_order: 3
translated_from: dictation-pipeline.md
---

# Pipeline de dictation

**Une session de dictation : l'installation explicite télécharge le modèle avant le chemin de traitement hors ligne**

```mermaid
flowchart TD
    subgraph SETUP["Installation — l'accès réseau est explicite"]
        SRC["CLI ou interface de paramètres"] --> DL["téléchargement/validation du modèle"] --> CACHE["cache de modèles local"]
    end

    subgraph OFFLINE["Dictation strictement hors ligne — garde réseau du processus Linux active"]
        CAP["Capture<br/>microphone → ffmpeg → drainage audio et pré-roll"]
        REC["Reconnaissance<br/>Silero VAD + modèle faster-whisper chargé localement"]
        STAB["Stabilisation<br/>audio en attente → redécodage → portes de validation des mots"]
        OUT["Sortie<br/>stdin de ydotool → application au focus ; repli presse-papiers"]
        CAP --> REC --> STAB --> OUT
    end

    CACHE -->|"modèle chargé localement uniquement"| REC
    SURROUND["Le cycle de vie et la configuration entourent la session"] -.-> OFFLINE
    OFFLINE -.->|"JSON d'état : disponibilité et appareil résolu"| UI["Interface et applet Plasma"]
```

1. **Capture** — le micro fournit des blocs d’environ 0,3 s en mono à 16 kHz. Si la reconnaissance prend du retard et que le tampon est plein, la dictée s’arrête avec un avertissement. Vérifiez la dernière phrase et répétez les mots manquants. La lecture d’un fichier attend que de la place se libère.
2. **Écoute** — chaque bloc est noté par Silero VAD (parole contre silence).
3. **Transcription** — le moteur sélectionné décode la parole en attente environ toutes les 0,9 secondes. Whisper utilise les mots validés pour le contexte. L'adaptateur de Parakeet renvoie des mots horodatés depuis son décodage TDT. Granite renvoie une lecture sans horodatages de mots.
4. **Valider le texte stable** — Whisper utilise les horodatages de mots et `commit_lag_s` ; les mots de l'adaptateur Parakeet se valident par la même porte au niveau du mot, et ceux de Cohere aussi. Granite (sans mots) attend que la lecture précédente persiste comme préfixe d'une nouvelle lecture. Une pause ou la limite d'audio en attente peut stabiliser la lecture courante. `commit_lag_s` est borné par un plancher par moteur (Whisper et Parakeet 2,5 s, Cohere 1,5 s, Granite 0,5 s) afin qu'un retard configuré court ne puisse jamais valider des mots avant que les lectures se stabilisent ; le champ numérique des paramètres n'offre aucune valeur en dessous du plancher du moteur sélectionné.
5. **Nettoyage** — les mots séparés par un trait d'union sont recollés, la majuscule initiale après une pause en milieu de phrase est mise en minuscule, et les hallucinations de fin de parole de Whisper sont retirées avant que quoi que ce soit ne soit tapé.
6. **Saisie** — les frappes partent vers la fenêtre active via ydotool (repli presse-papiers si cela échoue). Certains énoncés sont des commandes, pas de la dictée : un segment exactement égal à une phrase de commande (correspondance intégrale, #430) envoie les frappes correspondantes via le même backend au lieu de taper du texte — voir [Commandes vocales](voice-commands.md). Le hook texte utilisateur facultatif (`text_hook`, #456) réécrit ensuite le texte final de dictée dans un processus enfant hors du processus de dictée avant l'injection — refusé en mode strictement hors ligne, et tout échec du hook injecte le texte original ; voir [Hook texte](text-hook.md). La sortie d'arrière-plan est atténuée pendant que la session est active ; mettre duck_volume_pct à zéro utilise la coupure du son.
7. **Finalisation en fin de session** — quand la dictée se termine, une dernière passe sur le texte complet relance le nettoyeur d'hallucinations sur l'ensemble de la transcription validée : les artefacts qui traversent une limite de validation (une boucle de répétition scindée en deux commits, une phrase stock coupée en plein milieu, une répétition finale brisée à la limite) sont invisibles segment par segment mais visibles dans le texte joint, et sont retirés à ce niveau. Quand le texte finalisé diffère de ce qui a été tapé, l'application peut remplacer silencieusement le segment dicté dans le champ actif — vérifié contre le champ, limité au segment, commutateur `replace_at_end` (activé par défaut), voir [Remplacement en fin de session](replace-at-end.md).

Avant le décodage, la session rejette le silence et vérifie la durée minimale de la région détectée, puis conserve jusqu'à 400 ms d'audio déjà capturé de chaque côté, suivant la [convention de padding VAD de faster-whisper](https://github.com/SYSTRAN/faster-whisper/blob/v1.2.1/faster_whisper/vad.py). Un contexte borné évite les changements de reconnaissance dus à des découpes serrées sans ajouter de délai de capture ni d'audio synthétique. L'éligibilité de durée est vérifiée avant le padding, et la recherche de début de parole et les gardes de silence restent actives.

Quand Whisper valide le début d’une phrase et garde des mots en attente, le décodage suivant reprend jusqu’à 100 ms avant la limite estimée. Ce chevauchement protège les mots courts qui commencent avant l’horodatage indiqué. Il utilise uniquement l’audio déjà en mémoire. L’historique de confirmation avance du nombre de mots validés.

La reconnaissance utilise un GPU compatible quand il est disponible, sinon le CPU. Mesurez la latence et la contention sur le matériel cible ; les vérifications en conteneur n'établissent pas les performances temps réel.
