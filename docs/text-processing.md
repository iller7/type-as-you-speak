---
lang: en
title: "Text processing"
parent: Configuration
nav_order: 1
has_children: true
has_toc: false
---

# Text processing

How a committed segment is tidied, rewritten and delivered — cleanup, replacements, voice commands, the text hook, end-of-session replace and copy, and the clipboard fallback.

```mermaid
flowchart TD
    S["Committed segment"] --> G["Guards: hyphen re-joining, capitalisation, hallucination tails"]
    G --> C["Cleanup rules"]
    C --> R["Replacements"]
    R --> V["Voice commands"]
    V --> H["Text hook"]
    H --> O{"Injection?"}
    O -- "works" --> T["Type at the cursor"]
    O -- "fails" --> F["Clipboard fallback"]
```

How each stage behaves, one page each:

- [Text cleanup](text-cleanup.md) — the rules-only pass that drops fillers and resolves unambiguous self-corrections before typing.
- [Replacements](replacements.md) — the from => to list that rewrites words and phrases, inline or in a file.
- [Voice commands](voice-commands.md) — the opt-in matcher that turns spoken phrases into actions instead of text.
- [Text hook](text-hook.md) — the stdin/stdout contract that hands a committed segment to your own program.
- [Replace at end](replace-at-end.md) — swapping the typed text for the final cleaned version when the session ends.
- [Copy on end](copy-on-end.md) — copying the final text to the clipboard when the session ends.
- [Clipboard fallback](clipboard-fallback.md) — what happens to your clipboard when typing fails: save, paste fallback, restore.

<!-- Redirect stubs: the fragments below moved to the child pages
listed above; the anchors keep older links resolving to this page. -->
<a id="text-cleanup"></a>
<a id="replacements"></a>
<a id="voice-commands"></a>
<a id="text-hook"></a>
<a id="replace-at-end"></a>
<a id="copy-on-end"></a>
<a id="clipboard-fallback"></a>
