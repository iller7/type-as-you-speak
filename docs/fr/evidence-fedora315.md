---
lang: fr
title: "Fedora 45 et Python 3.15"
parent: Preuves de tests
nav_order: 5
translated_from: evidence-fedora315.md
---

# Fedora 45 et Python 3.15

La matrice Fedora construit Fedora 45, qui utilise son Python système 3.15 et le RPM `python3-onnxruntime` plutôt qu'une roue PyPI cp315 inexistante. Le plancher d'API ONNX Runtime est 1.26 ; les paquets de roues groupées ordinaires restent verrouillés sur 1.32. Un build Fedora consigne la NEVRA de son fournisseur ONNX natif, valide l'environnement combiné et audite le fournisseur réel ainsi que sa clôture de dépendances Python installée. Il rejette une copie ONNX groupée qui masquerait le fournisseur natif déclaré.

Après une installation propre du RPM Fedora 45 et un test de Qt hors écran, la CI utilise le Python système pour tester la reconnaissance sur CPU dans une étape distincte. Elle télécharge et vérifie d’abord le modèle épinglé. Une fois le réseau externe désactivé, elle trace les tests de reconnaissance sur les enregistrements publics et 15 secondes d’inactivité. La protection hors ligne et le moteur de reconnaissance doivent provenir du RPM. Le rapport donne les nombres de tests sans publier les transcriptions. Le microphone, le bureau, le GPU et les installations Python 3.15 depuis PyPI uniquement restent à vérifier séparément.

La voie CI utilisant l'image par défaut vérifie sa version Fedora attendue, afin qu'un futur changement d'image majeure par Dependabot ne puisse pas tester ou étiqueter silencieusement une autre distro. Les bibliothèques OS natives sont maintenues par Fedora ; le scan d'avis Python n'est pas un scan de vulnérabilités OS complet.
