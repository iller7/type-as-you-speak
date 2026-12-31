---
lang: en
title: "Configuration"
nav_order: 5
has_children: true
---

# Configuration

Choose model, device and privacy preferences in the settings window or configuration file. Changes apply to the next session.

{% include page-outline.md %}

## In this section

- [Text processing](text-processing.md) — cleanup, replacements, voice commands, the text hook, and how the session's text is delivered.
- [Engines and devices](engines-and-devices.md) — the recognition engines and their models, the device, the microphone, and the resident engine.
- [History and feedback](history-and-feedback.md) — the transcript history and the spoken readback.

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

## Diagnostic logs

On by default. The product writes one diagnostic line family — the session's `[live]` lines, the system lifecycle lines, the tray/monitor/pill children's stamped output, Qt's category messages and the model download's outcome lines — into the bounded log files under the state directory (`tays logs` reads them). The content contract is the same in every mode: diagnostics name keys and states, never values — no speech, hotwords, credentials or file contents.

The state directory also holds the session state protocol — `live.json`, `level.json`, `transcript.json` — which is not diagnostics: `transcript.json` carries the current session's committed transcript so the Monitor, the pill and `tays status` can render it. It is owner-only (0600 in the 0700 state dir) and bounded to the most recent session — a new session clears it, and Monitor removes it once it is an hour stale, on access (not secure erasure); the [privacy](privacy.md) disclosure covers the retention. Dictated text reaches those display surfaces by design; it never rides the diagnostic log family this switch governs — the sole exception is the opt-in `log_decoded_text` below.

The **System** tab's **Write diagnostic logs** checkbox (config key `diagnostics`) is the master switch. Off, no diagnostic line is written anywhere: the files stay empty and a problem then leaves no trace to diagnose — that is the trade, not a privacy gain, since the contract above already keeps the logs content-free; the switch trades diagnosability for zero output. Notifications, the pill, the tray and the Monitor window are unaffected. Each process reads the switch at startup: save, then stop/restart dictation (and the tray or monitor) to apply. The diagnostic keys (`debug_head`, `log_decoded_text`) ride the same family — they need this switch on to show anything. Per-run override: `DICTATE_DIAGNOSTICS`.

## Per-run overrides

Override settings without editing the file:

```bash
DICTATE_DEVICE=cpu DICTATE_MODEL=small.en tays start
DICTATE_CPU_THREADS=4 tays start
DICTATE_INPUT=alsa_input.webcam tays start
```

Precedence: **env var > config file > built-in default**.
