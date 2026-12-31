---
lang: en
title: "Settings window"
parent: Using dictation
nav_order: 1
---

# Settings window

The settings pages live in the Monitor window — one window, one navigation level. Open them with either:

```sh
tays monitor    # the window, on the Live tab
tays gui        # alias: the same window, opened on the settings pages
```


![The settings window on the Model & device tab — engine radios with their vendor marks, language, model size and download state, the device chip row, input device, CPU threads and strict offline dictation — under the shared status bar and above the global action row](assets/settings-window.png)

Published packages and the default source installer include the settings UI. For a pipx/pip installation, include the GUI extra as shown in [Install from source](install-source.md#alternative-pipx-or-pip).

{% include page-outline.md %}

## The tabs

Above the settings sits the shared status bar. It names the model and the exact runtime device — e.g. "● Listening - small.en on NVIDIA GeForce RTX 5090 (CUDA)" — carries the save state beside it (#1035), and adds a tail only on a genuine disagreement with the saved config: the privacy tail when the running policy differs ("privacy setting changed; stop and restart to apply"), or "(configured: … - applies to the next session)" when the configured device is not what the session runs on. "auto" always resolves to the running device, so it never counts as drift. 

Start/Stop rides the global bottom row below every tab (#991, reversing #682's Live-tab placement — the control is reachable wherever the user is, the first-run journey included); the row's left group is the tab's context — the settings pages' Reset and Open config here, the Live tab's Copy/Clear/Pin there (the save state rides the shared status bar above, #1035) — and its always-present right zone carries Show Pill, then Start/Stop rightmost (#993). 

#1031 unbusies the row: Cancel left it — discarding a session (pending audio and held text, nothing typed, where Stop finalises it) stays on the pill's row and `tays cancel`.

Every config option sits on one flat tab strip — no tabs within tabs:

- **History** — the transcript history, on by default:
  - the toggle that keeps each session's final text in a SQLite database you own (never audio, nothing leaves the machine), the retention choice (keep everything / 7 days / 30 days) and the entry list — listed newest first, each row in three columns: the entry's text clamped to two lines, the day (Today, Yesterday or the date), and the row's two controls, set apart by a padding and a fine rule; hovering a row shows the entry's full text and stamp in the Help panel.
  - A filter above the list searches the whole store, not just the current page, and ‹ › page controls appear beneath it when the results span more than one page.
  - The row controls copy (◇) or delete (✕) any entry, or **Delete all entries** (disabled while the store is empty); **Map…** opens a read-only word cloud of your recurring topics.
  - The list and its controls act on the store immediately; the toggle and the retention save on their own like every other setting.
- **Model & device** — the engine radios, the Tools row (one-click install of the shared torch chain), the model size with the two-step **Download** / **Verify** buttons (Verify greyed until the files complete, Download greyed with a done tick after), the device radios, and the input-device picker.
- **System** —
  - **Desktop** (the system tray icon, the appearance — Dictation Default, the designed look that follows the desktop, or a theme: Light and Dark listed first and the rest alphabetically, each theme entry showing a small colour swatch of its own palette (the default entry follows the desktop and shows the same colour swatch built from the palette it resolves to); selecting an entry applies it right away and the change saves on its own — and the dictation key; on KDE only, **Keep the window above others** (#1029) — there the Monitor's Pin-on-top button is hidden, and checking this records the choice and streams the desktop-side steps into the Help panel (the title-bar menu item, or a persistent window rule); unlike the engine settings it never waits for the next session)
  - Background audio ducking below it
  - **Typing input** — the first-run requirements report: on first show it checks the typing stack and the other requirements the first dictation needs (the same report `tays setup` prints), names what is missing with each requirement's remedy, and when the typing stack is incomplete offers **Fix input stack…** — its approval dialog shows every command before it runs and applies only what you approve; declining leaves the system exactly as it was, with dictation on its clipboard fallback
  - **Diagnostics** — the "Write diagnostic logs" master switch and the **Submit bug report** button, which saves your diagnostics and opens GitHub's bug report form prefilled with your environment — you describe the problem and paste your diagnostics there, and the finish steps that follow — the paste is the one step you must do by hand — rise as a highlighted callout, so they cannot be lost in the page.
- **Corrections** —
  - the cleanup model's download row at the top of the tab (model name and cache status, **Download**, and an enable checkbox that stays greyed out while the session-end pass is temporarily disabled — a future release may bring the pass back; the download never checks the box itself; saving writes `cleanup_model`). When the model cache cannot be located — a profile shipped without the download chain — the row degrades honestly: it names the cache status unavailable and **Download** stays disabled.
  - Then Hotwords, Hallucination tails, the text-cleanup pass (fillers list + extra self-correction rules) and the substitutions list (`from => to`, one per line), same treatment.
  - Each list has **one editor** (the words/phrases that are actually in effect — inline and file combined, one per line) and **one file entry** (where the list is kept; it comes pre-filled with the natural home next to your settings, and saving creates the file if it doesn't exist yet). A save writes the list to exactly one place — the file when a path is set (the inline copy is cleared so the list isn't in two places), or the settings when no path.
  - The cleanup rules and the substitutions are one per line — a comma inside a phrase is content, not a separator.
  - Voice commands also live on this tab: the matcher toggle (off by default — opt-in) and the commands-file entry; user commands live in the file only, there is no inline editor. See [configuration](text-processing.md#voice-commands).
- **Typing/Stability** — Typing & pacing, When dictation ends (replace the typed text with the final version; copy the final text to the clipboard), Decode stability.
- **About** — the product name, the app version, a table of every `tays` command and what it does — hover or select a row to read the command's full reference, parameters included — its license (AGPL-3.0-only), and links that open in your browser, each carrying its mark: the repository, the issue tracker, and a donation row (GitHub Sponsors and Ko-fi) — hover a link to read what it is in the Help panel, led by its mark, and hover any of the page's text rows (the version, the install disclosure, the description, the license, the maintainer) to read what it means the same way. No config, no network of its own.

## What each setting does

- **Engine**
  - selects Whisper (default), [Granite Speech](engines-and-devices.md#granite-speech), [Parakeet](engines-and-devices.md#parakeet) or [Cohere Transcribe](engines-and-devices.md#cohere-transcribe).
  - Each engine owns one row, with a short trade-off line beside its name (what it costs, what it gives) and the vendor's logo next to it — OpenAI for Whisper, Cohere, IBM for Granite Speech, NVIDIA for Parakeet. The dedicated engines grey out every control they cannot honour — one applicability registry ([configuration](engines-and-devices.md#engine), per-engine session defaults) decides which — and the re-transcription cadence shows the selected engine's default until you set it yourself.
  - Granite and Parakeet show their supported size as text, and Cohere shows a size slider instead. Use **Install system tools** to add their optional dependencies — one shared chain serves all three.
  - The progress area shows recognised package names and sizes. If installation fails, you can copy the command to retry.
- **Language** is the active engine’s matrix, and each engine keeps its own choice. Whisper gets every code: English and Auto-detect use English-only variants where available, other languages use multilingual variants. Cohere offers Auto-detect (its default) plus the 14 codes its API accepts — passing a code also sidesteps auto-detect being least accurate on very short clips. Granite and Parakeet accept no language hint at all, so their row shows only Auto-detect, greyed.
- **Model size** selects a Whisper model from tiny through large-v3; Cohere has its own slider between the 450M nano and the 2B weight. The line under the slider names the current selection, its download size and whether it is cached locally. Settings shows custom names separately — the row wears the callout treatment and says Download uses the name as-is, so a typo is visible before the failed download. Use `tays models --engine <name>` for the terminal list.
- **Download** uses the selection on screen, even before saving. Progress counts files, so one large weight file may take most of the time. See [model download results](install-first-run.md#download-a-model) for verification and repair.
- **Device** is a radio choice (Auto / GPU-CUDA / GPU-ROCm(AMD) / CPU) — each vendor option is enabled only when the _installed CTranslate2 build_ can actually use that GPU (hardware presence alone isn't enough: an AMD iGPU with the CUDA build stays greyed out, with the reason in the tooltip). AMD ROCm needs CTranslate2's ROCm wheel (the standard pip install is CUDA/CPU only).
- **Input device** picks which capture source dictation listens to: "default" follows the audio server's default source, or choose a named source — the same list `tays devices` prints, enumerated in the background so the window never blocks on the audio server. The choice survives a restart; a name the audio server no longer knows stays visible (the next session start warns about it and falls back to the default). See [configuration](engines-and-devices.md#input-device).
- **Background audio** — Choose the reduced volume (0 mutes) and fade time. The app leaves muted outputs alone and skips fades above 150% volume. It saves the original output name, volume or mute action and process ID in a private `duck.json` file. Switching outputs leaves the new device untouched. If restoration fails, the app keeps the file and retries on the next start. A successful restore removes it.

## The Help panel

Hover any field, button or label (or **Tab** to the field) and the **Help** panel explains what it does in plain English — the panel is the help surface, so hover shows no duplicate tooltip, and a registered control carries none: the coverage is complete, from the shared bar's session buttons to the settings row's own, and CI pins it so a new control cannot ship unregistered. 

An engine's tip leads with its vendor's logo, a "by ⟨vendor⟩" line and the model weights' licence; a link's tip leads with the link's mark the same way — the [licensing guide](licensing.md) carries the full terms; the marks are decorative identifiers and imply no endorsement. The **Help** button — at the end of the shared status line — opens and shuts the panel: it appears beside the tabs (below the status line, above the action row), resizable by dragging its edge, word-wrapped (long tips are never cropped), and it keeps updating while shut, so opening it always shows what the cursor is on. 

A **✕** in the panel's corner shuts it too; **F1** toggles it from the keyboard as well — F1 is never part of dictated text, so the dictation can't re-trigger it. Its open/shut state and width are remembered. While the first-run journey is active the panel carries its step guide instead — "Step 1 of 3 — Get your model", advancing as each step completes; the corner **✕** ends the guide as well as shutting the panel, and the hover stream takes over again ([first run and models](install-first-run.md)).

## Saving

Settings saves itself — there is no Save button to press (#1026). A field edit settles after a short pause (about a second), validates, and writes: your `config.toml` preserving its comments, and the hotwords / tails / cleanup files when their contents were edited. 

The shared status bar names the state (#1035) — "All changes saved" while everything is on disk, "Unsaved changes" while a settle is running, "Not saved" when a write is gated (a corrections file that cannot be read, for example — fix the path and the next change saves). The settled state gets a lifetime (#1049): "All changes saved" appears for a few seconds and then fades out gradually, while the pending and failed states stay visible — they are the signals the bar exists to carry. An edit that returns to its saved value before the pause writes nothing.

The window also watches `config.toml` itself: an edit made outside the window reloads into the fields when no change of yours is pending; when one is, it is a genuine conflict and the window asks whether to keep your changes (they overwrite the file) or reload from disk (they are discarded). The window's own writes never raise that question.

A `config.toml` that cannot be parsed whole is not a dead end: the window recovers the lines it can read and applies them, and for every setting it could not read a callout rises beside the affected control, saying what the config specifies, what the valid values are and which line the problem is on. 

A value that parses but names nothing the app can honour — an unknown engine or device — rises the same callout instead of falling back in silence. A value that parses but sits outside what its control can represent — a CPU thread count beyond the spinner's range, a theme outside the list, a model size outside the set the engine itself publishes (cohere's two weights, granite's and parakeet's one; a full owner/repo Hub id stays open for all three, and whisper's model name is not in this family, because any faster-whisper Hub name is legitimate and the Download/Verify path surfaces one that does not exist) — rises the same callout beside that control, and saving never writes the control's clamped display value back over the file's value: the callout is the signal, and the value in the file survives until you change it. 

Two more cases rise the same callout from the feed that discovers them, because the file alone cannot answer them: an input device name that is no capture source on this machine rises beside the picker once the source listing lands, naming the sources that exist and the fallback (the session falls back to default); a language code outside the active engine's matrix rises beside the language row, naming the codes that matrix carries — each engine keeps its own language, so one engine's code is never judged by another's matrix. Picking a real source or a code inside the matrix stands the row down — and so does your own edit of any control the callout names: the row re-derives from the choice and stands down the moment the value is representable again. 

Making any change (or saving) backs the broken file up once and then writes over it — the backup keeps the original recoverable by hand. The callouts stand down when the file parses cleanly again.

What stays on the row is **Reset to defaults…** (which backs the current file up first) and **Open config file** (which opens it in your editor). Changes apply to the next session. Both wear the same designed look as the Live row and the pill — one styling language for every raised action control in the window, in both schemes and every state (hover, focus, checked, pressed, disabled); the inline row glyphs keep their flat inline form (#992).

The config file itself — paths, engines and per-run overrides — is documented in [Configuration](configuration.md).