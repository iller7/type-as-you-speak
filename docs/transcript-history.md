---
lang: en
title: "Transcript history"
parent: Privacy and security
nav_order: 2
---

# Transcript history

Dictated text is kept in the local history by default (turn it off in the Settings History tab). When `transcript_history` is on, the final text of each completed dictation session is appended to a SQLite database you own at `$XDG_DATA_HOME/type-as-you-speak/history.db` (file `0600`, directory `0700`): a timestamp and the text, nothing else — never audio, never which application received it, and nothing leaves your machine. A pre-migration plain JSONL file is imported once on first access. The settings History tab lists the entries, deletes single entries or everything, and sets an automatic retention period (off / 7 days / 30 days); purging happens the next time the history is read or written — no timer, no background process. The feature is on by default, purely local, and strict offline mode is unaffected.
