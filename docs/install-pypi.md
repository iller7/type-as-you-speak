---
lang: en
title: "PyPI"
parent: Installation
nav_order: 7
---

# PyPI

`tays` is published on PyPI. Install it with pip or pipx:

```bash
pip install tays          # core: CLI, dictation, strict-offline processing
pip install "tays[gui]"   # add the Monitor/settings window
pipx install "tays[gui]"  # or install it in an isolated environment
```

The `[gui]` extra pulls in the settings window (PySide6 and tomlkit). Without it the CLI and dictation still work, and the window commands degrade with a hint. The engine extras — `granite`, `parakeet`, `cohere` — and the `cuda` extra install the same way when you need a specific engine or an NVIDIA GPU runtime.

## What pip does not install

pip installs Python packages only. You still need the system prerequisites: a Wayland or X11 desktop, microphone capture through ffmpeg, PulseAudio/PipeWire tools, a compatible ydotool client/daemon, clipboard fallback tools and desktop notifications. The [requirements](requirements.md) page lists them individually.

After installing, run `tays setup` — it reports what is missing and offers the consent-gated input fix — then follow [First run and models](install-first-run.md) to download a model and start dictation.

## How publication works

The maintainer registered a GitHub trusted publisher for the `tays` project name (workflow `release-pypi.yml`, environment `pypi`). A pending publisher converts to a normal project on its first successful use, and publication stays user-triggered — CI never publishes silently. The bytes published to PyPI are the release's own wheel and sdist, hashes included; the same files ship as [GitHub Release assets](install.md). Name ownership and trusted-publishing setup are tracked in [#327](https://github.com/iller7/type-as-you-speak/issues/327) / [#15](https://github.com/iller7/type-as-you-speak/issues/15).
