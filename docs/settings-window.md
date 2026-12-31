---
lang: en
title: "Settings window"
parent: Using dictation
nav_order: 1
has_children: true
has_toc: false
---

# Settings window

The settings pages live in the Monitor window — one window, one navigation level. Open them with either:

```sh
tays monitor    # the window, on the Live tab
tays gui        # alias: the same window, opened on the settings pages
```


![The settings window on the Model & device tab — engine radios with their vendor marks, language, model size and download state, the device chip row, input device, CPU threads and strict offline dictation — under the shared status bar and above the global action row](assets/settings-window.png)

Published packages and the default source installer include the settings UI. For a pipx/pip installation, include the GUI extra as shown in [Install from source](install-source.md#alternative-pipx-or-pip).

The settings window's surfaces, one page each:

- [The tabs](settings-tabs.md) — the shared status bar, the global action row and every tab's controls.
- [What each setting does](settings-reference.md) — the per-setting reference: engine, language, model, download, device, input, background audio.
- [The Help panel](settings-help-panel.md) — hover and Tab tips, F1, and the first-run step guide.
- [Saving](settings-saving.md) — autosave, config watching, callouts, Reset and Open config.

<!-- Redirect stubs: the fragments below moved to the child pages
listed above; the anchors keep older links resolving to this page. -->
<a id="the-tabs"></a>
<a id="what-each-setting-does"></a>
<a id="the-help-panel"></a>
<a id="saving"></a>
