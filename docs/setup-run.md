---
lang: en
title: "Run the app on Linux"
parent: Contributor setup
nav_order: 3
---

# Run the app on Linux

Follow the [system requirements](install-source.md#requirements) for ffmpeg, `pactl`, compatible ydotool/client-daemon input access, clipboard tools, notifications and libseccomp. `tays setup` diagnoses tools and creates sample configuration; with your consent it can install the missing system packages (input stack, GPU runtime, docs toolchain), but it does not grant device permissions.

```sh
uv run --locked tays setup
uv run --locked tays download
uv run --locked tays start
```

The download command fetches the model your configuration selects — `small.en` by default, the same model `tays setup` reports as missing — deliberately accesses the public model service and validates the local model. No environment overrides are needed: strict offline processing and the automatic device choice are already the configuration defaults; pass a model name to `tays download` only to fetch an extra model without changing the selection. 

The start command then captures your microphone and types into the focused window: use a disposable text editor and synthetic test phrases. Stop with Ctrl+C. Strict offline processing remains enabled; keep it enabled while developing the dictation path. See [privacy](privacy.md) for the process guard and [configuration](configuration.md) for override precedence and file locations.

To inspect the settings UI, run `uv run --locked tays gui` (an alias that opens the Monitor window on the Settings tab). Use the GUI tests for automated checks; do not let ordinary tests capture a microphone or send input to the desktop. 

The development environment ships without the CUDA runtime libraries, so a machine with an NVIDIA GPU starts dictation on CPU (int8) — the slow first load is that fallback, not a stall. The `tays setup` offer above is the product path; the unattended alternative is one `uv sync --locked --extra gui --extra cuda`, after which `tays` runs as documented above. Real hardware validation is described under [explicit GPU recognition](evidence-gpu.md).
