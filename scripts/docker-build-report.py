"""Report one Docker build for the consolidated package summary.

Parses a BuildKit build log (plain progress) for step cache utilisation,
adds the measured duration and a short build ID, prints one markdown table
row (to the job log) and writes the machine-readable report that the
consolidated "package summary" job turns into its single table:

    start=$(date +%s)
    rc=0
    docker buildx build ... . > build.log 2>&1 || rc=$?
    cat build.log
    python3 scripts/docker-build-report.py \\
        --log build.log --os "Ubuntu 24.04" --entry package \\
        --dockerfile packaging/containers/debian.Dockerfile \\
        --status "$([ "$rc" -eq 0 ] && echo completed || echo failed)" \\
        --duration "$(( $(date +%s) - start ))"

The report is written to ``build-report.json`` (or ``--json-out``).
"""

import argparse
import json
import re
import secrets
from pathlib import Path

STEP_STATUS = re.compile(r"^#(\d+)\s+(CACHED|DONE|ERROR)\b")
ID_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
FINISHED = ("CACHED", "DONE", "ERROR")


def parse_steps(log_text: str) -> dict[str, str]:
    """The final status per BuildKit step: ``{step_id: CACHED|DONE|ERROR}``."""
    steps: dict[str, str] = {}
    for line in log_text.splitlines():
        match = STEP_STATUS.match(line)
        if match:
            steps[match.group(1)] = match.group(2)
    return steps


def cached_pct(steps: dict[str, str]) -> int | None:
    """Cache utilisation: the share of finished steps that were CACHED."""
    finished = [status for status in steps.values() if status in FINISHED]
    if not finished:
        return None
    cached = sum(1 for status in finished if status == "CACHED")
    return round(100 * cached / len(finished))


def make_build_id() -> str:
    return "".join(secrets.choice(ID_ALPHABET) for _ in range(6))


def format_duration(seconds: int) -> str:
    seconds = max(0, int(seconds))
    hours, remainder = divmod(seconds, 3600)
    minutes, secs = divmod(remainder, 60)
    if hours:
        return f"{hours}h{minutes:02d}m"
    if minutes:
        return f"{minutes}m{secs:02d}s"
    return f"{secs}s"


def render_row(report: dict) -> str:
    status = "✅ completed" if report["status"] == "completed" else "❌ failed"
    cached = report.get("cached_pct")
    cached_cell = f"{cached}%" if cached is not None else "—"
    return (
        f"| {report['os']} | {report.get('entry', 'package')} | {report['id']} "
        f"| `{report['dockerfile']}` | {status} | {cached_cell} | {report['duration']} |"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Report one Docker build")
    parser.add_argument(
        "--log", default=None, help="BuildKit build log (plain progress)"
    )
    parser.add_argument("--os", required=True, help="human-readable OS name")
    parser.add_argument(
        "--entry", default="package", help="which build (toolchain|package)"
    )
    parser.add_argument("--dockerfile", required=True)
    parser.add_argument("--status", choices=["completed", "failed"], required=True)
    parser.add_argument("--duration", type=int, default=0, help="wall-clock seconds")
    parser.add_argument("--json-out", default="build-report.json")
    args = parser.parse_args(argv)

    steps: dict[str, str] = {}
    if args.log:
        try:
            steps = parse_steps(
                Path(args.log).read_text(encoding="utf-8", errors="replace")
            )
        except OSError:
            steps = {}
    report = {
        "os": args.os,
        "entry": args.entry,
        "id": make_build_id(),
        "dockerfile": args.dockerfile,
        "status": args.status,
        "cached_pct": cached_pct(steps),
        "duration": format_duration(args.duration),
        "duration_s": max(0, int(args.duration)),
    }
    Path(args.json_out).write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8"
    )
    print(render_row(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
