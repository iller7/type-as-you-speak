"""Verify public downloads read-only before exercising the installed wheel."""

import argparse
import hashlib
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SAFE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.+-]*")


def verify_checksums(directory: Path) -> None:
    """Require one safe manifest entry per downloaded payload, without extra files."""
    files = list(directory.iterdir())
    if any(
        path.is_symlink() or not path.is_file() or not SAFE_NAME.fullmatch(path.name)
        for path in files
    ):
        raise ValueError("Downloads must contain only regular files with safe names")
    manifest = directory / "SHA256SUMS"
    if not manifest.is_file():
        raise ValueError("Downloaded release is missing SHA256SUMS")
    entries = {}
    for line in manifest.read_text().splitlines():
        match = re.fullmatch(r"([0-9a-f]{64}) [ *]([A-Za-z0-9][A-Za-z0-9_.+-]*)", line)
        if not match or match[2] in entries:
            raise ValueError("Malformed or duplicate checksum entry")
        entries[match[2]] = match[1]
    if not entries or set(entries) != {path.name for path in files} - {"SHA256SUMS"}:
        raise ValueError("Checksum inventory differs from the downloaded assets")
    for name, expected in entries.items():
        with (directory / name).open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
                raise ValueError(f"Checksum mismatch: {name}")


def verify(tag: str, sha: str, repo: str) -> None:
    if not re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", tag):
        raise ValueError("Expected a stable vX.Y.Z tag")
    if not re.fullmatch(r"[0-9a-f]{40}", sha):
        raise ValueError("Expected a full source commit SHA")
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo):
        raise ValueError("Expected an owner/repository name")
    subprocess.run(
        ["gh", "release", "verify", tag, "--repo", repo], check=True, timeout=120
    )
    with tempfile.TemporaryDirectory(prefix="tays-published-") as temporary:
        assets = Path(temporary) / "assets"
        subprocess.run(
            ["gh", "release", "download", tag, "--repo", repo, "--dir", str(assets)],
            check=True,
            timeout=600,
        )
        verify_checksums(assets)
        for path in sorted(assets.iterdir()):
            print(
                f"Verify published asset and source provenance: {path.name}", flush=True
            )
            subprocess.run(
                ["gh", "release", "verify-asset", tag, str(path), "--repo", repo],
                check=True,
                timeout=120,
            )
            subprocess.run(
                [
                    "gh",
                    "attestation",
                    "verify",
                    str(path),
                    "--repo",
                    repo,
                    "--signer-workflow",
                    f"{repo}/.github/workflows/publish.yml",
                    "--source-ref",
                    f"refs/tags/{tag}",
                    "--source-digest",
                    sha,
                    "--deny-self-hosted-runners",
                ],
                check=True,
                timeout=120,
            )
        # Execute downloaded code only after every asset and its provenance passed.
        subprocess.run(
            [sys.executable, str(ROOT / "scripts/check-dist.py"), str(assets)],
            check=True,
            timeout=180,
            env={
                key: value
                for key, value in os.environ.items()
                if key not in {"GH_TOKEN", "GITHUB_TOKEN"}
            },
        )
    print(
        f"Published release {tag}: downloads, checksums, provenance and wheel smoke passed"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tag")
    parser.add_argument("sha", help="Verified source commit; use its matching checkout")
    parser.add_argument("--repo", required=True)
    args = parser.parse_args()
    try:
        verify(args.tag, args.sha, args.repo)
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        print(f"Published release verification failed: {error}", file=sys.stderr)
        raise SystemExit(1)
