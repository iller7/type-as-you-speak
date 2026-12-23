# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""Capture-device discovery and selection (#431).

pactl is the only listing path on purpose: dictation captures through
ffmpeg's pulse input, so the sources that matter are exactly the ones
PulseAudio/PipeWire's pactl knows. An ALSA-only listing (amixer,
arecord) would suggest devices the capture path cannot read.

The listing is names only — never audio content — so `tays devices`
output is safe to read, share or paste into an issue.
"""

import os
import subprocess
import sys

from . import config

# A hanging audio server must not hang the CLI, the picker or the session
# start: every probe carries an explicit timeout and a failure answer.
PACTL_TIMEOUT_S = 5


def list_sources() -> list[str] | None:
    """The capture sources the audio server knows, by name.

    ``None`` means the listing itself failed — pactl missing, server
    unreachable, timeout — which callers must tell apart from an empty
    list (a reachable server with no sources is a real, empty answer).
    """
    try:
        proc = subprocess.run(
            ["pactl", "list", "short", "sources"],
            capture_output=True,
            text=True,
            timeout=PACTL_TIMEOUT_S,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if proc.returncode != 0:
        return None
    names = []
    for line in proc.stdout.splitlines():
        # Short format: INDEX \t STATE \t NAME \t properties… — the name is
        # the third field; state and properties are never part of a device
        # selection, and keeping them out keeps the output redaction-safe.
        parts = line.split("\t")
        if len(parts) >= 3 and parts[2].strip():
            names.append(parts[2].strip())
    return names


def default_source() -> str | None:
    """The audio server's default capture source name, or None on failure."""
    try:
        proc = subprocess.run(
            ["pactl", "get-default-source"],
            capture_output=True,
            text=True,
            timeout=PACTL_TIMEOUT_S,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if proc.returncode != 0:
        return None
    name = proc.stdout.strip()
    return name or None


def resolve_input(cfg) -> str:
    """The capture source dictation will read: the DICTATE_INPUT override
    wins, then the config's ``input_device``, then ``"default"`` — the
    audio server's own choice (#431)."""
    env = os.environ.get("DICTATE_INPUT", "").strip()
    if env:
        return env
    value = str(cfg.get("input_device", "default")).strip()
    return value or "default"


def cmd_devices(_args) -> int:
    """``tays devices`` — list the capture sources, mark the current one."""
    sources = list_sources()
    if sources is None:
        print(
            "could not list capture sources: pactl is missing or the audio "
            "server is not running (install pulseaudio-utils or pipewire-pulse, "
            "then retry)",
            file=sys.stderr,
        )
        return 1
    cfg = config.load_config()
    current = resolve_input(cfg)
    default = default_source()
    print("Capture sources (PulseAudio / PipeWire)\n")
    if not sources:
        print("  (the audio server reports no capture sources)")
    for name in sources:
        mark = "   * (current)" if name == current else ""
        print(f"  {name}{mark}")
    print()
    if default:
        print(f"  Default source: {default}")
    print(f"  Current input: {current}")
    print("\n  Change it:")
    print("    per run:     DICTATE_INPUT=<name> tays start")
    print(
        '    permanently: input_device = "<name>"   in   ~/.config/type-as-you-speak/config.toml'
    )
    return 0
