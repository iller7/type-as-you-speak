---
lang: en
title: "First run and models"
parent: Installation
nav_order: 5
nav_next: /usage.html
---

# First run and models

After installing a [Debian/Ubuntu package](install-deb.md), [Fedora RPM](install-fedora.md) or [source snapshot](install-source.md), check desktop integration and download a model before starting dictation.

Nothing starts by itself after installation — that is intended: installing grants no input-device access and does not silently enable the daemon. The tray icon registers as a login entry — the packages install it system-wide, the source route wires a per-user entry through `tays setup` — and it appears at your next login. On GNOME the icon only renders once a StatusNotifier host is on the session bus — install an AppIndicator-style extension if your GNOME has none; without a host the icon shows as a broken placeholder. To start the application now, open **tays Dictation** from the application menu, or run `tays gui`, an alias that opens the Monitor window on the Settings tab; `tays tray` starts the icon alone.

{% include page-outline.md %}

## Check your setup

```sh
tays setup
tays status
```

Setup reports missing requirements; it does not silently grant input-device permissions. When the typing input stack is incomplete, setup offers the guided fix — the narrowly scoped `/dev/uinput` udev rule, any missing packages and the user daemon — printing every command before it runs and applying only what you approve; `tays setup --fix-input` is explicit consent for unattended runs. 

The app carries the same guided path, for the user who chooses the GUI: the settings window's **System** tab holds a **Typing input** section — on first show it reports what is missing, the same requirements each with its remedy, and when the typing stack is incomplete it offers **Fix input stack…**, whose approval dialog shows every command before it runs and applies only what you approve. 

Both ends are equivalent guided paths — no first-run step exists on only one side — so the desktop-only journey needs no terminal: open the app, fix the stack there if offered, download the model, press **Start**. Declining leaves the system unchanged and dictation on its clipboard fallback. 

You need a Wayland or X11 desktop, microphone capture through ffmpeg, PulseAudio/PipeWire tools, a compatible ydotool client/daemon, clipboard fallback tools and desktop notifications. Follow the reported steps and [troubleshooting guide](troubleshooting.md) for your desktop. The [source requirements](requirements.md) list these components individually. Setup also (re)writes the desktop menu entry that opens the Monitor window — the way to start the application when the tray icon is turned off or unavailable.

Strict offline dictation is enabled by default. Source installations need `libseccomp2` (Debian/Ubuntu) or `libseccomp` (Fedora/Arch); the Linux process guard must be available before microphone capture. Model downloads happen separately; see [privacy controls](privacy.md).

## Download a model

Before your first strict-offline session, select the engine and model in Settings and press **Download**. The model row is a two-step plan — **Download**, then **Verify**, greyed until the files complete. In a terminal, use `tays download` for the saved configuration or `tays setup --download-model` to include setup. The Hub resumes compatible transfers and respects `HF_HUB_CACHE`, `HF_HOME` and `XDG_CACHE_HOME`.

| Result | What to do |
| --- | --- |
| Validated | The model loaded locally on CPU. Start dictation to check your chosen device. |
| Model files downloaded, file check only | Choose **Install system tools**, then **Verify**. See [tool installation by package type](engine.md#granite-speech) if uv is missing. |
| Engine tools could not load | Repair the optional dependencies in the environment running the app, then retry verification. Downloading the weights again will not repair a broken runtime. |

The GUI offers **Cancel download** while a transfer or validation is running; closing settings also stops its child. Normal retries let the Hub resume compatible partial files after cancellation or interruption; force repair can restart the full transfer. GUI downloads time out after one hour, and failures leave dictation offline. 

A cached label means the local snapshot passed basic file and metadata checks. The app loads the model before opening the microphone. Cached models remain available for **Verify** — the standing re-check; after the files complete, **Download** greys out with a done tick. 

A verify-only run (an already-cached model — no repair) never claims a download: the in-flight line says *Verifying*, and the outcome — the model label and the status line — says *Verified*, so the button always has a legible result. A failure wears the theme's error colour on the model row's text instead of the callout treatment — the callout row says an action is needed, the error colour says something went wrong.

If files are incomplete or you suspect cache corruption, use **Repair download** or `tays download --engine whisper tiny.en --force` (replace `tiny.en` with your model). Repair deliberately downloads fresh Hub files and can transfer the full model again. Local model directories are validated without network access and are never overwritten by repair; replace invalid local files from a trusted source. Free cache disk space and retry after a disk-full error. No cache files are automatically pruned. A snapshot’s commit directory identifies its upstream revision; review the upstream model card and its separate weight licence, as described in [licensing scope](licensing.md).

## Start dictation

Open settings with `tays gui` — an alias that opens the Monitor window on the Settings tab — to choose a model, then follow [Using dictation](usage.md) to bind the shortcut and check your focused application's input. 

One rule guides every engine: the window points at the button that fixes whatever blocks Start — the **Install system tools** button under a torch-chain engine whose tools are missing, otherwise the **Download** button when the model is not cached. It switches to the Model tab when it isn't already open and flashes the target button once, so the required step is impossible to miss. 

The flash gets attention; two further layers communicate. 

A highlighted row rises beside the pointed-at control — the same callout accompanies **Install system tools** as **Download** — explaining the step in words and following every choice: the engine, the model and the language, and what has since become ready. The row's register follows the machine: an existing user — anyone who already has models cached — reads the plain, actionable line naming the model and the action, while a first-run user reads the teaching language, whose pitch is the selected model's own note. 

And the Help panel opens with a step guide — "Step 1 of 3 — Get your model" — that advances with you: once the model validates — or your own choice moves the selection to a model that is already cached — it moves to "Step 2 of 3 — Press Start", then "Step 3 of 3 — Bind a shortcut" after the first session; closing the panel ends the guide — a refused Start, or choosing an engine that blocks Start, begins it again. 

On validated success the row flips to the completion language — a verify-only advance says *Model verified*, the wording never claiming a download that did not happen — the global **Start** (visible on every tab) flashes in place, and the status line says the same. The claim never outlives the choice that earned it: the row, the status line and the step guide all re-derive from the current selection, so another engine, model or language retires a *verified* or *download done* line that does not apply, and a pick that blocks again steps the guide back to the model. 

Pressing **Start** before the engine is ready is refused with the reason — no cached model under strict offline, or the engine's optional tools missing — in the status bar (under the app's own name, "Dictation: …") and a desktop notification, before the volume or the microphone is touched; the refusal guides with the same rule, so the warning and the fix arrive together. Download the model or install the tools first, as above. 

CPU inference is available without an NVIDIA GPU. Installing GPU runtime libraries or passing a container build does not establish GPU acceleration; see [explicit hardware verification](evidence-gpu.md).

## Next step

For installation updates and removal, return to the guide for your [Debian/Ubuntu](install-deb.md#update-or-remove), [Fedora](install-fedora.md#update-or-remove) or [source](update-and-rollback.md) route.

Your next step: [Using dictation](usage.md) — bind the dictation shortcut and check your focused application's input.
