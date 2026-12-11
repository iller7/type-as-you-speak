"""Render the test run's coverage report as GitHub-native markdown.

Reads coverage.py's JSON report (``coverage.json``) and the no-regress floor
(``fail_under`` in pyproject.toml), then writes a per-module table plus the
overall result to ``$GITHUB_STEP_SUMMARY`` — the "Job summary" tab of the
check run, rendered by GitHub itself. With that variable unset the same
markdown is printed to stdout, so the report works locally:

    uv run --locked pytest --cov=type_as_you_speak --cov-report=json
    uv run --locked python scripts/coverage-summary.py

Informational only: the gate is pytest's ``fail_under`` — this script never
changes the exit status of the run it reports on.
"""

import argparse
import json
import os
import tomllib
from pathlib import Path


def floor_from_pyproject(path: Path) -> int | float | None:
    """The no-regress floor, or None when it is not configured."""
    try:
        with open(path, "rb") as stream:
            data = tomllib.load(stream)
        return data["tool"]["coverage"]["report"]["fail_under"]
    except (OSError, KeyError, ValueError):
        return None


def render(coverage: dict, floor: int | float | None) -> str:
    total = coverage["totals"]
    measured = total["percent_covered_display"]
    lines = ["## Coverage", ""]
    if floor is None:
        lines.append(f"Total coverage: **{measured}%** (no floor configured)")
    else:
        passed = float(total["percent_covered"]) >= float(floor)
        lines.append(
            f"Floor: **{float(floor):g}%** — measured **{measured}%** — "
            f"**{'PASS' if passed else 'BELOW FLOOR'}**"
        )
    lines += ["", "| Module | Coverage | Missed |", "| --- | ---: | ---: |"]
    for path in sorted(coverage["files"]):
        summary = coverage["files"][path]["summary"]
        lines.append(
            f"| `{path}` | {summary['percent_covered_display']}% "
            f"| {summary.get('missing_lines', 0)} |"
        )
    lines.append(f"| **TOTAL** | **{measured}%** | {total['missing_lines']} |")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Render the coverage report as markdown (stdout or the "
        "GitHub job summary)"
    )
    parser.add_argument(
        "coverage",
        nargs="?",
        default="coverage.json",
        help="coverage.py JSON report (default: coverage.json)",
    )
    parser.add_argument(
        "--pyproject",
        default="pyproject.toml",
        help="pyproject.toml holding the fail_under floor (default: pyproject.toml)",
    )
    args = parser.parse_args(argv)

    report = None
    note = ""
    try:
        with open(args.coverage, encoding="utf-8") as stream:
            report = json.load(stream)
    except (OSError, ValueError) as error:
        note = f"(report unavailable: {error})"

    floor = floor_from_pyproject(Path(args.pyproject))
    if report is not None:
        markdown = render(report, floor)
    else:
        markdown = (
            f"## Coverage\n\nNo coverage report available {note} — "
            "the tests step did not complete.\n"
        )

    target = os.environ.get("GITHUB_STEP_SUMMARY", "").strip()
    if target:
        with open(target, "a", encoding="utf-8") as stream:
            stream.write("\n" + markdown)
    else:
        print(markdown, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
