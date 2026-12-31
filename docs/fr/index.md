---
lang: fr
layout: minimal
title: "La dictation pour l'application que vous utilisez"
nav_exclude: true
has_toc: false
translated_from: index.md
---

{%- assign nav_locale = page.lang | default: 'en' -%}
{%- assign ui = site.data.i18n.strings[nav_locale] | default: site.data.i18n.strings.en -%}
<div class="home-landing">
<header class="landing-header">
<a class="wordmark" href="{{ '/' | relative_url }}"><img src="{{ '/assets/generated/app-icon.svg' | relative_url }}" width="42" height="42" alt="">tays Dictation</a>
<nav aria-label="Navigation principale"><a href="{{ '/fr/install.html' | relative_url }}">Documentation</a><a href="https://github.com/iller7/type-as-you-speak"><svg class="nav-icon" aria-hidden="true" viewBox="0 0 16 16" width="16" height="16"><path d="M6.766 11.328c-2.063-.25-3.516-1.734-3.516-3.656 0-.781.281-1.625.75-2.188-.203-.515-.172-1.609.063-2.062.625-.078 1.468.25 1.968.703.594-.187 1.219-.281 1.985-.281.765 0 1.39.094 1.953.265.484-.437 1.344-.765 1.969-.687.218.422.25 1.515.046 2.047.5.593.766 1.39.766 2.203 0 1.922-1.453 3.375-3.547 3.64.531.344.89 1.094.89 1.954v1.625c0 .468.391.734.86.547C13.781 14.359 16 11.53 16 8.03 16 3.61 12.406 0 7.984 0 3.563 0 0 3.61 0 8.031a7.88 7.88 0 0 0 5.172 7.422c.422.156.828-.125.828-.547v-1.25c-.219.094-.5.156-.75.156-1.031 0-1.64-.562-2.078-1.609-.172-.422-.36-.672-.719-.719-.187-.015-.25-.093-.25-.187 0-.188.313-.328.625-.328.453 0 .844.281 1.25.86.313.452.64.655 1.031.655s.641-.14 1-.5c.266-.265.47-.5.657-.656"/></svg>GitHub ↗</a><button class="theme-toggle" type="button" aria-label="Use dark theme" title="Change colour theme"><svg class="icon-moon" aria-hidden="true" viewBox="0 0 16 16" width="16" height="16"><path d="M9.598 1.591a.749.749 0 0 1 .785-.175 7.001 7.001 0 1 1-8.967 8.967.75.75 0 0 1 .961-.96 5.5 5.5 0 0 0 7.046-7.046.75.75 0 0 1 .175-.786Zm1.616 1.945a7 7 0 0 1-7.678 7.678 5.499 5.499 0 1 0 7.678-7.678Z"/></svg><svg class="icon-sun" aria-hidden="true" viewBox="0 0 16 16" width="16" height="16"><path d="M8 12a4 4 0 1 1 0-8 4 4 0 0 1 0 8Zm0-1.5a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5Zm5.657-8.157a.75.75 0 0 1 0 1.061l-1.061 1.06a.749.749 0 0 1-1.275-.326.749.749 0 0 1 .215-.734l1.06-1.06a.75.75 0 0 1 1.06 0Zm-9.193 9.193a.75.75 0 0 1 0 1.06l-1.06 1.061a.75.75 0 1 1-1.061-1.06l1.06-1.061a.75.75 0 0 1 1.061 0ZM8 0a.75.75 0 0 1 .75.75v1.5a.75.75 0 0 1-1.5 0V.75A.75.75 0 0 1 8 0ZM3 8a.75.75 0 0 1-.75.75H.75a.75.75 0 0 1 0-1.5h1.5A.75.75 0 0 1 3 8Zm13 0a.75.75 0 0 1-.75.75h-1.5a.75.75 0 0 1 0-1.5h1.5A.75.75 0 0 1 16 8Zm-8 5a.75.75 0 0 1 .75.75v1.5a.75.75 0 0 1-1.5 0v-1.5A.75.75 0 0 1 8 13Zm3.536-1.464a.75.75 0 0 1 1.06 0l1.061 1.06a.75.75 0 0 1-1.06 1.061l-1.061-1.06a.75.75 0 0 1 0-1.061ZM2.343 2.343a.75.75 0 0 1 1.061 0l1.06 1.061a.751.751 0 0 1-.018 1.042.751.751 0 0 1-1.042.018l-1.06-1.06a.75.75 0 0 1 0-1.06Z"/></svg></button>{% include language-selector.html %}</nav>
</header>
<section class="landing-hero" aria-labelledby="hero-title">
<div class="hero-copy">
<p class="release-line"><span class="live-dot" aria-hidden="true"></span>Bureau Linux <span aria-hidden="true">/</span> <a href="{{ site.data.build.release_url | escape }}">{{ site.data.build.release_tag | default: ui.latest_release | default: 'Latest release' | escape }}</a></p>
<h1 id="hero-title">Dictée vocale IA,<br><span>respectueuse de la vie privée et locale.</span></h1>
<p class="hero-description">Appuyez sur un raccourci, parlez naturellement dans l'application que vous utilisez, et vos mots sont saisis là où se trouve votre curseur — messages, notes, documents. La reconnaissance fonctionne sur votre machine ; le traitement strictement hors ligne est activé par défaut.</p>
<div class="hero-actions"><a class="primary-action" href="{{ '/fr/install.html' | relative_url }}">Installer pour Linux <span aria-hidden="true">↗</span></a><a class="text-action" href="{{ '/fr/usage.html' | relative_url }}">Lire le guide <span aria-hidden="true">→</span></a></div>
<p class="hero-footnote">Open source · Aucun compte de dictation requis</p>
</div>
<figure class="dictation-illustration" aria-label="Illustration de la voix qui devient texte grâce à un modèle sur votre appareil">
<div class="illustration-bar"><span class="window-dots" aria-hidden="true">● ● ●</span><span>SUR VOTRE APPAREIL</span><span class="shield" aria-hidden="true">◇</span></div>
<div class="voice-signal" aria-hidden="true"><span></span><span></span><span></span><span></span><span></span><span></span><span></span><span></span><span></span><span></span><span></span><span></span><span></span><span></span><span></span><span></span><span></span><span></span><span></span><span></span><span></span><span></span><span></span><span></span><span></span></div>
<div class="processing-label"><span class="privacy-dot" aria-hidden="true"></span>Modèle vocal sur votre appareil</div>
<div class="illustration-text"><span class="text-label">VOTRE CHAMP DE TEXTE ACTIF</span><p>Une note rapide, sans toucher le clavier.<span class="caret" aria-hidden="true"></span></p></div>
<figcaption>Flux de dictation illustré</figcaption>
</figure>
</section>
<div class="platform-strip"><span>Paquets Linux</span><a class="distro" href="{{ '/fr/install-deb.html' | relative_url }}">Debian</a><a class="distro" href="{{ '/fr/install-deb.html' | relative_url }}">Ubuntu</a><a class="distro" href="{{ '/fr/install-fedora.html' | relative_url }}">Fedora</a><a href="{{ '/fr/install.html' | relative_url }}">Choisissez votre distribution →</a></div>
<section class="feature-section" aria-labelledby="features-title">
<div class="section-heading"><p class="eyebrow">UN RACCOURCI, PUIS VOS MOTS</p><h2 id="features-title">Continuez à écrire dans l'application que vous utilisez.</h2></div>
<div class="feature-grid">
<article><span class="feature-number">01</span><h3>Parlez là où vous écrivez</h3><p>Lancez la dictation avec un raccourci et envoyez le texte à l'application active. Les autorisations de saisie et la compatibilité des applications s'appliquent.</p><a href="{{ '/fr/usage.html' | relative_url }}">Comment fonctionne la dictation →</a></article>
<article><span class="feature-number">02</span><h3>Choisissez le traitement local</h3><p>Téléchargez les modèles séparément, puis dictez hors ligne. La télémétrie reste désactivée. Un historique de transcription local conserve votre texte dicté sur cet ordinateur — activé par défaut, jamais l'audio, et à vous de le supprimer. Lisez les limites de protection avant de choisir une configuration.</p><a href="{{ '/fr/privacy.html' | relative_url }}">Contrôles de confidentialité →</a></article>
<article><span class="feature-number">03</span><h3>Ajustez votre configuration</h3><p>Choisissez un modèle, une langue et les réglages CPU/GPU dans la fenêtre de paramètres ou le fichier de configuration. Ajoutez des mots-clés pour les noms et la terminologie.</p><a href="{{ '/fr/configuration.html' | relative_url }}">Guide de configuration →</a></article>
</div>
</section>
<section class="start-panel" aria-labelledby="start-title"><div><p class="eyebrow">COMMENCER</p><h2 id="start-title">Prêt à dicter hors ligne.</h2><p>Choisissez le paquet pour votre distribution, téléchargez un modèle pendant l'installation, puis essayez la dictation dans un éditeur de texte jetable.</p></div><ol><li><strong>Installez votre paquet</strong><span>Adaptez-le à votre distribution Linux et à votre architecture.</span></li><li><strong>Téléchargez un modèle vocal</strong><span>Utilisez setup ou la fenêtre de paramètres.</span></li><li><strong>Commencez à parler</strong><span>Placez le focus dans un champ de texte et utilisez votre raccourci de dictation.</span></li></ol></section>
<section class="project-status" aria-labelledby="status-title"><h2 id="status-title">Qu'est-ce qui est disponible aujourd'hui ?</h2><p>Les paquets Debian 12/13, Ubuntu 24.04/26.04 et Fedora 45 bénéficient de vérifications automatisées : compilation, installation propre et mise à niveau/récupération. La reconnaissance sur CPU dispose d'une couverture automatisée distincte. La validation micro réel, saisie bureau et GPU nécessite encore un test sur matériel. Le paquet Arch peut être compilé à partir de la recette du dépôt — voir le [guide Arch non officiel]({{ '/fr/install-arch.html' | relative_url }}) ; Flatpak reste expérimental.</p><div class="status-links"><a href="{{ '/fr/testing.html' | relative_url }}">Compatibilité et tests →</a><a href="https://github.com/iller7/type-as-you-speak/issues">Issues et feuille de route ↗</a></div></section>
</div>
