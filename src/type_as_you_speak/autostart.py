# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""Own the per-user desktop presence: the tray login (autostart) entry, the
application menu entry, and the icons they resolve through the theme — the
menu entry's app icon and the tray's grey/red status pair (the same pair the
KDE applet installs beside it; the tray resolves its icons through the theme
so the StatusNotifier wire carries a resolvable IconName, #1146).

The per-user writers defer to a distro package's system entries (#585): when
the package's autostart or menu entry exists, the matching per-user copy is
skipped instead of shadowing it, so nothing duplicates the package's desktop
presence. The user-side ``Hidden=true`` entry is the exception — it is the
freedesktop opt-out a user exercises over a system entry on their own
explicit toggle. Every writer resolves the entry's command through the
stable ``~/.local/bin/tays`` link when one exists and is executable (issue
#469), so a setup run or a login-toggle click never rewires the wiring the
product owns; otherwise preserve the native import path and source CUDA
environment by selecting the launcher next to the interpreter rather than
invoking the interpreter directly. Hidden=true disables either tray entry.
"""

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from .xdg import xdg_base

# The entry name; a user-level file with this name shadows any system-wide
# entry of the same name (the freedesktop autostart lookup order).
APP_ID = "type-as-you-speak-tray"


def entry_path() -> Path:
    return xdg_base("XDG_CONFIG_HOME", ".config") / "autostart" / f"{APP_ID}.desktop"


def launcher_state() -> dict:
    """Whether a bare ``tays`` command resolves for the user (#619): the
    stable link's path when it exists and is executable, and whether
    ``tays`` is found on PATH. Setup and doctor report this so a missing
    launcher surfaces as a product state, not a shell mystery."""
    stable = Path.home() / ".local" / "bin" / "tays"
    return {
        "stable": str(stable)
        if stable.is_file() and os.access(stable, os.X_OK)
        else None,
        "on_path": shutil.which("tays") is not None,
    }


def _stable_launcher() -> Path | None:
    """The stable ``~/.local/bin/tays`` link issue #469 made canonical, when
    it exists and is executable. The path contract matches
    ``write_login_entries()``; the legacy writers resolve through it first so
    no code path rewires an entry's ``Exec=`` away from the wiring per entry.
    """
    launcher = Path.home() / ".local" / "bin" / "tays"
    if launcher.is_file() and os.access(launcher, os.X_OK):
        return launcher
    return None


def provenance_notice(executable: str | None = None) -> str | None:
    """A disclosure when the stable launcher and the invoking interpreter
    belong to different installs (#581): the entry will name the stable
    launcher, not the install that ran setup. None when there is no stable
    launcher, or when it resolves into the invoking interpreter's own
    environment. Resolution order is unchanged — this is disclosure, not
    a behaviour change to which install wins."""
    stable = _stable_launcher()
    if stable is None:
        return None
    target = stable.resolve()
    # The invoking interpreter's own environment is the venv/install path as
    # reported (sys.executable), NOT its realpath: a venv python is a symlink
    # to the base interpreter, so realpath would escape the venv to the base
    # and read the SAME install as a cross-install mismatch (#1000).
    invoking = Path(executable or sys.executable)
    if target.parent == invoking.parent:
        return None
    return (
        f"the stable launcher {stable} points at {target}, but this "
        f"setup ran from {invoking} — the desktop entries will launch "
        "the stable launcher's install, not this one"
    )


def resolve_launcher(executable: str) -> str | None:
    """The single launcher-resolution order every Python surface honours
    (issue #469, unified by #573): the stable ``~/.local/bin/tays`` link
    first when it exists and is executable, then the installation-aware
    launcher next to the interpreter — the ``environments/`` parent,
    ``tays-launcher``, then ``tays`` beside the interpreter. Returns
    ``None`` when no existing launcher can be named; callers keep their
    own fallback (``_command`` runs the interpreter itself, ``keybind``
    binds the stable default with a warning)."""
    stable = _stable_launcher()
    if stable is not None:
        return str(stable)
    binary = Path(executable).parent
    environment = binary.parent
    candidates = []
    if environment.parent.name == "environments":
        candidates.append(environment.parent.parent / "tays")
    candidates.extend((binary / "tays-launcher", binary / "tays"))
    for candidate in candidates:
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate)
    return None


def _command(
    executable: str, args: tuple[str, ...] = ("tray", "--detach")
) -> list[str]:
    """The launcher to run ``args`` with: the resolved launcher when one
    exists (see :func:`resolve_launcher`), else the interpreter itself
    (the package is importable wherever the user installed it)."""
    launcher = resolve_launcher(executable)
    if launcher is not None:
        return [launcher, *args]
    return [executable, "-m", "type_as_you_speak", *args]


def _exec_arg(value: str) -> str:
    """Desktop Entry strings unescape before Exec quoting and field expansion."""
    escaped = ""
    for character in value:
        if character == "\\":
            escaped += "\\" * 4
        elif character in '"`$':
            escaped += "\\" * 2 + character
        elif character == "%":
            escaped += "%%"
        elif character in "\n\r":
            raise ValueError("A login launcher cannot contain a line break")
        else:
            escaped += character
    return '"' + escaped + '"'


def _publish(path: Path, data: bytes) -> None:
    """Replace the app-owned file in one step without writing through a symlink."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as directory:
        staged = Path(directory) / path.name
        staged.write_bytes(data)
        staged.replace(path)


# ---- detection: does a distro package already own the entry? (#585) --------


def _system_autostart_dir() -> Path:
    """The freedesktop system autostart directory — fixed by the spec, where
    the distro packages install their tray entry (issue #207)."""
    return Path("/etc/xdg/autostart")


def system_tray_entry() -> Path | None:
    """The distro package's system tray entry, when one exists."""
    candidate = _system_autostart_dir() / f"{APP_ID}.desktop"
    return candidate if candidate.is_file() else None


def _data_dirs() -> list[Path]:
    raw = os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share"
    return [Path(part) for part in raw.split(":") if part]


def system_app_entry() -> Path | None:
    """The distro package's application menu entry, across XDG_DATA_DIRS."""
    for data_dir in _data_dirs():
        candidate = data_dir / "applications" / f"{APP_ENTRY_ID}.desktop"
        if candidate.is_file():
            return candidate
    return None


def _write(command: list[str], hidden: bool) -> Path:
    path = entry_path()
    lines = [
        "[Desktop Entry]",
        "Type=Application",
        "Name=tays Dictation (tray icon)",
        "Comment=The tays Dictation system tray icon: live voice-level "
        "meter, start/stop, monitor and settings.",
        "Exec=" + _exec_arg(command[0]) + " " + " ".join(command[1:]),
        "Terminal=false",
        "X-GNOME-Autostart-enabled=true",
    ]
    if hidden:
        lines.append("Hidden=true")
    _publish(path, ("\n".join(lines) + "\n").encode("utf-8"))
    return path


def enable(executable: str | None = None) -> Path | None:
    """Write (or re-enable) the autostart entry. Returns the entry path, or
    None when the distro package's system entry exists (#585): the per-user
    copy would shadow it, so the package keeps owning the entry."""
    if system_tray_entry() is not None:
        return None
    return _write(_command(executable or sys.executable), hidden=False)


def disable(executable: str | None = None) -> Path:
    """Turn the entry off with ``Hidden=true`` (see the module docstring).
    Returns the entry path (created with the hidden flag if absent). The
    user-side entry is the freedesktop opt-out over a package's system
    entry, so it is written even when one exists (#585)."""
    return _write(_command(executable or sys.executable), hidden=True)


# The application menu entry (issue #269): it opens the Monitor window, never
# dictation itself — launching from the app menu would type into whatever
# window holds focus, and the tray icon already offers start/stop. Its icon
# is the canonical coral app icon under the bare theme name — the same name
# the packages install their PNGs under. The panel applet's grey/red state
# icons carry -idle/-active names, so the two never collide.
APP_ENTRY_ID = "type-as-you-speak"
APP_ICON_NAME = "type-as-you-speak"


def app_entry_path() -> Path:
    return (
        xdg_base("XDG_DATA_HOME", ".local", "share")
        / "applications"
        / f"{APP_ENTRY_ID}.desktop"
    )


def app_icon_path() -> Path:
    return (
        xdg_base("XDG_DATA_HOME", ".local", "share")
        / "icons"
        / "hicolor"
        / "scalable"
        / "apps"
        / f"{APP_ICON_NAME}.svg"
    )


def install_app_entry(executable: str | None = None) -> tuple[Path | None, Path | None]:
    """Write the desktop menu entry and install its icon (issue #269).

    Independent of the tray autostart entry: users who turn the tray off
    still need a way to start the application. The icon is best effort — a
    missing icon file or an unwritable theme directory must not fail setup,
    so its path comes back as None when it could not be installed.

    Returns ``(None, None)`` when the distro package's system menu entry
    exists (#585): the per-user copy would shadow it, so the package keeps
    owning the menu presence."""
    if system_app_entry() is not None:
        return None, None
    return _write_app_entry(_command(executable or sys.executable, ("monitor",)))


def _write_app_entry(command: list[str]) -> tuple[Path, Path | None]:
    path = app_entry_path()
    lines = [
        "[Desktop Entry]",
        "Type=Application",
        "Name=tays Dictation",
        "GenericName=Dictation",
        "Comment=Speak, and your words are typed into the focused window in real time",
        "Exec=" + _exec_arg(command[0]) + " " + " ".join(command[1:]),
        f"Icon={APP_ICON_NAME}",
        "Terminal=false",
        "Categories=AudioVideo;Utility;",
        "Keywords=dictation;voice;speech-to-text;whisper;offline;privacy;typing;",
        "StartupNotify=false",
    ]
    _publish(path, ("\n".join(lines) + "\n").encode("utf-8"))
    return path, _install_app_icon()


def _install_app_icon() -> Path | None:
    """Copy the bundled app icon into the user's hicolor theme so the entry's
    ``Icon=`` resolves. Best effort: returns None on failure."""
    try:
        source = Path(__file__).resolve().parent / "icons" / f"{APP_ICON_NAME}.svg"
        if not source.is_file():
            return None
        target = app_icon_path()
        _publish(target, source.read_bytes())
    except OSError:
        return None
    _refresh_icon_cache(target.parents[2])
    return target


# The grey/red status pair the tray resolves through the theme (and the KDE
# applet installs beside it — one theme location, one pair of files).
STATUS_ICON_NAMES = ("type-as-you-speak-idle.svg", "type-as-you-speak-active.svg")


def status_icon_path(name: str) -> Path:
    return (
        xdg_base("XDG_DATA_HOME", ".local", "share")
        / "icons"
        / "hicolor"
        / "scalable"
        / "apps"
        / name
    )


def install_status_icons() -> list[Path]:
    """Copy the status pair into the user's hicolor theme so the tray's
    themed icons resolve and the StatusNotifier wire carries a resolvable
    IconName (#1146: hosts that render by theme name showed a placeholder
    for the nameless file icon). Best effort like the app icon: the tray
    falls back to the packaged SVGs when a copy is missing."""
    installed: list[Path] = []
    for name in STATUS_ICON_NAMES:
        try:
            source = Path(__file__).resolve().parent / "icons" / name
            if not source.is_file():
                continue
            target = status_icon_path(name)
            _publish(target, source.read_bytes())
        except OSError:
            continue
        installed.append(target)
    if installed:
        _refresh_icon_cache(installed[0].parents[2])
    return installed


def _refresh_icon_cache(theme_dir: Path) -> None:
    """Refresh the user cache without shadowing the system hicolor theme index."""
    try:
        updater = shutil.which("gtk-update-icon-cache")
        if updater:
            subprocess.run(
                [updater, "-f", "--ignore-theme-index", str(theme_dir)],
                capture_output=True,
                timeout=30,
                check=False,
            )
    except (OSError, subprocess.SubprocessError):
        pass


def write_login_entries() -> tuple[Path | None, Path | None, Path | None, bool]:
    """Write the tray autostart entry and the app-menu entry. Every writer
    resolves the entry's command through the stable ``~/.local/bin/tays``
    link when one exists and is executable (issue #469), and otherwise
    preserves the native import path — the module docstring's contract,
    honoured here like every other writer (#898): a source install's
    entries keep pointing at the stable launcher across upgrades and legacy
    rollback, a source-first wiring takes effect through what that link
    resolves to — never through a per-entry Exec edit — and a machine
    without the link gets a live entry instead of a dead one. Returns
    ``(tray_entry, menu_entry, icon_path_or_None, tray_hidden)``; a surface
    whose system entry a distro package owns comes back as None (#585).

    The config import stays lazy: this module is stdlib-only at import time
    (the installer and the wiring both run it without the package's other
    dependencies)."""
    from .config import load_config

    hidden = not load_config().get("tray_visible", True)
    # The status pair lands in the theme for the tray's themed icons (#1146)
    # — installed even when a system entry owns the menu, because the tray
    # itself still runs and resolves its icon through the theme.
    install_status_icons()
    tray = (
        None
        if system_tray_entry() is not None
        else _write(_command(sys.executable), hidden)
    )
    menu, icon = (
        (None, None)
        if system_app_entry() is not None
        else _write_app_entry(_command(sys.executable, ("monitor",)))
    )
    return tray, menu, icon, hidden


if __name__ == "__main__":
    tray, menu, icon, hidden = write_login_entries()
    if tray is None:
        print("Tray autostart -> skipped: the package's system entry owns login")
    else:
        print(f"Tray icon {'disabled' if hidden else 'autostart'} -> {tray}")
    if menu is None:
        print("Desktop menu entry -> skipped: the package's system entry exists")
    else:
        print(f"desktop menu entry -> {menu}")
    if menu is not None and icon is None:
        print("Could not install the app icon. The menu may show a generic icon.")
