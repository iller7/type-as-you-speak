"""Fetch one verified stable predecessor package for native upgrade smoke tests."""

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib

ROOT = Path(__file__).resolve().parents[1]
DISTROS = ("ubuntu24.04", "ubuntu26.04", "debian12", "debian13", "fedora45")
CORE_VERSION = re.compile(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)")


def version_tuple(value: str) -> tuple[int, ...]:
    if not isinstance(value, str) or not CORE_VERSION.fullmatch(value):
        raise ValueError("Expected a stable core X.Y.Z version")
    return tuple(int(part) for part in value.split("."))


def gh(*arguments: str, timeout: int = 120) -> str:
    """Capture CLI output so verification metadata never enters the build context."""
    return subprocess.run(
        ["gh", *arguments], check=True, capture_output=True, text=True, timeout=timeout
    ).stdout


def predecessor(candidate: str, repo: str) -> str:
    candidate_version = version_tuple(candidate)
    pages = json.loads(
        gh("api", f"repos/{repo}/releases?per_page=100", "--paginate", "--slurp")
    )
    if not isinstance(pages, list) or any(not isinstance(page, list) for page in pages):
        raise ValueError("Expected paginated release metadata")
    eligible = []
    for page in pages:
        for release in page:
            if not isinstance(release, dict):
                raise ValueError("Malformed release metadata")
            tag = release.get("tag_name")
            if (
                release.get("draft") is not False
                or release.get("prerelease") is not False
                or not isinstance(tag, str)
                or not tag.startswith("v")
                or not CORE_VERSION.fullmatch(tag[1:])
            ):
                continue
            version = version_tuple(tag[1:])
            if version < candidate_version:
                eligible.append((version, tag))
    if not eligible:
        raise ValueError(f"No stable predecessor release exists before {candidate}")
    return max(eligible)[1]


def source_commit(tag: str, repo: str) -> str:
    verified = json.loads(
        gh("release", "verify", tag, "--repo", repo, "--format", "json")
    )
    try:
        subjects = verified["verificationResult"]["statement"]["subject"]
        if not isinstance(subjects, list):
            raise ValueError("Invalid release subjects")
        matches = [
            subject
            for subject in subjects
            if isinstance(subject, dict)
            and subject.get("uri") == f"pkg:github/{repo}@{tag}"
        ]
        if len(matches) != 1:
            raise ValueError("Expected exactly one signed release source subject")
        sha = matches[0]["digest"]["sha1"]
    except (KeyError, TypeError) as error:
        raise ValueError("Verified release lacks a signed source commit") from error
    if not isinstance(sha, str) or not re.fullmatch(r"[0-9a-fA-F]{40}", sha):
        raise ValueError("Expected a full 40-character signed source commit SHA")
    return sha


def validate_output(directory: Path) -> None:
    if directory.is_symlink() or (
        directory.exists() and (not directory.is_dir() or any(directory.iterdir()))
    ):
        raise ValueError("Output directory must be fresh or empty")


def report_require(value: int) -> None:
    """Tell the workflow whether the upgrade lane has a predecessor to test.

    The step's GITHUB_OUTPUT carries ``require`` so the Docker build asks for
    the upgrade check exactly when a verified predecessor package was placed;
    a predecessor release that published no package for the lane leaves the
    output directory empty and the lane skips the check with a disclosure.
    """
    path = os.environ.get("GITHUB_OUTPUT")
    if path:
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(f"require={value}\n")


def prepare(distro: str, output_dir: Path, repo: str) -> None:
    if distro not in DISTROS:
        raise ValueError("Unsupported native package distro")
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo):
        raise ValueError("Expected an owner/repository name")
    validate_output(output_dir)
    candidate = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"][
        "version"
    ]
    tag = predecessor(candidate, repo)
    version = tag[1:]
    if distro.startswith("fedora"):
        asset = f"type-as-you-speak-{version}-1.fc{distro[6:]}.x86_64.rpm"
        canonical = "previous.rpm"
    else:
        asset = f"type-as-you-speak_{version}_{distro}_amd64.deb"
        canonical = "previous.deb"
    published = gh(
        "release",
        "view",
        tag,
        "--repo",
        repo,
        "--json",
        "assets",
        "-q",
        ".assets[].name",
    ).split()
    if asset not in published:
        print(f"Predecessor {tag} published no {asset}; upgrade check skipped.")
        # The build always names the previous context, so leave it present but
        # empty; the Dockerfile's upgrade stage skips on a missing predecessor.
        validate_output(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        report_require(0)
        return
    sha = source_commit(tag, repo)
    with tempfile.TemporaryDirectory(prefix="tays-upgrade-") as temporary:
        directory = Path(temporary)
        gh(
            "release",
            "download",
            tag,
            "--repo",
            repo,
            "--pattern",
            asset,
            "--dir",
            str(directory),
            timeout=600,
        )
        payload = directory / asset
        if (
            list(directory.iterdir()) != [payload]
            or payload.is_symlink()
            or not payload.is_file()
        ):
            raise ValueError(f"Expected exactly the selected distro package: {asset}")
        gh("release", "verify-asset", tag, str(payload), "--repo", repo)
        gh(
            "attestation",
            "verify",
            str(payload),
            "--repo",
            repo,
            "--source-ref",
            f"refs/tags/{tag}",
            "--source-digest",
            sha,
            "--signer-workflow",
            f"{repo}/.github/workflows/publish.yml",
            "--deny-self-hosted-runners",
        )
        validate_output(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        shutil.move(str(payload), output_dir / canonical)
    report_require(1)
    print(f"Prepared verified {tag} {distro} predecessor: {canonical}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--distro", choices=DISTROS, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--repo", required=True)
    args = parser.parse_args()
    try:
        prepare(args.distro, args.output_dir, args.repo)
    except (
        ValueError,
        KeyError,
        TypeError,
        OSError,
        subprocess.SubprocessError,
    ) as error:
        if isinstance(error, subprocess.CalledProcessError) and error.stderr:
            print(error.stderr.rstrip(), file=sys.stderr)
        print(f"Previous native package preparation failed: {error}", file=sys.stderr)
        raise SystemExit(1)
