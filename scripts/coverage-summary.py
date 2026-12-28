"""Render coverage report(s) as GitHub-native markdown.

Summary only (#775): the overall figure and the no-regress floor verdict.
The per-module breakdown belongs to the HTML artifact (htmlcov/, fetched on
demand) — printing a row per module on every run grew the log and buried
the one number anyone actually reads.

Single-report mode (the default): reads coverage.py's JSON report
(``coverage.json``) and the no-regress floor (``fail_under`` in
pyproject.toml), then writes the overall result to
``$GITHUB_STEP_SUMMARY`` — the "Job summary" tab of the check run, rendered
by GitHub itself. With that variable unset the same markdown is printed to
stdout, so the report works locally:

    uv run --locked pytest --cov=type_as_you_speak --cov-report=json
    uv run --locked python scripts/coverage-summary.py

Multi-report mode: each positional argument is ``LABEL=PATH`` (or a bare
path) to a coverage.py JSON report. One compact row carries each cell's
overall figure, plus the floor verdict against the report named by
``--canonical`` — so several cells (e.g. every Python version of a matrix)
produce a single summary:

    python scripts/coverage-summary.py \\
        "Python 3.11=coverage-3.11.json" "Python 3.14=coverage-3.14.json" \\
        --canonical "Python 3.14"

Informational only: the gate is pytest's ``fail_under`` on the canonical
cell — this script never changes the exit status of the run it reports on.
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
    return "\n".join(lines) + "\n"


def render_multi(
    reports: list[tuple[str, dict | None]],
    floor: int | float | None,
    canonical: str | None = None,
) -> str:
    """One compact summary for several reported cells.

    ``reports`` is an ordered ``(label, report)`` list; a ``None`` report
    renders as an unavailable cell. One row carries each cell's overall
    figure, and the floor verdict is judged against the report named by
    ``canonical``.
    """
    lines = ["## Coverage", ""]
    if floor is None:
        lines.append("No floor configured.")
    elif canonical is None:
        lines.append(f"Floor: **{float(floor):g}%** — no canonical cell was named.")
    else:
        report = next((r for label, r in reports if label == canonical), None)
        if report is None:
            lines.append(
                f"Floor: **{float(floor):g}%** — the canonical cell "
                f"**{canonical}** was not reported, so no verdict is shown."
            )
        else:
            passed = float(report["totals"]["percent_covered"]) >= float(floor)
            measured = report["totals"]["percent_covered_display"]
            lines.append(
                f"Floor: **{float(floor):g}%** — canonical cell **{canonical}**: "
                f"**{measured}%** — **{'PASS' if passed else 'BELOW FLOOR'}**"
            )
    lines.append("")
    if any(report is not None for _, report in reports):
        cells = " · ".join(
            f"{label} "
            + (
                "—"
                if report is None
                else f"**{report['totals']['percent_covered_display']}%**"
            )
            for label, report in reports
        )
        lines.append(f"Cells: {cells}")
    else:
        lines.append("No coverage reports were available.")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Render the coverage report as markdown (stdout or the "
        "GitHub job summary)"
    )
    parser.add_argument(
        "reports",
        nargs="*",
        default=["coverage.json"],
        help="coverage.py JSON report(s); each may be LABEL=PATH. "
        "One bare report = single-report mode (default: coverage.json); "
        "several reports = one consolidated summary with a row per cell",
    )
    parser.add_argument(
        "--canonical",
        default=None,
        help="in multi-report mode: the label the no-regress floor applies to",
    )
    parser.add_argument(
        "--pyproject",
        default="pyproject.toml",
        help="pyproject.toml holding the fail_under floor (default: pyproject.toml)",
    )
    args = parser.parse_args(argv)

    floor = floor_from_pyproject(Path(args.pyproject))
    single = len(args.reports) == 1 and "=" not in args.reports[0]
    if single:
        report = None
        note = ""
        try:
            with open(args.reports[0], encoding="utf-8") as stream:
                report = json.load(stream)
        except (OSError, ValueError) as error:
            note = f"(report unavailable: {error})"
        if report is not None:
            markdown = render(report, floor)
        else:
            markdown = (
                f"## Coverage\n\nNo coverage report available {note} — "
                "the tests step did not complete.\n"
            )
    else:
        reports = []
        for raw in args.reports:
            if "=" in raw:
                label, path = raw.split("=", 1)
            else:
                label, path = Path(raw).name, raw
            try:
                with open(path, encoding="utf-8") as stream:
                    reports.append((label, json.load(stream)))
            except (OSError, ValueError):
                reports.append((label, None))
        markdown = render_multi(reports, floor, args.canonical)

    target = os.environ.get("GITHUB_STEP_SUMMARY", "").strip()
    if target:
        with open(target, "a", encoding="utf-8") as stream:
            stream.write("\n" + markdown)
    else:
        print(markdown, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
