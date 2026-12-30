# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""Complete the typing input stack: detect, plan, apply — with consent.

Issue #548: on a clean Fedora 45, a user who accepts every install offer can
still not dictate — ydotool's packages may be present, but the user daemon
cannot open ``/dev/uinput`` (root-only by default) and no product step
completes the daemon setup. This module owns the full path to a working
typing session and is shared by every installation method, so there is one
implementation and no drift:

- ``tays setup`` offers it after the check list (``--fix-input`` is explicit
  consent for unattended runs; a non-interactive run prints the commands).
- ``tays doctor`` stays read-only and points here.
- ``install.sh`` delegates its input-completion step here (``--no-packages``:
  the installer already offered the packages in the same run).
- The settings window offers the same guided fix (issue #989): the System
  tab reports the stack, an approval dialog shows every command, and
  ``apply_steps`` runs exactly what was approved — the consent decision
  lives in the caller, the applying in here.

One consent covers the whole path, and nothing is ever applied silently:

1. Missing mapped OS packages (one package-manager call; the package map
   mirrors install.sh's ``dep_package``).
2. A narrowly scoped udev rule for ``/dev/uinput`` (``TAG+="uaccess"`` — the
   rule SECURITY.md prefers; never world-write, never input-group membership).
3. Load the ``uinput`` module when the device node is absent entirely.
4. Enable the user daemon: an existing loaded unit, or the fallback user unit
   install.sh has always generated.
5. Wait for the daemon socket; as a last resort start ``ydotoold`` detached,
   exactly like the app itself does at session start (system._ensure_ydotool_daemon).

Every command and the rule content are printed before consent. Declining
leaves the system untouched: diagnostics and the clipboard fallback keep
working, and the printed commands remain the manual remedy.
"""

from __future__ import annotations

import os
import re
import shlex
import shutil
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from . import console, input_tools
from .xdg import xdg_base

UINPUT_NODE = "/dev/uinput"
UINPUT_RULE_PATH = "/etc/udev/rules.d/99-ydotool-uinput.rules"
# The narrowly scoped rule SECURITY.md prefers: uaccess tags the node for the
# active-seat user only. Never MODE="0666" (world-write), never input-group
# membership (exposes every other input device to the user).
UINPUT_RULE = 'KERNEL=="uinput", TAG+="uaccess"\n'

# The package map mirrors install.sh's dep_package (names verified
# 2026-12-21, re-verified on Fedora 45 on 2026-12-24): the installer and the
# fixer must install the same package for the same command.
PACKAGE_MAP = {
    ("ffmpeg", "dnf"): "ffmpeg-free",
    ("ffmpeg", "apt-get"): "ffmpeg",
    ("pactl", "dnf"): "pulseaudio-utils",
    ("pactl", "apt-get"): "pulseaudio-utils",
    ("ydotool", "dnf"): "ydotool",
    ("ydotool", "apt-get"): "ydotool",
    ("wl-copy", "dnf"): "wl-clipboard",
    ("wl-copy", "apt-get"): "wl-clipboard",
    ("xclip", "dnf"): "xclip",
    ("xclip", "apt-get"): "xclip",
}

# The user units the distro packages may ship (install.sh checks the same
# two, in the same order).
USER_UNITS = ("ydotoold.service", "ydotool.service")


@dataclass
class InputState:
    """What the detection found — read-only facts, no decisions."""

    pm: str | None  # "dnf", "apt-get" or None
    missing_packages: list[str]  # distro package names for the missing exes
    client_ok: bool  # ydotool present and type-option compatible
    uinput: str  # "ok", "unwritable" or "missing"
    socket_ok: bool  # the selected daemon socket is reachable
    custom_socket: bool  # the user configured YDOTOOL_SOCKET themselves
    systemctl: bool  # a systemctl binary is present


@dataclass
class Step:
    """One planned action. ``argv`` None means guidance only — never run."""

    what: str  # the human description, printed before consent
    argv: list[str] | None = None
    stdin: bytes | None = None  # fed to argv's command (the rule content)
    sudo: bool = False  # prefix sudo when not already root
    write: tuple[Path, str] | None = None  # (path, content), user-side, O_EXCL


def uinput_state() -> str:
    """'ok', 'unwritable' or 'missing' — can this user's daemon open the node?

    A real open() is the ground truth: it honours ACLs and uaccess tags, which
    a mode-bit guess would miss (this is how SECURITY.md's scoped rule works).
    """
    try:
        fd = os.open(UINPUT_NODE, os.O_WRONLY)
    except FileNotFoundError:
        return "missing"
    except OSError:
        return "unwritable"
    os.close(fd)
    return "ok"


def _detect_pm() -> str | None:
    if shutil.which("dnf"):
        return "dnf"
    if shutil.which("apt-get"):
        return "apt-get"
    return None


def _session_clip() -> str:
    """The clipboard tool the session needs — install.sh's rule (its no-GUI
    default is wl-copy). Mirrored here so both surfaces agree."""
    if (
        os.environ.get("WAYLAND_DISPLAY")
        or os.environ.get("XDG_SESSION_TYPE") == "wayland"
    ):
        return "wl-copy"
    if os.environ.get("DISPLAY") or os.environ.get("XDG_SESSION_TYPE") == "x11":
        return "xclip"
    return "wl-copy"


def _custom_socket() -> bool:
    """Did the *user* configure a daemon socket? A YDOTOOL_SOCKET equal to
    the session default (the same derivation input_tools probes) is not a
    custom socket — the app itself sets that default in-process, and a
    leaked default must not turn into 'check your own daemon'."""
    configured = os.environ.get("YDOTOOL_SOCKET")
    if not configured:
        return False
    runtime = os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
    return configured != f"{runtime}/.ydotool_socket"


def detect(*, include_packages: bool = True) -> InputState:
    """Probe the input stack. Read-only: every probe degrades instead of
    raising, so this is safe on any session (and never touches a device)."""
    pm = _detect_pm()
    missing: list[str] = []
    if include_packages and pm:
        for exe in ("ffmpeg", "pactl", "ydotool", _session_clip()):
            if shutil.which(exe) is None:
                pkg = PACKAGE_MAP.get((exe, pm))
                if pkg and pkg not in missing:
                    missing.append(pkg)
    client_ok = shutil.which("ydotool") is not None and input_tools.client_supported()
    return InputState(
        pm=pm,
        missing_packages=missing,
        client_ok=client_ok,
        uinput=uinput_state(),
        socket_ok=input_tools.daemon_reachable(),
        custom_socket=_custom_socket(),
        systemctl=shutil.which("systemctl") is not None,
    )


def gaps(state: InputState) -> list[str]:
    """Human-readable gaps that the fixer can address. A custom
    YDOTOOL_SOCKET the user manages themselves is never 'ours' to fix."""
    out: list[str] = []
    if state.missing_packages:
        out.append("missing packages: " + ", ".join(state.missing_packages))
    if not state.client_ok:
        out.append("ydotool client missing or incompatible")
    if not state.socket_ok and not state.custom_socket:
        out.append("ydotool daemon socket unreachable")
    return out


def _unit_path() -> Path:
    return (
        xdg_base("XDG_CONFIG_HOME", ".config") / "systemd" / "user" / "ydotoold.service"
    )


def _unit_text(ydd: str) -> str:
    # Byte-identical to the fallback unit install.sh generates.
    return f"""[Unit]
Description=ydotool daemon (virtual input device)
After=graphical.target

[Service]
ExecStart={ydd}
Restart=on-failure

[Install]
WantedBy=graphical.target
"""


def _unit_lookup() -> tuple[str, str | None]:
    """('enable', unit) when a unit is loaded, ('generate', None) when both
    are absent (install.sh's fallback case), ('none', None) otherwise."""
    for unit in USER_UNITS:
        try:
            result = subprocess.run(
                [
                    "systemctl",
                    "--user",
                    "show",
                    "--property=LoadState",
                    "--value",
                    unit,
                ],
                capture_output=True,
                text=True,
                timeout=5,
            )
        except (OSError, subprocess.TimeoutExpired):
            return ("none", None)
        value = result.stdout.strip()
        if value == "loaded":
            return ("enable", unit)
        if value != "not-found":
            return ("none", None)
    return ("generate", None)


def _daemon_steps(state: InputState) -> list[Step]:
    if not state.systemctl:
        return [
            Step(
                what="no systemctl found — the app starts ydotoold on first dictation; "
                "for boot-time start, enable a user unit at your next login",
            )
        ]
    action, unit = _unit_lookup()
    if action == "enable":
        return [
            Step(
                what=f"enable and start the existing {unit}",
                argv=["systemctl", "--user", "enable", "--now", unit or ""],
            )
        ]
    if action == "generate":
        ydd = shutil.which("ydotoold")
        # The same path sanity check install.sh applies before embedding the
        # path in a unit file (ExecStart injection guard).
        if not ydd or not re.fullmatch(r"/[-.a-zA-Z0-9_+/]+", ydd):
            return [
                Step(
                    what="ydotoold is missing — typing stays on the clipboard fallback "
                    "until the ydotool daemon package is installed",
                )
            ]
        target = _unit_path()
        if target.is_symlink():
            return [
                Step(
                    what=f"refusing to write {target} (it is a symlink) — "
                    "enable the daemon unit manually",
                )
            ]
        steps: list[Step] = []
        if not target.exists():
            steps.append(
                Step(
                    what=f"write the fallback user unit {target}",
                    write=(target, _unit_text(ydd)),
                )
            )
        steps += [
            Step(
                what="reload the user manager",
                argv=["systemctl", "--user", "daemon-reload"],
            ),
            Step(
                what="enable and start the daemon unit",
                argv=["systemctl", "--user", "enable", "--now", "ydotoold.service"],
            ),
        ]
        return steps
    return [
        Step(
            what="the user manager state is unclear — check "
            "`systemctl --user status ydotool.service ydotoold.service`",
        )
    ]


def plan(state: InputState, *, include_packages: bool = True) -> list[Step]:
    """The full path from this state to a working typing session, in order.
    Guidance steps (argv None) are printed but never run."""
    steps: list[Step] = []
    if include_packages and state.missing_packages:
        if state.pm:
            steps.append(
                Step(
                    what="install the missing packages ("
                    + ", ".join(state.missing_packages)
                    + ")",
                    argv=[state.pm, "install", "-y", *state.missing_packages],
                    sudo=True,
                )
            )
        else:
            steps.append(
                Step(
                    what="no known package manager (dnf/apt-get) — install the "
                    "missing packages yourself",
                )
            )
    if state.uinput == "missing":
        steps.append(
            Step(
                what=f"load the uinput kernel module ({UINPUT_NODE} is absent)",
                argv=["modprobe", "uinput"],
                sudo=True,
            )
        )
    if state.uinput in ("unwritable", "missing"):
        if not Path(UINPUT_RULE_PATH).exists():
            steps.append(
                Step(
                    what=f"write the scoped udev rule {UINPUT_RULE_PATH} "
                    "(uinput only, uaccess tag — never world-write)",
                    argv=["tee", UINPUT_RULE_PATH],
                    stdin=UINPUT_RULE.encode(),
                    sudo=True,
                )
            )
        else:
            steps.append(
                Step(
                    what=f"keep the existing rule {UINPUT_RULE_PATH} (not overwritten)",
                )
            )
        if shutil.which("udevadm"):
            steps.append(
                Step(
                    what="reload the udev rules",
                    argv=["udevadm", "control", "--reload-rules"],
                    sudo=True,
                )
            )
            steps.append(
                Step(
                    what=f"re-apply the rules to {UINPUT_NODE}",
                    argv=["udevadm", "trigger", UINPUT_NODE],
                    sudo=True,
                )
            )
        else:
            steps.append(
                Step(
                    what="udevadm is missing — apply the rule yourself: "
                    "udevadm control --reload-rules && udevadm trigger /dev/uinput",
                )
            )
    if not state.socket_ok and not state.custom_socket:
        steps.extend(_daemon_steps(state))
    return steps


def _command_preview(step: Step) -> str:
    if step.write is not None:
        return f"write {step.write[0]} (no command)"
    if step.argv is None:
        return "(guidance only)"
    argv = list(step.argv)
    if step.sudo and os.getuid() != 0:
        argv = ["sudo", *argv]
    return " ".join(shlex.quote(a) for a in argv)


def _runs(step: Step) -> bool:
    """True when the step runs a command or writes a file (vs guidance)."""
    return step.argv is not None or step.write is not None


def consent_items(steps: list[Step]) -> list[tuple[str, str | None]]:
    """The consent display as data (#989): one entry per planned step —
    (what it does, the exact command or file write, None for a guidance-only
    step). Every command is shown before it runs on both surfaces: the CLI
    prints these, the settings window's approval dialog shows them. One
    source, so what is approved and what is shown cannot drift."""
    return [
        (step.what, _command_preview(step) if _runs(step) else None) for step in steps
    ]


def _print_plan_step(step: Step) -> None:
    """One planned step before consent: what it does, and the exact command
    (or file write) it will run — every command is printed before it runs."""
    what, preview = consent_items([step])[0]
    if console.color_enabled():
        glyph = (
            console.paint("→", "cyan")
            if preview is not None
            else console.paint("·", "dim")
        )
        print(f"  {glyph} {what}")
        if preview is not None:
            print(f"    {console.paint(preview, 'dim')}")
    else:
        print(f"  [{'i' if preview is None else '$'}] {what}")
        if preview is not None:
            print(f"       {preview}")


def _run_step(step: Step, *, emit: Callable[[str], None] = print) -> bool:
    """Run one planned step. Returns False on failure (the plan stops).
    Status lines go to ``emit`` — print by default (the CLI), a collector
    in the settings window's fix path (#989) — so both surfaces see the
    same words as the fix runs."""
    if step.write is not None:
        path, content = step.write
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(content)
        except OSError as e:
            emit(console.fail_note(f"could not write {path}: {e}"))
            return False
        return True
    assert step.argv is not None
    argv = list(step.argv)
    if step.sudo and os.getuid() != 0:
        argv = ["sudo", *argv]
    preview = _command_preview(step)
    if console.color_enabled():
        emit(f"      {console.paint('$ ' + preview, 'dim')}")
    else:
        emit(f"  $ {preview}")
    try:
        result = subprocess.run(
            argv,
            input=step.stdin,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=600,
        )
    except (OSError, subprocess.TimeoutExpired) as e:
        emit(console.fail_note(f"could not run: {e}"))
        return False
    if result.returncode != 0:
        emit(console.fail_note(f"exited with {result.returncode}"))
        err = result.stderr.decode(errors="replace").strip()
        if err:
            emit(f"    {console.paint(err.splitlines()[0], 'dim')}")
        return False
    return True


def apply_steps(steps: list[Step], emit: Callable[[str], None]) -> bool:
    """Apply the approved plan in order — the one implementation both fix
    paths go through (#989): the CLI's consent prompt and the settings
    window's approval dialog each make the decision, then hand the steps
    here. Every status line goes to ``emit`` (the CLI prints; the GUI
    collects), so both surfaces show the same words as the fix runs.
    Guidance steps are shown, never run; the plan stops at the first
    failure. Returns True when every step ran."""
    for step in steps:
        runs = _runs(step)
        if console.color_enabled():
            glyph = console.paint("→" if runs else "·", "cyan" if runs else "dim")
            emit(f"  {glyph} {step.what}")
        else:
            emit(f"  ->   {step.what}" if runs else f"  [i]  {step.what}")
        if runs and not _run_step(step, emit=emit):
            return False
    return True


def start_daemon_last_resort(state: InputState) -> None:
    """Last resort, exactly the app's own behaviour: with the permissions in
    place, start ydotoold detached if the socket is still down, then wait
    briefly for it. One implementation for both fix paths (#989): the CLI's
    ensure_input and the settings window's guided fix."""
    if not input_tools.daemon_reachable() and not state.custom_socket:
        if uinput_state() == "ok":
            from . import system  # local: keeps the fixer import-light

            system._ensure_ydotool_daemon()
            for _ in range(10):
                if input_tools.daemon_reachable():
                    break
                time.sleep(0.25)


def ensure_input(*, assume_yes: bool = False, include_packages: bool = True) -> int:
    """The consent-gated fix path. 0 when typing input is complete (or a
    custom socket is the user's own business), 1 when it is not — including
    when the user declines, which must leave the system exactly as it was."""
    state = detect(include_packages=include_packages)
    if state.custom_socket and not state.socket_ok:
        print(
            f"  {console.miss_mark()} your configured YDOTOOL_SOCKET is unreachable — "
            "check your own daemon (see SECURITY.md)"
        )
        return 1
    missing = gaps(state)
    if not missing:
        print(f"  {console.ok_mark()} typing input is complete — nothing to fix")
        return 0

    steps = plan(state, include_packages=include_packages)
    print()
    print(console.section("Input stack — what is missing:"))
    for gap in missing:
        print(f"  {console.miss_mark()} {gap}")
    print()
    print(console.section("The fix — every command is printed before it runs:"))
    for step in steps:
        _print_plan_step(step)
    if any(step.sudo for step in steps):
        print(f"  {console.paint('(sudo may ask for your password)', 'dim')}")

    if not assume_yes:
        if not sys.stdin.isatty():
            print(
                "\n  Non-interactive run: nothing was changed. Apply the fix with "
                "`tays setup --fix-input`, or run the commands above yourself."
            )
            return 1
        try:
            answer = input(console.paint("Apply these fixes now?", "bold") + " [y/N] ")
        except EOFError:
            answer = ""
        if answer.strip().lower() not in ("y", "yes"):
            print(
                "\n  Left unchanged — nothing was installed or modified. Dictation "
                "falls back to the clipboard; the commands above are the manual remedy."
            )
            return 1

    print()
    print(console.section("Applying the fix:"))
    if not apply_steps(steps, emit=print):
        print()
        print(
            console.fail_note(
                "the fix stopped here — steps above this one already applied; "
                "rerun `tays setup` after fixing the error above"
            )
        )
        return 1

    start_daemon_last_resort(state)

    final = detect(include_packages=False)
    print()
    print(console.section("Typing input after the fix:"))
    if final.client_ok:
        print(f"  {console.ok_mark()} ydotool client")
    else:
        print(
            f"  {console.miss_mark()} ydotool client — the package step above was "
            "declined or failed"
        )
    if final.socket_ok:
        print(f"  {console.ok_mark()} ydotool daemon socket")
    elif final.custom_socket:
        detail = "custom YDOTOOL_SOCKET — check your own daemon (SECURITY.md)"
        if console.color_enabled():
            print(f"  {console.info_mark()} {detail}")
        else:
            print(f"  [i]    {detail}")
    elif final.uinput == "ok":
        print(
            f"  {console.ok_mark()} /dev/uinput writable — ydotoold starts on first "
            "dictation if it is not running"
        )
    else:
        print(
            f"  {console.miss_mark()} /dev/uinput {final.uinput} — dictation stays "
            "on the clipboard fallback"
        )
    return 0 if (final.client_ok and final.socket_ok) else 1


def main(argv: list[str] | None = None) -> int:
    """``python -m type_as_you_speak.input_setup`` — install.sh's delegation
    entry point. --ensure is the verb marker; --fix-input/--yes is explicit
    consent for unattended runs; --no-packages skips the package step (the
    installer already offered the packages in the same run)."""
    args = sys.argv[1:] if argv is None else list(argv)
    known = ("--ensure", "--fix-input", "--yes", "--no-packages")
    if any(a not in known for a in args):
        print(
            "usage: python -m type_as_you_speak.input_setup "
            "[--ensure] [--fix-input|--yes] [--no-packages]",
            file=sys.stderr,
        )
        return 2
    return ensure_input(
        assume_yes=any(a in ("--fix-input", "--yes") for a in args),
        include_packages="--no-packages" not in args,
    )


if __name__ == "__main__":
    sys.exit(main())
