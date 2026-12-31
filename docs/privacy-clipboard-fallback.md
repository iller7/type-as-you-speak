---
lang: en
title: "Clipboard fallback"
parent: Privacy and security
nav_order: 3
---

# Clipboard fallback

When ydotool is unavailable, dictated text is delivered on the clipboard instead of being typed. The clipboard is a privacy-relevant surface: clipboard managers keep a history of everything that passes through, and other applications can read it. The fallback therefore treats the dictated text as something to put back, not to keep:

- The previous clipboard is read once, before the session's first overwrite, and only while a restore is scheduled (`clipboard_restore_s` > 0). The snapshot lives in the session's memory for the session's duration — never written to disk.
- At session end the snapshot is handed to a short-lived detached restore helper over a pipe — never in arguments, the environment, a file or the logs. Logs carry exception types only, never clipboard content.
- The helper restores the snapshot only while the clipboard still holds the dictation text; anything the user (or another application) copied in the meantime wins. It fires `clipboard_restore_s` seconds (30 by default) after the session ends; `0` disables the restore and the dictation text stays on the clipboard, as before.
- The helper inherits the strict-offline guard and never touches the network. Nothing about this path leaves the machine.
