"""Exercise the runner bootstrap offline without invoking sudo or changing APT."""

import os
from pathlib import Path
import subprocess

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts/ci-apt.sh"


@pytest.fixture
def bootstrap(tmp_path):
    source = tmp_path / "ubuntu.sources"
    source.write_text("Types: deb\n")
    # Only the absolute path to the runner's source file differs in this fixture.
    script = SCRIPT.read_text().replace(
        "/etc/apt/sources.list.d/ubuntu.sources", '"$PWD/ubuntu.sources"'
    )
    sudo = tmp_path / "sudo"
    sudo.write_text("""#!/bin/sh
echo "$@" >> calls
case " $* " in
  *" $FAIL_STEP "*) exit 100 ;;
esac
""")
    sudo.chmod(0o700)

    def run(*args, fail="none"):
        result = subprocess.run(
            ["/bin/bash", "-c", script, "ci-apt.sh", *args, "rpm"],
            cwd=tmp_path,
            env={**os.environ, "PATH": str(tmp_path), "FAIL_STEP": fail},
            capture_output=True,
            text=True,
            timeout=5,
        )
        log = tmp_path / "calls"
        return result.returncode, log.read_text().splitlines() if log.exists() else []

    return source, run


def test_ubuntu_sources_and_retries_apply_to_both_steps(bootstrap):
    source, run = bootstrap
    result, calls = run()
    assert result == 0
    update, install = calls
    for command in calls:
        assert f"Dir::Etc::sourcelist={source}" in command
        assert "Dir::Etc::sourceparts=-" in command
        assert "Acquire::Retries=3" in command
    assert "APT::Update::Error-Mode=any" in update
    assert "install -y --no-install-recommends rpm" in install


def test_missing_ubuntu_sources_stop_before_apt(bootstrap):
    source, run = bootstrap
    source.unlink()
    assert run() == (1, [])


@pytest.mark.parametrize("args", [(), ("--probe",)])
def test_failed_refresh_never_installs_from_stale_indexes(bootstrap, args):
    _, run = bootstrap
    result, calls = run(*args, fail="update")
    assert result == 100
    assert len(calls) == 1


def test_only_manual_probe_packages_are_optional(bootstrap):
    _, run = bootstrap
    assert run(fail="install")[0] == 100
    result, calls = run("--probe", fail="install")
    assert result == 0
    assert "--no-install-recommends" not in calls[-1]
