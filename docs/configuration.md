---
lang: en
title: "Configuration"
nav_order: 5
---

# Configuration

Choose model, device and privacy preferences in the settings window or configuration file. Changes apply to the next session.

{% include page-outline.md %}

## Edit settings

Every key is optional. Use the settings window or download the sample from the [generated reference](reference.md#configuration-defaults). If you are working from a source checkout, copy its sample:

```bash
mkdir -p ~/.config/type-as-you-speak
cp config/default.toml ~/.config/type-as-you-speak/config.toml
```

Use the settings window for model, device, language and privacy options. Set `strict_offline = true` to require local dictation and download models separately. For terminology and proper nouns, use `hotwords` or a hotwords file (whisper engine only — the other engines have no prompt API to inject them into).

Unknown keys in `config.toml` are ignored — dictation keeps running on the defaults — but they no longer pass silently: `tays status`, `tays doctor` and the start of a session each list what was ignored, what has the wrong type and what a `DICTATE_*` override could not convert. Warnings name keys and positions only, never values, so they stay safe to read and share. The corrections files get the same treatment: `tays status` and `tays doctor` report each file's malformed-line count — counts only, never line content. `tays doctor` is the full read-only report — desktop, input tools, strict-offline guard, capture sources, model cache, GPU fallback ladder, recorded keybind and these warnings — and `tays doctor --json` gives the same to scripts. See [troubleshooting](troubleshooting.md).

Changing the Whisper language selects the matching model for a standard slider position: Auto-detect — the default — and every language but English pick the multilingual twin, an explicit English picks the English-only variant. A custom model stays selected until you move the slider. Whisper's `language` and Cohere's `cohere_language` are separate knobs: switching engines never carries one engine's choice into the other, and Granite and Parakeet detect the language themselves and accept no hint.

In **Corrections**, use UTF-8 text files with one entry per line. Settings combines inline entries with file entries, ignores comments starting with `#` and keeps the first spelling of each entry. For the cleanup rules and substitutions lists a phrase may contain `#` — only a line starting with `#` is a comment there. The hotwords, tails and fillers lists instead cut an entry at the first `#` anywhere in the line, so keep `#` out of those lists. Commas and semicolons separate entries and cannot appear inside one. The editor splits the hotwords box on them, and a hotwords file entry containing a comma is fragmented the same way, because the engine prompt joins entries with commas. A corrections file the product creates arrives pre-populated with a worked format sample: the commented header plus starter lines to edit or clear, so the boxes show real entries from the first run and the format is visible before you type. `tays setup` seeds every corrections file — the path your config names, or the file's natural home next to `config.toml` when it names none — creating an absent file from the sample and refilling a 0-byte leftover (an empty file carries nothing of yours, so seeding it destroys nothing); a file with content is never rewritten. A save in Settings likewise creates a missing file from the sample. A save carrying your own entries writes those entries; the sample only fills a file that would otherwise be created empty. Cancelling **Browse** leaves the current path in place. **Open in editor** accepts paths starting with `~/`.

If Settings cannot read a corrections file, the auto-save is gated to protect the original entries: the row's label says **Not saved** and nothing is written. Check the path, permissions and encoding — the next change saves once the file reads. Dictation can still use the inline entries when a file is unreadable.

Choose different files for hotwords, tails and the configuration. Settings checks all three before writing. If a write fails, it tries to restore the original bytes and remove new files. The row's label stays honest — **Unsaved changes** — and the status line names the problem; fix it and the next change retries. Your edits stay in the window.

If Settings asks you to verify a file, check it before saving again. The dialog lists any recovery copies you need. These hidden `.bak` files sit beside `config.toml` and can contain private entries. Restore the affected file from its copy if necessary, verify it, then remove the copy.

![Settings window showing model, language, device and strict offline controls](assets/settings-window.png)

Actual settings window with the default configuration, rendered on a Linux offscreen test display. Desktop integration and GPU operation were not exercised.

The [generated reference](reference.md#configuration-defaults) lists every option and its shipped default. Download the complete sample there instead of maintaining a second copy of the defaults in this guide. The same reference lists every `DICTATE_*` environment variable and the config option it overrides for a single run ([Environment variable overrides](reference.md#environment-variable-overrides)).

Diagnostic overrides, for testing only and never part of a config: `DICTATE_DRY_RUN` runs the pipeline without typing, `DICTATE_WAV` replaces the microphone with a WAV file, and `DICTATE_REALTIME` paces that file playback at chunk rate. They have no config-file equivalent.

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

## Transcript history

On by default. When `transcript_history` is on, the final text of every completed dictation session is appended to a SQLite database you own — `$XDG_DATA_HOME/type-as-you-speak/history.db` (file `0600`, directory `0700`) — with a timestamp and the text only: never audio, never which application received it. A pre-migration plain JSONL file (`history.jsonl`) is imported once on first access; the database is the store. It is a single owner-only file you can inspect with any SQLite tool or delete yourself; nothing leaves the machine, the feature is purely local, and strict offline mode is unaffected. See [privacy](privacy.md#transcript-history-opt-in) for the full disclosure.

`history_retention` sets how long entries are kept before they are deleted automatically: `"off"` (keep everything — the default), `"7d"` or `"30d"`. Purging happens the next time the history is read or written — opening the History tab, saving a new entry — never on a timer and never from a background process. An unknown value keeps everything, the same safe direction as the rest of the config. The settings window exposes both in **History**; the entry list there deletes single entries or everything. Per-run overrides: `DICTATE_TRANSCRIPT_HISTORY`, `DICTATE_HISTORY_RETENTION`.

**Map…** (beside **Delete all entries**) opens a read-only word cloud of what you talk about in its own window: recurring words packed edge-to-edge — the more often you mention a topic, the larger it is drawn — in a mixed palette, the dense word-cloud shape rather than a graph (no circle, no links). It is a lexical map, not a semantic one: no model, no network, no understanding of meaning, just your recurring words (house normalisation, common function words and contractions filtered out). It considers the newest 200 entries and shows up to 40 topics (the caption says what is shown), reads the same store through the same reader — retention and purge-on-access apply — and never writes to it: the map is a projection, not a second store, and nothing about the entries is logged. A topic must recur in at least two entries, so a one-off mention never becomes a topic.

## Speech readback

Off by default. When `speech_readback` is on, the **last segment delivered** to your app is read back aloud after dictation ends — a spoken confirmation of what was just captured, not the whole transcript. A session you cancelled, one that overran, or one that delivered nothing never speaks, and a voice command (delivered as key events, no text) never speaks either.

The route is the desktop's speech-dispatcher stack — `spd-say` in pipe mode, the same local stack screen readers use — so no new dependency is added, and a machine without the tool simply does not speak (a startup warning names the key). The privacy contract is the text hook's, applied to a fixed local tool: the text rides the child's **stdin** only — never in arguments, never as an environment variable, never in a file — and the child is detached and fire-and-forget, so the session never lingers on synthesis. The readback fires **after the duck is restored**, so it plays at your normal volume and never fights the background-audio duck. Logs carry character counts only.

Strict offline does not refuse this feature — the deliberate deviation from the text hook (the #441 decision): the hook runs arbitrary user code whose network behaviour is unverifiable, while the readback runs a fixed local toolchain whose network sockets the inherited process guard denies, leaving local speech-dispatcher IPC. This is a TOML-only knob (no settings-window control in this first release). Per-run override: `DICTATE_SPEECH_READBACK`. See [privacy](privacy.md#speech-readback) for the full disclosure.

## Diagnostic logs

On by default. The product writes one diagnostic line family — the session's `[live]` lines, the system lifecycle lines, the tray/monitor/pill children's stamped output, Qt's category messages and the model download's outcome lines — into the bounded log files under the state directory (`tays logs` reads them). The content contract is the same in every mode: diagnostics name keys and states, never values — no speech, hotwords, credentials or file contents.

The state directory also holds the session state protocol — `live.json`, `level.json`, `transcript.json` — which is not diagnostics: `transcript.json` carries the current session's committed transcript so the Monitor, the pill and `tays status` can render it. It is owner-only (0600 in the 0700 state dir) and bounded to the most recent session — a new session clears it, and Monitor removes it once it is an hour stale, on access (not secure erasure); the [privacy](privacy.md) disclosure covers the retention. Dictated text reaches those display surfaces by design; it never rides the diagnostic log family this switch governs — the sole exception is the opt-in `log_decoded_text` below.

The **System** tab's **Write diagnostic logs** checkbox (config key `diagnostics`) is the master switch. Off, no diagnostic line is written anywhere: the files stay empty and a problem then leaves no trace to diagnose — that is the trade, not a privacy gain, since the contract above already keeps the logs content-free; the switch trades diagnosability for zero output. Notifications, the pill, the tray and the Monitor window are unaffected. Each process reads the switch at startup: save, then stop/restart dictation (and the tray or monitor) to apply. The diagnostic keys (`debug_head`, `log_decoded_text`) ride the same family — they need this switch on to show anything. Per-run override: `DICTATE_DIAGNOSTICS`.

## Engine

<img src="{{ '/assets/generated/vendor-openai.svg' | relative_url }}" width="20" height="20" alt="OpenAI logo"> Whisper — the default engine — is OpenAI's model.

`engine` selects the recognition engine: `"whisper"` (the default), `"cohere"` (Cohere Transcribe — optional extras, see below), `"granite"` (IBM's Granite Speech) or `"parakeet"` (NVIDIA's Parakeet TDT). An unknown value falls back to `whisper`, and `DICTATE_ENGINE` overrides it per run. Each engine's model is a separate setting: `model_name` for whisper, `granite_model` for granite, `parakeet_model` for parakeet, `cohere_model` for cohere (all in the reference).

**Commit lag.** The sample configuration sets `commit_lag_s` to 1.2 seconds. Settings and the engine apply a 2.5-second minimum for Whisper and Parakeet, a 1.5-second minimum for Cohere and a 0.5-second minimum for Granite. This controls how much recent speech to hold for context. A pause or the end of a session can commit words sooner.

Check `commit_lag_s` in `tays status --json`. While stopped, it shows the effective value for the next session. During dictation it shows the current session’s value, or `null` if unavailable. Changing settings mid-session only affects the next launch.

**Per-engine session defaults.** Each engine carries its own default bundle for the session knobs, applied when you have not set the key yourself — an explicit key in the config (or the per-run environment override) always wins. Note that a config seeded by `tays setup` carries the shared default explicitly (the bundled sample ships the key): on such a file, removing the key is what lets the engine bundle apply. Today Cohere's bundle spaces the re-transcription cadence (`transcribe_every_s`) further apart than the shared default (the #753 measurement): at the shared 0.9-second pace Cohere's re-decodes churn measurably, and the wider spacing is what stabilises its chat-template decoding — the rounds themselves are modest, so this is not a cost trade-off. The values are finalised by measurement. Saving honours the same rule: while the cadence shows the engine default and you have not set the key, saving Settings leaves the key out of the config — a floating default is never written as a choice; choosing a value is what records one. The Settings window likewise greys out any control the selected engine cannot honour — the whisper-only decode knobs, the hotwords row, CPU threads, and the language row for engines that accept no hint — so an enabled control never poses as one that works.

**Boundary overlap.** After a whole commit — forced progress or a pause — the committed region's `overlap_s` tail (default 1.5 seconds) stays decodable, so the next round re-hears the boundary in full: a word truncated at the region edge is recovered there instead of dropped. The re-hearing is gated like every other reading — it commits once it survives a re-decode, and a drifted re-hearing is held, never typed. Wordless engines only (Granite); Whisper, Parakeet and Cohere commit with word timestamps and are unaffected. `0` turns retention off.

### Granite Speech

<img src="{{ '/assets/generated/vendor-ibm.svg' | relative_url }}" width="40" height="15" alt="IBM logo"> Granite Speech is IBM's speech-recognition model.

```toml
engine = "granite"
granite_model = "470m"   # the only release; a full owner/repo id also works
```

Choose **Install system tools** in Settings, then **Verify** to check that the model loads. Whisper needs none of these optional packages.

- **DEB, RPM and system Python installs** run the chain through `uv`. The AUR and Fedora packages depend on `uv`; the deb recommends it — a distribution that does not package it (Ubuntu 24.04 LTS, for instance) installs fine, and the app covers the gap: it resolves `uv` beyond the desktop PATH (e.g. `~/.local/bin`, where pipx puts it), and if `uv` is genuinely missing **Install system tools** prints the exact install command instead of failing. The button installs binary wheels for torch, transformers and torchaudio under `$XDG_DATA_HOME/type-as-you-speak/tools/<python-tag>`. The default is `~/.local/share/type-as-you-speak/tools/` followed by a directory such as `cpython-314`. One tools directory serves Granite, Parakeet and Cohere alike — installs that predate the rename keep using the legacy `granite/` directory, so no re-download. No administrator privileges or system pip changes are needed for the tools.
- **[Source installs](install-source.md#optional-engine-tools) and virtual environments** install the matching extra into the app environment using its pip or, if absent, uv.

After a distro Python upgrade, choose **Install system tools** again for the new Python version. If an interrupted native install leaves tools that fail verification, close the app, move the affected Python tag directory aside and retry. Keep the separate model cache. Avoid `sudo pip` and `--break-system-packages`.

| Device choice | What Settings installs |
| --- | --- |
| CPU | CPU wheels from the PyTorch CPU index, about 1.3 GB in the measured environment |
| GPU-CUDA | GPU-capable torch, about 5.5 GB with dependencies. Press **Install system tools** again after changing from a CPU-only build. |
| Auto | CPU wheels when the PCI scan confirms there is no NVIDIA card. Otherwise it uses the GPU-capable build. |

The supported model is Granite Speech 470m TurboCTC, about 946 MB. If you specify a compatible Hub repository as `granite_model = "owner/repo"`, Settings preserves that ID when saving and uses it for downloads. You can [download it before installing the tools](install-first-run.md#download-a-model). Strict-offline sessions need a cached model. The adapter disables Hub kernels with `USE_HUB_KERNELS` to avoid resolving them online at load time.

Granite detects English, French, German, Spanish, Portuguese, Italian and Japanese and supplies punctuation and capitalisation. The Whisper `language` and `prompt_tail_words` settings have no effect on Granite.

### Parakeet

<img src="{{ '/assets/generated/vendor-nvidia.svg' | relative_url }}" width="20" height="20" alt="NVIDIA logo"> Parakeet is NVIDIA's speech-recognition model.

```toml
engine = "parakeet"
parakeet_model = "0.6b-v3"   # the only release; a full owner/repo id also works
```

The install story is identical to Granite's — same **Install system tools** button, same shared tools directory, same two-step **Download** → **Verify** flow (the two extras carry the same packages). The supported model is Parakeet TDT 0.6B v3, about 2.5 GB; the repository's `.nemo` and `.gguf` files belong to other runtimes and are not downloaded. The weights are [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/) — attribution required, see the [licensing guide](licensing.md). Strict-offline sessions need a cached model, and the adapter disables Hub kernels with `USE_HUB_KERNELS` like Granite's.

Parakeet detects 25 European languages (including English) and supplies native punctuation. It transcribes word timestamps, so dictation commits word by word like Whisper's. The Whisper `language`, `hotwords` and `prompt_tail_words` settings have no effect on it.

### Cohere Transcribe

<img src="{{ '/assets/generated/vendor-cohere.svg' | relative_url }}" width="20" height="20" alt="Cohere logo"> Cohere Transcribe is the model from Cohere.

```toml
engine = "cohere"
cohere_model = "2.0-nano"   # "2.0" is the heavier weight; a full owner/repo id also works
```

The install story is identical to Granite's and Parakeet's — same **Install system tools** button, same shared tools directory, same two-step **Download** → **Verify** flow (the three extras carry the same packages). The two official weights are Cohere Transcribe 2 Nano — about 0.9 GB, 450M parameters, the default — and Cohere Transcribe 2, about 4.3 GB; the repository's `tests/` sample fixtures are not downloaded. The weights are [Apache 2.0](https://www.apache.org/licenses/LICENSE-2.0), see the [licensing guide](licensing.md). Strict-offline sessions need a cached model, and the adapter disables Hub kernels with `USE_HUB_KERNELS` like the other torch-chain engines.

Cohere detects 14 languages (English, French, German, Italian, Spanish, Portuguese, Greek, Dutch, Polish, Mandarin Chinese, Japanese, Korean, Vietnamese and Arabic) and supplies punctuation. It transcribes word timestamps, so dictation commits word by word like Whisper's, and it stays quiet on silence — clips with no speech commit nothing. Audio longer than 35 seconds is split at quiet points and rejoined transparently, word times included. `cohere_language` (default `"auto"`) passes one of those 14 codes to the decode instead of detecting, which also sidesteps auto-detection being least accurate on very short clips (the model card measures the rise on clips under about 3–4 seconds); a code outside the 14 degrades to detection with a log line. The Whisper `language`, `hotwords` and `prompt_tail_words` settings have no effect on it — the model documents no prompt or context API, so the committed-tail prompt is ignored.

### Resident engine

Off by default. With `resident_engine = true`, a separate long-lived holder process keeps the engine's model warm between sessions: it loads the model once — including the throwaway warmup decode — and serves each session's decode requests over a Unix-domain socket in the owner-only state directory. A session that finds the holder warm connects to it instead of loading the model locally; the socket only appears once the load and warmup are done, so a warm connect never waits on a half-loaded model. A cold holder never costs you a session: it loads locally exactly as before and, best-effort, spawns a holder for the next session. A holder that dies mid-session is always surfaced to the session, but what happens to the words in flight is engine-dependent: whisper re-decodes on its in-process CPU fallback, the same path a GPU failure takes; granite, parakeet and cohere recover through the same shape of ladder (#812) — the affected round probes for a respawned holder first, and with none, rebuilds the same engine's model locally on CPU. The rebuild is cache-only: a machine without the cached weights degrades to reporting that nothing was delivered, never claiming success. The ladder runs whether or not the holder feature is on — a plain decode failure recovers the same way — and it is not free: rounds stall for the seconds the model load takes, and the session keeps the CPU model in RAM for its lifetime.

The holder exits after `holder_idle_s` (300 seconds by default) with no open session connection and no request in flight, releasing RAM and VRAM completely — process exit, not merely dropping the model. A running session holds one persistent connection for its lifetime, so the timer can never fire mid-session; the connection drop at session end starts the countdown. A value that is not a positive finite number falls back to the default — the `text_hook_timeout_s` pattern; there is deliberately no "0 means forever" sentinel, because a forgotten holder pinning memory forever is a footgun. `tays stop` does not stop the holder: keeping it warm between sessions is the feature.

The cost is disclosed, never hidden. While warm, the holder keeps the whole model resident, and `tays status` reports whether the feature is on, the holder's pid, its measured RSS from `/proc` (never an estimate) and the idle bound. On GPU the resident weights can contend with other GPU tenants — users who need that VRAM back keep the default (off) or shorten the idle bound. The first session after the holder starts (or after an idle unload) still pays the cold load; the holder removes the load cost from subsequent sessions inside the window.

Linux-only: the feature needs `flock`, `AF_UNIX` and the strict-offline process guard; elsewhere the key is ignored with a warning naming the key, never a value. Every registered engine is a valid holder engine — whisper, granite, parakeet and cohere (maintainer decision 2026-12-28). The holder announces the engine it loaded on each fresh connection, and a session whose engine differs — a per-run `--engine` override, say — loads locally instead: a session never meets another engine's holder, the guarantee the whisper-only v1 gave, now engine-agnostic. The holder is the app's own inference code, so it runs under strict offline: it applies the same irreversible process guard before importing the inference stack, and fails closed — exits without loading a model — if the guard cannot be installed. Audio travels as base64 float32 over the socket; no dictated text, audio or config value is ever logged. Per-run overrides: `DICTATE_RESIDENT_ENGINE`, `DICTATE_HOLDER_IDLE_S`. A change to the engine, the model or the device config takes effect within one idle window: the holder re-checks its fingerprint (which covers every engine's model key) on every new connection and exits on a mismatch, and turning the feature off ends the same way — the holder ages out after the last connection.

## Per-run overrides

Override settings without editing the file:

```bash
DICTATE_DEVICE=cpu DICTATE_MODEL=small.en tays start
DICTATE_CPU_THREADS=4 tays start
DICTATE_INPUT=alsa_input.webcam tays start
```

Precedence: **env var > config file > built-in default**.

## Input device

`input_device` picks the microphone dictation listens to: `"default"` (the built-in) follows the audio server's default capture source, or set it to a source name from `tays devices` (PulseAudio / PipeWire — both, since capture runs through ffmpeg's pulse input). A name the audio server does not list gets one warning at session start and falls back to the default — never silence. `tays devices` lists the sources and marks the current one; the settings window offers the same list as a picker under **Model & device**. `DICTATE_INPUT` overrides the choice for one run. The output of `tays devices` is names only — it never touches audio content.

## GPU vs CPU

- **`device = "auto"`** (default): tries the GPU with the biggest model it can hold, then falls back to CPU. Good default if other apps (e.g. an LLM) are reserving some VRAM. A fallback to CPU arrives as one desktop notification per session naming the classified cause and pointing at `tays doctor` — never a silent switch.
- **`device = "cuda"`**: forces the GPU and fails clearly if none is usable — no silent slow-CPU fallback. When the CUDA runtime is missing the start is refused before the session begins, with the fix hint (see [troubleshooting](troubleshooting.md#gpu-runtime)).
- **`device = "rocm"`**: forces the AMD GPU. Needs a ROCm-enabled CTranslate2 build — the standard pip wheel is CUDA/CPU only; see [troubleshooting](troubleshooting.md#gpu-runtime) and [test evidence](test-evidence.md).
- **`device = "cpu"`**: always CPU (int8). Works on any machine, just slower.

Pick a smaller `model_name` (e.g. `small.en`) to reduce per-round GPU/CPU cost and increase transcription rate, at a small accuracy cost. If accuracy suffers — a first word or phrase-edge word keeps coming out wrong, for example — a bigger model is the usual fix on a GPU; see the [troubleshooting guide](troubleshooting.md#typing-and-recognition).

`tays doctor` states which device a session will use and why; the [troubleshooting guide](troubleshooting.md#gpu-runtime) covers a CPU session on a GPU machine and the consent-gated runtime fix.
