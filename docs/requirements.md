---
lang: en
title: "Requirements"
parent: Install from source
nav_order: 1
---

# Requirements

| What                                                 | Why                                             | Install                                          |
| ---------------------------------------------------- | ----------------------------------------------- | ------------------------------------------------ |
| **Wayland or X11** (KDE, GNOME, Niri, Hyprland, …)   | keystrokes are injected into the focused window | your compositor / window manager — either works  |
| **NVIDIA GPU** _(optional, recommended)_             | fast, low-CPU transcription                     | your driver — otherwise it runs on CPU (slower)  |
| **Python**                                 | the engine                                      | An existing Python 3.11–3.14 interpreter                                        |
| **ffmpeg**                                           | mic capture                                     | `apt install ffmpeg` / `dnf install ffmpeg-free`      |
| **PulseAudio/PipeWire** (`pactl`)                    | duck output while the mic is live               | `apt install pulseaudio-utils` / `dnf install pulseaudio-utils` |
| **Compatible ydotool** + its daemon                  | type into the focused window                    | `dnf install ydotool` on Fedora; on Debian/Ubuntu see the compatibility check below |
| **Clipboard** (`wl-copy` on Wayland, `xclip` on X11) | clipboard fallback if typing fails              | `apt install wl-clipboard` / `apt install xclip` |
| **libnotify** (`notify-send`)                        | desktop notifications                           | usually present                                  |

Run `tays setup` to check the input client and daemon separately. The client must advertise `--file`, `--escape`, `--key-delay` and `--key-hold`. Dictation passes speech through stdin with literal backslashes.

The daemon check connects to `YDOTOOL_SOCKET` or the session’s default socket without sending keystrokes. A reachable socket does not prove that typing works in your desktop session.

[Debian 12’s client](https://packages.debian.org/bookworm/ydotool) is too old. Debian 13 offers [ydotool in trixie-backports](https://packages.debian.org/trixie-backports/ydotool). The [Debian and Ubuntu app packages](install-deb.md) include private input tools. On other distributions, check the available client and daemon before enabling a user service. After installing these tools on a new distribution, run `tays setup` to verify them. Setup also offers the consent-gated fix for the rest of the input stack — the narrowly scoped `/dev/uinput` udev rule and the user daemon — printing every command first and changing nothing you decline.
