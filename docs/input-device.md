---
lang: en
title: "Input device"
parent: Engines and devices
nav_order: 2
---

# Input device

`input_device` picks the microphone dictation listens to: `"default"` (the built-in) follows the audio server's default capture source, or set it to a source name from `tays devices` (PulseAudio / PipeWire — both, since capture runs through ffmpeg's pulse input). A name the audio server does not list gets one warning at session start and falls back to the default — never silence. `tays devices` lists the sources and marks the current one; the settings window offers the same list as a picker under **Model & device**. `DICTATE_INPUT` overrides the choice for one run. The output of `tays devices` is names only — it never touches audio content.
