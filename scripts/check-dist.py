"""Check installable metadata and the files downstream packagers need."""

from email.parser import BytesParser
import argparse
import subprocess
import tempfile
import venv
import os
import tomllib
import re
import tarfile
import zipfile
from pathlib import Path


def check_identity(metadata, project, label):
    name = re.sub(r"[-_.]+", "-", metadata.get("Name") or "").lower()
    expected_name = re.sub(r"[-_.]+", "-", project["name"]).lower()
    if name != expected_name or metadata.get("Version") != project["version"]:
        raise ValueError(f"{label} identity differs from the project name/version")


def licence_paths(root: Path) -> set[str]:
    directory = root / "packaging/third-party-notices"
    if not (directory / "manifest.json").is_file():
        raise ValueError("Supplemental notice manifest is missing")
    files = {"LICENSE", "NOTICE", "COMMERCIAL.md"}
    for path in directory.rglob("*"):
        if path.is_symlink():
            raise ValueError("Supplemental notice sources must not be symlinks")
        if path.is_file():
            files.add(path.relative_to(root).as_posix())
    return files


def check_licences(metadata, project, files):
    if metadata.get("License-Expression") != project["license"]:
        raise ValueError("Package licence expression differs from pyproject.toml")
    if set(metadata.get_all("License-File", [])) != files:
        raise ValueError("Package licence notice declarations differ from the source")


def check_source_notices(source, prefix, root, files):
    for relative in files | {"scripts/check-third-party-notices.py"}:
        path = root / relative
        if path.is_symlink():
            raise ValueError("Notice sources must not be symlinks")
        try:
            member = source.getmember(f"{prefix}/{relative}")
            if (
                not member.isfile()
                or member.size != path.stat().st_size
                or source.extractfile(member).read() != path.read_bytes()
            ):
                raise ValueError(f"Source notice or checker differs: {relative}")
        except (KeyError, AttributeError) as exc:
            raise ValueError(f"Source notice or checker missing: {relative}") from exc


def check_distributions(directory: Path) -> None:
    wheels = list(directory.glob("*.whl"))
    sources = list(directory.glob("*.tar.gz"))
    if len(wheels) != 1 or len(sources) != 1:
        raise ValueError("Expected one wheel and one source archive in dist/")
    root = Path(__file__).resolve().parents[1]
    project = tomllib.loads((root / "pyproject.toml").read_text())["project"]
    licence_files = licence_paths(root)
    with zipfile.ZipFile(wheels[0]) as wheel:
        metadata_path = next(
            n for n in wheel.namelist() if n.endswith(".dist-info/METADATA")
        )
        metadata = BytesParser().parsebytes(wheel.read(metadata_path))
        check_licences(metadata, project, licence_files)
        prefix = metadata_path.rsplit("/", 1)[0] + "/licenses/"
        for name in licence_files:
            path = prefix + name
            if (
                path not in wheel.namelist()
                or wheel.read(path) != (root / name).read_bytes()
            ):
                raise ValueError(f"Wheel licence notice missing or stale: {name}")
        check_identity(metadata, project, "Wheel")
        entrypoints = next(
            n for n in wheel.namelist() if n.endswith(".dist-info/entry_points.txt")
        )
        if "tays = type_as_you_speak.cli:main" not in wheel.read(entrypoints).decode():
            raise ValueError("Wheel is missing the tays entry point")
        if "type_as_you_speak/gui.py" not in wheel.namelist():
            raise ValueError("Wheel is missing the settings window")
        # The desktop add-ons ship as package data (#633): `tays setup`
        # installs them from the wheel, so a wheel without them silently
        # loses the feature on every pipx/distro install.
        for addon in (
            "type_as_you_speak/data/applet/metadata.json",
            "type_as_you_speak/data/applet/contents/ui/main.qml",
            "type_as_you_speak/data/gnome-extension/metadata.json",
            "type_as_you_speak/data/gnome-extension/extension.js",
        ):
            if addon not in wheel.namelist():
                raise ValueError(f"Wheel is missing the add-on data: {addon}")
    required = {
        "install.sh",
        "scripts/install-source.py",
        "uv.lock",
        "config/default.toml",
        "packaging/aur/PKGBUILD.in",
        "packaging/fedora/type-as-you-speak.spec",
        "packaging/deb/build-deb.sh",
        "data/type-as-you-speak.desktop",
        "data/type-as-you-speak.metainfo.xml",
        "data/icons/type-as-you-speak-512.png",
        # The RPM and AUR builds stage the shell completions from the sdist
        # (issue #531).
        "completions/tays.bash",
        "completions/_tays",
        "scripts/audit.py",
        "packaging/build-ydotool.sh",
        "packaging/containers/debian.Dockerfile",
    }
    with tarfile.open(sources[0]) as source:
        names = {name.split("/", 1)[1] for name in source.getnames() if "/" in name}
        prefix = f"tays-{project['version']}"
        try:
            metadata = BytesParser().parsebytes(
                source.extractfile(f"{prefix}/PKG-INFO").read()
            )
            source_project = tomllib.loads(
                source.extractfile(f"{prefix}/pyproject.toml").read().decode()
            )["project"]
        except (KeyError, AttributeError) as error:
            raise ValueError("Source identity metadata missing") from error
        check_identity(metadata, project, "Source metadata")
        check_identity(
            {
                "Name": source_project.get("name"),
                "Version": source_project.get("version"),
            },
            project,
            "Source project",
        )
        check_licences(metadata, project, licence_files)
        if source_project.get("license") != project["license"]:
            raise ValueError("Source project licence differs from the checkout")
        check_source_notices(source, prefix, root, licence_files)
    if missing := required - names:
        raise ValueError(f"Source archive is missing: {', '.join(sorted(missing))}")


def _native_package_name(root: Path) -> str:
    """The OS package name, read from the packaging sources that define it.

    It deliberately does not track the Python distribution name (#327):
    renaming the deb/rpm packages would orphan every installed package on
    upgrade, so the release inventory carries the native name while the
    wheel and sdist carry the distribution name. Both packaging sources
    must agree."""

    def field(path: Path, name: str) -> str:
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.startswith(f"{name}:"):
                return line.split(":", 1)[1].strip()
        raise ValueError(f"{path} declares no {name}:")

    names = {
        field(root / "packaging/deb/control", "Package"),
        field(root / "packaging/fedora/type-as-you-speak.spec", "Name"),
    }
    if len(names) != 1:
        raise ValueError(f"Native package names disagree: {sorted(names)}")
    return names.pop()


def check_release_assets(directory: Path) -> None:
    root = Path(__file__).resolve().parents[1]
    project = tomllib.loads((root / "pyproject.toml").read_text())["project"]
    version = project["version"]
    # Release inventory policy: update alongside .github/workflows/packages.yml.
    # The deb/rpm assets carry the native package name, not the
    # distribution name (#327 renamed the distribution only).
    name = _native_package_name(root)
    debian = ("debian12", "debian13", "ubuntu24.04", "ubuntu26.04")
    fedora = (45,)
    debs = [f"{name}_{version}_{distro}_amd64.deb" for distro in debian]
    rpms = {
        f"{name}-{version}-1.fc{distro}.{arch}.rpm": (
            name,
            version,
            f"1.fc{distro}",
            arch,
        )
        for distro in fedora
        for arch in ("src", "x86_64")
    }
    expected = {
        *debs,
        *rpms,
        f"tays-{version}-py3-none-any.whl",
        f"tays-{version}.tar.gz",
        # The one-step installer is attached to every release (issue #270).
        "install.sh",
        *(f"{distro}-dependencies.cdx.json" for distro in debian),
        *(f"fedora{distro}-dependencies.cdx.json" for distro in fedora),
    }
    actual = {path.name for path in directory.iterdir()}
    if actual != expected or any(
        path.is_symlink() or not path.is_file() for path in directory.iterdir()
    ):
        raise ValueError(
            f"Release inventory mismatch: missing={sorted(expected - actual)}, unexpected={sorted(actual - expected)}"
        )
    check_distributions(directory)
    for filename in debs:
        metadata = BytesParser().parsebytes(
            subprocess.check_output(
                ["dpkg-deb", "--field", str(directory / filename)],
                timeout=15,
            )
        )
        if (
            metadata.get("Package"),
            metadata.get("Version"),
            metadata.get("Architecture"),
        ) != (name, version, "amd64"):
            raise ValueError(f"Debian metadata mismatch: {filename}")
    for filename, wanted in rpms.items():
        metadata = (
            subprocess.check_output(
                [
                    "rpm",
                    "--query",
                    "--package",
                    "--queryformat",
                    "%{NAME}\t%{VERSION}\t%{RELEASE}\t%|SOURCEPACKAGE?{src}:{%{ARCH}}|\n",
                    str(directory / filename),
                ],
                text=True,
                timeout=15,
            )
            .strip()
            .split("\t")
        )
        if tuple(metadata) != wanted:
            raise ValueError(f"RPM metadata mismatch: {filename}")


def check_installed_wheel(directory: Path) -> None:
    """Exercise the exact wheel in a clean venv, with no source imports or downloads."""
    root = Path(__file__).resolve().parents[1]
    version = tomllib.loads((root / "pyproject.toml").read_text())["project"]["version"]
    wheel = next(directory.glob("*.whl")).resolve()
    with tempfile.TemporaryDirectory(prefix="tays-wheel-") as temporary:
        venv.EnvBuilder(with_pip=True).create(temporary)
        python = Path(temporary) / (
            "Scripts/python.exe" if os.name == "nt" else "bin/python"
        )
        subprocess.run(
            [
                str(python),
                "-I",
                "-m",
                "pip",
                "--isolated",
                "install",
                "--disable-pip-version-check",
                "--no-index",
                "--no-deps",
                str(wheel),
            ],
            check=True,
            capture_output=True,
            env={**os.environ, "PIP_CONFIG_FILE": os.devnull},
            timeout=60,
        )
        reported = subprocess.check_output(
            [str(python), "-I", "-m", "type_as_you_speak", "--version"],
            cwd=temporary,
            text=True,
            timeout=15,
        ).strip()
        if reported != f"tays Dictation {version}":
            raise ValueError("Installed wheel identity differs from release metadata")
        subprocess.run(
            [str(python), "-I", "-m", "type_as_you_speak", "--help"],
            cwd=temporary,
            check=True,
            stdout=subprocess.DEVNULL,
            timeout=15,
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--release-assets",
        action="store_true",
        help="Require the complete Linux/Python release inventory and native headers",
    )
    parser.add_argument("directory", type=Path, nargs="?", default=Path("dist"))
    args = parser.parse_args()
    if args.release_assets:
        check_release_assets(args.directory)
    else:
        check_distributions(args.directory)
    check_installed_wheel(args.directory)
    print("Distribution metadata and installed wheel verified")
