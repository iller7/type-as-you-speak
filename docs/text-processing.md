---
lang: en
title: "Text processing"
parent: Configuration
nav_order: 1
---

# Text processing

How a committed segment is tidied, rewritten and delivered — cleanup, replacements, voice commands, the text hook, end-of-session replace and copy, and the clipboard fallback.

{% include page-outline.md %}

## Text cleanup

`cleanup_text` turns on an optional local pass that tidies recognized text before it is typed. Spoken fillers (`cleanup_fillers`, default "um", "uh", "erm") are dropped, and unambiguous self-corrections are resolved: "the red one — I mean the blue one" keeps the blue one, and "never mind ..." drops the retraction. A restart marked by a comma ("never mind, let's do Y instead") is kept — when in doubt, both halves survive. The pass is rules only: no model, no network, and it works with every engine. It is on by default: spoken fillers (`cleanup_fillers`, default "um", "uh", "erm") and unambiguous self-corrections are tidied before typing unless you turn the pass off.

Extra rules live in `cleanup_rules` (inline) and `cleanup_rules_file`, one per line: `drop-after: <phrase>` drops the phrase and everything after it, `keep-after: <phrase>` keeps only what follows it. For example, `drop-after: the bold` turns "let's go the bold part" into "let's go", and `keep-after: I mean` turns "the red one, I mean the blue" into "the blue". Lines starting with `#` and blank lines are ignored; malformed lines are skipped with a count, never their content. Filler matching is word-boundary based, so "uh-oh" and "dumb" are safe. The built-in corrections are English; the filler list is yours to edit for any language. Both act per committed segment. The defaults ship worked sample lines (`drop-after: oops`, `keep-after: I mean`, `keep-after: no wait`) — active values that apply while cleanup is on; edit or clear them to suit.

The settings window exposes the same options in **Corrections**. Per-run overrides: `DICTATE_CLEANUP`, `DICTATE_CLEANUP_FILLERS`, `DICTATE_CLEANUP_RULES` (and the `_FILE` variants). The rules override carries the file's lines-only format — one rule per line, entries separated by newlines — so a phrase containing a comma survives whole; the fillers override stays a comma-separated list. Cleanup changes nothing about logging: the session log stays char-counts-only, and a segment cleanup empties completely is logged as a fact only.

### Cleanup model (session end)

**Descoped.** The cleanup-model pass is out of the project's scope — the decision is recorded in the project's issue tracker. Validation confirmed the blocker: the rewrite depends on the target app exposing its text through the accessibility bus, and on a default desktop the pass cannot deliver into the field you typed in. The `cleanup_model` setting and the `DICTATE_CLEANUP_MODEL` override are ignored, and the Settings window hides the row entirely. The implementation stays in the codebase.

The pass is an optional second stage: at the end of a session, a small local model rewrites the committed transcript one last time — grammar, punctuation, capitalisation, never content — and the replace-at-end swap delivers the rewritten text. Live typing is untouched: the pass runs after the last commit. The model is not bundled; it would be fetched once — with `tays download --cleanup`. When the project hosts a pre-converted copy of the model on the Hub, the download takes it directly and skips the conversion; otherwise — and whenever the hosted copy is not available — it fetches the source weights (about 1 GB) and converts them one time to the local inference format, which needs the torch toolchain. Either way a short calibration run validates the model on this machine before it is used. The conversion recipe and the hosted artifact's contents are documented in [Distribution](distribution.md#cleanup-model-artifact). Inference is entirely local and runs inside the restricted dictation process; the session log carries char counts and rejection categories, never transcript content. English only for now.

The pass is conservative by design and its output is gated: a rewrite is adopted only when it passes validation (length sanity, no model meta-commentary, no repeated phrases) — anything else keeps the finalised transcript untouched. The underlying model can still drop or change a fact in rare cases; where exactness matters, treat the dictation as a draft.

## Replacements

Where hotwords steer recognition — transcribe a term correctly — `replacements` fixes the text after the fact: every occurrence of a phrase is written the way you prefer (spellings, preferred wordings, jargon, names). The table is purely local and engine-agnostic (like cleanup, it acts on committed text), and an empty table is off — there is no separate toggle. Each entry is one `from => to` substitution: in the inline list `replacements` or in `replacements_file`, the first `=>` splits, `#` comments and blank lines are ignored, and malformed lines are skipped with a count, never their content. For example, `teh => the` turns "I saw teh cat" into "I saw the cat". An empty right-hand side removes the phrase.

Matching is conservative: case-insensitive (dictated casing is unreliable), word-boundary based — the same pattern as the fillers, so "doc" never matches "doctor" — and the longest source applies first. A substitution's output is never re-substituted: a target containing another rule's source ("Node.js" holding "js") stays as written. The settings window exposes the same options in **Corrections**.

The full text pipeline, in order: guards (hyphen re-joining, capitalisation, hallucination tails) → cleanup rules → replacements → voice commands → text hook → commit. Per-run overrides: `DICTATE_REPLACEMENTS`, `DICTATE_REPLACEMENTS_FILE`. The substitutions override carries the file's lines-only format — one substitution per line, entries separated by newlines — so a phrase containing a comma survives whole. Replacements change nothing about logging: the session log stays char-counts-only, and a segment replacements empties completely is logged as a fact only.

## Voice commands

Some utterances are not dictation — they are editing commands. Say "paste" or "undo that" as a whole utterance and the app sends the matching keystrokes through the same injection backend instead of typing the words. The built-in table covers the everyday commands: new paragraph, new line, select all, copy that, cut that, paste, undo that, redo that, delete that, delete word, bold that, italic that, go to start, go to end.

Matching is whole-utterance by design (the #430 decision): the recognised segment must equal a command phrase exactly — after normalising case, punctuation and whitespace — so a phrase embedded in a sentence never fires: "I said delete that file" stays dictation, as does "please paste this into the doc". The feature is opt-in: `voice_commands` is false by default — the #430 slice shipped enabled in v0.12.0 and v0.13.0, but desktop QA found the exact-phrase matching fiddly, so the toggle is how you turn it on. Commands act on committed text after cleanup and replacements and before injection — engine-agnostic like the rest of the corrections.

Your own commands live in `voice_commands_file`: one `phrase => key combo` per line. Lines starting with `#` and blank lines are skipped; a `#` elsewhere in the line stays part of the phrase. `+` joins a modifier and the key ("ctrl+shift+v"), `,` separates several combos sent in order. Entries add to the built-in table or override a built-in of the same phrase. Malformed lines are skipped with a count, never their content. The built-in vocabulary is fixed; the toggle switches the whole feature on or off.

Matching is purely local: no speech, no dictated text and no command content leaves the process, and strict offline mode is unaffected. A command commits no text: it never reaches the model as a decode prompt, never appears in the capture panel, and the session log carries counts only ("voice command (+4 key events)"), never the phrase. If the keystrokes cannot be delivered, the session keeps the audio and retries — the phrase is never typed as text as a fallback.

The settings window exposes the toggle and the file entry under **Corrections**. Per-run overrides: `DICTATE_VOICE_COMMANDS`, `DICTATE_VOICE_COMMANDS_FILE`.

## Text hook

For everything the built-in corrections cannot express — your own formatting conventions, a glossary pass, an external tool you already trust — there is an opt-in **text hook**: your own executable, set as `text_hook = "/path/to/your/script"`. It is off by default (`text_hook = ""`) and there is no settings-window control in this first release: it is a TOML-only knob, per-run overrides `DICTATE_TEXT_HOOK` and `DICTATE_TEXT_HOOK_TIMEOUT_S`.

The contract is deliberately small. For every committed segment — the final dictation text, after guards, cleanup, replacements and voice-command matching — the app runs your executable as a child process, writes the text to its **stdin** and reads the rewritten text from its **stdout** (one trailing newline is ignored). The path is the only argument; the dictation text itself never travels in arguments, as an environment variable or in a file. Your script's exit code, runtime and output are yours: a timeout, a non-zero exit, an oversized reply (> 64 KiB), undecodable bytes or an empty one all inject the **original** text — a broken hook never costs you the dictation, and the failing segment is never retried: a script that timed out will not succeed on retry, so the next segment simply runs the hook again. The timeout bound is `text_hook_timeout_s` — seconds allowed per committed segment, 30 by default; a value that is not a positive number keeps the default, because the bound never disappears (a hung hook must not block injection). What the child sees: the text on stdin, plus a minimal documented environment allowlist — `PATH`, `HOME`, `LANG`, every `LC_*` locale variable and the hook's own `DICTATE_TEXT_HOOK*` overrides; the rest of the application's environment stays with the application. It is not run through a shell, so no shell profile applies; use absolute paths for anything the script calls itself.

Two safety rails apply. The path is validated at configuration time: it must exist and carry the executable bit, or `tays` warns at session start (the warning names the key, never the path — paths can be private). And **strict offline mode refuses the hook** (the #456 decision): a user script's network behaviour is unverifiable, so under strict offline the hook is never run and the original text is typed. Turning strict offline off is your explicit choice — the app itself ships no cloud service either way.

The hook sees your dictation text: that is the point, and it is why the disclosure matters. It runs outside the dictation process, as a short-lived child — the same shape as the clipboard-restore helper — and the spawn gate fails closed: under strict mode the guard is already installed and the hook is refused before it can spawn. Nothing is logged but facts: exception types, exit codes and counts — never the dictated text, the script's output or the configured path. See [privacy](privacy.md#user-text-hook) for the full disclosure.

## Replace at end

Words are typed as you speak. When dictation ends, the app can silently replace the dictated text with the final version — the one with punctuation and clean-up applied. No window opens and no extra step is added: the replacement happens where your cursor is, and text that was already in the document is never touched — only the span this session typed.

The app records exactly what it typed and compares it with the final transcript. When the two match — the common case — nothing happens. When they differ, it selects the recorded span, reads the field back, and types the final text only if the selection landed where expected; a read-back after typing confirms the result. If the check cannot run — the field is not readable, the span is missing or ambiguous, or the target app does not expose its text to the desktop accessibility interface (AT-SPI) — nothing changes and the final text stays in the capture panel with a notification.

The mechanism is a verified selection plus plain keystrokes, over the desktop accessibility interface on a local Unix socket: no network, no clipboard on this path, and the same behaviour on Wayland and X11 — no X11-only tools required. Applications that keep their text private to the accessibility interface keep the typed words as-is. Toggle: `replace_at_end` (on by default), shown in the settings window under **Typing** (When dictation ends). Per-run override: `DICTATE_REPLACE_AT_END`.

## Copy on end

On by default: the final transcript is copied to the clipboard when the session ends — and it stays there: the clipboard-restore helper never rides this path, because you asked for the text. The copy uses the same desktop clipboard tool as the fallback, and the text rides a pipe — never the arguments, the environment, a file or the logs (char counts only). Strict offline mode is unaffected.

This is the answer to the session that placed nothing: when no text box had focus, the typed words had nowhere to go. With `copy_on_end` on, the clipboard carries the final transcript and a failed placement's notification names it. With it off, the pill opens with the transcript instead — the manual show path (#917), so the Monitor's suppression of the automatic pill (#834) cannot swallow it — and the text is reachable from there, never silently nowhere; the session-end notification then names the switch, so the answer shows up at the moment the expectation arises. The fallback is the delivery surface, not the dictation-time pill: it opens on the failed placement alone, and closing it follows the pill's usual close rules.

Shown in the settings window under **Typing** (When dictation ends) — the group named for the moment the behaviour happens. Per-run override: `DICTATE_COPY_ON_END`.

## Clipboard fallback

When ydotool cannot inject into the focused window, the fallback delivers the dictated text on the clipboard instead: each committed chunk is copied and you paste it yourself. The done notification says the text is on the clipboard. Overwriting the clipboard is privacy-relevant — clipboard managers keep a history and other applications can read it — so the fallback preserves the previous clipboard:

- Before the session's first overwrite, the current clipboard is read once and kept in memory — only while a restore is scheduled, and only for the session's duration.
- When the session ends, a short-lived detached helper restores that snapshot — but only while the clipboard still holds the dictation text. Anything you (or another application) copied in the meantime wins, and the clipboard is left alone.
- `clipboard_restore_s` sets how many seconds after the session ends the helper fires: `30.0` by default — long enough to paste the final chunk, short enough not to linger. `0` never restores: the clipboard keeps the dictation text (the previous behaviour). The snapshot is handed to the helper over a pipe — never in arguments, the environment, a file or the logs.

This is a TOML-only knob (no settings-window control). Per-run override: `DICTATE_CLIPBOARD_RESTORE_S`. See [privacy](privacy.md#clipboard-fallback) for the full disclosure.
