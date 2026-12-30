---
lang: fr
title: "Fedora"
parent: Installation
nav_order: 2
translated_from: install-fedora.md
---

# Fedora

Installez le RPM binaire publié qui correspond à Fedora 45 et à l'architecture x86-64, depuis [la dernière release](https://github.com/iller7/type-as-you-speak/releases/latest). Les RPM source (`.src.rpm`) servent à la reconstruction, pas à l'installation bureau ordinaire.

{% include page-outline.md %}

## Choisissez votre paquet

| Votre système | Profil | Python natif / ONNX Runtime |
| --- | --- | --- |
| Fedora 45 | `fc45` | Python 3.15 avec le RPM ONNX Runtime natif de Fedora |

Choisissez le profil correspondant ci-dessous ; l'exemple est Fedora 45. La page de release doit contenir le nom de fichier résultant.

```sh
profile=fc45
tag="$(gh release view --repo iller7/type-as-you-speak --json tagName --jq .tagName)"
package="type-as-you-speak-${tag#v}-1.${profile}.x86_64.rpm"
```

## Télécharger et vérifier

{% include fr/verify-install-download.md %}

## Installer

Une fois la vérification réussie :

```sh
sudo dnf install "./$package"
```

Le paquet Fedora 45 dépend de son ONNX Runtime natif et utilise l'interprèteur système sans le remplacer. L'installeur source ordinaire attend Python 3.11–3.14, donc utilisez le RPM natif sur Fedora 45. L'adaptation de l'installeur source reste dans [#18](https://github.com/iller7/type-as-you-speak/issues/18).

Poursuivez avec [Premier lancement et modèles](install-first-run.md). La reconnaissance CPU du paquet installé est vérifiée sur Fedora 45 ; la saisie bureau réelle et le fonctionnement GPU nécessitent encore une acceptation sur la machine cible. Voir [la matrice de qualification](testing.md).

## Mettre à jour ou supprimer

Arrêtez la dictation, sélectionnez une release plus récente pour le même profil Fedora et répétez les étapes de téléchargement et de vérification. Puis mettez à jour avec :

```sh
sudo dnf upgrade "./$package"
```

Ces étapes utilisent les téléchargements de GitHub Release ; elles ne configurent pas un dépôt Copr. Pour supprimer, lancez `tays uninstall` — la commande de suppression pour chaque voie d’installation. Elle détecte la voie et chaque surface bureau que l’application a pu placer, affiche le plan exact — ce qui est supprimé et ce qui est conservé (la configuration, le cache de modèles et l’historique des sessions par défaut) — n’applique que les étapes que vous approuvez, propose de copier l’historique des sessions et de supprimer les modules complémentaires que l’application a installés, et affiche (sans les exécuter) la commande du gestionnaire de paquets pour la dernière étape :

```sh
sudo dnf remove type-as-you-speak
```

La commande du gestionnaire de paquets, seule, supprime le paquet et ses fichiers système, mais pas les surfaces de niveau utilisateur : la configuration, le cache de modèles, l’historique des sessions, le lien de la touche Dictée et les modules complémentaires restent en place. Le contrat complet inter-voies — ce qui part, ce qui reste, ce qui vous revient, la procédure manuelle de repli et les notes d’après-suppression — est sur la page [Supprimer l’installation](remove.md).

Les tests automatiques du cycle de vie des paquets préservent les fichiers de configuration/données/cache de test présents dans le répertoire personnel pendant la suppression. Sauvegardez votre configuration et votre cache de modèles avant de changer d'installation.

Voir [Premier lancement et modèles](install-first-run.md).