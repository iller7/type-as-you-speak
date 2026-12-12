# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""The freedesktop autostart entry for the tray icon.

Every desktop starts programs from the user's ``autostart`` directory at
session start — the same mechanism every other tray app (Dropbox, Spotify)
uses to be there from first install. This module owns the ONE per-user
entry for `tays tray`:

  * ``enable(executable)`` writes it (``Exec=<executable> -m
    type_as_you_speak tray --detach`` — the interpreter that wrote it is the
    one that can always run the package, so no PATH guessing);
  * ``disable()`` turns it off WITHOUT deleting it: ``Hidden=true`` is the
    documented Desktop Entry way to switch an autostart off, and because a
    user entry shadows a system-wide one with the same name, this also
    disables the /etc/xdg/autostart entry a package may have shipped.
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


def _write(executable: str, hidden: bool) -> Path:
    path = entry_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "[Desktop Entry]",
        "Type=Application",
        "Name=type-as-you-speak (tray icon)",
        "Comment=The type-as-you-speak system tray icon: live voice-level "
        "meter, start/stop, monitor and settings.",
        f"Exec={executable} -m type_as_you_speak tray --detach",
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
