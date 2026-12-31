---
lang: en
layout: minimal
title: Dictation for the app you are using
nav_exclude: true
has_toc: false
---

{%- assign nav_locale = page.lang | default: 'en' -%}
{%- assign ui = site.data.i18n.strings[nav_locale] | default: site.data.i18n.strings.en -%}
<div class="home-landing">
<header class="landing-header">
<a class="wordmark" href="{{ '/' | relative_url }}"><img src="{{ '/assets/generated/app-icon.svg' | relative_url }}" width="42" height="42" alt="">tays Dictation</a>
<nav aria-label="Main navigation"><a href="{{ '/install.html' | relative_url }}">Documentation</a><a href="https://github.com/iller7/type-as-you-speak"><svg class="nav-icon" aria-hidden="true" viewBox="0 0 16 16" width="16" height="16"><path d="M6.766 11.328c-2.063-.25-3.516-1.734-3.516-3.656 0-.781.281-1.625.75-2.188-.203-.515-.172-1.609.063-2.062.625-.078 1.468.25 1.968.703.594-.187 1.219-.281 1.985-.281.765 0 1.39.094 1.953.265.484-.437 1.344-.765 1.969-.687.218.422.25 1.515.046 2.047.5.593.766 1.39.766 2.203 0 1.922-1.453 3.375-3.547 3.64.531.344.89 1.094.89 1.954v1.625c0 .468.391.734.86.547C13.781 14.359 16 11.53 16 8.03 16 3.61 12.406 0 7.984 0 3.563 0 0 3.61 0 8.031a7.88 7.88 0 0 0 5.172 7.422c.422.156.828-.125.828-.547v-1.25c-.219.094-.5.156-.75.156-1.031 0-1.64-.562-2.078-1.609-.172-.422-.36-.672-.719-.719-.187-.015-.25-.093-.25-.187 0-.188.313-.328.625-.328.453 0 .844.281 1.25.86.313.452.64.655 1.031.655s.641-.14 1-.5c.266-.265.47-.5.657-.656"/></svg>GitHub ↗</a><button class="theme-toggle" type="button" aria-label="Use dark theme" title="Change colour theme"><svg class="icon-moon" aria-hidden="true" viewBox="0 0 16 16" width="16" height="16"><path d="M9.598 1.591a.749.749 0 0 1 .785-.175 7.001 7.001 0 1 1-8.967 8.967.75.75 0 0 1 .961-.96 5.5 5.5 0 0 0 7.046-7.046.75.75 0 0 1 .175-.786Zm1.616 1.945a7 7 0 0 1-7.678 7.678 5.499 5.499 0 1 0 7.678-7.678Z"/></svg><svg class="icon-sun" aria-hidden="true" viewBox="0 0 16 16" width="16" height="16"><path d="M8 12a4 4 0 1 1 0-8 4 4 0 0 1 0 8Zm0-1.5a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5Zm5.657-8.157a.75.75 0 0 1 0 1.061l-1.061 1.06a.749.749 0 0 1-1.275-.326.749.749 0 0 1 .215-.734l1.06-1.06a.75.75 0 0 1 1.06 0Zm-9.193 9.193a.75.75 0 0 1 0 1.06l-1.06 1.061a.75.75 0 1 1-1.061-1.06l1.06-1.061a.75.75 0 0 1 1.061 0ZM8 0a.75.75 0 0 1 .75.75v1.5a.75.75 0 0 1-1.5 0V.75A.75.75 0 0 1 8 0ZM3 8a.75.75 0 0 1-.75.75H.75a.75.75 0 0 1 0-1.5h1.5A.75.75 0 0 1 3 8Zm13 0a.75.75 0 0 1-.75.75h-1.5a.75.75 0 0 1 0-1.5h1.5A.75.75 0 0 1 16 8Zm-8 5a.75.75 0 0 1 .75.75v1.5a.75.75 0 0 1-1.5 0v-1.5A.75.75 0 0 1 8 13Zm3.536-1.464a.75.75 0 0 1 1.06 0l1.061 1.06a.75.75 0 0 1-1.06 1.061l-1.061-1.06a.75.75 0 0 1 0-1.061ZM2.343 2.343a.75.75 0 0 1 1.061 0l1.06 1.061a.751.751 0 0 1-.018 1.042.751.751 0 0 1-1.042.018l-1.06-1.06a.75.75 0 0 1 0-1.06Z"/></svg></button>{% include language-selector.html %}</nav>
</header>
<section class="landing-hero" aria-labelledby="hero-title">
<div class="hero-copy">
<p class="release-line"><span class="live-dot" aria-hidden="true"></span>Linux desktop <span aria-hidden="true">/</span> <a href="{{ site.data.build.release_url | escape }}">{{ site.data.build.release_tag | default: ui.latest_release | default: 'Latest release' | escape }}</a></p>
<h1 id="hero-title">AI voice dictation,<br><span>privacy-first and local.</span></h1>
<p class="hero-description">Press a shortcut, speak naturally in the app you are using, and your words are typed where your cursor is — messages, notes, documents. Recognition runs on your machine; strict offline processing is enabled by default.</p>
<div class="hero-actions"><a class="primary-action" href="{{ '/install.html' | relative_url }}">Install for Linux <span aria-hidden="true">↗</span></a><a class="text-action" href="{{ '/usage.html' | relative_url }}">Read the guide <span aria-hidden="true">→</span></a></div>
<p class="hero-footnote">Open source · No dictation account required</p>
</div>
<figure class="dictation-illustration" aria-label="Illustration of speech becoming text through an on-device model">
<div class="illustration-bar"><span class="window-dots" aria-hidden="true">● ● ●</span><span>ON YOUR DEVICE</span><span class="shield" aria-hidden="true">◇</span></div>
<div class="voice-signal" aria-hidden="true"><span></span><span></span><span></span><span></span><span></span><span></span><span></span><span></span><span></span><span></span><span></span><span></span><span></span><span></span><span></span><span></span><span></span><span></span><span></span><span></span><span></span><span></span><span></span><span></span><span></span></div>
<div class="processing-label"><span class="privacy-dot" aria-hidden="true"></span>On-device speech model</div>
<div class="illustration-text"><span class="text-label">YOUR FOCUSED TEXT FIELD</span><p>A quick note, without reaching for the keyboard.<span class="caret" aria-hidden="true"></span></p></div>
<figcaption>Illustrated dictation flow</figcaption>
</figure>
</section>
<div class="platform-strip"><span>Linux packages</span><a class="distro" href="{{ '/install-deb.html' | relative_url }}">Debian</a><a class="distro" href="{{ '/install-deb.html' | relative_url }}">Ubuntu</a><a class="distro" href="{{ '/install-fedora.html' | relative_url }}">Fedora</a><a href="{{ '/install.html' | relative_url }}#published-packages">Choose your distribution →</a></div>
<section class="feature-section" aria-labelledby="features-title">
<div class="section-heading"><p class="eyebrow">A SHORTCUT, THEN YOUR WORDS</p><h2 id="features-title">Keep writing in the app you use.</h2></div>
<div class="feature-grid">
<article><span class="feature-number">01</span><h3>Speak where you write</h3><p>Start dictation with a shortcut and send text to the focused app. Input permissions and application compatibility apply.</p><a href="{{ '/usage.html' | relative_url }}">How dictation works →</a></article>
<article><span class="feature-number">02</span><h3>Choose local processing</h3><p>Download models separately, then dictate offline. Telemetry stays disabled. A local transcript history keeps your dictated text on this computer — on by default, never audio, and yours to delete. Read the protection boundaries before choosing a setup.</p><a href="{{ '/privacy.html' | relative_url }}">Privacy controls →</a></article>
<article><span class="feature-number">03</span><h3>Adjust your setup</h3><p>Choose a model, language and CPU/GPU settings in the settings window or configuration file. Add hotwords for names and terminology.</p><a href="{{ '/configuration.html' | relative_url }}">Configuration guide →</a></article>
</div>
</section>
<section class="start-panel" aria-labelledby="start-title"><div><p class="eyebrow">GET STARTED</p><h2 id="start-title">Get ready to dictate offline.</h2><p>Pick the package for your distribution, download a model during setup, then try dictation in a disposable text editor.</p></div><ol><li><strong>Install your package</strong><span>Match your Linux distribution and architecture.</span></li><li><strong>Download a speech model</strong><span>Use setup or the settings window.</span></li><li><strong>Start speaking</strong><span>Focus a text field and use your dictation shortcut.</span></li></ol></section>
<section class="project-status" aria-labelledby="status-title"><h2 id="status-title">What is available today?</h2><p>Debian 12/13, Ubuntu 24.04/26.04 and Fedora 45 packages have automated build, clean-install and upgrade/recovery checks. CPU recognition has separate automated coverage. Real microphone, desktop input and GPU acceptance still needs hardware QA. Arch can be built from the recipe in the repository — see the [unofficial Arch guide]({{ '/install-arch.html' | relative_url }}); Flatpak remains experimental.</p><div class="status-links"><a href="{{ '/testing.html' | relative_url }}">Compatibility and testing →</a><a href="https://github.com/iller7/type-as-you-speak/issues">Issues and roadmap ↗</a></div></section>
</div>
