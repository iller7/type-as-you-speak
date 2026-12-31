---
lang: fr
title: "Diagnostics de la sonde de confidentialité"
parent: Preuves de tests
nav_order: 6
translated_from: evidence-privacy-probe.md
---

# Diagnostics de la sonde de confidentialité

La sonde réseau natif Linux capture privément la sortie des sous-processus et n'expose que l'étape en échec, le statut de sortie/signal numérique et des comptages de reconnaissance/numéros de cas bornés. Les avertissements du tracer et les timeouts échouent toujours de manière sûre. Un numéro de cas est sa position indexée à partir de 1 dans cette collection, utilisant le même checkout et les dépendances verrouillées :

```sh
uv run --locked pytest --collect-only -q -m recognition tests/recognition/test_recognition.py
```

La collecte ne télécharge pas de modèle ni n'utilise de micro. Les rapports omettent les node IDs, paramètres, chemins, transcriptions, charges utiles d'assertion et stdout/stderr bruts. L'étape de reconnaissance autonome conserve son acceptation exactitude/latence ; la sonde tracée exécute les mêmes cas et seuils plus sa tentative de télémétrie et sa fenêtre d'inactivité de 15 secondes. Une sonde ignorée, désélectionnée, vide ou incomplète ne peut pas rapporter de succès. Une panne d'exactitude du composite de pause en ARM64 a été reproduite avec et sans traçage sous #45 ; cela n'établit pas la cause de la panne intermittente x86 précédente de la CI ni ne certifie les paquets ARM.
