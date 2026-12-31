---
lang: en
title: "History and feedback"
parent: Configuration
nav_order: 3
---

# History and feedback

What dictation keeps and what it says back — the transcript history and the spoken readback.

{% include page-outline.md %}

## Transcript history

On by default. When `transcript_history` is on, the final text of every completed dictation session is appended to a SQLite database you own — `$XDG_DATA_HOME/type-as-you-speak/history.db` (file `0600`, directory `0700`) — with a timestamp and the text only: never audio, never which application received it. A pre-migration plain JSONL file (`history.jsonl`) is imported once on first access; the database is the store. It is a single owner-only file you can inspect with any SQLite tool or delete yourself; nothing leaves the machine, the feature is purely local, and strict offline mode is unaffected. See [privacy](privacy.md#transcript-history-opt-in) for the full disclosure.

`history_retention` sets how long entries are kept before they are deleted automatically: `"off"` (keep everything — the default), `"7d"` or `"30d"`. Purging happens the next time the history is read or written — opening the History tab, saving a new entry — never on a timer and never from a background process. An unknown value keeps everything, the same safe direction as the rest of the config. The settings window exposes both in **History**; the entry list there deletes single entries or everything. Per-run overrides: `DICTATE_TRANSCRIPT_HISTORY`, `DICTATE_HISTORY_RETENTION`.

**Map…** (beside **Delete all entries**) opens a read-only word cloud of what you talk about in its own window: recurring words packed edge-to-edge — the more often you mention a topic, the larger it is drawn — in a mixed palette, the dense word-cloud shape rather than a graph (no circle, no links). It is a lexical map, not a semantic one: no model, no network, no understanding of meaning, just your recurring words (house normalisation, common function words and contractions filtered out). It considers the newest 200 entries and shows up to 40 topics (the caption says what is shown), reads the same store through the same reader — retention and purge-on-access apply — and never writes to it: the map is a projection, not a second store, and nothing about the entries is logged. A topic must recur in at least two entries, so a one-off mention never becomes a topic.

## Speech readback

Off by default. When `speech_readback` is on, the **last segment delivered** to your app is read back aloud after dictation ends — a spoken confirmation of what was just captured, not the whole transcript. A session you cancelled, one that overran, or one that delivered nothing never speaks, and a voice command (delivered as key events, no text) never speaks either.

The route is the desktop's speech-dispatcher stack — `spd-say` in pipe mode, the same local stack screen readers use — so no new dependency is added, and a machine without the tool simply does not speak (a startup warning names the key). The privacy contract is the text hook's, applied to a fixed local tool: the text rides the child's **stdin** only — never in arguments, never as an environment variable, never in a file — and the child is detached and fire-and-forget, so the session never lingers on synthesis. The readback fires **after the duck is restored**, so it plays at your normal volume and never fights the background-audio duck. Logs carry character counts only.

Strict offline does not refuse this feature — the deliberate deviation from the text hook (the #441 decision): the hook runs arbitrary user code whose network behaviour is unverifiable, while the readback runs a fixed local toolchain whose network sockets the inherited process guard denies, leaving local speech-dispatcher IPC. This is a TOML-only knob (no settings-window control in this first release). Per-run override: `DICTATE_SPEECH_READBACK`. See [privacy](privacy.md#speech-readback) for the full disclosure.
