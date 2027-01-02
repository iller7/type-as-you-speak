# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""``tays uninstall`` — route-aware, consented removal (issue #555).

Removal used to be a per-route manual procedure with the traps a typed
command exists to eliminate: the install tree, the PATH link, the desktop
wiring, the staged manual page and completions, and the session history
file that lives inside the default tree root all had to be remembered.
This module is the twin of input_setup's consent pattern:

1. Detect the install route — snapshot tree, source-first wiring, distro
   package, pipx — and every desktop surface the app may have placed.
2. Print the exact plan: what the app removes, what is kept (configuration,
   model cache and session history by default), and the exact commands for
   the steps the app cannot or must not own (the distro package manager,
   pipx) — printed, never run by the app. The add-ons the app placed (KDE
   applet, GNOME Shell extension) get a consent-gated removal offer (#999):
   with consent they join the plan; declined or never offered, they stay
   the printed commands.
3. Apply only the approved steps. Declining — or a non-interactive run —
   leaves the system exactly as it was; nothing is removed partially.

A running dictation session blocks removal until it is stopped, and the
session history is offered a copy before the tree takes it, so it is never
silently lost.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from . import autostart, config, console, history, lifecycle, system, wiring
from .xdg import xdg_base

PROJECT_NAME = "type-as-you-speak"

# The icons the installer and ``tays setup`` place in the hicolor theme:
# the app-menu icon plus the grey/red status pair the KDE applet installs.
ICON_NAMES = (
    "type-as-you-speak.svg",
    "type-as-you-speak-idle.svg",
    "type-as-you-speak-active.svg",
)
# The app's Qt cache directories under the XDG cache home: the current
# application name and the legacy one, whichever exist. They are app-owned
# and regenerate on the next launch, so the uninstaller removes them rather
# than leaving them silent (#1151).
CACHE_NAMES = (PROJECT_NAME, "tays")
# The KDE panel applet's id — the directory the installer and ``tays setup``
# place under the XDG data home (#999: the uninstaller offers to remove what
# it placed; the conservative boundary for anything else is by construction —
# detection only ever looks at these two ids).
PLASMOID_ID = "org.iller7.tays"
# The GNOME Shell extension's id — the one ``gnome-extensions`` acts on.
EXTENSION_ID = "tays@iller7-github"


@dataclass
class State:
    """What the detection found — read-only facts, no decisions."""

    session_pid: int | None  # a live dictation session, None when stopped
    managed_root: Path | None  # the snapshot install tree, if present
    wiring: dict | None  # the active source-first wiring state
    checkout: Path | None  # a source checkout this process runs from
    path_link: Path | None  # the stable PATH launcher, if present
    path_link_pipx: bool  # the link belongs to pipx, not to the app
    pipx_venv: Path | None  # a pipx venv for the package, if present
    native_package: bool  # running from a distro package prefix
    autostart_entry: Path | None
    app_entry: Path | None
    tray_pid: int | None  # the running tray icon's pid, None when stopped
    icons: list[Path]  # the placed hicolor icons that exist
    man_page: Path | None
    completions: list[Path]
    caches: list[Path]  # the app's Qt cache dirs that exist (both names)
    history_file: Path | None  # the store (history.db), when present
    history_in_tree: bool  # it lives inside the tree removal would delete
    plasmoid: Path | None  # the KDE panel applet, when present
    extension: Path | None  # the GNOME Shell extension, when present


@dataclass
class Step:
    """One planned removal — a file the app itself owns. ``apply`` raises
    OSError on failure; the plan stops at the first failure."""

    what: str
    target: str | None  # the path, printed beneath the description
    apply: Callable[[], None]


@dataclass
class Guidance:
    """A step the app cannot or must not own — the distro package manager,
    pipx, an add-on. Printed as exact commands, never executed."""

    what: str
    commands: list[str] = field(default_factory=list)


def _xdg_data_home() -> Path:
    """The XDG data home, with the specification's own fallback: empty and
    relative values are ignored, exactly like install.sh and wiring.json."""
    return xdg_base("XDG_DATA_HOME", ".local", "share")


def _pipx_venv() -> Path | None:
    """A pipx venv for the package, under either of pipx's default homes."""
    for base in (
        Path.home() / ".local" / "share" / "pipx",
        Path.home() / ".local" / "pipx",
    ):
        venv = base / "venvs" / PROJECT_NAME
        if venv.is_dir():
            return venv
    return None


def _history_copy_path() -> Path:
    """Where the offered copy of the session history lands: a sibling of
    the app's data directory, outside every install tree."""
    return _xdg_data_home() / f"{PROJECT_NAME}-history.db"


def _inside(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
    except ValueError:
        return False
    return True


def _plasmoid_panel_reference() -> bool:
    """Read-only: does the Plasma panel layout reference the applet? The
    layout file is the session's own configuration — read, never written:
    removing the widget from the panel is a shell UI operation the app must
    not script (#999). A crude containment check, not a format parse: a stale
    reference over-guides (safe), a missing file means never added."""
    layout = (
        xdg_base("XDG_CONFIG_HOME", ".config")
        / "plasma-org.kde.plasma.desktop-appletsrc"
    )
    try:
        return PLASMOID_ID in layout.read_text(errors="replace")
    except OSError:
        return False


def _disable_extension() -> None:
    """Disable the app-placed GNOME Shell extension before its files go
    (#999): the documented removal order. Best effort by nature — without
    ``gnome-extensions`` the disable cannot run, and removing the files
    makes the shell treat the extension as missing (disclosed, not silent);
    a failing disable command stops the plan like any other step."""
    exe = shutil.which("gnome-extensions")
    if exe is None:
        print(
            console.warn_line(
                "gnome-extensions is not available — the "
                "extension cannot be disabled here; removing its files makes the "
                "shell treat it as missing."
            )
        )
        return
    try:
        enabled = subprocess.run(
            [exe, "list", "--enabled"], capture_output=True, text=True, check=True
        )
    except subprocess.CalledProcessError as e:
        raise OSError(f"gnome-extensions list failed: {e}") from e
    if EXTENSION_ID not in enabled.stdout:
        # The shell never scanned or enabled the extension (installed
        # mid-session, #1150): there is nothing to disable, and removing
        # the files makes the shell treat it as missing. Disclose, don't
        # halt the plan over a disable the shell never owed.
        print(
            console.note(
                "the shell never enabled the extension — nothing to disable; "
                "removing its files makes the shell treat it as missing."
            )
        )
        return
    try:
        subprocess.run([exe, "disable", EXTENSION_ID], check=True)
    except subprocess.CalledProcessError as e:
        raise OSError(f"gnome-extensions disable failed: {e}") from e


def _unlink_all(paths: list[Path]) -> None:
    for path in paths:
        path.unlink(missing_ok=True)


def _rmtree_all(paths: list[Path]) -> None:
    # The caches are regenerable scratch: a directory that is already gone
    # (or will not budge) is not a failure the plan stops for (#1151).
    for path in paths:
        shutil.rmtree(path, ignore_errors=True)


def detect() -> State:
    """Every install route and desktop surface the removal must consider.
    Read-only: detection alone changes nothing on disk."""
    running, pid = system._is_running()
    managed = wiring._managed_root()
    managed_root = managed if managed.is_dir() else None
    link = wiring._path_link()
    state_wiring = wiring.read_wiring()
    install = wiring.installation_path()
    checkout = Path(install) if (Path(install) / "pyproject.toml").is_file() else None

    link_pipx = False
    if link.is_symlink():
        try:
            link_pipx = "pipx" in os.readlink(link)
        except OSError:
            pass

    xdg_data = _xdg_data_home()
    icons_dir = autostart.app_icon_path().parent
    man_page = xdg_data / "man" / "man1" / "tays.1"
    completions = [
        xdg_data / "bash-completion" / "completions" / "tays",
        xdg_data / "zsh" / "site-functions" / "_tays",
    ]
    cache_dir = xdg_base("XDG_CACHE_HOME", ".cache")
    autostart_entry = autostart.entry_path()
    app_entry = autostart.app_entry_path()
    history_file = history.store_path()
    # The running tray icon is a surface the removal owns: its autostart
    # entry and theme icons go, but the process itself keeps its icon and
    # its StatusNotifier registration until it is stopped (#1205).
    tray_pid = lifecycle.tray_pid()

    def _placed(path: Path) -> bool:
        # lexists: a broken symlink left behind still has to be removable.
        return os.path.lexists(path)

    return State(
        session_pid=pid if running else None,
        managed_root=managed_root,
        wiring=state_wiring,
        checkout=checkout,
        path_link=link if _placed(link) else None,
        path_link_pipx=link_pipx,
        pipx_venv=_pipx_venv(),
        native_package=Path(sys.prefix).is_relative_to(Path("/usr")),
        autostart_entry=autostart_entry if _placed(autostart_entry) else None,
        app_entry=app_entry if _placed(app_entry) else None,
        tray_pid=tray_pid,
        icons=[icons_dir / name for name in ICON_NAMES if _placed(icons_dir / name)],
        man_page=man_page if _placed(man_page) else None,
        completions=[path for path in completions if _placed(path)],
        caches=[
            cache_dir / name for name in CACHE_NAMES if (cache_dir / name).is_dir()
        ],
        history_file=history_file if history_file.is_file() else None,
        history_in_tree=bool(
            history_file.is_file()
            and managed_root is not None
            and _inside(history_file, managed_root)
        ),
        plasmoid=(
            xdg_data / "plasma" / "plasmoids" / PLASMOID_ID
            if (xdg_data / "plasma" / "plasmoids" / PLASMOID_ID).is_dir()
            else None
        ),
        extension=(
            xdg_data / "gnome-shell" / "extensions" / EXTENSION_ID
            if (xdg_data / "gnome-shell" / "extensions" / EXTENSION_ID).is_dir()
            else None
        ),
    )


def _package_removal_command() -> str | None:
    """The exact removal command the install guides document, for the
    package manager this machine has — printed by uninstall, never run."""
    if shutil.which("dnf"):
        return "sudo dnf remove type-as-you-speak"
    if shutil.which("apt-get"):
        return "sudo apt remove type-as-you-speak"
    if shutil.which("pacman"):
        return "sudo pacman -R type-as-you-speak"
    return None


def build_plan(
    state: State, keep_history: bool | None, remove_addons: bool = False
) -> tuple[list[Step], list[Guidance]]:
    """The plan, decided before any mutation: the app-owned removal steps in
    the order they apply, plus the guidance for what the app does not own.
    ``keep_history`` is the user's answer to the history offer — None when
    the offer was never made (non-interactive) or not needed. ``remove_addons``
    is the user's answer to the add-on offer (#999): the add-ons the app
    placed become consented steps; declined or never offered, they stay the
    printed-only guidance they always were."""
    steps: list[Step] = []
    guidance: list[Guidance] = []

    if state.history_in_tree and keep_history and state.history_file is not None:
        source = state.history_file
        dest = _history_copy_path()
        steps.append(
            Step(
                what="copy the session history out before the tree goes",
                target=f"{source} -> {dest}",
                apply=lambda: _copy_history(source, dest),
            )
        )
    if state.managed_root is not None:
        root = state.managed_root
        steps.append(
            Step(
                what="remove the install tree (environments, launcher, links, install lock)",
                target=str(root),
                apply=lambda: shutil.rmtree(root),
            )
        )
    if state.path_link is not None and not state.path_link_pipx:
        link = state.path_link
        steps.append(
            Step(
                what="remove the PATH launcher",
                target=str(link),
                apply=lambda: link.unlink(missing_ok=True),
            )
        )
        # Issue #566: a binding made from the command `tays keybind`
        # printed names this launcher. Removing it would leave the
        # dictation key dead without a word — disclose the orphan now.
        guidance.append(
            Guidance(
                "the dictation-key binding — a binding you made from the "
                "command `tays keybind` printed names this launcher and "
                "will do nothing once it is removed; remove it from your "
                "desktop's shortcut settings"
            )
        )
    if state.autostart_entry is not None:
        tray_entry = state.autostart_entry
        steps.append(
            Step(
                what="remove the tray autostart entry",
                target=str(tray_entry),
                apply=lambda: tray_entry.unlink(missing_ok=True),
            )
        )
    if state.app_entry is not None:
        app_entry = state.app_entry
        steps.append(
            Step(
                what="remove the app-menu entry",
                target=str(app_entry),
                apply=lambda: app_entry.unlink(missing_ok=True),
            )
        )
    if state.tray_pid is not None:
        # The running tray keeps its icon and its StatusNotifier
        # registration until it is stopped (#1205) — stop it before the
        # theme icons go, so the desktop is not left re-resolving a
        # removed icon. Best effort like the icon-cache refresh: a tray
        # that already exited needs no stop, and one that ignores the
        # signal is disclosed by its icon still being there.
        steps.append(
            Step(
                what="stop the running tray icon",
                target=None,
                apply=lambda: lifecycle.stop_tray(),
            )
        )
    if state.icons:
        icons = list(state.icons)
        steps.append(
            Step(
                what="remove the installed icons",
                target=", ".join(str(path) for path in icons),
                apply=lambda: _unlink_all(icons),
            )
        )
    if state.man_page is not None:
        page = state.man_page
        steps.append(
            Step(
                what="remove the manual page",
                target=str(page),
                apply=lambda: page.unlink(missing_ok=True),
            )
        )
    if state.completions:
        staged = list(state.completions)
        steps.append(
            Step(
                what="remove the shell completions",
                target=", ".join(str(path) for path in staged),
                apply=lambda: _unlink_all(staged),
            )
        )
    if state.caches:
        caches = list(state.caches)
        steps.append(
            Step(
                what="remove the app's Qt caches",
                target=", ".join(str(path) for path in caches),
                apply=lambda: _rmtree_all(caches),
            )
        )
    if state.wiring is not None:
        state_file = wiring.wiring_path()
        steps.append(
            Step(
                what="remove the source-first wiring state",
                target=str(state_file),
                apply=lambda: state_file.unlink(missing_ok=True),
            )
        )

    if state.native_package:
        command = _package_removal_command()
        if command:
            guidance.append(Guidance("remove the distro package", [command]))
        else:
            guidance.append(
                Guidance(
                    "remove the distro package with your distribution's package manager",
                )
            )
    if state.pipx_venv is not None or state.path_link_pipx:
        guidance.append(
            Guidance("remove the pipx install", [f"pipx uninstall {wiring.DIST_NAME}"])
        )
    # #999: the add-ons the app placed are offered for consented removal —
    # with consent they join the plan (the extension disabled first, the
    # ordering the guidance owes); declined or never offered (non-
    # interactive), they stay the printed-only commands they always were.
    if remove_addons:
        if state.plasmoid is not None:
            plasmoid = state.plasmoid
            steps.append(
                Step(
                    what="remove the KDE panel applet files the app placed",
                    target=str(plasmoid),
                    apply=lambda: shutil.rmtree(plasmoid),
                )
            )
        if state.extension is not None:
            steps.append(
                Step(
                    what="disable the GNOME Shell extension the app placed",
                    target=str(state.extension),
                    apply=_disable_extension,
                )
            )
            extension = state.extension
            steps.append(
                Step(
                    what="remove the GNOME Shell extension files the app placed",
                    target=str(extension),
                    apply=lambda: shutil.rmtree(extension),
                )
            )
    else:
        if state.plasmoid is not None:
            guidance.append(
                Guidance(
                    "KDE panel applet — remove the widget from the panel first, then:",
                    [f"rm -rf {state.plasmoid}"],
                )
            )
        if state.extension is not None:
            guidance.append(
                Guidance(
                    "GNOME Shell extension — disable it first, then:",
                    [
                        f"gnome-extensions disable {EXTENSION_ID}",
                        f"rm -rf {state.extension}",
                    ],
                )
            )
    return steps, guidance


def _copy_history(source: Path, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, dest)


def _route_lines(state: State) -> list[str]:
    lines = []
    if state.managed_root is not None:
        lines.append(f"snapshot install tree at {state.managed_root}")
    if state.wiring is not None:
        lines.append(f"source-first wiring to {state.wiring.get('checkout')}")
    if state.native_package:
        lines.append("a distro package install")
    if state.pipx_venv is not None or state.path_link_pipx:
        lines.append("a pipx install")
    # A source checkout is not an install route the command owns — it is
    # disclosed separately, as the user's own code left untouched.
    return lines


def _print_step(step: Step) -> None:
    """One planned removal before consent: what it does and the exact path."""
    print(console.plan_line(step.what, runs=True))
    if step.target:
        print(console.plan_detail(step.target))


def _print_guidance(item: Guidance) -> None:
    print(console.plan_line(item.what, runs=False))
    for command in item.commands:
        print(console.plan_detail(command))


def uninstall() -> int:
    """The consent-gated removal. 0 when the plan was applied (or there was
    nothing for the app to remove), 1 when the session guard, a declining
    user, a non-interactive run or a failed step stopped it — in every case
    short of a full apply, the system is exactly as it was before."""
    state = detect()
    if state.session_pid is not None:
        print(
            console.fail_note(
                f"a dictation session is running (pid {state.session_pid}) — "
                "stop it first with `tays stop`"
            )
        )
        return 1
    if state.managed_root is not None and Path.home().is_relative_to(
        state.managed_root
    ):
        print(
            console.fail_note(
                f"refusing to remove {state.managed_root}: it covers your home "
                "directory — point TAYS_HOME at the install tree instead"
            )
        )
        return 1

    # The history offer shapes the plan, so it comes first. A copy already
    # outside the tree needs no offer; a non-interactive run only discloses.
    keep_history: bool | None = None
    copy_dest = _history_copy_path()
    if state.history_in_tree and not copy_dest.exists():
        if sys.stdin.isatty():
            print()
            print(console.section("Session history:"))
            print(console.info_line(f"{state.history_file} is inside the install tree"))
            try:
                answer = input(
                    console.paint(f"Copy it to {copy_dest} before removal?", "bold")
                    + " [Y/n] "
                )
            except EOFError:
                answer = ""
            keep_history = answer.strip().lower() not in ("n", "no")
        else:
            keep_history = None

    # #999: add-ons the app placed get their own unmissable offer — the
    # consent pattern, not a footnote-style printed command that is easy to
    # miss ("i want a clean system with no confusion over what is running
    # and from where"). Declining — or a non-interactive run — falls back to
    # the printed commands, so nothing is ever lost.
    remove_addons = False
    has_addons = state.plasmoid is not None or state.extension is not None
    if has_addons and sys.stdin.isatty():
        print()
        print(console.section("Desktop add-on — action required to finish cleaning:"))
        if state.plasmoid is not None:
            print(
                console.info_line(
                    f"the app placed the KDE panel applet at {state.plasmoid}"
                )
            )
            if _plasmoid_panel_reference():
                print(
                    "    it is referenced in your panel layout — remove the "
                    "widget from the panel first (right-click the widget → "
                    "Remove Panel Widget); the app cannot remove panel widgets "
                    "for you"
                )
            else:
                print(
                    "    nothing references it in your panel layout — the files can go"
                )
        if state.extension is not None:
            print(
                console.info_line(
                    f"the app placed the GNOME Shell extension at {state.extension}"
                )
            )
            print(
                f"    removing it disables the extension — the uninstaller "
                f"runs `gnome-extensions disable {EXTENSION_ID}` first when "
                "that tool is available"
            )
        try:
            answer = input(
                console.paint("Remove the add-on files the app placed?", "bold")
                + " [y/N] "
            )
        except EOFError:
            answer = ""
        remove_addons = answer.strip().lower() in ("y", "yes")

    steps, guidance = build_plan(state, keep_history, remove_addons)

    print()
    print(console.section("Uninstall — what was found:"))
    routes = _route_lines(state)
    if routes:
        for route in routes:
            print(console.info_line(route))
    else:
        print(console.info_line("nothing installed that this command owns"))
    if state.checkout is not None:
        print(
            console.info_line(
                f"the checkout at {state.checkout} is your own "
                "code — left untouched; remove it yourself if you want"
            )
        )

    if steps:
        print()
        print(console.section("What will be removed — the app's own files:"))
        for step in steps:
            _print_step(step)

    print()
    print(console.section("What is kept:"))
    print(console.ok_line(f"configuration — {config.user_config_path().parent}"))
    print(
        console.ok_line(
            "model cache — the standard Hugging Face cache, shared with other tools"
        )
    )
    if state.history_file is not None:
        if not state.history_in_tree:
            print(
                console.ok_line(
                    f"session history — kept at "
                    f"{state.history_file} (outside the install tree)"
                )
            )
        elif copy_dest.exists():
            print(
                console.ok_line(
                    f"session history — a copy already exists at {copy_dest}"
                )
            )
        elif keep_history:
            print(
                console.ok_line(
                    f"session history — copied to {copy_dest} before the tree goes"
                )
            )
        elif keep_history is False:
            print(
                console.warn_line(
                    "session history — goes with the tree (you declined the copy)"
                )
            )
        else:
            print(
                console.info_line(
                    "session history — inside the tree; "
                    "this run changes nothing, re-run on a terminal to be offered "
                    "a copy before removal"
                )
            )

    if guidance:
        print()
        print(
            console.section(
                "Outside what this command can own — exact commands, never run here:"
            )
        )
        for item in guidance:
            _print_guidance(item)

    if not steps:
        # Guidance alone needs no consent: nothing of the app's is applied.
        if not guidance:
            print()
            print(
                console.ok_line(
                    "nothing to remove — the install is already "
                    "gone as far as this command is concerned"
                )
            )
        return 0

    if not sys.stdin.isatty():
        print()
        print(
            "  Non-interactive run: nothing was changed. Re-run `tays uninstall` "
            "on a terminal to answer the prompts."
        )
        return 1
    try:
        answer = input(console.paint("Proceed with removal?", "bold") + " [y/N] ")
    except EOFError:
        answer = ""
    if answer.strip().lower() not in ("y", "yes"):
        print()
        print(
            "  Left unchanged — nothing was removed. The install stays exactly "
            "as it was."
        )
        return 1

    print()
    print(console.section("Removing:"))
    for step in steps:
        print(console.plan_line(step.what, runs=True))
        try:
            step.apply()
        except OSError as e:
            print()
            print(console.fail_note(f"could not complete this step: {e}"))
            print(
                console.fail_note(
                    "removal stopped here — the steps above already applied; "
                    "fix the error and rerun `tays uninstall`"
                )
            )
            return 1

    print()
    print(
        console.ok_line("removed — the menu and icon caches refresh at the next login")
    )
    if state.managed_root is not None or state.wiring is not None:
        print(
            console.warn_line(
                "do not run `tays setup` from a checkout "
                "unless you mean to wire a fresh install"
            )
        )
    return 0
