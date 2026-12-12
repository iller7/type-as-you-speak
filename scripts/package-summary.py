"""Consolidate the per-OS Docker build reports into one package summary.

Each package job reports its build with ``scripts/docker-build-report.py``
and uploads it as a ``build-report-<distro>`` artifact; this job downloads
those and renders a single table — one row per OS (per build entry) with
the build ID, Dockerfile, status, cache utilisation and duration — plus
the family results. An OS that failed before it could report still gets a
row (marked with its family result), so the table always shows every OS
that was due to build:

    python3 scripts/package-summary.py \\
        --family "deb=success" --family "rpm=failure" --family "arch=success"

With ``$GITHUB_STEP_SUMMARY`` set the table is appended to the job summary,
otherwise it is printed to stdout.
"""

import argparse
import json
import os
from pathlib import Path

FAMILY_OS = {
    "deb": (
        ("Ubuntu 24.04", "ubuntu24.04", "packaging/containers/debian.Dockerfile"),
        ("Ubuntu 26.04", "ubuntu26.04", "packaging/containers/debian.Dockerfile"),
        ("Debian 12", "debian12", "packaging/containers/debian.Dockerfile"),
        ("Debian 13", "debian13", "packaging/containers/debian.Dockerfile"),
    ),
    "rpm": (
        ("Fedora 44", "fedora44", "packaging/containers/fedora.Dockerfile"),
        ("Fedora 45", "fedora45", "packaging/containers/fedora.Dockerfile"),
    ),
    "arch": (("Arch Linux", "arch", "packaging/containers/arch.Dockerfile"),),
}


def collect_reports(directory: Path) -> dict[tuple[str, str], dict]:
    """The per-OS build reports, keyed by ``(os, entry)``."""
    reports: dict[tuple[str, str], dict] = {}
    for artifact in sorted(directory.glob("build-report-*/build-report.json")):
        try:
            report = json.loads(artifact.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        reports[(report["os"], report.get("entry", "package"))] = report
    return reports


def _mark(result: str) -> str:
    return "✅" if result == "success" else "❌"


def _row(os_name: str, report: dict) -> str:
    status = "✅ completed" if report["status"] == "completed" else "❌ failed"
    cached = report.get("cached_pct")
    cached_cell = f"{cached}%" if cached is not None else "—"
    return (
        f"| {os_name} | {report.get('entry', 'package')} | {report['id']} "
        f"| `{report['dockerfile']}` | {status} | {cached_cell} | {report['duration']} |"
    )


def render(
    families: list[tuple[str, str]], reports: dict[tuple[str, str], dict]
) -> str:
    lines = ["## Package builds", "", "| Family | Result |", "| --- | --- |"]
    for family, result in families:
        lines.append(f"| {family} | {_mark(result)} {result} |")
    lines += [
        "",
        "| OS | Entry | ID | Dockerfile | Status | Cached | Duration |",
        "| --- | --- | --- | --- | --- | ---: | ---: |",
    ]
    results = dict(families)
    for family, entries in FAMILY_OS.items():
        for os_name, distro, dockerfile in entries:
            os_reports = [
                (entry, value)
                for (os_, entry), value in sorted(reports.items())
                if os_ == os_name
            ]
            if not os_reports:
                result = results.get(family, "skipped")
                lines.append(
                    f"| {os_name} | — | — | `{dockerfile}` "
                    f"| {_mark(result)} {result} | — | — |"
                )
                continue
            for _entry, report in os_reports:
                lines.append(_row(os_name, report))
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Consolidate the per-OS build reports")
    parser.add_argument(
        "--family",
        action="append",
        default=[],
        metavar="NAME=RESULT",
        help="family result, e.g. deb=success (repeatable)",
    )
    parser.add_argument(
        "--dir", default=".", help="directory holding build-report-* artifacts"
    )
    args = parser.parse_args(argv)

    families = []
    for raw in args.family:
        name, _, result = raw.partition("=")
        families.append((name, result))
    markdown = render(families, collect_reports(Path(args.dir)))

    target = os.environ.get("GITHUB_STEP_SUMMARY", "").strip()
    if target:
        with open(target, "a", encoding="utf-8") as stream:
            stream.write("\n" + markdown)
    else:
        print(markdown, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
