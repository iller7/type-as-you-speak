---
title: "First run and models"
parent: Installation
nav_order: 4
---

# First run and models

After installing a [Debian/Ubuntu package](install-deb.md), [Fedora RPM](install-fedora.md) or [source snapshot](install-source.md), check desktop integration and download a model before starting dictation.

{% include page-outline.md %}

## Check your setup

```sh
tays setup
tays status
```

Setup reports missing requirements; it does not silently grant input-device permissions. You need a Wayland or X11 desktop, microphone capture through ffmpeg, PulseAudio/PipeWire tools, a compatible ydotool client/daemon, clipboard fallback tools and desktop notifications. Follow the reported steps and [troubleshooting guide](troubleshooting.md) for your desktop. The [source requirements](install-source.md#requirements) list these components individually. Setup also (re)writes the desktop menu entry that opens the Monitor window — the way to start the application when the tray icon is turned off or unavailable.

Strict offline dictation is enabled by default. Source installations need `libseccomp2` (Debian/Ubuntu) or `libseccomp` (Fedora/Arch); the Linux process guard must be available before microphone capture. Model downloads happen separately; see [privacy controls](privacy.md).

## Download a model

Download your selected model before the first strict-offline session with `tays download` or the GUI Download button — both are engine-aware: they fetch the model of your configured engine (whisper by default; see [Engine](configuration.md#engine) for granite). Both paths validate the model on CPU using local files before reporting success. You can also use `tays setup --download-model` to combine setup with the explicit download. The Hub owns resumable transfers and its cache, honoring `HF_HUB_CACHE`, `HF_HOME` and `XDG_CACHE_HOME`; model size depends on your selection.

The GUI offers **Cancel download** while a transfer or validation is running; closing settings also stops its child. Normal retries let the Hub resume compatible partial files after cancellation or interruption; force repair can restart the full transfer. GUI downloads time out after one hour, and failures leave dictation offline. A **cached locally** label checks the selected snapshot’s required files and JSON, not every byte of the weights; actual model loading still validates before microphone capture. Cached models remain available for **Download / verify**.

If files are incomplete or you suspect cache corruption, use **Repair download** or `tays download tiny.en --force` (replace `tiny.en` with your model). Repair deliberately downloads fresh Hub files and can transfer the full model again. Local model directories are validated without network access and are never overwritten by repair; replace invalid local files from a trusted source. Free cache disk space and retry after a disk-full error. No cache files are automatically pruned. A snapshot’s commit directory identifies its upstream revision; review the upstream model card and its separate weight licence, as described in [licensing scope](licensing.md).

## Start dictation

Open settings with `tays gui` — an alias that opens the Monitor window on the Settings tab — to choose a model, then follow [Using dictation](usage.md) to bind the shortcut and check your focused application's input. CPU inference is available without an NVIDIA GPU. Installing GPU runtime libraries or passing a container build does not establish GPU acceleration; see [explicit hardware verification](testing.md#explicit-gpu-recognition).

For installation updates and removal, return to the guide for your [Debian/Ubuntu](install-deb.md#update-or-remove), [Fedora](install-fedora.md#update-or-remove) or [source](install-source.md#update-and-rollback) route.
