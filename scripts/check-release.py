"""Validate shared release metadata without importing the application or ML stack."""

import argparse
import ast
import json
import re
import shlex
import tomllib
import xml.etree.ElementTree as ET
from pathlib import Path


# Arch packages the Python ecosystem separately, so the AUR recipe enumerates
# runtime dependencies by hand (issue #484; the #455 drift left
# python-ctranslate2/python-tokenizers out of depends). Every [project]
# dependency must map to the Arch package that ships it; names follow the
# Arch python-* convention, with overrides for distributions Arch renames
# (e.g. PySide6-Essentials is the pyside6 package).
AUR_DEPENDENCY_PACKAGES = {
    "ctranslate2": "python-ctranslate2",
    "dbus-next": "python-dbus-next",
    "faster-whisper": "python-faster-whisper",
    "numpy": "python-numpy",
    "onnxruntime": "python-onnxruntime",
    "tokenizers": "python-tokenizers",
}

# Dependencies that legitimately need no depends entry, mapped to the reason.
# Empty today; record any future exemption here rather than dropping the guard.
AUR_DEPENDENCY_EXEMPTIONS: dict[str, str] = {}


def check_appstream(path: Path, version: str) -> None:
    current = ET.parse(path).find("releases/release")
    if current is None or current.get("version") != version:
        raise ValueError(f"AppStream must start with release {version}")
    expected = f"https://github.com/iller7/type-as-you-speak/releases/tag/v{version}"
    if (
        current.findtext("url[@type='details']") != expected
        or current.find("description") is not None
    ):
        raise ValueError(
            f"AppStream must link to {expected} without static release notes"
        )


def check_versions(root: Path, tag: str | None = None) -> str:
    project = tomllib.loads((root / "pyproject.toml").read_text())["project"]
    version = project["version"]
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise ValueError(
            "Only stable X.Y.Z versions are supported by this release workflow"
        )
    init = ast.parse((root / "src/type_as_you_speak/__init__.py").read_text())
    init_version = next(
        ast.literal_eval(n.value)
        for n in init.body
        if isinstance(n, ast.Assign)
        and any(isinstance(t, ast.Name) and t.id == "__version__" for t in n.targets)
    )
    spec = (root / "packaging/fedora/type-as-you-speak.spec").read_text()
    aur = (root / "packaging/aur/PKGBUILD.in").read_text()
    flatpak = json.loads(
        (root / "packaging/flatpak/io.github.iller7.TypeAsYouSpeak.json").read_text()
    )
    applet = json.loads(
        (root / "src/type_as_you_speak/data/applet/metadata.json").read_text()
    )
    extension = json.loads(
        (root / "src/type_as_you_speak/data/gnome-extension/metadata.json").read_text()
    )
    app_source = flatpak["modules"][-1]["sources"][0]
    if app_source.get("type") != "dir" or app_source.get("path") != "../..":
        raise ValueError("Flatpak prototype must build the current checkout")
    check_appstream(root / "data/type-as-you-speak.metainfo.xml", version)
    locked = tomllib.loads((root / "uv.lock").read_text())
    roots = [
        package
        for package in locked["package"]
        if "editable" in package.get("source", {})
    ]
    if (
        len(roots) != 1
        or roots[0]["name"] != project["name"]
        or roots[0]["source"] != {"editable": "."}
    ):
        raise ValueError("uv.lock must contain exactly one editable root package")
    versions = {
        "__init__": init_version,
        "uv.lock": roots[0]["version"],
        "Fedora": re.search(r"^Version:\s+(\S+)", spec, re.M).group(1),
        "AUR": re.search(r"^pkgver=(\S+)", aur, re.M).group(1),
        "Applet": applet["KPlugin"]["Version"],
        "GNOME extension": extension["version"],
    }
    if tag is not None:
        versions["tag"] = (
            tag.removeprefix("v") if tag.startswith("v") else "invalid tag"
        )
    for name, value in versions.items():
        if value != version:
            raise ValueError(
                f"{name} version {value!r} does not match project version {version}"
            )
    return version


def aur_depends_entries(recipe: str) -> set[str]:
    """Package names in the recipe's depends array, version pins dropped."""
    block = re.search(r"^depends=\((.*?)^\)", recipe, re.M | re.S)
    if block is None:
        raise ValueError("PKGBUILD template has no depends=(...) array")
    names = set()
    for entry in shlex.split(block.group(1), comments=True):
        name = re.match(r"[A-Za-z0-9][A-Za-z0-9@._+-]*", entry)
        if name is None:
            raise ValueError(f"Unparseable depends entry: {entry!r}")
        names.add(name.group(0))
    return names


def check_aur_dependencies(root: Path) -> None:
    """Every runtime dependency must have a matching AUR depends entry."""
    project = tomllib.loads((root / "pyproject.toml").read_text())["project"]
    depends = aur_depends_entries(
        (root / "packaging" / "aur" / "PKGBUILD.in").read_text()
    )
    for requirement in project.get("dependencies", []):
        match = re.match(r"\s*([A-Za-z0-9][A-Za-z0-9._-]*)", requirement)
        if match is None:
            raise ValueError(f"Unparseable dependency requirement: {requirement!r}")
        name = re.sub(r"[-_.]+", "-", match.group(1)).lower()
        if name in AUR_DEPENDENCY_EXEMPTIONS:
            continue
        package = AUR_DEPENDENCY_PACKAGES.get(name)
        if package is None:
            raise ValueError(
                f"Runtime dependency {name!r} has no AUR package mapping; add it "
                "to AUR_DEPENDENCY_PACKAGES (or exempt it with a reason) in "
                "scripts/check-release.py"
            )
        if package not in depends:
            raise ValueError(
                f"Runtime dependency {name!r} is shipped by {package!r}, which "
                "is missing from depends in packaging/aur/PKGBUILD.in"
            )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tag")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    try:
        version = check_versions(root, args.tag)
        check_aur_dependencies(root)
    except (ValueError, AttributeError, StopIteration, KeyError) as exc:
        parser.error(str(exc))
    print(f"Release metadata agrees: {version}")


if __name__ == "__main__":
    main()
