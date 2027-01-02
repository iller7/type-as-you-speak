# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""Desktop add-ons: the KDE Plasma panel applet and the GNOME Shell
extension, installed by ``tays setup`` for the detected desktop.

Both add-ons are pure controls driving the ``tays`` CLI. They used to be
opt-in only (``install.sh --applet`` / ``--gnome-extension``) and only
worked from a checkout. The sources now ship as package data, so setup
installs the matching add-on from any install route, and ``install.sh``
delegates here instead of duplicating the copy logic in shell.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
from dataclasses import dataclass, field
from importlib.resources import files
from pathlib import Path

from . import console
from .xdg import xdg_base

KDE_APPLET_ID = "org.iller7.tays"
GNOME_EXTENSION_ID = "tays@iller7-github"

# The grey/red status pair the KDE applet resolves through the icon theme.
KDE_ICONS = ("type-as-you-speak-idle.svg", "type-as-you-speak-active.svg")


@dataclass
class AddonResult:
    """What one add-on install did. ``enabled`` is GNOME-only: True/False
    when the enable was attempted, None when it was not (no
    ``gnome-extensions`` binary). ``note`` is the follow-up the user still
    has to do by hand, when any."""

    desktop: str  # "kde" | "gnome"
    installed: list[Path] = field(default_factory=list)
    enabled: bool | None = None
    note: str | None = None


def _plasma_panel_reference() -> bool:
    """Read-only: does the Plasma panel layout reference the applet? The
    layout file is the session's own configuration — read, never written:
    a stale reference over-guides (safe), a missing file means never added."""
    layout = (
        xdg_base("XDG_CONFIG_HOME", ".config")
        / "plasma-org.kde.plasma.desktop-appletsrc"
    )
    try:
        return KDE_APPLET_ID in layout.read_text(errors="replace")
    except OSError:
        return False


def active_panel_addon(*, which=shutil.which, data_home=None) -> str | None:
    """The panel add-on that is the active surface on this desktop, or None.
    GNOME: the extension directory is present and the shell has it enabled.
    KDE: the applet directory is present and the panel layout references it.
    The tray defers to whichever is active so the desktop shows one icon,
    not two (#1207)."""
    data_home = _data_home() if data_home is None else data_home
    extension = data_home / "gnome-shell" / "extensions" / GNOME_EXTENSION_ID
    if extension.is_dir():
        exe = which("gnome-extensions")
        if exe is None:
            return "gnome"  # dir present, no tooling to ask: the shell owns it
        try:
            out = subprocess.run(
                [exe, "list", "--enabled"], capture_output=True, text=True, timeout=10
            )
        except (OSError, subprocess.SubprocessError):
            return "gnome"
        return "gnome" if GNOME_EXTENSION_ID in out.stdout else None
    applet = data_home / "plasma" / "plasmoids" / KDE_APPLET_ID
    if applet.is_dir() and _plasma_panel_reference():
        return "kde"
    return None


def detect_desktop(env=None, which=shutil.which) -> str | None:
    """'kde' or 'gnome' for the session's desktop, None when neither is
    identifiable. ``XDG_CURRENT_DESKTOP`` / ``XDG_SESSION_DESKTOP`` win
    (tokenised on ':', so 'ubuntu:GNOME' and 'KDE:…' both resolve); the
    binary fallback covers sessions that do not set them. KDE takes
    precedence when both signals disagree — deterministic, and a session
    with both binaries installed still gets one add-on."""
    env = os.environ if env is None else env
    for var in ("XDG_CURRENT_DESKTOP", "XDG_SESSION_DESKTOP"):
        tokens = [
            token.strip().upper()
            for token in env.get(var, "").split(":")
            if token.strip()
        ]
        if "KDE" in tokens or "PLASMA" in tokens:
            return "kde"
        if "GNOME" in tokens:
            return "gnome"
    if which("plasmashell") or which("kpackagetool"):
        return "kde"
    if which("gnome-extensions"):
        return "gnome"
    return None


def _data_home() -> Path:
    return xdg_base("XDG_DATA_HOME", ".local", "share")


def _source(name: str) -> Path:
    """The bundled add-on tree ('applet' / 'gnome-extension') as a real
    filesystem path — the package installs unzipped, so importlib
    resources resolve into the venv or the checkout."""
    try:
        path = Path(os.fspath(files("type_as_you_speak") / "data" / name))
    except (TypeError, ValueError) as e:
        raise RuntimeError(
            f"bundled add-on source {name!r} is not a filesystem path"
        ) from e
    if not path.is_dir():
        raise FileNotFoundError(f"bundled add-on source missing: {name}")
    return path


def _guard_destination(dest: Path) -> None:
    """Refuse to clobber a foreign tree: a destination that exists without
    the add-on's own ``metadata.json`` is not ours (install.sh's pre-check,
    kept here so every entry point shares it)."""
    if dest.exists() and not (dest / "metadata.json").is_file():
        raise ValueError(
            f"unexpected existing path at {dest} — check its contents before installing"
        )


def _replace_tree(source: Path, dest: Path) -> None:
    if dest.exists():
        shutil.rmtree(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(source, dest)


def install_kde(data_home: Path | None = None) -> AddonResult:
    """Install the Plasma applet plus the icon-theme status pair it
    resolves through. Adding the widget to the panel stays manual —
    Plasma has no supported CLI for it."""
    data_home = _data_home() if data_home is None else data_home
    dest = data_home / "plasma" / "plasmoids" / KDE_APPLET_ID
    _guard_destination(dest)
    _replace_tree(_source("applet"), dest)
    icon_dir = data_home / "icons" / "hicolor" / "scalable" / "apps"
    icon_dir.mkdir(parents=True, exist_ok=True)
    icons = []
    for name in KDE_ICONS:
        target = icon_dir / name
        shutil.copy2(files("type_as_you_speak") / "icons" / name, target)
        icons.append(target)
    return AddonResult(
        "kde",
        installed=[dest, *icons],
        note="right-click the panel → Add Widgets… → 'type-as-you-speak' → add",
    )


def install_gnome(
    data_home: Path | None = None,
    *,
    run=subprocess.run,
    which=shutil.which,
) -> AddonResult:
    """Install the GNOME Shell extension and enable it, when the shell's
    tooling is present. A failed/absent enable leaves the files installed
    and says so — the extension still lands with one command."""
    data_home = _data_home() if data_home is None else data_home
    dest = data_home / "gnome-shell" / "extensions" / GNOME_EXTENSION_ID
    _guard_destination(dest)
    _replace_tree(_source("gnome-extension"), dest)
    result = AddonResult("gnome", installed=[dest])
    enable = f"gnome-extensions enable {GNOME_EXTENSION_ID}"
    if not which("gnome-extensions"):
        result.note = f"gnome-extensions not found — enable with: {enable}"
        return result
    completed = run(
        ["gnome-extensions", "enable", GNOME_EXTENSION_ID],
        capture_output=True,
        text=True,
        check=False,
    )
    result.enabled = completed.returncode == 0
    if not result.enabled:
        # #1152: the shell scans extension directories only at login, so a
        # directory placed mid-session is unknown to the running shell and
        # the enable fails with "does not exist" — re-running the command in
        # this session fails identically. Word the note for that case: the
        # extension takes effect at the next login, where the enable works.
        output = f"{completed.stderr or ''}{completed.stdout or ''}".lower()
        if "doesn't exist" in output or "does not exist" in output:
            result.note = (
                f"extension installed — the shell scans extension directories "
                f"at login, so the extension takes effect at your next login; "
                f"enable it there with: {enable} (or the Extensions app)"
            )
        else:
            result.note = (
                f"extension installed but not enabled — enable it with: {enable}"
            )
    return result


def install_for(desktop: str, data_home: Path | None = None) -> AddonResult:
    if desktop == "kde":
        return install_kde(data_home)
    if desktop == "gnome":
        return install_gnome(data_home)
    raise ValueError(f"unknown desktop: {desktop!r}")


def print_result(result: AddonResult) -> None:
    for path in result.installed:
        print(console.ok_line(path))
    if result.enabled is True:
        print(console.ok_line(f"enabled {GNOME_EXTENSION_ID}"))
    if result.note:
        print(console.note(result.note))


def main(argv=None) -> int:
    """``python -m type_as_you_speak.addons [--kde] [--gnome]`` — the
    install.sh entry point. With no flag, the detected desktop's add-on
    is installed; a detected-desktop miss is a skip, not an error."""
    parser = argparse.ArgumentParser(
        prog="tays addons",
        description="Install the KDE Plasma applet / GNOME Shell extension "
        "(detected desktop, or forced with --kde/--gnome).",
    )
    parser.add_argument("--kde", action="store_true", help="install the KDE applet")
    parser.add_argument(
        "--gnome", action="store_true", help="install the GNOME Shell extension"
    )
    args = parser.parse_args(argv)
    targets = []
    if args.kde:
        targets.append("kde")
    if args.gnome:
        targets.append("gnome")
    if not targets:
        desktop = detect_desktop()
        if desktop is None:
            print(
                console.info_line(
                    "no KDE Plasma or GNOME desktop detected — skipping"
                    " the panel add-on"
                )
            )
            return 0
        targets = [desktop]
    failed = False
    for desktop in targets:
        try:
            print_result(install_for(desktop))
        except (OSError, ValueError) as e:
            print(console.fail_note(str(e)))
            failed = True
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
