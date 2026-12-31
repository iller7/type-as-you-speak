---
lang: en
title: "Clipboard fallback"
parent: Text processing
nav_order: 7
---

# Clipboard fallback

When ydotool cannot inject into the focused window, the fallback delivers the dictated text on the clipboard instead: each committed chunk is copied and you paste it yourself. The done notification says the text is on the clipboard. Overwriting the clipboard is privacy-relevant — clipboard managers keep a history and other applications can read it — so the fallback preserves the previous clipboard:

```mermaid
sequenceDiagram
    participant S as Session
    participant C as Clipboard
    participant H as Restore helper
    S->>C: read once before the first overwrite, kept in memory
    S->>C: each committed chunk is copied
    Note over S,C: the session ends
    S->>H: the snapshot, handed over a pipe, fires after clipboard_restore_s
    H->>C: restore only while the clipboard still holds the dictation text
```

- Before the session's first overwrite, the current clipboard is read once and kept in memory — only while a restore is scheduled, and only for the session's duration.
- When the session ends, a short-lived detached helper restores that snapshot — but only while the clipboard still holds the dictation text. Anything you (or another application) copied in the meantime wins, and the clipboard is left alone.
- `clipboard_restore_s` sets how many seconds after the session ends the helper fires: `30.0` by default — long enough to paste the final chunk, short enough not to linger. `0` never restores: the clipboard keeps the dictation text (the previous behaviour). The snapshot is handed to the helper over a pipe — never in arguments, the environment, a file or the logs.

This is a TOML-only knob (no settings-window control). Per-run override: `DICTATE_CLIPBOARD_RESTORE_S`. See [privacy](privacy-clipboard-fallback.md) for the full disclosure.
