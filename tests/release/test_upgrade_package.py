"""Previous native packages enter the build context only after trusted verification."""

import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/prepare-upgrade-package.py"
REPO = "iller7/type-as-you-speak"
SHA = "b" * 40


def release(version, **extra):
    return {"tag_name": f"v{version}", "draft": False, "prerelease": False, **extra}


FAKE_GH = r"""#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
args = sys.argv[1:]
with open(os.environ['TAYS_LOG'], 'a') as log:
    log.write(json.dumps(args) + '\n')
fault = os.environ.get('TAYS_FAULT', '')
stage = ' '.join(args[:2])
if fault == stage:
    sys.exit(1)
if fault == 'malformed ' + stage:
    print('invalid JSON')
    sys.exit(0)
if args[0] == 'api':
    print(os.environ['TAYS_RELEASES'])
elif stage == 'release view':
    print(os.environ.get('TAYS_ASSETS', ''))
elif stage == 'release verify':
    print(os.environ['TAYS_VERIFIED'])
elif stage == 'release download':
    directory = Path(args[args.index('--dir') + 1])
    name = args[args.index('--pattern') + 1]
    if fault == 'missing':
        sys.exit(0)
    (directory / name).write_bytes(b'verified native fixture')
    if fault == 'extra':
        (directory / 'extra').write_bytes(b'unexpected')
elif stage not in ('release verify-asset', 'attestation verify'):
    sys.exit(86)
"""


def run_helper(
    tmp_path,
    monkeypatch,
    *,
    releases=None,
    subject=None,
    fault="",
    distro="ubuntu24.04",
    output=None,
    candidate="0.6.0",
    assets=None,
):
    # Exercise the CLI against a fixed project fixture, independent of release-please bumps.
    project = tmp_path / "project"
    (project / "scripts").mkdir(parents=True)
    script = project / "scripts" / SCRIPT.name
    script.write_bytes(SCRIPT.read_bytes())
    (project / "pyproject.toml").write_text(f'[project]\nversion = "{candidate}"\n')
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    gh = bin_dir / "gh"
    gh.write_text(FAKE_GH)
    gh.chmod(0o755)
    log = tmp_path / "commands.jsonl"
    temporary = tmp_path / "temporary"
    temporary.mkdir()
    output = output or tmp_path / "context"
    releases = releases if releases is not None else [[release("0.5.7")]]
    if assets is None:
        if distro.startswith("fedora"):
            assets = [f"type-as-you-speak-0.5.7-1.fc{distro[6:]}.x86_64.rpm"]
        else:
            assets = [f"type-as-you-speak_0.5.7_{distro}_amd64.deb"]
    subject = (
        subject
        if subject is not None
        else [{"uri": f"pkg:github/{REPO}@v0.5.7", "digest": {"sha1": SHA}}]
    )
    result = subprocess.run(
        [
            sys.executable,
            str(script),
            "--distro",
            distro,
            "--repo",
            REPO,
            "--output-dir",
            str(output),
        ],
        env={
            **os.environ,
            "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
            "TAYS_LOG": str(log),
            "TAYS_RELEASES": json.dumps(releases),
            "TAYS_VERIFIED": json.dumps(
                {"verificationResult": {"statement": {"subject": subject}}}
            ),
            "TAYS_FAULT": fault,
            "TAYS_ASSETS": ",".join(assets),
            "GITHUB_OUTPUT": str(tmp_path / "gh_output"),
            "TMPDIR": str(temporary),
        },
        capture_output=True,
        text=True,
        timeout=30,
    )
    commands = (
        [json.loads(line) for line in log.read_text().splitlines()]
        if log.exists()
        else []
    )
    assert not list(temporary.iterdir()), "Temporary download leaked"
    return result, commands, output


@pytest.mark.parametrize(
    "distro",
    ["ubuntu24.04", "ubuntu26.04", "debian12", "debian13", "fedora45"],
)
def test_verified_package_has_exact_distro_arch_and_trusted_provenance(
    tmp_path, monkeypatch, distro
):
    result, commands, output = run_helper(tmp_path, monkeypatch, distro=distro)
    assert result.returncode == 0, result.stderr
    suffix = "rpm" if distro.startswith("fedora") else "deb"
    assert [p.name for p in output.iterdir()] == [f"previous.{suffix}"]
    assert (output / f"previous.{suffix}").read_bytes() == b"verified native fixture"
    assert "--paginate" in commands[0] and "--slurp" in commands[0]
    assert commands[1] == [
        "release",
        "view",
        "v0.5.7",
        "--repo",
        REPO,
        "--json",
        "assets",
        "-q",
        ".assets[].name",
    ]
    assert commands[2] == [
        "release",
        "verify",
        "v0.5.7",
        "--repo",
        REPO,
        "--format",
        "json",
    ]
    download = commands[3]
    name = download[download.index("--pattern") + 1]
    expected = (
        f"type-as-you-speak-0.5.7-1.fc{distro[6:]}.x86_64.rpm"
        if suffix == "rpm"
        else f"type-as-you-speak_0.5.7_{distro}_amd64.deb"
    )
    assert name == expected
    asset, provenance = commands[4:]
    assert asset[:3] == ["release", "verify-asset", "v0.5.7"]
    assert Path(asset[3]).name == expected
    assert provenance[:2] == ["attestation", "verify"]
    for flag, value in {
        "--repo": REPO,
        "--source-ref": "refs/tags/v0.5.7",
        "--source-digest": SHA,
        "--signer-workflow": f"{REPO}/.github/workflows/publish.yml",
    }.items():
        assert provenance[provenance.index(flag) + 1] == value
    assert "--deny-self-hosted-runners" in provenance


@pytest.mark.parametrize(
    ("candidate", "expected"),
    [("0.6.0", "0.5.10"), ("0.6.1", "0.6.0"), ("0.7.0", "0.6.0"), ("1.0.0", "0.7.0")],
)
def test_selection_is_paginated_semver_strictly_before_candidate(
    tmp_path, monkeypatch, candidate, expected
):
    releases = [
        [
            release("0.6.0"),
            release("0.7.0"),
            release("0.5.9"),
            release("0.5.99", draft=True),
        ],
        [release("0.5.10"), release("0.5.20", prerelease=True), release("0.5.30rc1")],
    ]
    subject = [{"uri": f"pkg:github/{REPO}@v{expected}", "digest": {"sha1": SHA}}]
    result, commands, _ = run_helper(
        tmp_path, monkeypatch, releases=releases, subject=subject, candidate=candidate
    )
    assert result.returncode == 0, result.stderr
    assert commands[1][2] == f"v{expected}"


@pytest.mark.parametrize("releases", [[], [[]], [[release("0.6.0"), release("0.7.0")]]])
def test_no_predecessor_fails_clearly(tmp_path, monkeypatch, releases):
    result, commands, output = run_helper(tmp_path, monkeypatch, releases=releases)
    assert result.returncode != 0
    assert "predecessor" in result.stderr.lower()
    assert len(commands) == 1
    assert not output.exists()


@pytest.mark.parametrize(
    "fault",
    [
        "api repos/iller7/type-as-you-speak/releases?per_page=100",
        "release verify",
        "release download",
        "release verify-asset",
        "attestation verify",
        "extra",
        "missing",
        "malformed release verify",
        "malformed api repos/iller7/type-as-you-speak/releases?per_page=100",
    ],
)
def test_failure_never_publishes_or_falls_back(tmp_path, monkeypatch, fault):
    result, commands, output = run_helper(
        tmp_path,
        monkeypatch,
        fault=fault,
        releases=[[release("0.5.7"), release("0.5.6")]],
    )
    assert result.returncode != 0
    assert commands, result.stderr
    assert not output.exists()
    assert all("v0.5.6" not in command for command in commands)


@pytest.mark.parametrize(
    "subject",
    [
        [],
        [{"uri": f"pkg:github/{REPO}@v0.5.7", "digest": {"sha1": "short"}}],
        [{"uri": f"pkg:github/{REPO}@v0.5.6", "digest": {"sha1": SHA}}],
        [{"name": f"pkg:github/{REPO}@v0.5.7", "digest": {"sha1": SHA}}],
        [{"uri": f"pkg:github/{REPO}@v0.5.7", "digest": {"sha1": SHA}}] * 2,
    ],
)
def test_untrusted_source_identity_fails_before_download(
    tmp_path, monkeypatch, subject
):
    result, commands, output = run_helper(tmp_path, monkeypatch, subject=subject)
    assert result.returncode != 0
    assert not output.exists()
    assert len(commands) == 3
    assert not [
        command for command in commands if command[:2] == ["release", "download"]
    ]


def test_nonempty_output_preserves_existing_files_before_network(tmp_path, monkeypatch):
    output = tmp_path / "context"
    output.mkdir()
    existing = output / "keep"
    existing.write_text("preserved")
    result, commands, _ = run_helper(tmp_path, monkeypatch, output=output)
    assert result.returncode != 0
    assert not commands
    assert existing.read_text() == "preserved"


def test_candidate_requires_stable_core_semver(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("upgrade_package", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "ROOT", tmp_path)
    (tmp_path / "pyproject.toml").write_text('[project]\nversion = "0.6.1rc1"\n')
    with pytest.raises(ValueError, match="stable"):
        module.prepare("ubuntu24.04", tmp_path / "output", REPO)


def test_existing_empty_output_accepts_only_canonical_payload(tmp_path, monkeypatch):
    output = tmp_path / "empty"
    output.mkdir()
    result, _, _ = run_helper(tmp_path, monkeypatch, output=output)
    assert result.returncode == 0, result.stderr
    assert [path.name for path in output.iterdir()] == ["previous.deb"]


@pytest.mark.parametrize("releases", [{}, [release("0.5.7")], [[None]]])
def test_malformed_inventory_fails_closed(tmp_path, monkeypatch, releases):
    result, commands, output = run_helper(tmp_path, monkeypatch, releases=releases)
    assert result.returncode != 0
    assert len(commands) == 1
    assert not output.exists()


def test_predecessor_without_the_lane_package_skips_the_upgrade_check(
    tmp_path, monkeypatch
):
    result, commands, output = run_helper(tmp_path, monkeypatch, assets=[])
    assert result.returncode == 0, result.stderr
    assert "upgrade check skipped" in result.stdout
    assert output.is_dir() and not any(output.iterdir())
    assert not [
        command for command in commands if command[:2] == ["release", "download"]
    ]
    assert "require=0" in (tmp_path / "gh_output").read_text()


def test_a_prepared_predecessor_reports_the_upgrade_requirement(tmp_path, monkeypatch):
    result, _, output = run_helper(tmp_path, monkeypatch)
    assert result.returncode == 0, result.stderr
    assert [path.name for path in output.iterdir()] == ["previous.deb"]
    assert "require=1" in (tmp_path / "gh_output").read_text()
