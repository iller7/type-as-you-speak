---
lang: en
title: "Privacy and security"
nav_order: 8
has_children: true
has_toc: false
---

# Privacy and network access

This guide describes the current source checkout. Download binaries from [the latest published release](https://github.com/iller7/type-as-you-speak/releases/latest); unreleased source changes may differ. Desktop/GPU acceptance remains in progress.

What each surface does with your text, audio and machine, one page each:

- [Strict offline dictation](strict-offline.md) — the default: no network path for dictation, and the process guard that enforces it.
- [Transcript history](transcript-history.md) — the local history you own, and how to turn it off.
- [Clipboard fallback](privacy-clipboard-fallback.md) — what the clipboard fallback preserves and restores.
- [User text hook](user-text-hook.md) — the one feature that deliberately hands your text to your own program.
- [Speech readback](speech-readback.md) — the optional spoken readback of the last delivered segment.
- [Telemetry controls](telemetry-controls.md) — the controls enforced before inference imports.
- [Verification and diagnostics](verification-diagnostics.md) — how the privacy claims are verified: strace probes and pinned assets.
- [Documentation website](documentation-website.md) — the docs site's own footprint: no cookies, no analytics.

<!-- Redirect stubs: the fragments below moved to the child pages
listed above; the anchors keep older links resolving to this page. -->
<a id="strict-offline-dictation"></a>
<a id="transcript-history"></a>
<a id="clipboard-fallback"></a>
<a id="user-text-hook"></a>
<a id="speech-readback"></a>
<a id="telemetry-controls"></a>
<a id="verification-and-diagnostics"></a>
<a id="documentation-website"></a>
