# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""Source-first wiring (issue #469): make a source checkout authoritative
for every desktop surface — the tray autostart entry, the app-menu entry,
the PATH ``tays`` link and (on a managed snapshot install) the venv link
the snapshot launcher runs through — and revert the same wiring.

The product owns the wiring: ``tays use-checkout <path>`` and
``tays use-snapshot`` change and restore the links instead of the user
hand-editing them, and every surface discloses where the install lives and
which checkout a wiring points at (``report()``), so drift is visible
before a session misbehaves. ``install.sh`` takes an active wiring over
with explicit disclosure; ``--prune``/``--rollback`` refuse over it.
"""

import json
import os
from pathlib import Path
import subprocess
import sys

from . import autostart
from .xdg import xdg_base

PROJECT_NAME = "type-as-you-speak"

# The distribution name — pyproject's [project].name, the package name on
# PyPI and in pip/pipx commands. It is deliberately NOT PROJECT_NAME above:
# the data, state and venv directories keep the repository's name, so
# existing installs and install.sh stay compatible with the rename.
DIST_NAME = "tays"


class WiringError(RuntimeError):
    """A wiring request that would leave a desktop surface inconsistent —
    the refusal names what stands in the way and how to move it aside."""


def wiring_path() -> Path:
    """The wiring state file: ``$XDG_STATE_HOME/type-as-you-speak/wiring.json``.

    The XDG base directory specification ignores empty and relative values;
    install.sh mirrors this fallback, so the two never disagree on the file.
    """
    return xdg_base("XDG_STATE_HOME", ".local", "state") / PROJECT_NAME / "wiring.json"


def read_wiring() -> dict | None:
    """The active wiring state, or None when no wiring is active. A corrupt
    state file must not brick the surfaces: it reads as no wiring."""
    try:
        state = json.loads(wiring_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(state, dict) or not state.get("checkout"):
        return None
    return state


def _managed_root() -> Path:
    """Where install.sh installs: ``TAYS_HOME``, else the default data dir."""
    return Path(
        os.environ.get("TAYS_HOME") or Path.home() / ".local" / "share" / PROJECT_NAME
    )


def _path_link() -> Path:
    """The stable PATH launcher the desktop entries run — install.sh's
    ``BIN_DIR``/``BIN_LINK``."""
    return Path.home() / ".local" / "bin" / "tays"


def current_checkout(package_file: str | None = None) -> Path | None:
    """The checkout this process's package lives under, or None when the
    package is an installed product (pipx / wheel / source snapshot). The
    first ``pyproject.toml`` found walking up decides: one naming the
    project is a checkout, any other ends the search."""
    here = Path(package_file or __file__)
    for parent in here.parents:
        pyproject = parent / "pyproject.toml"
        if pyproject.is_file():
            try:
                import tomllib

                with pyproject.open("rb") as handle:
                    name = tomllib.load(handle).get("project", {}).get("name", "")
            except (OSError, ValueError):
                name = ""
            return parent if name == DIST_NAME else None
    return None


def installation_path(package_file: str | None = None) -> str:
    """Where this process's type_as_you_speak lives, for disclosure:

    1. a checkout — the package file sits under a tree whose
       ``pyproject.toml`` names the project;
    2. a managed snapshot — the first ancestor that looks like install.sh's
       root (the ``tays`` launcher beside a ``venv`` link);
    3. ``TAYS_HOME`` when set;
    4. the interpreter prefix.

    A managed install wired source-first runs the checkout's venv python, so
    its installation path derives to the checkout; a mismatch with the wired
    checkout is exactly the drift the surfaces must show."""
    checkout = current_checkout(package_file)
    if checkout is not None:
        return str(checkout)
    here = Path(package_file or __file__)
    # (2) A managed snapshot root: the launcher beside the venv link.
    for parent in here.parents:
        if (parent / "tays").is_file() and os.path.lexists(parent / "venv"):
            return str(parent)
    # (3) An explicit install root, (4) the interpreter prefix.
    tays_home = os.environ.get("TAYS_HOME")
    if tays_home:
        return tays_home
    return sys.prefix


def report() -> dict:
    """The disclosure every surface carries: where this install lives, which
    checkout a source-first wiring points at, whether the two disagree, and
    the build identity of the running code (#911): the short commit for a
    source checkout, None for a packaged install (never a fabricated hash —
    the version is then the identity). Additive to the status contract (the
    #436 pattern): older consumers ignore unknown fields."""
    state = read_wiring()
    install = installation_path()
    wired = state["checkout"] if state else None
    return {
        "install_path": install,
        "wired_checkout": wired,
        "wiring_mismatch": bool(wired) and wired != install,
        "build": build_id(),
    }


def _git_dir(root: Path) -> Path | None:
    """The git directory of a checkout: ``.git`` itself, or the directory a
    ``.git`` pointer file names (worktrees). None when neither exists."""
    git = root / ".git"
    if git.is_file():
        try:
            line = git.read_text(encoding="utf-8").strip()
        except OSError:
            return None
        if not line.startswith("gitdir: "):
            return None
        target = Path(line.split("gitdir: ", 1)[1].strip())
        return target if target.is_absolute() else root / target
    return git if git.is_dir() else None


def build_id() -> str | None:
    """The short commit hash this process runs from, or None.

    Issue #840: a window's rendering is determined by the code it loaded at
    launch, so the About disclosure names that build — the short hash when
    running from a git checkout, nothing when packaged (the header's version
    is then the identity). Read from the git directory directly (loose ref,
    packed ref, detached HEAD, worktree pointer — and a linked worktree's
    refs, which live in the common dir it names, #849); a missing or
    unreadable metadata degrades to None rather than failing the window."""
    root = current_checkout()
    if root is None:
        return None
    git = _git_dir(root)
    if git is None:
        return None
    try:
        head = (git / "HEAD").read_text(encoding="utf-8").strip()
    except OSError:
        return None
    if not head.startswith("ref: "):
        return head[:7] if head else None
    ref = head[len("ref: ") :].strip()
    # A linked worktree's git dir holds HEAD, but the refs live in the
    # common dir it points at (#849) — follow the commondir file so the
    # lookup covers both, loose ref first then packed-refs.
    dirs = [git]
    common = git / "commondir"
    if common.is_file():
        try:
            target = (git / common.read_text(encoding="utf-8").strip()).resolve()
        except OSError:
            target = None
        if target is not None and target.is_dir():
            dirs.append(target)
    for d in dirs:
        loose = d / ref
        if loose.is_file():
            try:
                return loose.read_text(encoding="utf-8").strip()[:7]
            except OSError:
                return None
    for d in dirs:
        packed = d / "packed-refs"
        if packed.is_file():
            try:
                for line in packed.read_text(encoding="utf-8").splitlines():
                    if line.startswith("#") or line.startswith("^"):
                        continue
                    parts = line.split()
                    if len(parts) == 2 and parts[1] == ref:
                        return parts[0][:7]
            except OSError:
                return None
    return None


def _checkout_root(path: str) -> Path:
    root = Path(path).expanduser().resolve()
    pyproject = root / "pyproject.toml"
    if not root.is_dir() or not pyproject.is_file():
        raise WiringError(f"{root} is not a {DIST_NAME} checkout (no pyproject.toml)")
    try:
        import tomllib

        with pyproject.open("rb") as handle:
            name = tomllib.load(handle).get("project", {}).get("name", "")
    except (OSError, ValueError):
        name = ""
    if name != DIST_NAME:
        raise WiringError(f"{root} is not a {DIST_NAME} checkout")
    return root


def _check_checkout_venv(root: Path) -> None:
    """The checkout must be runnable as-is: its venv's python imports the
    package and answers the version check, and its ``tays`` console script
    exists (the PATH link points at it)."""
    venv = root / ".venv"
    python = venv / "bin" / "python"
    if not venv.is_dir():
        raise WiringError(f"{root} has no .venv — run `uv sync` in the checkout first")
    if not python.is_file() or not os.access(python, os.X_OK):
        raise WiringError(
            f"{python} is missing or not executable — run `uv sync` in the checkout first"
        )
    try:
        out = subprocess.run(
            [str(python), "-I", "-m", "type_as_you_speak", "--version"],
            capture_output=True,
            text=True,
            timeout=30,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        out = ""
    if not out.strip().startswith(DIST_NAME):
        # The CLI's --version line names the product ("tays Dictation …");
        # the distribution name is its prefix (#749 renamed the product,
        # and the check must name what the CLI actually answers).
        raise WiringError(
            f"{python} does not answer the version check — the checkout's venv "
            "cannot import type_as_you_speak; run `uv sync` in it first"
        )
    tays = venv / "bin" / "tays"
    if not tays.is_file() or not os.access(tays, os.X_OK):
        raise WiringError(f"{tays} is missing — run `uv sync` in the checkout first")


def _record_unmanaged_wiring(
    root: Path, *, path_link_created: bool, path_link_target: str
) -> None:
    """The wiring state for a checkout with no managed snapshot install:
    only the PATH link, no venv link to restore."""
    wiring_state = {
        "mode": "unmanaged",
        "checkout": str(root),
        "managed_root": None,
        "venv_link": None,
        "venv_original": None,
        "path_link_created": path_link_created,
        "path_link_target": path_link_target,
    }
    out = wiring_path()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(wiring_state, indent=2) + "\n", encoding="utf-8")


def wire_from_setup(package_file: str | None = None) -> dict:
    """Write the stable PATH launcher for a dev checkout, as ./install.sh
    does for a source install (#638): `tays setup` from a checkout must
    leave the same end state — bare `tays` on PATH and every desktop
    surface resolving through the stable link, including the panel add-on
    whose only candidates are the stable link, the snapshot venv and PATH.

    Only the unmanaged case is wired here. A managed snapshot install is
    never hijacked by a diagnostics command — switch explicitly with
    `tays use-checkout` — and a foreign ~/.local/bin/tays is never
    overwritten. Desktop entries are left to the caller, which writes them
    against the stable link once it exists.

    Returns an outcome dict for the caller to report: "outcome" is one of
    "wired", "already-wired", "snapshot-present", "foreign-link",
    "venv-unrunnable" or "not-a-checkout"; "link" names the stable
    launcher when relevant and "detail" carries the refusal reason."""
    root = current_checkout(package_file)
    if root is None:
        return {"outcome": "not-a-checkout"}
    # A managed install owns the stable launcher; setup does not take it
    # over (use_checkout does, explicitly and reversibly).
    if os.path.lexists(_managed_root() / "venv"):
        return {"outcome": "snapshot-present"}
    try:
        _check_checkout_venv(root)
    except WiringError as error:
        return {"outcome": "venv-unrunnable", "detail": str(error)}
    bin_link = _path_link()
    target = root / ".venv" / "bin" / "tays"
    if bin_link.is_symlink() and os.readlink(bin_link) == str(target):
        state = read_wiring()
        if not (state and state.get("checkout") == str(root)):
            _record_unmanaged_wiring(
                root, path_link_created=False, path_link_target=str(target)
            )
        return {"outcome": "already-wired", "link": str(bin_link)}
    if os.path.lexists(bin_link):
        return {
            "outcome": "foreign-link",
            "detail": (
                f"{bin_link} already exists and does not point at this"
                " checkout — move it aside before wiring"
            ),
        }
    bin_link.parent.mkdir(parents=True, exist_ok=True)
    bin_link.symlink_to(target)
    _record_unmanaged_wiring(root, path_link_created=True, path_link_target=str(target))
    return {"outcome": "wired", "link": str(bin_link)}


def use_checkout(path: str) -> None:
    """Make a source checkout authoritative for every desktop surface.

    On a managed snapshot install the ``venv`` environment link is re-pointed
    at the checkout's venv (the recorded original is restored by
    ``use_snapshot()``); elsewhere only the PATH link and the desktop entries
    change. Everything is validated before anything is mutated: a refusal
    leaves the desktop exactly as it was."""
    root = _checkout_root(path)
    _check_checkout_venv(root)
    managed = _managed_root()
    venv_link = managed / "venv"
    launcher = managed / "tays"
    bin_link = _path_link()
    state = read_wiring()

    # The plan, decided before any mutation.
    if venv_link.is_symlink():
        if launcher.is_file() and os.access(launcher, os.X_OK):
            mode = "managed"
            # The raw readlink string: relative targets stay relative and
            # the restore re-creates exactly what was there. A rewire must
            # not record the wired checkout as the original — when a wiring
            # is already active on this link, keep its recorded original.
            if (
                state
                and state.get("mode") == "managed"
                and state.get("venv_link") == str(venv_link)
                and "venv_original" in state
            ):
                venv_original = state["venv_original"]
            else:
                venv_original = os.readlink(venv_link)
        else:
            raise WiringError(
                f"{managed} looks like a managed install (its venv is an "
                "environment link) but the tays launcher is missing — re-run "
                "./install.sh to complete it before wiring"
            )
    elif venv_link.is_dir():
        raise WiringError(
            f"{venv_link} is a real directory (the legacy layout) — re-run "
            "./install.sh to rebuild the snapshot install before wiring"
        )
    else:
        mode = "unmanaged"
        venv_original = None

    # PATH-link ownership: a link this wiring created (or re-pointed) is the
    # wiring's to move; the installer's own link pointing at the snapshot
    # launcher stays; anything foreign is refused.
    if os.path.lexists(bin_link):
        if not bin_link.is_symlink():
            raise WiringError(
                f"{bin_link} exists and is not a type-as-you-speak link — "
                "move it aside before wiring"
            )
        target = os.readlink(bin_link)
        owned_by_wiring = bool(
            state
            and state.get("path_link_created")
            and target == state.get("path_link_target")
        )
        if not owned_by_wiring and target != str(launcher):
            raise WiringError(
                f"{bin_link} belongs to something else (it points at {target}) "
                "— move it aside before wiring"
            )
    link_target = (
        str(launcher) if mode == "managed" else str(root / ".venv" / "bin" / "tays")
    )

    # Mutate: the managed venv link becomes the checkout's venv. Managed mode
    # only comes from the plan's symlink branch, so there is a link to
    # replace.
    if mode == "managed":
        venv_link.unlink()
        venv_link.symlink_to(root / ".venv")
    # The PATH link: re-point the wiring's own, create it when absent, or
    # leave the installer's link in place.
    bin_link.parent.mkdir(parents=True, exist_ok=True)
    if os.path.lexists(bin_link):
        owned_by_wiring = bool(
            state
            and state.get("path_link_created")
            and os.readlink(bin_link) == state.get("path_link_target")
        )
        created = owned_by_wiring
        if owned_by_wiring:
            bin_link.unlink()
            bin_link.symlink_to(link_target)
    else:
        created = True
        bin_link.symlink_to(link_target)
    # The desktop entries always run the stable launcher: the checkout becomes
    # authoritative through what that link resolves to, never through a new
    # Exec line. The tray opt-out (Settings) is respected as ever.
    tray_entry, menu_entry, icon_installed, tray_hidden = (
        autostart.write_login_entries()
    )

    wiring_state = {
        "mode": mode,
        "checkout": str(root),
        "managed_root": str(managed) if mode == "managed" else None,
        "venv_link": str(venv_link) if mode == "managed" else None,
        "venv_original": venv_original,
        "path_link_created": created,
        "path_link_target": link_target,
    }
    out = wiring_path()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(wiring_state, indent=2) + "\n", encoding="utf-8")

    print(f"source-first wiring: {root} is now authoritative")
    if tray_entry is None:
        print("  tray entry  -> skipped: the package's system entry owns login")
    else:
        print(f"  tray entry  -> {tray_entry}" + (" (hidden)" if tray_hidden else ""))
    if menu_entry is None:
        print("  menu entry  -> skipped: the package's system entry exists")
    else:
        print(f"  menu entry  -> {menu_entry}")
    if menu_entry is not None and icon_installed is None:
        print("  note: the app icon could not be installed")
    print("  revert with: tays use-snapshot")


def use_snapshot() -> None:
    """Revert the source-first wiring: the snapshot install takes over again.

    Restores the recorded venv link, removes the PATH link this wiring
    created (anything else stays), rewrites the desktop entries and drops the
    wiring state. Idempotent: without an active wiring it says so and changes
    nothing."""
    state = read_wiring()
    if state is None:
        print("no source-first wiring is active — nothing to revert")
        return
    # The managed venv link goes back to the recorded original — the raw
    # readlink string, so relative targets stay relative. A removed original
    # must not leave a dangling link.
    if state.get("venv_link"):
        link = Path(state["venv_link"])
        original = state.get("venv_original")
        if original:
            if link.is_symlink():
                link.unlink()
            link.symlink_to(original)
        elif link.is_symlink():
            link.unlink()
    # The PATH link this wiring created goes away — after a defensive check
    # that it still points where the wiring left it. The installer's own link
    # (never recorded as created) stays.
    bin_link = _path_link()
    if (
        state.get("path_link_created")
        and bin_link.is_symlink()
        and os.readlink(bin_link) == state.get("path_link_target")
    ):
        bin_link.unlink()
    # The desktop entries keep pointing at the stable launcher; a non-
    # destructive revert never deletes them. When the launcher itself is
    # gone the entries are inert — say so instead of leaving them silent.
    autostart.write_login_entries()
    if not os.path.lexists(bin_link):
        print(
            f"note: the desktop entries still point at the stable launcher "
            f"{bin_link}, which no longer exists — run ./install.sh (or "
            "'tays use-checkout <path>') to put a launcher back on PATH"
        )
    try:
        wiring_path().unlink()
    except OSError:
        pass
    managed_root = state.get("managed_root")
    if managed_root:
        print(f"reverted to the snapshot install at {managed_root}")
    else:
        print("reverted the source-first wiring")


def cmd_use_checkout(args) -> int:
    try:
        use_checkout(args.path)
    except WiringError as error:
        print(f"tays: {error}", file=sys.stderr)
        return 1
    return 0


def cmd_use_snapshot(args) -> int:
    use_snapshot()
    return 0
