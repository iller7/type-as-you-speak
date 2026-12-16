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

With ``--pr-scope`` the table marks DEB profiles outside the pull request matrix as skipped.

With ``$GITHUB_STEP_SUMMARY`` set the table is appended to the job summary,
otherwise it is printed to stdout.
"""

import argparse
import json
import os
from pathlib import Path

DEB_PROFILES = json.loads(
    (
        Path(__file__).resolve().parents[1] / "packaging/containers/deb-profiles.json"
    ).read_text()
)
FAMILY_OS = {
    "deb": tuple(
        (profile["os"], distro, "packaging/containers/debian.Dockerfile")
        for distro, profile in DEB_PROFILES.items()
    ),
    "rpm": (("Fedora 45", "fedora45", "packaging/containers/fedora.Dockerfile"),),
    "arch": (("Arch Linux", "arch", "packaging/containers/arch.Dockerfile"),),
}

# The workflow policy tests check this against the actual PR matrix.
PR_SCOPE_BUILT = {"ubuntu26.04"}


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


def breakdown(reports: list[dict]) -> list[str]:
    cache_rows = []
    package_rows = []
    for report in reports:
        metrics = report.get("metrics")
        if not metrics:
            continue
        name = report["os"]
        if report.get("entry") == "package":
            size = metrics.get("output_bytes")
            payload = f"{size / 1048576:.1f} MiB" if size is not None else "—"
            phases = _times(metrics, "build", "upgrade", "smoke", "recognition")
            package_rows.append(
                f"| {name} | {_times(metrics, 'job')} | {payload} | {phases} |"
            )
        if "mode" in metrics:
            hits = f"{metrics['hits']}/{metrics['steps']}"
            times = _times(metrics, "manifest", "unpack", "toolchain", "export")
            cache_rows.append(f"| {name} | {metrics['mode']} | {hits} | {times} |")

    lines = []
    if cache_rows:
        lines += [
            "",
            "### Toolchain cache",
            "",
            "| OS | Mode | Explicit hits | Manifest | Unpack | Setup | Save |",
            "| --- | --- | ---: | ---: | ---: | ---: | ---: |",
            *cache_rows,
            "",
            "Hits count explicit CACHED steps. Warm builds can also unpack layers.",
        ]
    if package_rows:
        lines += [
            "",
            "### Package timings",
            "",
            "| OS | Job to report | Output | Build | Upgrade | Install | Model + ASR |",
            "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
            *package_rows,
            "",
            "Step times can overlap. A dash means unavailable or inapplicable.",
        ]
    return lines


def _times(metrics: dict, *names: str) -> str:
    return " | ".join(
        f"{metrics[name + '_s']}s" if name + "_s" in metrics else "—" for name in names
    )


def render(
    families: list[tuple[str, str]],
    reports: dict[tuple[str, str], dict],
    pr_scope: bool = False,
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
                if pr_scope and family == "deb" and distro not in PR_SCOPE_BUILT:
                    # Not due to build on a pull request — don't dress this
                    # up as a family-result row.
                    lines.append(
                        f"| {os_name} | — | — | `{dockerfile}` "
                        f"| ⏭ skipped (PR scope) | — | — |"
                    )
                    continue
                result = results.get(family, "skipped")
                lines.append(
                    f"| {os_name} | — | — | `{dockerfile}` "
                    f"| {_mark(result)} {result} | — | — |"
                )
                continue
            for _entry, report in os_reports:
                lines.append(_row(os_name, report))
    lines.extend(breakdown([reports[k] for k in sorted(reports)]))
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
    parser.add_argument(
        "--pr-scope",
        action="store_true",
        help="mark DEB profiles pull requests do not build as skipped",
    )
    parser.add_argument(
        "--toolchain-report",
        type=Path,
        help="Show the cache writer metrics in its own job",
    )
    args = parser.parse_args(argv)

    families = []
    for raw in args.family:
        name, _, result = raw.partition("=")
        families.append((name, result))
    if args.toolchain_report:
        report = json.loads(args.toolchain_report.read_text(encoding="utf-8"))
        elapsed = _times(report.get("metrics", {}), "job")
        header = (
            f"**{report['os']}** · Job to report {elapsed} · Build {report['duration']}"
        )
        markdown = header + "\n" + "\n".join(breakdown([report])) + "\n"
    else:
        markdown = render(
            families, collect_reports(Path(args.dir)), pr_scope=args.pr_scope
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
