"""Report one Docker build for the consolidated package summary.

Parses a BuildKit build log (plain progress) for step cache utilisation,
adds the measured duration and a short build ID, prints one markdown table
row (to the job log) and writes the machine-readable report that the
consolidated "package summary" job turns into its single table:

    bash scripts/build-with-report.sh "Ubuntu 24.04" package packaging/containers/debian.Dockerfile

The report is written to ``build-report.json`` (or ``--json-out``).
"""

import argparse
import json
import os
import re
import secrets
import time
from pathlib import Path

STEP_STATUS = re.compile(r"^#(\d+)\s+(CACHED|DONE|ERROR)\b")
ID_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
FINISHED = ("CACHED", "DONE", "ERROR")
STEP_LINE = re.compile(r"^#(\d+) (.+)")
STAGE = re.compile(r"^\[(?:(\w+) )?(\d{1,4})/(\d{1,4})\] (RUN|COPY) ")
DONE = re.compile(r"^DONE (\d+(?:\.\d+)?)s\b")


def build_metrics(log: str, *, forced: bool = False) -> dict:
    """Keep only timings and counts. BuildKit repeats headers and cumulative durations when progress interleaves."""
    stages = {}
    positions = set()
    total = 0
    seconds = {}
    hits = set()
    extracted = set()
    for line in log.splitlines():
        match = STEP_LINE.match(line)
        if not match:
            continue
        step, text = match.groups()
        if stage := STAGE.match(text):
            name, index, count, operation = stage.groups()
            # A single-stage build (Arch) omits the stage name.
            name = name or "build"
            if name == "toolchain":
                positions.add(int(index))
                total = int(count)
            if name == "toolchain" or (
                operation == "RUN" and name in ("build", "upgrade", "smoke")
            ):
                stages[step] = name
            elif name == "verify" and "scripts/prepare-test-model.py" in text:
                stages[step] = "recognition"
        elif text.startswith("importing cache manifest from gha:"):
            stages[step] = "manifest"
        elif text.startswith("exporting to GitHub Actions Cache"):
            stages[step] = "export"
        elif text.startswith("extracting sha256:"):
            extracted.add(step)
        elif text == "CACHED":
            hits.add(step)
        elif done := DONE.match(text):
            seconds[step] = float(done[1])
        elif text.startswith("ERROR"):
            seconds.pop(step, None)
            hits.discard(step)

    metrics = {}
    toolchain = {step for step, name in stages.items() if name == "toolchain"}
    # BuildKit may attribute the shared FROM (step 1) to another stage. All other positions must be present.
    complete = (
        total > 0 and set(range(2, total + 1)) <= positions and total in positions
    )
    if complete and toolchain and toolchain <= (hits | seconds.keys()):
        reused = toolchain & (hits | extracted)
        if forced:
            mode = "forced"
        elif not reused:
            mode = "cold"
        else:
            mode = "warm" if reused == toolchain else "partial"
        metrics.update(mode=mode, hits=len(toolchain & hits), steps=len(toolchain))
    for step, elapsed in seconds.items():
        if step not in stages:
            continue
        name = stages[step]
        if name == "toolchain" and step in extracted:
            name = "unpack"
        key = name + "_s"
        metrics[key] = round(metrics.get(key, 0) + elapsed, 1)
    return metrics


def output_bytes(distro: str) -> int | None:
    """Measure only files selected for the native package upload."""
    directory = Path("dist/packages") / distro
    if not distro or not directory.is_dir() or directory.is_symlink():
        return None
    sizes = [
        path.stat().st_size
        for path in directory.iterdir()
        if path.name.endswith((".deb", ".rpm", ".cdx.json"))
        and not path.is_symlink()
        and path.is_file()
    ]
    return sum(sizes) if sizes else None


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

    log = ""
    if args.log:
        try:
            log = Path(args.log).read_text(encoding="utf-8", errors="replace")
        except OSError:
            pass
    metrics = build_metrics(
        log,
        forced=args.entry == "toolchain"
        and os.getenv("NO_CACHE_FILTER") == "toolchain",
    )
    if start := os.getenv("PACKAGE_JOB_START"):
        metrics["job_s"] = max(0, int(time.time()) - int(start))
    if args.entry == "package" and args.status == "completed":
        metrics["output_bytes"] = output_bytes(os.getenv("DISTRO", ""))
    report = {
        "os": args.os,
        "entry": args.entry,
        "id": make_build_id(),
        "dockerfile": args.dockerfile,
        "status": args.status,
        "cached_pct": cached_pct(parse_steps(log)),
        "metrics": metrics,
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
