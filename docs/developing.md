---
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
| [CI](ci.md) | Understand triggers, job selection, required gates and action pinning |
| [Releases](releases.md) | Follow a change from feature PR through immutable publication and recovery |
| [Distribution](distribution.md) | Distinguish release assets from package-manager channels and verify provenance |
| [Caching](caching.md) | Diagnose dependency/toolchain cache misses without caching qualification results |

The guides describe the current checkout. For an installed version, use its release tag, assets and notes. GitHub Issues records decisions and remaining work; the source workflows and scripts define executable behaviour.

## Keeping this current

Update the matching developer guide in each pull request that changes setup, architecture, tests, CI, packaging or releases. After merging, check that the guide still describes the resulting source and that any applicable Pages deployment succeeds. Keep a short explanation of consequential decisions with a link to the issue; prefer the latest decision over superseded issue text.

Dependency upgrades that change the locked CTranslate2, Qt for Python, PyAV or faster-whisper distributions must review their upstream notice record and refresh the [supplemental notices](https://github.com/iller7/type-as-you-speak/tree/master/packaging/third-party-notices) manifest (immutable release commit and SHA256). An upgrade cannot silently inherit the previous version's review; the offline checker enforces this inside `make check`.
