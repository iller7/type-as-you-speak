---
lang: fr
title: "Accessibilité"
nav_order: 9
translated_from: accessibility.md
---

# Accessibilité

L'interface utilisateur et l'annonce d'état de cette application visent **WCAG 2.2 Niveau AA** — la Recommandation stable actuelle du W3C. (WCAG 2.3 est encore en projet et WCAG 3 n'est pas publiée, donc 2.2 AA est le seuil concret contre lequel nous nous mesurons.) La dictation elle-même est vocale d'abord, mais tout ce qui l'entoure — démarrer et arrêter, les paramètres, les changements d'état, les erreurs — doit rester accessible sans pointeur et sans dépendre uniquement de la vue.

{% include page-outline.md %}

## Ce que nous fournissons aujourd'hui

- **Des notifications bureau pour chaque changement d'état.** La préparation, l'écoute et l'arrêt sont tous annoncés par le système de notifications bureau (`notify-send`), que les lecteurs d'écran et les piles de notifications captent. Aucun changement d'état n'est silencieux.
- **Une touche de dictée globale.** `tays keybind` affiche les étapes exactes pour lier un raccourci run-command sur votre bureau (KDE, GNOME, Sway, …). Une pression démarre la dictation, la suivante l'arrête — pas de souris, pas de menu. L'applet KDE Plasma offre le même démarrage/arrêt depuis un menu. `tays keybind --push-to-talk` affiche une paire optionnelle de maintien pour parler (`start` à la pression, `stop` au relâchement) sur les bureaux qui transmettent l'événement de relâchement d'une touche (Sway, Hyprland) ; le toggle reste le mode par défaut, et les deux modes annoncent chaque changement d'état.
- **Navigation au clavier dans les paramètres.** Utilisez les flèches pour régler la taille du modèle. Dans Corrections, appuyez sur **Tab** pour passer de chaque liste au chemin du fichier, puis aux boutons Browse et Open in editor. **Maj+Tab** permet de revenir en arrière. Le nom accessible de chaque commande précise la liste concernée.
- **Focus visible et thème système.** La fenêtre utilise le style et la palette de couleurs propres au bureau, donc elle hérite du thème, de la taille de police et des indicateurs de focus de l'utilisateur. Rien dans la fenêtre n'est réservé à la souris.
- **Une aide en langage clair sur chaque champ et chaque vue.** Le survol **ou la navigation Tab** vers n'importe quel contrôle — ainsi que la forme d'onde et la transcription de l'onglet Monitor — affiche son explication en anglais clair dans le panneau Help de la fenêtre : avec retour à la ligne, jamais tronquée, lisible d'un coup d'œil ou par lecteur d'écran. Le panneau est la surface d'aide ; les contrôles ne portent aucune info-bulle de survol en double. **F1** ouvre et ferme le panneau depuis le clavier : le bouton Help lui-même n'est volontairement pas focalisable (un bouton focalisable serait basculé par la space/enter dictée qu'il reproduit), donc F1 garde le panneau hors de la souris.

## Exigences lors de la création ou de la modification de la GUI (PySide6)

- **Le clavier d'abord.** Chaque nouvel élément interactif doit être accessible avec Tab et utilisable sans pointeur (Enter/Space pour activer, flèches pour les curseurs). N'ajoutez pas de contrôles réservés à la souris ni d'interactions uniquement au glisser.
- **Gardez l'indicateur de focus.** Ne supprimez pas le rectangle de focus de la plateforme. Si un style personnalisé est introduit, fournissez un état de focus visible de contraste équivalent.
- **Couleurs système, jamais de texte à faible contraste codé en dur.** Utilisez la palette de la plateforme (ou les couleurs standard de `QStyle`) pour que la fenêtre suive le thème et les réglages de contraste élevé de l'utilisateur. Le texte sur n'importe quel fond doit tenir le contraste WCAG 1.4.3 (4,5:1 pour le texte normal).
- **Pas uniquement par la couleur (WCAG 1.4.1).** Les états qui ne diffèrent que par la couleur (activé/désactivé, avertissements) doivent aussi différer par le texte, l'icône ou l'état.
- **Chaque nouveau champ reçoit une entrée `TIPS`** (dans `gui_data.py`) rédigée d'abord en anglais clair, pour que l'aide du panneau Help reste complète — un test échoue si un champ est laissé sans.
- **Annoncez les changements d'état** via `system._notify(...)` — un utilisateur qui ne peut pas regarder la fenêtre doit quand même entendre le démarrage, l'arrêt et les erreurs.
- **Donnez des noms accessibles aux widgets peu explicites** (`setAccessibleName`) quand leur étiquette ne les décrit pas déjà.
- **Aucune perte de contenu avec un texte agrandi.** Gardez le texte dans des conteneurs défilants ou redimensionnables plutôt que dans des étiquettes de taille fixe qui tronquent quand l'utilisateur agrandit les polices système.

## Limitations connues

- **L'application cible est hors périmètre.** La dictation écrit dans la fenêtre que vous avez mise au focus ; que *cette* application annonce le texte entrant, ou soit accessible par ailleurs, relève de la responsabilité de cette application, pas de celle-ci.
- **Le remplacement en fin de session s'appuie sur l'accessibilité de l'application cible.** Le remplacement en fin de session ([configuration](text-processing.md#remplacement-en-fin-de-session)) localise et vérifie le segment dicté via l'interface d'accessibilité du bureau (AT-SPI). Il ne fonctionne que là où l'application cible expose son texte — la même interface que les technologies d'assistance utilisent. Quand elle ne peut pas lire ou vérifier le champ, rien n'est remplacé : les mots tapés restent et une notification bureau indique que le texte final se trouve dans le panneau de capture — le résultat est donc annoncé plutôt que silencieux. L'application elle-même n'ajoute aucune barrière — elle consomme l'infrastructure d'accessibilité de la plateforme et échoue en sécurité.
- **La transcription est visuelle seulement.** La fenêtre Monitor (et le bouton **Monitor** de l'applet) affiche ce qui a été entendu sous forme de transcription visuelle plus une forme d'onde, mais cette transcription n'est pas annoncée à un lecteur d'écran. Un utilisateur qui ne peut pas regarder la fenêtre reçoit quand même l'état — démarrage, arrêt et erreurs — via les notifications bureau et le journal d'activité. La [lecture vocale](history-and-feedback.md#lecture-vocale) facultative (#441) ajoute une confirmation parlée du dernier segment livré après chaque session — ce qui vient d'être capturé, lu à voix haute via la pile vocale locale du bureau — mais la transcription complète reste visuelle seulement.

## Site de documentation

Le site vise la WCAG 2.2 AA avec une navigation clavier, un lien d'évitement, des contrôles de thème/recherche étiquetés, des liens soulignés dans le texte, des tableaux défilants focalisables et des diagrammes exprimés en blocs de code Mermaid que le site rend en SVG. Le texte et le code à lire héritent de la taille de police de base du navigateur ; les titres conservent une hiérarchie séparée. Utilisez les plans de page de Développement et les liens précédent/suivant pour naviguer dans les guides plus longs.

Vérifiez les pages construites dans les deux thèmes, à des largeurs bureau et étroites, avec un moteur d'accessibilité comme axe-core. Exercez aussi la navigation clavier, la recherche, le changement de thème, le texte agrandi, le défilement des tableaux et l'ordre de lecture des diagrammes. Un passage automatisé est une preuve utile, mais [le W3C explique que les outils seuls ne peuvent pas déterminer la conformité d'accessibilité](https://www.w3.org/WAI/test-evaluate/). L'acceptation lecteur d'écran/technologie d'assistance et les limites d'évaluation enregistrées restent suivies dans [#30](https://github.com/iller7/type-as-you-speak/issues/30). Les traductions du site et le sélecteur de langue sont suivis dans [#182](https://github.com/iller7/type-as-you-speak/issues/182).

## Signaler un problème d'accessibilité

Ouvrez une issue sur le dépôt avec la technologie d'assistance que vous utilisez (lecteur d'écran, configuration sans souris, thème à contraste élevé, …), la version de l'application, et ce qui a été bloqué ou mal annoncé. Les rapports d'accessibilité sont triés comme n'importe quel autre bug — et une barrière confirmée est corrigée ou suivie, pas balayée.
