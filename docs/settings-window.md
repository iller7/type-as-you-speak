---
lang: en
title: "Settings window"
nav_order: 3
---

# Settings window

The settings pages live in the Monitor window — one window, one navigation level. Open them with either:

```sh
tays monitor    # the window, on the Live tab
tays gui        # alias: the same window, opened on the settings pages
```

If a window is already open, either command brings it forward and switches to the requested tab.

Published packages and the default source installer include the settings UI. For a pipx/pip installation, include the GUI extra as shown in [Install from source](install-source.md#alternative-pipx-or-pip).

{% include page-outline.md %}

## The tabs

Above the settings sits the shared status bar. It names the model and the exact runtime device — e.g. "● Listening - small.en on NVIDIA GeForce RTX 5090 (CUDA)" — and adds a tail only on a genuine disagreement with the saved config: the privacy tail when the running policy differs ("privacy setting changed; stop and restart to apply"), or "(configured: … - applies to the next session)" when the configured device is not what the session runs on. "auto" always resolves to the running device, so it never counts as drift. Start/Stop and Cancel ride the global bottom row below every tab (#991, reversing #682's Live-tab placement — the control is reachable wherever the user is, the first-run journey included); Cancel is enabled only while a session runs; it discards the session (pending audio and held text, nothing typed) where Stop finalises it.

Every config option sits on one flat tab strip — no tabs within tabs:

- **History** — the opt-in transcript history: the toggle that keeps each session's final text in a SQLite database you own (never audio, nothing leaves the machine), the retention choice (keep everything / 7 days / 30 days) and the entry list — listed newest first, each row in three columns: the entry's text clamped to two lines, the day (Today, Yesterday or the date), and the row's two controls, set apart by a padding and a fine rule; hovering a row shows the entry's full text and stamp in the Help panel. A filter above the list searches the whole store, not just the current page, and ‹ › page controls appear beneath it when the results span more than one page. The row controls copy (◇) or delete (✕) any entry, or **Delete all entries** (disabled while the store is empty). The list and its controls act on the store immediately; the toggle and the retention go through **Save** like every other setting.
- **Model & device** — the engine radios, the Tools row (one-click install of the shared torch chain), the model size + **Download** button, the device radios, and the input-device picker.
- **System** — **Desktop** (the system tray icon, the appearance — follow the system or pick a theme, listed Light and Dark first and the rest alphabetically, each theme entry showing a small colour swatch of its own palette (the System entry follows the desktop and shows none); selecting an entry applies it right away and **Save** persists it — and the dictation key; unlike the engine settings it never waits for the next session), and Background audio ducking below it, then **Diagnostics** — the "Write diagnostic logs" master switch and the **Submit bug report** button, which saves your diagnostics and opens GitHub's bug report form prefilled with your environment — you describe the problem and paste your diagnostics there.
- **Corrections** — the cleanup model's download row at the top of the tab (model name and cache status, **Download**, and an enable checkbox that stays greyed out while the session-end pass is temporarily disabled — a future release may bring the pass back; the download never checks the box itself; Save writes `cleanup_model`). When the model cache cannot be located — a profile shipped without the download chain — the row degrades honestly: it names the cache status unavailable and **Download** stays disabled. Then Hotwords, Hallucination tails, the optional text-cleanup pass (fillers list + extra self-correction rules) and the substitutions list (`from => to`, one per line), same treatment. Each list has **one editor** (the words/phrases that are actually in effect — inline and file combined, one per line) and **one file entry** (where the list is kept; it comes pre-filled with the natural home next to your settings, and saving creates the file if it doesn't exist yet). Save writes the list to exactly one place — the file when a path is set (the inline copy is cleared so the list isn't in two places), or the settings when no path. The cleanup rules and the substitutions are one per line — a comma inside a phrase is content, not a separator. Voice commands also live on this tab: the matcher toggle (off by default — opt-in) and the commands-file entry; user commands live in the file only, there is no inline editor. See [configuration](configuration.md#voice-commands).
- **Typing/Stability** — Typing & pacing, Delivery (replace the typed text with the final version when dictation ends), Decode stability.
- **About** — the product name, the app version, a table of every `tays` command and what it does — hover or select a row to read the command's full reference, parameters included — its license (AGPL-3.0-only), and links that open in your browser, each carrying its mark: the repository, the issue tracker, and a donation row (GitHub Sponsors and Ko-fi) — hover a link to read what it is in the Help panel, led by its mark. No config, no network of its own.

## What each setting does

- **Engine** selects Whisper (default), [Granite Speech](configuration.md#granite-speech), [Parakeet](configuration.md#parakeet) or [Cohere Transcribe](configuration.md#cohere-transcribe). Each engine owns one row, with a short trade-off line beside its name (what it costs, what it gives) and the vendor's logo next to it — OpenAI for Whisper, Cohere, IBM for Granite Speech, NVIDIA for Parakeet. The dedicated engines grey out every control they cannot honour — one applicability registry ([configuration](configuration.md#engine), per-engine session defaults) decides which — and the re-transcription cadence shows the selected engine's default until you set it yourself. Granite and Parakeet show their supported size as text, and Cohere shows a size slider instead. Use **Install system tools** to add their optional dependencies — one shared chain serves all three. The progress area shows recognised package names and sizes. If installation fails, you can copy the command to retry.
- **Language** is the active engine’s matrix, and each engine keeps its own choice. Whisper gets every code: English and Auto-detect use English-only variants where available, other languages use multilingual variants. Cohere offers Auto-detect (its default) plus the 14 codes its API accepts — passing a code also sidesteps auto-detect being least accurate on very short clips. Granite and Parakeet accept no language hint at all, so their row shows only Auto-detect, greyed.
- **Model size** selects a Whisper model from tiny through large-v3; Cohere has its own slider between the 450M nano and the 2B weight. The line under the slider names the current selection, its download size and whether it is cached locally. Settings shows custom names separately. Use `tays models --engine <name>` for the terminal list.
- **Download** uses the selection on screen, even before saving. Progress counts files, so one large weight file may take most of the time. See [model download results](install-first-run.md#download-a-model) for verification and repair.
- **Device** is a radio choice (Auto / GPU-CUDA / GPU-ROCm(AMD) / CPU) — each vendor option is enabled only when the _installed CTranslate2 build_ can actually use that GPU (hardware presence alone isn't enough: an AMD iGPU with the CUDA build stays greyed out, with the reason in the tooltip). AMD ROCm needs CTranslate2's ROCm wheel (the standard pip install is CUDA/CPU only).
- **Input device** picks which capture source dictation listens to: "default" follows the audio server's default source, or choose a named source — the same list `tays devices` prints, enumerated in the background so the window never blocks on the audio server. The choice survives a restart; a name the audio server no longer knows stays visible (the next session start warns about it and falls back to the default). See [configuration](configuration.md#input-device).
- **Background audio** — Choose the reduced volume (0 mutes) and fade time. The app leaves muted outputs alone and skips fades above 150% volume. It saves the original output name, volume or mute action and process ID in a private `duck.json` file. Switching outputs leaves the new device untouched. If restoration fails, the app keeps the file and retries on the next start. A successful restore removes it.

## The Help panel

Hover any field or its label (or **Tab** to the field) and the **Help** panel explains what it does in plain English — the panel is the help surface, so hover shows no duplicate tooltip. An engine's tip leads with its vendor's logo, a "by ⟨vendor⟩" line and the model weights' licence; a link's tip leads with the link's mark the same way — the [licensing guide](licensing.md) carries the full terms; the marks are decorative identifiers and imply no endorsement. The **Help** button — at the end of the shared status line — opens and shuts the panel: it appears beside the tabs (below the status line, above the action row), resizable by dragging its edge, word-wrapped (long tips are never cropped), and it keeps updating while shut, so opening it always shows what the cursor is on. A **✕** in the panel's corner shuts it too; **F1** toggles it from the keyboard as well — F1 is never part of dictated text, so the dictation can't re-trigger it. Its open/shut state and width are remembered.

## Saving

**Save** writes your `config.toml` preserving its comments, and writes the hotwords / tails / cleanup files when their contents were edited; **Revert** reloads; **Open config file** opens it in your editor. Changes apply to the next session.

The config file itself — paths, engines and per-run overrides — is documented in [Configuration](configuration.md).