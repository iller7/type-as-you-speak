"""Decide whether the dev sync must preserve an installed CUDA runtime.

`make setup` syncs the editable environment with `uv sync --locked --extra
gui`. uv's precise sync prunes packages outside the requested extras, so a
re-sync would strip the locked cu12 wheel family that an earlier
consent-gated fix (`tays setup --fix-gpu`) installed — the strip loop
#855 closes. When the checkout's venv already carries the complete family
the sync must ask for the `cuda` extra too; when it does not, the command
stays byte-identical to the light default (#648) and nothing new is
installed without consent (#559).

Contracts (#855 acceptance):

- the family fact is read from the #785 owner (``cuda.CUDA_PACKAGES``) —
  no wheel names or sonames hardcoded here;
- stdlib-only, and run OUTSIDE uv: a ``uv run`` invocation would trigger
  the strip before the flags apply;
- complete family -> ``--extra cuda`` on stdout; absent OR partial ->
  nothing (the fixer re-runs, never a half-proven runtime);
- never fails the build: an unreadable state prints nothing to stdout and
  exits 0 — today's behaviour is the fallback.
"""

import argparse
import importlib.util
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]


def _cuda_packages() -> tuple[str, ...]:
    """The #785 owner's wheel names, loaded by path: this runs on the
    system interpreter outside the venv, so no package import is possible
    (and ``cuda.py`` itself is stdlib-only)."""
    facts = REPO_ROOT / "src" / "type_as_you_speak" / "cuda.py"
    spec = importlib.util.spec_from_file_location("_cuda_facts", facts)
    if spec is None or spec.loader is None:
        raise OSError(f"cannot load the CUDA fact owner: {facts}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return tuple(module.CUDA_PACKAGES)


def presence_flag(venv: Path) -> str:
    """``--extra cuda`` when the venv carries the complete family, else ``""``.

    A wheel's installation record is its ``*.dist-info`` directory in
    site-packages (the library files themselves are hardlinks from the uv
    cache, whose mtimes are cache inodes — the dist-info dir is the
    authoritative record of what the environment holds). Any site-packages
    tree of the venv carrying every wheel of the family counts as complete;
    a partial family counts as absent — the fixer re-runs, never a
    half-proven runtime.
    """
    packages = _cuda_packages()
    sites = sorted(venv.glob("lib/python*/site-packages"))
    if not sites:
        return ""
    best = 0
    for site in sites:
        found = 0
        for package in packages:
            normalized = package.replace("-", "_")
            if next(site.glob(f"{normalized}-*.dist-info"), None) is not None:
                found += 1
        best = max(best, found)
    return "--extra cuda" if best == len(packages) else ""


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Print the uv sync extra that preserves an installed CUDA "
            "runtime family (empty when none is installed)."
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
    except OSError as exc:
        # Never fail the build: warn on stderr, sync as before (#855).
        print(
            f"warning: cannot inspect {args.venv} ({exc}) — "
            "syncing without the cuda extra",
            file=sys.stderr,
        )
        flag = ""
    if flag:
        print(flag)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
