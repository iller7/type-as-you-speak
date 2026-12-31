---
lang: fr
title: "Mise à jour et retour en arrière"
parent: Installer depuis les sources
nav_order: 6
translated_from: update-and-rollback.md
---

# Mise à jour et retour en arrière

Pour une installation source ordinaire, arrêtez la dictation et mettez à jour le checkout et l'instantané installé ensemble :

```bash
cd type-as-you-speak
git pull
./install.sh --cpu  # ou conservez votre profil auto/CUDA d'origine
```

Un téléchargement de dépendance, une divergence de lock, une erreur de build ou de validation CLI laisse l'environnement actif en place. Dès qu'une mise à jour réussie a conservé un prédécesseur, `./install.sh --rollback` le restaure sans uv ni accès réseau. Arrêtez d'abord la dictation.

Les configurations et les caches de modèles ne sont pas versionnés ni restaurés ; examinez les conseils de migration avant d'exécuter une application plus ancienne. Un environnement éditable hérité conservé dépend toujours de son checkout d'origine, il ne peut donc pas restaurer du code source historique.

Si l'installeur s'arrête brutalement pendant l'activation, relancez la même commande depuis le checkout. L'installeur vérifie la bascule en attente sous son verrou d'installation avant de commencer une autre mise à jour ou un autre retour en arrière. Si vous faisiez un retour en arrière, relancez `./install.sh --rollback` pour terminer la bascule interrompue. Une fois le retour en arrière terminé, le relancer délibérément échange les deux versions. Une copie autonome de `install.sh` a besoin du réseau pour récupérer d'abord le checkout.

Gardez `.previous-venv.pending` et les répertoires d'environnement intacts pendant la récupération. L'installeur accepte un `TAYS_HOME` symbolique mais attend le répertoire `environments` et ses cibles gérées à l'intérieur de cette racine. Si la récupération signale un état manquant ou ambigu, préservez le répertoire pour inspection. La récupération couvre l'interruption de processus. Elle ne peut pas garantir la récupération après une coupure d'alimentation ou des dégâts système de fichiers.

Pour les contributeurs, `make setup` crée l'environnement de développement éditable. Après avoir pullé des changements, relancez-le pour synchroniser le lock.
