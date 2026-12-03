"""Verify supplemental upstream notices and their exact dependency versions offline."""

import argparse
import hashlib
import importlib.metadata
import json
from pathlib import Path, PurePosixPath
import re
import tomllib


DEFAULT_NOTICES = Path(__file__).resolve().parents[1] / "packaging/third-party-notices"


def canonical(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def relative_path(value: str) -> PurePosixPath:
    path = PurePosixPath(value)
    if not value or "\\" in value or path.is_absolute() or ".." in path.parts:
        raise ValueError(f"Unsafe notice path: {value}")
    return path


def notice_versions(directory: Path) -> tuple[dict[str, str], dict[str, str]]:
    directory = directory.resolve()
    manifest = json.loads((directory / "manifest.json").read_text())
    schema = manifest["schema_version"]
    if schema not in (1, 2) or not manifest["components"]:
        raise ValueError("Unsupported or empty notice manifest")
    expected = {}
    kinds = {}
    for component in manifest["components"]:
        kind = component.get("kind", "native")
        if kind not in ("native", "vendored"):
            raise ValueError(f"Unknown notice component kind: {kind}")
        if kind == "vendored" and schema == 1:
            raise ValueError("Vendored components require schema_version 2")
        if not re.fullmatch(r"[0-9a-f]{40}", component["source"]["commit"]):
            raise ValueError("Notice source must identify an immutable commit")
        if not component["files"] or not component["packages"]:
            raise ValueError("Notice components need files and package versions")
        if not component["source"]["repository"].startswith("https://"):
            raise ValueError("Notice source needs its upstream HTTPS repository")
        for entry in component["files"]:
            path = directory / relative_path(entry["path"])
            relative_path(entry["source_path"])
            if not path.resolve().is_relative_to(directory):
                raise ValueError(f"Notice path escapes directory: {entry['path']}")
            if hashlib.sha256(path.read_bytes()).hexdigest() != entry["sha256"]:
                raise ValueError(f"Notice checksum differs: {entry['path']}")
        for name, version in component["packages"].items():
            if kind == "native" and component["source"]["tag"] != f"v{version}":
                raise ValueError(f"Notice release tag differs from {name} {version}")
            key = canonical(name)
            if kind == "native" and key in expected:
                raise ValueError(f"Duplicate notice package: {key}")
            if key in expected and expected[key] != version:
                raise ValueError(f"Conflicting notice version for {key}")
            expected[key] = version
            kinds[key] = kind
    return expected, kinds


def installed_versions(directory: Path) -> dict[str, set[str]]:
    versions = {}
    for dist in importlib.metadata.distributions(path=[str(directory)]):
        name = dist.metadata["Name"]
        if not name or not dist.version:
            raise ValueError("Installed distribution lacks a name or version")
        key = canonical(name)
        if key in versions:
            raise ValueError(f"Duplicate installed distribution: {key}")
        versions[key] = {dist.version}
    return versions


def locked_versions(path: Path) -> dict[str, set[str]]:
    versions = {}
    with path.open("rb") as source:
        for package in tomllib.load(source)["package"]:
            versions.setdefault(canonical(package["name"]), set()).add(
                package["version"]
            )
    return versions


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--notices", type=Path, default=DEFAULT_NOTICES)
    origin = parser.add_mutually_exclusive_group(required=True)
    origin.add_argument(
        "--lock", type=Path, help="Validate the locked dependency profile"
    )
    origin.add_argument(
        "--installed", type=Path, help="Validate installed distribution metadata"
    )
    args = parser.parse_args(argv)
    try:
        expected, kinds = notice_versions(args.notices)
        actual = (
            locked_versions(args.lock)
            if args.lock
            else installed_versions(args.installed)
        )
        for name, version in expected.items():
            present = actual.get(name)
            if kinds[name] == "vendored":
                if not present:
                    raise ValueError(
                        f"Vendored host {name} is no longer present; review the "
                        f"FFmpeg closure it bundles and these codec notices"
                    )
            elif present != {version}:
                raise ValueError(
                    f"Review upstream notices for missing or changed {name} (expected {version})"
                )
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.error(str(exc))
    print(
        f"Supplemental notice hashes and versions verified for {len(expected)} distributions."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
