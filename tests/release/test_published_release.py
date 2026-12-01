"""Published downloads must pass integrity/provenance checks before execution."""

import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/verify-published-release.py"
SHA = "a" * 40
REPO = "iller7/type-as-you-speak"


def checker():
    assert SCRIPT.is_file(), "Published release verifier is not implemented"
    spec = importlib.util.spec_from_file_location("published_release", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def manifest(directory):
    lines = []
    for path in sorted(directory.iterdir()):
        if path.name != "SHA256SUMS":
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            lines.append(f"{digest}  {path.name}\n")
    (directory / "SHA256SUMS").write_text("".join(lines))


@pytest.mark.parametrize(
    "fault",
    [
        "none",
        "changed",
        "missing",
        "extra",
        "duplicate",
        "traversal",
        "symlink",
        "empty",
    ],
)
def test_manifest_covers_exact_downloads_without_unsafe_paths(tmp_path, fault):
    artifact = tmp_path / "public.whl"
    artifact.write_bytes(b"public artifact fixture")
    manifest(tmp_path)
    sums = tmp_path / "SHA256SUMS"
    if fault == "changed":
        artifact.write_bytes(b"corrupt download")
    elif fault == "missing":
        artifact.unlink()
    elif fault == "extra":
        (tmp_path / "unexpected.whl").write_bytes(b"extra download")
    elif fault == "duplicate":
        sums.write_text(sums.read_text() * 2)
    elif fault == "traversal":
        sums.write_text("0" * 64 + "  ../outside.whl\n")
    elif fault == "symlink":
        artifact.unlink()
        artifact.symlink_to(sums)
    elif fault == "empty":
        sums.write_text("")
    if fault == "none":
        checker().verify_checksums(tmp_path)
    else:
        with pytest.raises(ValueError):
            checker().verify_checksums(tmp_path)


FAKE_GH = """#!/usr/bin/env python3
import json, os, shutil, sys
from pathlib import Path
args=sys.argv[1:]
with open(os.environ['TAYS_GH_LOG'],'a') as log:
    log.write(json.dumps(args)+'\\n')
operation=tuple(args[:2])
stages={('release','verify'):'release',('release','download'):'download',
        ('release','verify-asset'):'asset',('attestation','verify'):'provenance'}
if operation not in stages: sys.exit(86)
failure=os.environ.get('TAYS_FAIL','')
if failure.removeprefix('late-') == stages[operation]:
    if not failure.startswith('late-') or any(Path(arg).name == os.environ['TAYS_FAIL_NAME'] for arg in args[2:]):
        sys.exit(1)
if operation == ('release','download'):
    output=Path(args[args.index('--dir')+1]); output.mkdir(parents=True)
    for path in Path(os.environ['TAYS_DOWNLOADS']).iterdir():
        shutil.copy2(path,output/path.name)
"""


@pytest.fixture(scope="module")
def published_assets(tmp_path_factory):
    directory = tmp_path_factory.mktemp("published-assets")
    subprocess.run(
        [sys.executable, "-m", "build", "--no-isolation", "--outdir", str(directory)],
        cwd=ROOT,
        check=True,
        capture_output=True,
        timeout=120,
    )
    (directory / "public-package.deb").write_bytes(b"public native artifact fixture")
    manifest(directory)
    return directory


def run_verifier(tmp_path, published_assets, fault="", tag="v0.6.0", sha=SHA):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    fake = bin_dir / "gh"
    fake.write_text(FAKE_GH)
    fake.chmod(0o755)
    log = tmp_path / "gh.jsonl"
    result = subprocess.run(
        [sys.executable, str(SCRIPT), tag, sha, "--repo", REPO],
        env={
            **os.environ,
            "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
            "TAYS_DOWNLOADS": str(published_assets),
            "TAYS_GH_LOG": str(log),
            "TAYS_FAIL": fault,
            "TAYS_FAIL_NAME": max(path.name for path in published_assets.iterdir()),
        },
        capture_output=True,
        text=True,
        timeout=120,
    )
    commands = (
        [json.loads(line) for line in log.read_text().splitlines()]
        if log.exists()
        else []
    )
    return result, commands


def test_verified_downloads_reach_real_installed_wheel_smoke(
    tmp_path, published_assets
):
    result, commands = run_verifier(tmp_path, published_assets)
    assert result.returncode == 0, result.stderr
    assert "Distribution metadata and installed wheel verified" in result.stdout
    assert commands[0][:3] == ["release", "verify", "v0.6.0"]
    provenance = [
        command for command in commands if command[:2] == ["attestation", "verify"]
    ]
    assert len(provenance) == len(list(published_assets.iterdir()))
    for command in provenance:
        for flag, value in {
            "--repo": REPO,
            "--source-digest": SHA,
            "--source-ref": "refs/tags/v0.6.0",
            "--signer-workflow": f"{REPO}/.github/workflows/publish.yml",
        }.items():
            assert command[command.index(flag) + 1] == value
        assert "--deny-self-hosted-runners" in command
    assert all(
        command[:2]
        in [
            ["release", "verify"],
            ["release", "download"],
            ["release", "verify-asset"],
            ["attestation", "verify"],
        ]
        for command in commands
    )


@pytest.mark.parametrize(
    "fault",
    ["release", "download", "asset", "provenance", "late-asset", "late-provenance"],
)
def test_failed_verification_never_reaches_wheel_execution(
    tmp_path, published_assets, fault
):
    result, commands = run_verifier(tmp_path, published_assets, fault)
    assert result.returncode != 0
    assert commands, result.stderr
    assert "Distribution metadata and installed wheel verified" not in result.stdout
    if fault in {"release", "download"}:
        assert not any(command[:2] == ["attestation", "verify"] for command in commands)


@pytest.mark.parametrize(
    "tag,sha", [("master", SHA), ("v1.0.0;echo unsafe", SHA), ("v0.6.0", "short")]
)
def test_invalid_identity_fails_before_github(tmp_path, published_assets, tag, sha):
    result, commands = run_verifier(tmp_path, published_assets, tag=tag, sha=sha)
    assert result.returncode != 0
    assert not commands


def test_corrupt_native_download_blocks_even_a_valid_wheel(tmp_path, published_assets):
    corrupted = tmp_path / "downloads"
    shutil.copytree(published_assets, corrupted)
    (corrupted / "public-package.deb").write_bytes(b"corrupt native download")
    result, commands = run_verifier(tmp_path, corrupted)
    assert result.returncode != 0
    assert "Checksum mismatch" in result.stderr
    assert "Distribution metadata and installed wheel verified" not in result.stdout
    assert not any(command[:2] == ["attestation", "verify"] for command in commands)
