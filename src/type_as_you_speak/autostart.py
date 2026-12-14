# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""Own the per-user desktop presence: the tray login (autostart) entry, the
application menu entry, and the icon the menu entry resolves through the theme.

A user entry shadows the native package's system entry. Preserve the native import path and source CUDA environment by selecting their launcher rather than invoking the interpreter directly. Hidden=true disables either tray entry.
"""
import os
import shutil
import subprocess
import sys
from pathlib import Path

# The entry name; a user-level file with this name shadows any system-wide
# entry of the same name (the freedesktop autostart lookup order).
APP_ID = "type-as-you-speak-tray"


def entry_path() -> Path:
    xdg = os.environ.get("XDG_CONFIG_HOME", os.path.expanduser("~/.config"))
    return Path(xdg) / "autostart" / f"{APP_ID}.desktop"


def _command(executable: str, args: tuple[str, ...] = ("tray", "--detach")) -> list[str]:
    """The launcher to run ``args`` with: the installation-aware launcher next
    to the interpreter when there is one, else the interpreter itself (the
    package is importable wherever the user installed it)."""
    binary = Path(executable).parent
    environment = binary.parent
    candidates = []
    if environment.parent.name == "environments":
        candidates.append(environment.parent.parent / "tays")
    candidates.extend((binary / "tays-launcher", binary / "tays"))
    for candidate in candidates:
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return [str(candidate), *args]
    return [executable, "-m", "type_as_you_speak", *args]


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


# The application menu entry (issue #269): it opens the Monitor window, never
# dictation itself — launching from the app menu would type into whatever
# window holds focus, and the tray icon already offers start/stop. The icon
# name is deliberately not the bare "type-as-you-speak": the KDE panel applet
# installs its grey/red state icons under that name in the same hicolor theme
# directory, and the two must not clobber each other.
APP_ENTRY_ID = "type-as-you-speak"
APP_ICON_NAME = "type-as-you-speak-app"


def app_entry_path() -> Path:
    xdg = os.environ.get("XDG_DATA_HOME", os.path.expanduser("~/.local/share"))
    return Path(xdg) / "applications" / f"{APP_ENTRY_ID}.desktop"


def app_icon_path() -> Path:
    xdg = os.environ.get("XDG_DATA_HOME", os.path.expanduser("~/.local/share"))
    return Path(xdg) / "icons" / "hicolor" / "scalable" / "apps" / f"{APP_ICON_NAME}.svg"


def install_app_entry(executable: str | None = None) -> tuple[Path, Path | None]:
    """Write the desktop menu entry and install its icon (issue #269).

    Independent of the tray autostart entry: users who turn the tray off
    still need a way to start the application. The icon is best effort — a
    missing icon file or an unwritable theme directory must not fail setup,
    so its path comes back as None when it could not be installed."""
    command = _command(executable or sys.executable, ("monitor",))
    path = app_entry_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "[Desktop Entry]",
        "Type=Application",
        "Name=Type As You Speak",
        "GenericName=Dictation",
        "Comment=Speak, and your words are typed into the focused window in real time",
        "Exec=" + _exec_arg(command[0]) + " " + " ".join(command[1:]),
        f"Icon={APP_ICON_NAME}",
        "Terminal=false",
        "Categories=AudioVideo;Utility;",
        "Keywords=dictation;voice;speech-to-text;whisper;offline;privacy;typing;",
        "StartupNotify=false",
    ]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path, _install_app_icon()


def _install_app_icon() -> Path | None:
    """Copy the bundled app icon into the user's hicolor theme so the entry's
    ``Icon=`` resolves. Best effort: returns None on failure."""
    try:
        source = Path(__file__).resolve().parent / "icons" / f"{APP_ICON_NAME}.svg"
        if not source.is_file():
            return None
        target = app_icon_path()
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(source.read_bytes())
    except OSError:
        return None
    _refresh_icon_cache(target.parent.parent)
    return target


def _refresh_icon_cache(theme_dir: Path) -> None:
    """Make hicolor visible to icon lookup tools: a standard index.theme when
    none exists (listing every directory already there), then a cache refresh
    when the tool is available. Never raises — icon visibility is best effort."""
    try:
        index = theme_dir / "index.theme"
        if not index.is_file():
            dirs = ",".join(
                f"{child.name}:{child.name}"
                for child in sorted(theme_dir.iterdir())
                if child.is_dir()
            )
            lines = ["[Icon Theme Directory]", "Name=hicolor"]
            if dirs:
                lines.append(f"Directories={dirs}")
            index.write_text("\n".join(lines) + "\n", encoding="utf-8")
        updater = shutil.which("gtk-update-icon-cache")
        if updater:
            subprocess.run(
                [updater, "-f", str(theme_dir)],
                capture_output=True,
                timeout=30,
                check=False,
            )
    except (OSError, subprocess.SubprocessError):
        pass
