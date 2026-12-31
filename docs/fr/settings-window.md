---
lang: fr
title: "Fenêtre de paramètres"
parent: Utilisation de la dictation
nav_order: 1
translated_from: settings-window.md
has_children: true
has_toc: false
---

# Fenêtre de paramètres

Les pages de paramètres vivent dans la fenêtre Monitor — une seule fenêtre, un seul niveau de navigation. Ouvrez-les avec l'une ou l'autre :

```sh
tays monitor    # la fenêtre, sur l'onglet Live
tays gui        # alias : la même fenêtre, ouverte sur les pages de paramètres
```


![La fenêtre de paramètres sur l'onglet Model & device — boutons radio des moteurs avec leurs emblèmes fournisseurs, langue, taille du modèle et état de téléchargement, la rangée de puces d'appareil, périphérique d'entrée, threads CPU et dictation strictement hors ligne — sous la barre d'état partagée et au-dessus de la ligne d'actions globale](../assets/settings-window.png)

Les paquets publiés et l'installateur de sources par défaut incluent l'interface de paramètres. Pour une installation pipx/pip, incluez l'extra GUI comme indiqué dans [Installer depuis les sources](install-source.md).

Les surfaces de la fenêtre de paramètres, une page chacune :

- [Les onglets](settings-tabs.md) — la barre d'état partagée, la ligne d'actions globale et les commandes de chaque onglet.
- [Ce que fait chaque réglage](settings-reference.md) — la référence par réglage : moteur, langue, modèle, téléchargement, appareil, entrée, audio d'arrière-plan.
- [Le panneau Help](settings-help-panel.md) — les invites au survol et à Tab, F1 et le guide des premières étapes.
- [Enregistrement](settings-saving.md) — sauvegarde automatique, surveillance de la config, encadrés, Réinitialiser et Ouvrir la configuration.

<!-- Redirect stubs: the fragments below moved to the child pages
listed above; the anchors keep older links resolving to this page. -->
<a id="the-tabs"></a>
<a id="what-each-setting-does"></a>
<a id="the-help-panel"></a>
<a id="saving"></a>
