---
lang: en
title: "Replace at end"
parent: Text processing
nav_order: 5
---

# Replace at end

Words are typed as you speak. When dictation ends, the app can silently replace the dictated text with the final version — the one with punctuation and clean-up applied. No window opens and no extra step is added: the replacement happens where your cursor is, and text that was already in the document is never touched — only the span this session typed.

```mermaid
flowchart TD
    E["Dictation ends"] --> M{"Typed text == final version?"}
    M -- "yes" --> N["Nothing happens"]
    M -- "no" --> S["Select the recorded span, read the field back"]
    S --> L{"Selection landed where expected?"}
    L -- "no" --> K["Nothing changes; the final text stays in the panel"]
    L -- "yes" --> T["Type the final text, confirm by read-back"]
```

The app records exactly what it typed and compares it with the final transcript. When the two match — the common case — nothing happens. When they differ, it selects the recorded span, reads the field back, and types the final text only if the selection landed where expected; a read-back after typing confirms the result. If the check cannot run — the field is not readable, the span is missing or ambiguous, or the target app does not expose its text to the desktop accessibility interface (AT-SPI) — nothing changes and the final text stays in the capture panel with a notification.

The mechanism is a verified selection plus plain keystrokes, over the desktop accessibility interface on a local Unix socket: no network, no clipboard on this path, and the same behaviour on Wayland and X11 — no X11-only tools required. Applications that keep their text private to the accessibility interface keep the typed words as-is. Toggle: `replace_at_end` (on by default), shown in the settings window under **Typing** (When dictation ends). Per-run override: `DICTATE_REPLACE_AT_END`.
