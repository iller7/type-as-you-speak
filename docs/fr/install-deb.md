---
lang: fr
title: "Debian et Ubuntu"
parent: Installation
nav_order: 1
translated_from: install-deb.md
---

# Debian et Ubuntu

Installez le `.deb` publié qui correspond exactement à votre distribution, votre version et votre architecture x86-64 (`amd64`). Partez de [la dernière release](https://github.com/iller7/type-as-you-speak/releases/latest) ; n'installez pas un paquet construit pour une autre distribution ou une autre ABI Python. Si votre version exacte ne figure pas dans le tableau ci-dessous, la règle qui le suit indique le profil qui correspond.

{% include page-outline.md %}

## Choisissez votre paquet

| Votre système | Profil | Python natif |
| --- | --- | --- |
| Debian 12 | `debian12` | 3.11 |
| Debian 13 | `debian13` | 3.13 |
| Ubuntu 24.04 | `ubuntu24.04` | 3.12 |
| Ubuntu 26.04 | `ubuntu26.04` | 3.14 |

Le tableau liste tous les profils que la matrice de construction produit — aucun paquet n'est construit pour les versions intermédiaires comme Ubuntu 26.10. Quand votre version exacte n'y figure pas, choisissez le profil le plus récent dont le **Python natif** correspond à votre propre version mineure de Python : `python3 --version` l'affiche (p. ex. `Python 3.14.8`). L'ABI Python est la frontière de compatibilité — un paquet construit contre la même version mineure fonctionne sur toute version qui livre ce Python (Ubuntu 26.10 livre la 3.14, donc `ubuntu26.04` lui correspond). Les dépendances restantes se résolvent depuis l'archive de votre propre version au moment de l'installation.

Sélectionnez votre profil ci-dessous ; l'exemple est Ubuntu 24.04. La page de release doit contenir le nom de fichier résultant. Ces paquets incluent des outils de saisie privés compatibles ; l'installation ne donne pas accès aux périphériques de saisie et n'active pas le démon en silence.

```sh
profile=ubuntu24.04
tag="$(gh release view --repo iller7/type-as-you-speak --json tagName --jq .tagName)"
package="type-as-you-speak_${tag#v}_${profile}_amd64.deb"
```

## Télécharger et vérifier

{% include fr/verify-install-download.md %}

## Installer

Une fois la vérification réussie :

```sh
sudo apt install "./$package"
```

Poursuivez avec [Premier lancement et modèles](install-first-run.md). La dictation ordinaire nécessite un bureau Linux ; les vérifications automatiques de paquets n'établissent ni la compatibilité du microphone, ni la saisie dans la fenêtre au focus, ni la compatibilité GPU. Voir [la matrice de qualification](testing.md) pour les frontières testées.

## Mettre à jour ou supprimer

Arrêtez la dictation, sélectionnez une release plus récente pour le même profil, puis répétez les étapes de téléchargement et de vérification avant de l'installer avec la même commande `apt install`. Ces étapes ne configurent aucun dépôt APT publié.

Pour supprimer, lancez `tays uninstall` — la commande de suppression pour chaque voie d’installation. Elle détecte la voie et chaque surface bureau que l’application a pu placer, affiche le plan exact — ce qui est supprimé et ce qui est conservé (la configuration, le cache de modèles et l’historique des sessions par défaut) — n’applique que les étapes que vous approuvez, propose de copier l’historique des sessions et de supprimer les modules complémentaires que l’application a installés, et affiche (sans les exécuter) la commande du gestionnaire de paquets pour la dernière étape :

```sh
sudo apt remove type-as-you-speak
```

La commande du gestionnaire de paquets, seule, supprime le paquet et ses fichiers système, mais pas les surfaces de niveau utilisateur : la configuration, le cache de modèles, l’historique des sessions, le lien de la touche Dictée et les modules complémentaires restent en place. Le contrat complet inter-voies — ce qui part, ce qui reste, ce qui vous revient, la procédure manuelle de repli et les notes d’après-suppression — est sur la page [Supprimer l’installation](remove.md).

Les tests automatiques du cycle de vie des paquets préservent les fichiers de configuration/données/cache de test présents dans le répertoire personnel pendant la suppression. Sauvegardez votre configuration et votre cache de modèles avant de changer d'installation.

Voir [Premier lancement et modèles](install-first-run.md).