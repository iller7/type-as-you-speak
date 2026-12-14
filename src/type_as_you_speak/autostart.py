# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""Own the per-user tray login entry and its installation-aware launcher.

A user entry shadows the native package's system entry. Preserve the native import path and source CUDA environment by selecting their launcher rather than invoking the interpreter directly. Hidden=true disables either entry.
"""
import os
import sys
from pathlib import Path

# The entry name; a user-level file with this name shadows any system-wide
# entry of the same name (the freedesktop autostart lookup order).
APP_ID = "type-as-you-speak-tray"


def entry_path() -> Path:
    xdg = os.environ.get("XDG_CONFIG_HOME", os.path.expanduser("~/.config"))
    return Path(xdg) / "autostart" / f"{APP_ID}.desktop"


def _command(executable: str) -> list[str]:
    binary = Path(executable).parent
    environment = binary.parent
    candidates = []
    if environment.parent.name == "environments":
        candidates.append(environment.parent.parent / "tays")
    candidates.extend((binary / "tays-launcher", binary / "tays"))
    for candidate in candidates:
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return [str(candidate), "tray", "--detach"]
    return [executable, "-m", "type_as_you_speak", "tray", "--detach"]


def _exec_arg(value: str) -> str:
    """Desktop Entry strings unescape before Exec quoting and field expansion."""
    escaped = ""
    for character in value:
        if character == "\\":
            escaped += "\\" * 4
        elif character in '\"`$':
            escaped += "\\" * 2 + character
        elif character == "%":
            escaped += "%%"
        elif character in "\n\r":
            raise ValueError("A login launcher cannot contain a line break")
        else:
            escaped += character
    return '"' + escaped + '"'


def _write(executable: str, hidden: bool) -> Path:
    path = entry_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    command = _command(executable)
    lines = [
        "[Desktop Entry]",
        "Type=Application",
        "Name=type-as-you-speak (tray icon)",
        "Comment=The type-as-you-speak system tray icon: live voice-level "
        "meter, start/stop, monitor and settings.",
        "Exec=" + _exec_arg(command[0]) + " " + " ".join(command[1:]),
        "Terminal=false",
        "X-GNOME-Autostart-enabled=true",
    ]
    if hidden:
        lines.append("Hidden=true")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def enable(executable: str | None = None) -> Path:
    """Write (or re-enable) the autostart entry. Returns the entry path."""
    return _write(executable or sys.executable, hidden=False)


def disable(executable: str | None = None) -> Path:
    """Turn the entry off with ``Hidden=true`` (see the module docstring).
    Returns the entry path (created with the hidden flag if absent)."""
    return _write(executable or sys.executable, hidden=True)
