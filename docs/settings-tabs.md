---
lang: en
title: "The tabs"
parent: Settings window
nav_order: 1
---

# The tabs

Above the settings sits the shared status bar. It names the model and the exact runtime device — e.g. "● Listening - small.en on NVIDIA GeForce RTX 5090 (CUDA)" — carries the save state beside it (#1035), and adds a tail only on a genuine disagreement with the saved config: the privacy tail when the running policy differs ("privacy setting changed; stop and restart to apply"), or "(configured: … - applies to the next session)" when the configured device is not what the session runs on. "auto" always resolves to the running device, so it never counts as drift. 

Start/Stop rides the global bottom row below every tab (#991, reversing #682's Live-tab placement — the control is reachable wherever the user is, the first-run journey included); the row's left group is the tab's context — the settings pages' Reset and Open config here, the Live tab's Copy/Clear/Pin there (the save state rides the shared status bar above, #1035) — and its always-present right zone carries Show Pill, then Start/Stop rightmost (#993). 

#1031 unbusies the row: Cancel left it — discarding a session (pending audio and held text, nothing typed, where Stop finalises it) stays on the pill's row and `tays cancel`.

Every config option sits on one flat tab strip — no tabs within tabs:

- **History** — the transcript history, on by default:
  - the toggle that keeps each session's final text in a SQLite database you own (never audio, nothing leaves the machine), the retention choice (keep everything / 7 days / 30 days) and the entry list — listed newest first, each row in three columns: the entry's text clamped to two lines, the day (Today, Yesterday or the date), and the row's two controls, set apart by a padding and a fine rule; hovering a row shows the entry's full text and stamp in the Help panel.
  - A filter above the list searches the whole store, not just the current page, and ‹ › page controls appear beneath it when the results span more than one page.
  - The row controls copy (◇) or delete (✕) any entry, or **Delete all entries** (disabled while the store is empty); **Map…** opens a read-only word cloud of your recurring topics.
  - The list and its controls act on the store immediately; the toggle and the retention save on their own like every other setting.

  ![The History tab: the keep-history checkbox, the retention selector on Keep everything, and the saved-entries panel with its filter, Map… and Delete all entries buttons — empty before the first dictation](assets/tab-history.png)

- **Model & device** — the engine radios, the Tools row (one-click install of the shared torch chain), the model size with the two-step **Download** / **Verify** buttons (Verify greyed until the files complete, Download greyed with a done tick after), the device radios, and the input-device picker.
- **System** —
  - **Desktop** (the system tray icon, the appearance — System Default, the designed look that follows the desktop, or a theme: Light and Dark listed first and the rest alphabetically, each theme entry showing a small colour swatch of its own palette (the default entry follows the desktop and shows the same colour swatch built from the palette it resolves to; where Qt's colour-scheme reading does not carry the desktop's, the desktop's own portal report decides; a window opened before the portal has answered re-resolves the moment the first answer arrives, so it never stays baked in the wrong scheme); selecting an entry applies it right away — including the flip back to System Default, which re-styles every surface in one emit even on a desktop whose platform read-back sticks — and the change saves on its own — and the dictation key; on KDE only, **Keep the window above others** (#1029) — there the Monitor's Pin-on-top button is hidden, and checking this records the choice and streams the desktop-side steps into the Help panel (the title-bar menu item, or a persistent window rule); unlike the engine settings it never waits for the next session)
  - Background audio ducking below it
  - **Typing input** — the first-run requirements report: on first show it checks the typing stack and the other requirements the first dictation needs (the same report `tays setup` prints), names what is missing with each requirement's remedy, and when the typing stack is incomplete offers **Fix input stack…** — its approval dialog shows every command before it runs and applies only what you approve; declining leaves the system exactly as it was, with dictation on its clipboard fallback
  - **Diagnostics** — the "Write diagnostic logs" master switch and the **Submit bug report** button, which saves your diagnostics and opens GitHub's bug report form prefilled with your environment — you describe the problem and paste your diagnostics there, and the finish steps that follow — the paste is the one step you must do by hand — rise as a highlighted callout, so they cannot be lost in the page.
- **Corrections** —
  - the cleanup model's download row at the top of the tab (model name and cache status, **Download**, and an enable checkbox that stays greyed out while the session-end pass is temporarily disabled — a future release may bring the pass back; the download never checks the box itself; saving writes `cleanup_model`). When the model cache cannot be located — a profile shipped without the download chain — the row degrades honestly: it names the cache status unavailable and **Download** stays disabled.
  - Then Hotwords, Hallucination tails, the text-cleanup pass (fillers list + extra self-correction rules) and the substitutions list (`from => to`, one per line), same treatment.
  - Each list has **one editor** (the words/phrases that are actually in effect — inline and file combined, one per line) and **one file entry** (where the list is kept; it comes pre-filled with the natural home next to your settings, and saving creates the file if it doesn't exist yet). A save writes the list to exactly one place — the file when a path is set (the inline copy is cleared so the list isn't in two places), or the settings when no path.
  - The cleanup rules and the substitutions are one per line — a comma inside a phrase is content, not a separator.
  - Voice commands also live on this tab: the matcher toggle (off by default — opt-in) and the commands-file entry; user commands live in the file only, there is no inline editor. See [configuration](voice-commands.md).

  ![The Corrections tab: the hotwords box and its file field, the hallucination tails list and its file field, the cleanup toggle and the fillers box](assets/tab-corrections.png)

- **Typing/Stability** — Typing & pacing, When dictation ends (replace the typed text with the final version; copy the final text to the clipboard), Decode stability.

  ![The Typing/Stability tab: type speed, commit lag, transcribe cadence and stop-after-silence fields, the replace-at-end and copy-on-end checkboxes, and the decode-stability fields](assets/tab-typing_stability.png)

- **About** — the product name, the app version, a table of every `tays` command and what it does — hover or select a row to read the command's full reference, parameters included — its license (AGPL-3.0-only), and links that open in your browser, each carrying its mark: the repository, the issue tracker, and a donation row (GitHub Sponsors and Ko-fi) — hover a link to read what it is in the Help panel, led by its mark, and hover any of the page's text rows (the version, the install disclosure, the description, the license, the maintainer) to read what it means the same way. No config, no network of its own.
