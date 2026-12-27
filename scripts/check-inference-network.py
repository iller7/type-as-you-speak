# SPDX-License-Identifier: AGPL-3.0-only
"""Linux native-network regression check using only public, pinned test assets."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
REPORT_PREFIX = "TAYS_PROBE_RESULT "
REPORT_COUNTS = (
    "collected",
    "passed",
    "failed",
    "skipped",
    "deselected",
    "collection_errors",
)


class ProbeResults:
    """Report only counts and collection-order indices, never pytest payloads."""

    def __init__(self):
        self.cases = {}
        self.passed = 0
        self.failed = 0
        self.skipped = 0
        self.deselected = 0
        self.collection_errors = 0
        self.failures = []

    def pytest_collection_finish(self, session):
        self.cases = {
            item.nodeid: index for index, item in enumerate(session.items, start=1)
        }

    def pytest_deselected(self, items):
        self.deselected += len(items)

    def pytest_collectreport(self, report):
        if report.failed:
            self.collection_errors += 1
        if report.skipped:
            self.skipped += 1

    def pytest_runtest_logreport(self, report):
        if report.when == "call" and report.passed:
            self.passed += 1
        if report.skipped:
            self.skipped += 1
        if report.failed:
            self.failed += 1
            if len(self.failures) < 8:
                self.failures.append(
                    {"case": self.cases.get(report.nodeid, 0), "phase": report.when}
                )

    def summary(self):
        return {
            "collected": len(self.cases),
            "passed": self.passed,
            "failed": self.failed,
            "skipped": self.skipped,
            "deselected": self.deselected,
            "collection_errors": self.collection_errors,
            "failures": self.failures,
        }

    def succeeded(self):
        return completed(self.summary())


def completed(report):
    return (
        report["collected"] > 0
        and report["passed"] == report["collected"]
        and not report["failures"]
        and not any(
            report[key]
            for key in ("failed", "skipped", "deselected", "collection_errors")
        )
    )


def recognition_summary(output, *, require_success=False):
    """Allow only bounded integers and phase enums across the subprocess boundary."""
    reports = [line for line in output.splitlines() if line.startswith(REPORT_PREFIX)]
    if require_success and len(reports) != 1:
        raise RuntimeError("expected exactly one recognition report")
    for line in reversed(reports):
        if len(line) > 4096:
            continue
        try:
            data = json.loads(line[len(REPORT_PREFIX) :])
            if not isinstance(data, dict) or not all(
                type(data.get(key)) is int and 0 <= data[key] <= 10000
                for key in REPORT_COUNTS
            ):
                continue
            failures = data.get("failures")
            if not isinstance(failures, list) or len(failures) > 8:
                continue
            if not all(
                isinstance(item, dict)
                and type(item.get("case")) is int
                and 0 <= item["case"] <= data["collected"]
                and item.get("phase") in ("setup", "call", "teardown")
                for item in failures
            ):
                continue
        except (ValueError, TypeError, RecursionError):
            continue
        if require_success and not completed(data):
            raise RuntimeError("incomplete recognition report")
        fields = [f"{key}={data[key]}" for key in REPORT_COUNTS]
        fields.extend(f"case {item['case']} ({item['phase']})" for item in failures)
        return "recognition: " + ", ".join(fields)
    if require_success:
        raise RuntimeError("missing or invalid recognition report")
    return "recognition summary unavailable"


def trace_command(command, log, environment):
    stage = "inference" if "--probe" in command else "positive control"
    try:
        result = subprocess.run(
            [
                "strace",
                "--kill-on-exit",
                "-f",
                "-qq",
                "-e",
                "trace=%network",
                "-e",
                "signal=none",
                "-e",
                "raw=all",
                "-o",
                str(log),
                *command,
            ],
            env=environment,
            capture_output=True,
            text=True,
            timeout=120,
        )
    except subprocess.TimeoutExpired as error:
        raise RuntimeError(
            f"{stage} network check timed out after 120 seconds"
        ) from error
    if result.returncode != 0 or "strace:" in result.stderr:
        reasons = []
        if result.returncode < 0:
            reasons.append(f"signal {-result.returncode}")
        elif result.returncode:
            reasons.append(f"exit status {result.returncode}")
        if "strace:" in result.stderr:
            reasons.append("tracer diagnostics")
        if "--probe" in command:
            reasons.append(recognition_summary(result.stdout))
        raise RuntimeError(f"{stage} probe or tracer failed: " + "; ".join(reasons))
    if "--probe" in command:
        print(recognition_summary(result.stdout, require_success=True))
    return log.read_text()


def check(model, engine="whisper", installed_path=None):
    environment = dict(os.environ)
    # A collection override can hide cases without registering them as deselected.
    environment.pop("PYTEST_ADDOPTS", None)
    environment.pop("PYTEST_PLUGINS", None)
    environment.update(
        ORT_DISABLE_TELEMETRY="0",
        HF_HUB_DISABLE_TELEMETRY="0",
        HF_XET_TELEMETRY_ENABLED="1",
        DO_NOT_TRACK="0",
        HF_HUB_OFFLINE="0",
        HF_HUB_DISABLE_IMPLICIT_TOKEN="1",
        PYTEST_DISABLE_PLUGIN_AUTOLOAD="1",
    )
    with tempfile.TemporaryDirectory(prefix="tays-network-") as directory:
        work = Path(directory)
        environment["HF_HOME"] = str(work / "hub")
        environment["HF_HUB_CACHE"] = str(work / "hub" / "hub")
        environment["XDG_CONFIG_HOME"] = str(work / "config")
        environment["XDG_STATE_HOME"] = str(work / "state")
        control = trace_command(
            [sys.executable, str(__file__), "--control"], work / "control", environment
        )
        if control.count("socket(") < 2:
            raise RuntimeError(
                "network tracer positive control did not observe thread/child sockets"
            )
        if installed_path is not None:
            environment["PYTHONPATH"] = str(installed_path)
        trace = trace_command(
            [
                sys.executable,
                str(__file__),
                "--probe",
                "--model",
                str(model),
                "--engine",
                engine,
                *(
                    ["--installed-path", str(installed_path)]
                    if installed_path is not None
                    else []
                ),
            ],
            work / "probe",
            environment,
        )
        if trace.strip():
            raise RuntimeError(
                "network activity or invalid trace detected during inference"
            )
    print(
        "No network syscalls observed during strict local inference and 15 seconds idle."
    )


def control():
    import socket
    import threading

    def attempt():
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM):
            pass

    thread = threading.Thread(target=attempt)
    thread.start()
    thread.join()
    subprocess.run(
        [
            sys.executable,
            "-c",
            "import socket; socket.socket(socket.AF_INET, socket.SOCK_DGRAM).close()",
        ],
        check=True,
    )


def probe(model, engine="whisper", installed_path=None):
    from type_as_you_speak import offline
    from type_as_you_speak.privacy import disable_inference_telemetry

    package_args = []
    if installed_path is not None:
        if not Path(offline.__file__).resolve().is_relative_to(installed_path):
            raise RuntimeError("offline guard did not come from the installed package")
        package_args = [
            "-o",
            "pythonpath=",
            "--recognition-installed-path",
            str(installed_path),
        ]
    offline.enforce()
    disable_inference_telemetry()
    from huggingface_hub.utils import send_telemetry
    import pytest

    send_telemetry("type-as-you-speak/privacy-regression")
    results = ProbeResults()
    suite = "test_recognition.py" if engine == "whisper" else "optional_cpu.py"
    # Keep pytest's user lookup/cache IO outside the inference network contract.
    with tempfile.TemporaryDirectory(prefix="tays-probe-") as directory:
        status = pytest.main(
            [
                "-q",
                "-p",
                "no:cacheprovider",
                "--basetemp",
                str(Path(directory) / "pytest"),
                "-m",
                "recognition",
                str(ROOT / "tests/recognition" / suite),
                "--recognition-model",
                str(model),
                *package_args,
                *(["--cpu-probe", engine] if engine != "whisper" else []),
            ],
            plugins=[results],
        )
    exit_code = int(status) or int(not results.succeeded())
    if exit_code == 0:
        time.sleep(15)
    print(REPORT_PREFIX + json.dumps(results.summary()), flush=True)
    return exit_code


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path)
    parser.add_argument(
        "--installed-path",
        type=Path,
        help="Require imports from the installed package directory",
    )
    parser.add_argument(
        "--engine",
        choices=("whisper", "granite", "parakeet", "cohere"),
        default="whisper",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--control", action="store_true", help=argparse.SUPPRESS)
    mode.add_argument("--probe", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.control:
        control()
        return 0
    if not args.model:
        parser.error("--model must point to the explicitly prepared public test model")
    installed = args.installed_path.resolve() if args.installed_path else None
    if args.probe:
        return probe(args.model.resolve(), args.engine, installed)
    if sys.platform != "linux":
        parser.error("native-network tracing currently requires Linux and strace")
    try:
        check(args.model.resolve(), args.engine, installed)
    except (OSError, RuntimeError) as error:
        print(str(error), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
