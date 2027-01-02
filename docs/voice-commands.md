---
lang: en
title: "Voice commands"
parent: Text processing
nav_order: 3
---

# Voice commands

Some utterances are not dictation — they are editing commands. Say "paste" or "undo that" as a whole utterance and the app sends the matching keystrokes through the same injection backend instead of typing the words. The built-in table covers the everyday commands: new paragraph, new line, select all, copy that, cut that, paste, undo that, redo that, delete that, delete word, bold that, italic that, go to start, go to end.

Matching is whole-utterance by design (the #430 decision): the recognised segment must equal a command phrase exactly — after normalising case, punctuation and whitespace — so a phrase embedded in a sentence never fires: "I said delete that file" stays dictation, as does "please paste this into the doc". The feature is opt-in: `voice_commands` is false by default — the #430 slice shipped enabled in v0.12.0 and v0.13.0, but desktop QA found the exact-phrase matching fiddly, so the toggle is how you turn it on. Commands act on committed text after cleanup and replacements and before injection — engine-agnostic like the rest of the corrections.

```mermaid
flowchart TD
    U["Recognised utterance"] --> N["Normalise case, punctuation, whitespace"]
    N --> E{"Equals a command phrase?"}
    E -- "no" --> D["Dictation: the words are typed"]
    E -- "yes" --> K["The key combo is sent instead"]
    K --> X{"Keystrokes delivered?"}
    X -- "no" --> R["Keep the audio and retry; the phrase is never typed"]
```

Your own commands live in `voice_commands_file`: one `phrase => key combo` per line. Lines starting with `#` and blank lines are skipped; a `#` elsewhere in the line stays part of the phrase. `+` joins a modifier and the key ("ctrl+shift+v"), `,` separates several combos sent in order. Entries add to the built-in table or override a built-in of the same phrase. Malformed lines are skipped with a count, never their content. The built-in vocabulary is fixed; the toggle switches the whole feature on or off.

Matching is purely local: no speech, no dictated text and no command content leaves the process, and strict offline mode is unaffected. A command commits no text: it never reaches the model as a decode prompt, never appears in the capture panel, and the session log carries counts only ("voice command (+4 key events)"), never the phrase. If the keystrokes cannot be delivered, the session keeps the audio and retries — the phrase is never typed as text as a fallback.

The settings window exposes the toggle and the file entry under **Corrections**. Per-run overrides: `DICTATE_VOICE_COMMANDS`, `DICTATE_VOICE_COMMANDS_FILE`.
