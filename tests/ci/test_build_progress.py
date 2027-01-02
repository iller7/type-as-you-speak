"""Exercise the real package steps with an offline Buildx stand-in."""

import json
import os
from pathlib import Path
import select
import subprocess
import sys
import time

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
pytestmark = pytest.mark.skipif(
    (ROOT / "PKG-INFO").is_file() and not (ROOT / ".github/workflows").is_dir(),
    reason="Source distributions intentionally omit GitHub workflow metadata",
)


@pytest.fixture
def build(tmp_path):
    (tmp_path / "scripts").symlink_to(ROOT / "scripts", target_is_directory=True)
    docker = tmp_path / "docker"
    docker.write_text(
        r"""#!/bin/bash
printf '%s\n' "$@" > arguments
echo '#1 CACHED' >&2
read -r -t 5 || exit 99
echo '#2 DONE 1s'
exit "$RESULT"
"""
    )
    docker.chmod(0o755)
    jobs = yaml.load(
        (ROOT / ".github/workflows/packages.yml").read_text(), Loader=yaml.BaseLoader
    )["jobs"]

    def run(job, step_name, result=0):
        step = next(s for s in jobs[job]["steps"] if s.get("name") == step_name)
        env = {
            **os.environ,
            "PATH": f"{tmp_path}:{Path(sys.executable).parent}:{os.environ['PATH']}",
            "RESULT": str(result),
            "PACKAGE_JOB_START": str(int(time.time()) - 30),
            "GITHUB_STEP_SUMMARY": str(tmp_path / "summary"),
            "OS_NAME": "Test distro",
            "BASE_IMAGE": "example:1",
            "DISTRO": "fixture",
            "FEDORA_VERSION": "45",
            "REQUIRE_UPGRADE": "1",
            "NO_CACHE_FILTER": "toolchain",
            "RUNNER_TEMP": str(tmp_path),
        }
        with subprocess.Popen(
            ["bash", "-e", "-c", step["run"]],
            cwd=tmp_path,
            env=env,
            text=True,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
        ) as process:
            # Buildx waits for our input. A buffered log cannot pass this handshake.
            try:
                assert select.select([process.stdout], [], [], 3)[0]
                assert process.stdout.readline() == "#1 CACHED\n"
            finally:
                output, _ = process.communicate("continue\n", timeout=10)
        assert "#1 CACHED" not in output
        assert output.count("#2 DONE") == 1
        report = json.loads((tmp_path / "build-report.json").read_text())
        return process.returncode, report

    return run


@pytest.mark.parametrize(
    ("job", "step", "entry"),
    [
        ("deb", "Refresh shared package toolchain", "toolchain"),
        ("rpm", "Refresh shared package toolchain", "toolchain"),
        ("deb", "Build, audit and install native package", "package"),
        ("rpm", "Build, audit and install native RPM", "package"),
        ("arch", "Build Arch package from this checkout", "package"),
    ],
)
def test_live_progress_and_report(build, tmp_path, job, step, entry):
    code, report = build(job, step)
    assert code == 0
    assert report["status"] == "completed"
    assert report["entry"] == entry
    assert report["cached_pct"] == 50
    assert report["metrics"]["job_s"] >= 30
    if entry == "toolchain":
        assert "Job to report" in (tmp_path / "summary").read_text()
    assert (tmp_path / "build.log").read_text() == "#1 CACHED\n#2 DONE 1s\n"
    args = (tmp_path / "arguments").read_text().splitlines()
    assert args[:2] == ["buildx", "build"]
    assert "--progress=plain" in args
    assert args[args.index("-f") + 1] == report["dockerfile"]
    assert args[-1] == "."
    if job == "arch":
        return
    assert "BASE_IMAGE=example:1" in args
    assert (
        args[args.index("--cache-from") + 1]
        == "type=gha,scope=tays-toolchain-v1-fixture"
    )
    if job == "rpm":
        assert "EXPECTED_FEDORA=45" in args
    if entry == "toolchain":
        assert args[args.index("--no-cache-filter") + 1] == "toolchain"
        assert args[args.index("--target") + 1] == "toolchain"
        assert "--cache-to" in args
    else:
        assert "--cache-to" not in args
        assert "REQUIRE_UPGRADE=1" in args
        assert f"previous={tmp_path}/previous-package" in args
        assert "type=local,dest=dist/packages/fixture" in args


@pytest.mark.parametrize(("result", "bad_log"), [(23, False), (0, True), (23, True)])
def test_build_and_capture_errors_fail_the_job(build, tmp_path, result, bad_log):
    if bad_log:
        (tmp_path / "build.log").mkdir()
    code, report = build("arch", "Build Arch package from this checkout", result)
    assert code != 0
    if result:
        assert code == result
    assert report["status"] == "failed"
