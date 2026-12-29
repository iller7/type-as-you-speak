"""Decide whether the dev sync must preserve an installed engine chain.

`make setup` syncs the editable environment with `uv sync --locked --extra
gui` (plus the runtime-preservation flag). uv's precise sync prunes
packages outside the requested extras, so a re-sync would strip the engine
chain an earlier product-path install added — the GUI's Install system
tools button, or an explicit extra sync — the strip loop #859 closes by
extending #855's preservation to the engine extras.

Contracts (#859 acceptance):

- the chain facts are read from pyproject.toml — the extras owner — with
  no package names hardcoded here;
- stdlib-only, and run OUTSIDE uv: a ``uv run`` invocation would trigger
  the strip before the flags apply;
- an engine extra whose package set the venv carries completely -> that
  extra on stdout. The three extras resolve to the identical locked set
  today (pyproject's own comments), so the canonical first one is the
  chain's name; the per-extra check keeps the preservation correct if the
  chains ever diverge, and emits the extra the venv actually holds.
  Absent OR partial -> nothing (the product's install path re-runs,
  never a half chain);
- never fails the build: an unreadable state prints nothing to stdout and
  exits 0 — today's behaviour is the fallback.
"""

import argparse
import re
import sys
import tomllib
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]

# Canonical order: pyproject's own listing. Not package names — the
# extras' public interface names, like the `gui`/`cuda` extras the
# Makefile already asks for.
ENGINE_EXTRAS = ("granite", "parakeet", "cohere")


def _extra_packages() -> dict[str, tuple[str, ...]]:
    """Each engine extra's package names, read from pyproject.toml (the
    extras owner). Specifiers look like ``name[marker]>=1,<2``; the PEP
    508 name is the leading identifier."""
    with (REPO_ROOT / "pyproject.toml").open("rb") as fh:
        data = tomllib.load(fh)
    extras = data["project"]["optional-dependencies"]
    result: dict[str, tuple[str, ...]] = {}
    for extra in ENGINE_EXTRAS:
        names = []
        for spec in extras.get(extra, ()):
            match = re.match(r"[A-Za-z0-9][A-Za-z0-9._-]*", spec)
            if match:
                names.append(match.group(0))
        if names:
            result[extra] = tuple(names)
    return result


def presence_flag(venv: Path) -> str:
    """``--extra <engine>`` when the venv carries one engine extra's
    complete package set, else ``""``.

    A package's installation record is its ``*.dist-info`` directory in
    site-packages — the authoritative record of what the environment
    holds (the same rule #855's runtime detection uses). Any site-packages
    tree of the venv carrying every package of an extra's set counts as
    complete; a partial set counts as absent — the product's install path
    re-runs, never a half chain.
    """
    sites = sorted(venv.glob("lib/python*/site-packages"))
    if not sites:
        return ""
    for extra, packages in _extra_packages().items():
        for site in sites:
            if all(
                next(site.glob(f"{pkg.replace('-', '_')}-*.dist-info"), None)
                is not None
                for pkg in packages
            ):
                return f"--extra {extra}"
    return ""


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Print the uv sync extra that preserves an installed engine "
            "chain (empty when none is installed)."
        )
    )
    parser.add_argument(
        "--venv",
        type=Path,
        default=REPO_ROOT / ".venv",
        help="the venv to inspect (default: the checkout's .venv)",
    )
    args = parser.parse_args(argv)
    try:
        flag = presence_flag(args.venv)
    except (OSError, tomllib.TOMLDecodeError, KeyError) as exc:
        # Never fail the build: warn on stderr, sync as before (#859).
        print(
            f"warning: cannot inspect {args.venv} ({exc}) — "
            "syncing without an engine extra",
            file=sys.stderr,
        )
        flag = ""
    if flag:
        print(flag)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
