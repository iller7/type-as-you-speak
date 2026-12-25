---
lang: en
title: Developing
nav_order: 11
has_toc: false
---

# Developing type-as-you-speak

Developer documentation for people who build, test, package or contribute to type-as-you-speak. For installation and dictation, use the user guides above.

## Start here

| Guide | Use it to |
| --- | --- |
| [Contributor setup](contributor-setup.md) | Prepare the editable checkout, run focused checks and preview the docs |
| [Architecture](architecture.md) | Find the code responsible for capture, recognition, input, configuration and lifecycle |
| [Testing and platforms](testing.md) | Choose automated checks and understand desktop/GPU qualification gaps |
| [Test evidence](test-evidence.md) | Read the measurements and regressions behind the coverage claims |
| [CI](ci.md) | Understand triggers, job selection, required gates and action pinning |
| [Releases](releases.md) | Follow a change from feature PR through immutable publication and recovery |
| [Distribution](distribution.md) | Distinguish release assets from package-manager channels and verify provenance |
| [Caching](caching.md) | Diagnose dependency/toolchain cache misses without caching qualification results |

The guides describe the current checkout. For an installed version, use its release tag, assets and notes. GitHub Issues records decisions and remaining work; the source workflows and scripts define executable behaviour.

## Keeping this current

Update the matching developer guide in each pull request that changes setup, architecture, tests, CI, packaging or releases. After merging, check that the guide still describes the resulting source and that any applicable Pages deployment succeeds. Keep a short explanation of consequential decisions with a link to the issue; prefer the latest decision over superseded issue text.

Dependency upgrades that change the locked CTranslate2, Qt for Python, PyAV or faster-whisper distributions must review their upstream notice record and refresh the [supplemental notices](https://github.com/iller7/type-as-you-speak/tree/master/packaging/third-party-notices) manifest (immutable release commit and SHA256). An upgrade cannot silently inherit the previous version's review; the offline checker enforces this inside `make check`.

## Translating the docs site

The site is multilingual (issue #182): English (`docs/*.md`) is the source language, and each translation lives in `docs/<locale>/`. The locales and their display names are registered in `docs/_data/i18n.yml`, which also carries the shared UI strings (navigation labels, the language selector, the theme toggle's accessible names). A translated page declares its `lang` and the English page it came from (`translated_from: <file>`). Translate the prose, not the product: commands, identifiers, configuration keys, and the English UI labels the app actually shows stay verbatim — the application itself is not localised yet (that is issue #30), so a French page naming a button says **Save**, as the button says.

`make docs` runs `scripts/check-translations.py`, and CI runs it on every docs change. It fails on integrity errors — a missing or wrong `lang`, a missing `translated_from`, a source that no longer exists — and warns when an English page was committed after its translation: that warning is how an English change identifies the stale translation, and updating the translation is part of the same follow-up. `--strict` turns the warning into an error for release checks: the publish workflow runs the checker with `--strict` on every release tag, so a stale translation blocks the release until its translation lands. Coverage is enforced, not just reported: every English page needs a translation in every locale the site offers — a locale is offered when its index page exists — or a declaration in `docs/_data/translation-exclusions.yml`, the reviewed list of pages that intentionally stay untranslated. An uncovered page fails the check in every mode. The exclusion list takes a flat `- page.md` shape — one page per entry, the reason in a comment line above it — and any other shape fails the check instead of being ignored. The site keeps its explicit fallback for exempted pages: the language selector offers the locale's index, and in-page links to an untranslated page stay English — never silently labelled as translated. The generated command reference keeps its English content with a visible banner on locale variants: it is generated from the CLI, and a parallel translated summary would drift silently.

The docs job fetches full Git history to compare each source page with its translation. A shallow checkout or unavailable commit history produces an `UNKNOWN` warning and fails `--strict`. The checker skips the literal paths listed under `exclude` in `docs/_config.yml`; only the flat `- item` shape is supported, and any other shape fails the check instead of being ignored.

Review: a translation lands as its own pull request, reviewed for technical accuracy against the English source by a maintainer who knows the subject — the reviewer checks that no command, key or version number was "translated" and that the prose keeps the source's meaning. Ownership is per page: whoever translates a page owns keeping it current, and the stale warning above is the trigger.
