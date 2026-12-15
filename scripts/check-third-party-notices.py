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


def verify_file(directory: Path, entry: dict) -> None:
    path = directory / relative_path(entry["path"])
    if not path.resolve().is_relative_to(directory.resolve()):
        raise ValueError(f"Notice or asset path escapes directory: {entry['path']}")
    if hashlib.sha256(path.read_bytes()).hexdigest() != entry["sha256"]:
        raise ValueError(f"Notice or asset checksum differs: {entry['path']}")


def notice_versions(directory: Path, installed: Path | None) -> dict[str, set[str]]:
    directory = directory.resolve()
    manifest = json.loads((directory / "manifest.json").read_text())
    schema = manifest["schema_version"]
    if schema not in (1, 2, 3) or not manifest["components"]:
        raise ValueError("Unsupported or empty notice manifest")
    expected = {}
    vendored = set()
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
            relative_path(entry["source_path"])
            verify_file(directory, entry)
        if "asset" in component:
            if kind != "vendored" or schema != 3:
                raise ValueError("Bundled assets require a vendored schema 3 component")
            asset = component["asset"]
            relative_path(asset["path"])
            if not re.fullmatch(r"[0-9a-f]{64}", asset["sha256"]):
                raise ValueError("Expected a bundled asset SHA-256")
            if installed:
                verify_file(installed, asset)
        for name, version in component["packages"].items():
            key = canonical(name)
            versions = [version] if isinstance(version, str) else version
            if (
                not isinstance(versions, list)
                or not versions
                or not all(isinstance(v, str) and v for v in versions)
                or (isinstance(version, list) and (kind != "vendored" or schema != 3))
            ):
                raise ValueError(f"Invalid notice versions for {key}")
            if kind == "native" and component["source"]["tag"] != f"v{version}":
                raise ValueError(f"Notice release tag differs from {name} {version}")
            if key in expected:
                # Multiple components may share a wheel, e.g. x264 and x265 in PyAV.
                if (
                    kind != "vendored"
                    or key not in vendored
                    or expected[key] != set(versions)
                ):
                    raise ValueError(f"Duplicate or conflicting notice package: {key}")
            expected[key] = set(versions)
            if kind == "vendored":
                vendored.add(key)
    return expected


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
        expected = notice_versions(args.notices, args.installed)
        actual = (
            locked_versions(args.lock)
            if args.lock
            else installed_versions(args.installed)
        )
        if args.installed:
            # DEB/RPM builds use the distro FFmpeg executable. The upstream
            # PyAV notices still apply to the unmodified Python lock profile.
            if "av" in actual:
                raise ValueError("Native packages must not bundle PyAV")
            expected.pop("av", None)
        for name, reviewed in expected.items():
            # The lock covers all Python versions. Each native bundle selects one.
            present = actual.get(name, set())
            if (
                not present
                or not present <= reviewed
                or (args.lock and present != reviewed)
            ):
                raise ValueError(
                    f"Review upstream notices for missing or changed {name} "
                    f"(reviewed {sorted(reviewed)}, found {sorted(present)})"
                )
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.error(str(exc))
    print(
        f"Supplemental notice hashes and versions verified for {len(expected)} distributions."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
