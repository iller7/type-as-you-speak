---
lang: en
title: "Saving"
parent: Settings window
nav_order: 4
---

# Saving

Settings saves itself — there is no Save button to press (#1026). A field edit settles after a short pause (about a second), validates, and writes: your `config.toml` preserving its comments, and the hotwords / tails / cleanup files when their contents were edited. 

The shared status bar names the state (#1035) — "All changes saved" while everything is on disk, "Unsaved changes" while a settle is running, "Not saved" when a write is gated (a corrections file that cannot be read, for example — fix the path and the next change saves). The settled state gets a lifetime (#1049): "All changes saved" appears for a few seconds and then fades out gradually, while the pending and failed states stay visible — they are the signals the bar exists to carry. An edit that returns to its saved value before the pause writes nothing.

The window also watches `config.toml` itself: an edit made outside the window reloads into the fields when no change of yours is pending; when one is, it is a genuine conflict and the window asks whether to keep your changes (they overwrite the file) or reload from disk (they are discarded). The window's own writes never raise that question.

A `config.toml` that cannot be parsed whole is not a dead end: the window recovers the lines it can read and applies them, and for every setting it could not read a callout rises beside the affected control, saying what the config specifies, what the valid values are and which line the problem is on. The view follows the row: a callout that rises is scrolled into view, so it is never left off-screen at whatever you scrolled to. 

A value that parses but names nothing the app can honour — an unknown engine or device — rises the same callout instead of falling back in silence. A value that parses but sits outside what its control can represent — a CPU thread count beyond the spinner's range, a theme outside the list, a model size outside the set the engine itself publishes (cohere's two weights, granite's and parakeet's one; a full owner/repo Hub id stays open for all three, and whisper's model name is not in this family, because any faster-whisper Hub name is legitimate and the Download/Verify path surfaces one that does not exist) — rises the same callout beside that control, and saving never writes the control's clamped display value back over the file's value: the callout is the signal, and the value in the file survives until you change it. 

Two more cases rise the same callout from the feed that discovers them, because the file alone cannot answer them: an input device name that is no capture source on this machine rises beside the picker once the source listing lands, naming the sources that exist and the fallback (the session falls back to default); a language code outside the active engine's matrix rises beside the language row, naming the codes that matrix carries — each engine keeps its own language, so one engine's code is never judged by another's matrix. Picking a real source or a code inside the matrix stands the row down — and so does your own edit of any control the callout names: the row re-derives from the choice and stands down the moment the value is representable again. 

Making any change (or saving) backs the broken file up once and then writes over it — the backup keeps the original recoverable by hand. The callouts stand down when the file parses cleanly again.

What stays on the row is **Reset to defaults…** (which backs the current file up first) and **Open config file** (which opens it in your editor). Changes apply to the next session. Both wear the same designed look as the Live row and the pill — one styling language for every raised action control in the window, in both schemes and every state (hover, focus, checked, pressed, disabled); the inline row glyphs keep their flat inline form (#992).

The config file itself — paths, engines and per-run overrides — is documented in [Configuration](configuration.md).
