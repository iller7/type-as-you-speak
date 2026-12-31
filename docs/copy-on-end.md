---
lang: en
title: "Copy on end"
parent: Text processing
nav_order: 6
---

# Copy on end

On by default: the final transcript is copied to the clipboard when the session ends — and it stays there: the clipboard-restore helper never rides this path, because you asked for the text. The copy uses the same desktop clipboard tool as the fallback, and the text rides a pipe — never the arguments, the environment, a file or the logs (char counts only). Strict offline mode is unaffected.

This is the answer to the session that placed nothing: when no text box had focus, the typed words had nowhere to go. With `copy_on_end` on, the clipboard carries the final transcript and a failed placement's notification names it. With it off, the pill opens with the transcript instead — the manual show path (#917), so the Monitor's suppression of the automatic pill (#834) cannot swallow it — and the text is reachable from there, never silently nowhere; the session-end notification then names the switch, so the answer shows up at the moment the expectation arises. The fallback is the delivery surface, not the dictation-time pill: it opens on the failed placement alone, and closing it follows the pill's usual close rules.

Shown in the settings window under **Typing** (When dictation ends) — the group named for the moment the behaviour happens. Per-run override: `DICTATE_COPY_ON_END`.
