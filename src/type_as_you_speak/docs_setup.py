# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""Complete the docs-build toolchain: detect, plan, apply — with consent.

Issue #669: `make docs` on a machine without Ruby/Bundler failed with a
bare `bundle: not found` / `Error 127`, and the setup guide stated the
requirement without an availability path. The product must not assume
developer tooling: `tays setup` checks for the toolchain in a source
checkout and offers a consent-gated install, the same pattern as the
input (#548) and GPU (#559) fixers.

The check is checkout-only: an installed layout has no docs/ tree to
build, so the toolchain is never a requirement there. One consent covers
the package-manager call; every command is printed before it runs;
declining leaves the system untouched and `make docs` keeps failing with
the guard's pointer to this path. The pins (``docs/.ruby-version``,
``docs/Gemfile.lock``) stay the reproducible CI versions — the fixer
installs a working distro toolchain, and the build itself is the version
proof (its first run needs network, so setup never runs it).
"""

from __future__ import annotations

import os
import re
import shlex
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from . import console

# The package map mirrors input_setup's convention: one package-manager
# call for every missing tool. Names verified 2026-12-26 — apt on Ubuntu
# 26.10 (ruby 3.3, ruby-bundler 4.0.18 in the archive), dnf per the
# Fedora packages database (ruby, rubygem-bundler).
PACKAGE_MAP = {
    ("ruby", "apt-get"): "ruby",
    ("ruby", "dnf"): "ruby",
    ("bundle", "apt-get"): "ruby-bundler",
    ("bundle", "dnf"): "rubygem-bundler",
    # The development headers: native gems in the docs build (bigdecimal
    # via sass-embedded's google-protobuf) compile against ruby.h, which
    # the runtime packages alone do not carry.
    ("headers", "apt-get"): "ruby-dev",
    ("headers", "dnf"): "ruby-devel",
}

# A source checkout is the only place the docs toolchain is a requirement:
# an installed layout (pipx/wheel) has no docs/ to build. Same checkout
# probe as setup's sample-config fallback.
CHECKOUT_GEMFILE = Path(__file__).resolve().parents[2] / "docs" / "Gemfile"


@dataclass
class DocsState:
    """What the detection found — read-only facts, no decisions."""

    in_checkout: bool  # a docs/ tree sits next to this checkout's source
    pm: str | None  # "dnf", "apt-get" or None
    ruby_present: bool  # a ruby binary is on PATH
    bundle_present: bool  # a bundle binary is on PATH
    ruby_version: str | None  # the version ruby reports (None: absent/unparsable)
    bundle_version: str | None  # the version bundle reports
    ruby_pin: str | None  # docs/.ruby-version, when readable
    bundler_pin: str | None  # Gemfile.lock's BUNDLED WITH, when readable
    ruby_headers: bool | None  # ruby.h present in ruby's header dir (None: not probed)


@dataclass
class Step:
    """One planned action. ``argv`` None means guidance only — never run."""

    what: str  # the human description, printed before consent
    argv: list[str] | None = None
    sudo: bool = False  # prefix sudo when not already root


def _detect_pm() -> str | None:
    if shutil.which("dnf"):
        return "dnf"
    if shutil.which("apt-get"):
        return "apt-get"
    return None


def _tool_version(exe: str, pattern: str) -> str | None:
    """The version `exe --version` reports, or None (absent, failing or
    unparsable). Detection degrades instead of raising: it is read-only
    and must be safe on any machine."""
    if shutil.which(exe) is None:
        return None
    try:
        result = subprocess.run(
            [exe, "--version"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=10,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result.returncode != 0:
        return None
    match = re.search(pattern, result.stdout.decode(errors="replace"))
    return match.group(1) if match else None


def _ruby_headers() -> bool | None:
    """Whether ruby's own header directory holds ruby.h — the file mkmf
    looks for when a native gem compiles. None when ruby is absent or the
    probe fails: detection degrades instead of raising, and an unparsable
    probe says nothing about the headers."""
    if shutil.which("ruby") is None:
        return None
    try:
        result = subprocess.run(
            ["ruby", "-rrbconfig", "-e", "print RbConfig::CONFIG['rubyhdrdir']"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=10,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result.returncode != 0:
        return None
    hdr = result.stdout.decode(errors="replace").strip()
    if not hdr:
        return None
    return os.path.isfile(os.path.join(hdr, "ruby.h"))


def _ruby_pin(docs: Path) -> str | None:
    try:
        text = (docs / ".ruby-version").read_text(encoding="utf-8").strip()
    except OSError:
        return None
    return text or None


def _bundler_pin(docs: Path) -> str | None:
    """The BUNDLED WITH version from Gemfile.lock (the line after the
    marker), or None when the lockfile is absent/unparsable."""
    try:
        lines = (docs / "Gemfile.lock").read_text(encoding="utf-8").splitlines()
    except OSError:
        return None
    for i, line in enumerate(lines):
        if line.strip() == "BUNDLED WITH" and i + 1 < len(lines):
            version = lines[i + 1].strip()
            return version or None
    return None


def detect() -> DocsState:
    """Probe the docs toolchain. Read-only: every probe degrades instead of
    raising. Outside a checkout there is nothing to check — the state says
    so and the gaps stay empty."""
    if not CHECKOUT_GEMFILE.is_file():
        return DocsState(
            in_checkout=False,
            pm=None,
            ruby_present=False,
            bundle_present=False,
            ruby_version=None,
            bundle_version=None,
            ruby_pin=None,
            bundler_pin=None,
            ruby_headers=None,
        )
    docs = CHECKOUT_GEMFILE.parent
    pm = _detect_pm()
    ruby_present = shutil.which("ruby") is not None
    bundle_present = shutil.which("bundle") is not None
    return DocsState(
        in_checkout=True,
        pm=pm,
        ruby_present=ruby_present,
        bundle_present=bundle_present,
        ruby_version=_tool_version("ruby", r"ruby\s+([\d.]+)"),
        bundle_version=_tool_version("bundle", r"([\d.]+)"),
        ruby_pin=_ruby_pin(docs),
        bundler_pin=_bundler_pin(docs),
        ruby_headers=_ruby_headers(),
    )


def gaps(state: DocsState) -> list[str]:
    """Human-readable gaps. Outside a checkout the toolchain is not a
    requirement, so the gaps are always empty."""
    if not state.in_checkout:
        return []
    out: list[str] = []
    if not state.ruby_present:
        pin = f" (docs pins {state.ruby_pin})" if state.ruby_pin else ""
        out.append(f"Ruby not found on PATH{pin} — docs builds need it")
    if not state.bundle_present:
        pin = f" (Gemfile.lock pins {state.bundler_pin})" if state.bundler_pin else ""
        out.append(f"Bundler (`bundle`) not found on PATH{pin} — docs builds need it")
    if state.ruby_headers is False:
        out.append(
            "Ruby headers not found — the docs build's native gems compile "
            "against ruby.h and need the development headers"
        )
    return out


def plan(state: DocsState) -> list[Step]:
    """The path from this state to a docs-buildable toolchain. Guidance
    steps (argv None) are printed but never run."""
    if not state.in_checkout:
        return []
    steps: list[Step] = []
    if (
        not state.ruby_present
        or not state.bundle_present
        or state.ruby_headers is False
    ):
        if state.pm:
            packages: list[str] = []
            for exe, present in (
                ("ruby", state.ruby_present),
                ("bundle", state.bundle_present),
            ):
                if not present:
                    pkg = PACKAGE_MAP[(exe, state.pm)]
                    if pkg not in packages:
                        packages.append(pkg)
            if state.ruby_headers is False:
                pkg = PACKAGE_MAP[("headers", state.pm)]
                if pkg not in packages:
                    packages.append(pkg)
            steps.append(
                Step(
                    what="install the docs toolchain packages ("
                    + ", ".join(packages)
                    + ")",
                    argv=[state.pm, "install", "-y", *packages],
                    sudo=True,
                )
            )
        else:
            steps.append(
                Step(
                    what="no known package manager (dnf/apt-get) — install Ruby, "
                    "Bundler and the development headers yourself "
                    "(see docs/contributor-setup.md)",
                )
            )
    return steps


def _command_preview(step: Step) -> str:
    argv = list(step.argv or [])
    if step.sudo and os.getuid() != 0:
        argv = ["sudo", *argv]
    return " ".join(shlex.quote(a) for a in argv)


def _print_plan_step(step: Step) -> None:
    """One planned step before consent: what it does, and the exact command
    (or guidance) it carries — every command is printed before it runs."""
    runs = step.argv is not None
    print(console.plan_line(step.what, runs=runs))
    if runs:
        print(console.plan_detail(_command_preview(step)))


def _run_step(step: Step) -> bool:
    """Run one planned step. Returns False on failure (the plan stops)."""
    assert step.argv is not None
    argv = list(step.argv)
    if step.sudo and os.getuid() != 0:
        argv = ["sudo", *argv]
    preview = _command_preview(step)
    print(console.command_echo(preview))
    try:
        result = subprocess.run(
            argv,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=600,
        )
    except (OSError, subprocess.TimeoutExpired) as e:
        print(console.fail_note(f"could not run: {e}"))
        return False
    if result.returncode != 0:
        print(console.fail_note(f"exited with {result.returncode}"))
        err = result.stderr.decode(errors="replace").strip()
        if err:
            print(f"    {console.paint(err.splitlines()[0], 'dim')}")
        return False
    return True


def _pin_mismatches(final: DocsState) -> list[str]:
    """Tools on PATH at a version that differs from the pin the gap line
    cited (#1162): the package-manager fix installs whatever the distro
    carries, which need not be the reproducible pin. Both sides must be
    known — an unparsable version or an absent pin file says nothing, so
    it is not reported as a mismatch."""
    out: list[str] = []
    if final.ruby_version and final.ruby_pin and final.ruby_version != final.ruby_pin:
        out.append(f"ruby {final.ruby_version} ≠ pinned {final.ruby_pin}")
    if (
        final.bundle_version
        and final.bundler_pin
        and final.bundle_version != final.bundler_pin
    ):
        out.append(f"bundler {final.bundle_version} ≠ pinned {final.bundler_pin}")
    return out


def ensure_docs(*, assume_yes: bool = False) -> int:
    """The consent-gated fix path. 0 when the docs toolchain is ready (or
    there is no docs tree here to build), 1 when it is not — including when
    the user declines, which must leave the system exactly as it was."""
    state = detect()
    if not state.in_checkout:
        return 0
    missing = gaps(state)
    if not missing:
        print(console.ok_line("docs toolchain is ready — nothing to fix"))
        return 0

    steps = plan(state)
    print()
    print(console.section("Docs toolchain — what is missing:"))
    for gap in missing:
        print(console.miss_line(gap))
    print()
    print(console.section("The fix — every command is printed before it runs:"))
    for step in steps:
        _print_plan_step(step)
    if state.ruby_pin or state.bundler_pin:
        pins = []
        if state.ruby_pin:
            pins.append(f"Ruby {state.ruby_pin} — docs/.ruby-version")
        if state.bundler_pin:
            pins.append(f"Bundler {state.bundler_pin} — docs/Gemfile.lock")
        print(
            "  "
            + console.paint(
                "(reproducible pins: "
                + "; ".join(pins)
                + ". The docs CI job uses these exact versions.)",
                "dim",
            )
        )

    runnable = any(step.argv is not None for step in steps)
    if runnable and not assume_yes:
        if not sys.stdin.isatty():
            print(
                "\n  Non-interactive run: nothing was changed. Apply the fix with "
                "`tays setup --fix-docs`, or run the commands above yourself."
            )
            return 1
        try:
            answer = input(console.paint("Apply these fixes now?", "bold") + " [y/N] ")
        except EOFError:
            answer = ""
        if answer.strip().lower() not in ("y", "yes"):
            print(
                "\n  Left unchanged — nothing was installed. `make docs` keeps "
                "failing with the missing-tool message; the commands above are "
                "the manual remedy."
            )
            return 1

    if runnable:
        print()
        print(console.section("Applying the fix:"))
        for step in steps:
            if step.argv is None:
                print(console.plan_line(step.what, runs=False))
                continue
            print(console.plan_line(step.what, runs=True))
            if not _run_step(step):
                print()
                print(
                    console.fail_note(
                        "the fix stopped here — rerun `tays setup` after fixing "
                        "the error above"
                    )
                )
                return 1

    # Re-detect and report honestly: the toolchain facts are re-probed, not
    # assumed from the plan.
    final = detect()
    print()
    print(console.section("Docs toolchain after the fix:"))
    if final.ruby_present and final.bundle_present and final.ruby_headers is not False:
        print(
            console.ok_line(
                f"ruby {final.ruby_version or '(version unparsable)'}"
                f" + bundler {final.bundle_version or '(version unparsable)'} on PATH"
            )
        )
        mismatches = _pin_mismatches(final)
        if mismatches:
            # #1162: the ✓ above is presence-only — say when the tools are
            # not at the pins the gap line cited, and name the route that
            # installs the exact versions.
            print(
                console.note(
                    "(on PATH but not at the pinned versions: "
                    + "; ".join(mismatches)
                    + " — the docs CI job uses the pins; a version manager "
                    "can install the exact versions)"
                )
            )
        print(
            console.note(
                "(run `make docs` to build — the first bundle install needs network)"
            )
        )
        return 0
    print(
        console.miss_line(
            "docs toolchain still missing (declined, "
            "guidance-only route, or a failed step); `make docs` fails until it "
            "is available"
        )
    )
    return 1
