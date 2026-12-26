---
lang: fr
title: "Développement"
nav_order: 11
has_toc: false
translated_from: developing.md
---

# Développer type-as-you-speak

Documentation destinée aux personnes qui construisent, testent, empaquetent ou contribuent à type-as-you-speak. Pour l'installation et la dictation, utilisez les guides utilisateur ci-dessus.

## Commencer ici

| Guide | Sert à |
| --- | --- |
| [Configuration des contributeurs](contributor-setup.md) | Préparer le checkout éditable, exécuter des vérifications ciblées et prévisualiser la documentation |
| [Architecture](architecture.md) | Trouver le code responsable de la capture, de la reconnaissance, de la saisie, de la configuration et du cycle de vie |
| [Tests et plateformes](testing.md) | Choisir les vérifications automatisées et comprendre les lacunes de qualification bureau/GPU |
| [Preuves de tests](test-evidence.md) | Lire les mesures et les régressions qui étayent les affirmations de couverture |
| [CI](ci.md) | Comprendre les déclencheurs, la sélection des jobs, les gates requis et l'épinglage des actions |
| [Publications](releases.md) | Suivre un changement de la PR de fonctionnalité jusqu'à la publication immuable et la récupération |
| [Distribution](distribution.md) | Distinguer les assets de release des canaux de gestionnaire de paquets et vérifier la provenance |
| [Cache](caching.md) | Diagnostiquer les cache misses de dépendances/toolchain sans mettre les résultats de qualification en cache |

Les guides décrivent le checkout actuel. Pour une version installée, utilisez son tag de release, ses assets et ses notes. GitHub Issues consigne les décisions et le travail restant ; les workflows et les scripts sources définissent le comportement exécutable.

## La maintenir à jour

Mettez à jour le guide de développement correspondant dans chaque pull request qui change l'installation, l'architecture, les tests, la CI, l'empaquetage ou les releases. Après le merge, vérifiez que le guide décrit toujours le code source résultant et que tout déploiement Pages applicable réussit. Conservez une courte explication des décisions importantes avec un lien vers l'issue ; préférez la décision la plus récente au texte d'issue remplacé.

Les mises à niveau de dépendances qui changent les distributions verrouillées de CTranslate2, Qt for Python, PyAV ou faster-whisper doivent passer en revue le registre de leurs notices amont et rafraîchir le manifeste des [notices supplémentaires](https://github.com/iller7/type-as-you-speak/tree/master/packaging/third-party-notices) (commit de release immuable et SHA256). Une mise à niveau ne peut pas hériter silencieusement de la revue de la version précédente ; le vérificateur hors ligne l'impose dans `make check`.

## Traduire le site de documentation

Le site est multilingue (issue #182) : l'anglais (`docs/*.md`) est la langue source, et chaque traduction vit dans `docs/<locale>/`. Les locales et leurs noms d'affichage sont enregistrées dans `docs/_data/i18n.yml`, qui porte aussi les chaînes d'interface partagées (libellés de navigation, sélecteur de langue, noms accessibles de l'interrupteur de thème). Une page traduite déclare sa `lang` et la page anglaise dont elle provient (`translated_from: <file>`). Tradisez la prose, pas le produit : les commandes, identificateurs, clés de configuration et les libellés d'interface anglais que l'application affiche réellement restent verbatim — l'application elle-même n'est pas encore localisée (c'est l'issue #30), donc une page française qui nomme un bouton écrit **Save**, comme le dit le bouton.

`make docs` exécute `scripts/check-translations.py`, et la CI l'exécute à chaque changement de documentation. Elle échoue sur les erreurs d'intégrité — un `lang` manquant ou erroné, un `translated_from` manquant, une source qui n'existe plus — et avertit lorsqu'une page anglaise a été commitée après sa traduction : cet avertissement est la façon dont un changement anglais identifie la traduction périmée, et mettre à jour la traduction fait partie du même suivi. `--strict` transforme l'avertissement en erreur pour les vérifications de release : le workflow de publication exécute le contrôle avec `--strict` à chaque tag de release, donc une traduction périmée bloque la release jusqu'à ce que sa traduction soit à jour. La couverture est imposée, pas seulement rapportée : chaque page anglaise doit avoir une traduction dans chaque locale que le site propose — une locale est proposée quand sa page d'index existe — ou une déclaration dans `docs/_data/translation-exclusions.yml`, la liste revue des pages qui restent volontairement non traduites. Une page non couverte fait échouer le contrôle dans tous les modes. La liste d'exclusions prend une forme plate `- page.md` — une page par entrée, la raison dans une ligne de commentaire au-dessus — et toute autre forme fait échouer le contrôle au lieu d'être ignorée. Le site conserve son repli explicite pour les pages déclarées exclues : le sélecteur de langue retombe sur l'index de la locale, et les liens vers une page non traduite restent en anglais — explicites, jamais étiquetés silencieusement comme traduits. La référence de commandes générée conserve son contenu anglais avec une bannière visible sur les variantes de locale : elle est générée depuis la CLI, et un résumé traduit en parallèle dériverait silencieusement.

La CI récupère tout l’historique Git pour comparer chaque page source avec sa traduction. Un historique incomplet ou indisponible entraîne un avertissement `UNKNOWN` et un échec en mode `--strict`. Le contrôle ignore les chemins explicites de la liste `exclude` dans `docs/_config.yml` ; seule la forme plate `- item` est prise en charge, et toute autre forme fait échouer le contrôle au lieu d'être ignorée.

Revue : une traduction atterrit comme sa propre pull request, vérifiée pour son exactitude technique face à la source anglaise par un mainteneur qui connaît le sujet — le relecteur vérifie qu'aucune commande, aucune clé et aucun numéro de version n'a été « traduit » et que la prose conserve le sens de la source. La responsabilité est par page : qui traduit une page se charge de la maintenir à jour, et l'avertissement de périmé ci-dessus est le déclencheur.