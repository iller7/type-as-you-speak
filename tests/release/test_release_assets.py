"""Release gates read artifact headers, not just version-looking filenames."""

import importlib.util
import io
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import tomllib
import zipfile

import pytest

ROOT = Path(__file__).resolve().parents[2]
VERSION = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]


def checker():
    spec = importlib.util.spec_from_file_location(
        "release_dist", ROOT / "scripts/check-dist.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def python_artifacts(tmp_path_factory):
    directory = tmp_path_factory.mktemp("python-artifacts")
    subprocess.run(
        [sys.executable, "-m", "build", "--no-isolation", "--outdir", str(directory)],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
        timeout=120,
    )
    return directory


@pytest.fixture
def distributions(tmp_path, python_artifacts):
    for artifact in python_artifacts.iterdir():
        shutil.copy2(artifact, tmp_path / artifact.name)
    return tmp_path


def test_current_built_python_artifacts_are_valid(distributions):
    checker().check_distributions(distributions)


@pytest.mark.parametrize("changed", [False, True], ids=["missing", "changed"])
def test_wheel_must_retain_supplemental_notices(distributions, changed):
    archive = next(distributions.glob("*.whl"))
    with zipfile.ZipFile(archive) as wheel:
        contents = {name: wheel.read(name) for name in wheel.namelist()}
    target = next(name for name in contents if name.endswith("/silero-vad/LICENSE.txt"))
    if changed:
        contents[target] = b"Changed attribution"
    else:
        del contents[target]
    with zipfile.ZipFile(archive, "w") as wheel:
        for name, data in contents.items():
            wheel.writestr(name, data)
    with pytest.raises(ValueError, match="notice"):
        checker().check_distributions(distributions)


def test_source_archive_preserves_all_supplemental_notices(distributions):
    with tarfile.open(next(distributions.glob("*.tar.gz"))) as source:
        for path in (ROOT / "packaging/third-party-notices").rglob("*"):
            if path.is_file():
                member = f"tays-{VERSION}/{path.relative_to(ROOT)}"
                assert source.extractfile(member).read() == path.read_bytes()


@pytest.mark.parametrize("changed", [False, True], ids=["missing", "changed"])
@pytest.mark.parametrize(
    "target",
    [
        "NOTICE",
        "packaging/third-party-notices/manifest.json",
        "packaging/third-party-notices/ctranslate2/LICENSE.txt",
        "packaging/third-party-notices/qt-for-python/LGPL-3.0-only.txt",
        "scripts/check-third-party-notices.py",
    ],
)
def test_source_notices_and_checker_cannot_be_omitted_or_changed(
    distributions, target, changed
):
    archive = next(distributions.glob("*.tar.gz"))
    with tarfile.open(archive) as source:
        members = [
            (member, source.extractfile(member).read() if member.isfile() else None)
            for member in source.getmembers()
        ]
    with tarfile.open(archive, "w:gz") as source:
        for member, content in members:
            if member.name == f"tays-{VERSION}/{target}":
                if not changed:
                    continue
                content = b"Changed supplemental notice or checker\n"
                member.size = len(content)
            source.addfile(member, io.BytesIO(content) if content is not None else None)
    with pytest.raises(ValueError, match="notice"):
        checker().check_distributions(distributions)


@pytest.mark.parametrize("field,value", [("Name", "foreign-app"), ("Version", "0.0.1")])
def test_wheel_header_mismatch_is_rejected_despite_expected_filename(
    distributions, field, value
):
    wheel_path = next(distributions.glob("*.whl"))
    with zipfile.ZipFile(wheel_path) as wheel:
        contents = {name: wheel.read(name) for name in wheel.namelist()}
    metadata = next(name for name in contents if name.endswith(".dist-info/METADATA"))
    lines = contents[metadata].decode().splitlines()
    contents[metadata] = "\n".join(
        f"{field}: {value}" if line.startswith(field + ": ") else line for line in lines
    ).encode()
    with zipfile.ZipFile(wheel_path, "w") as wheel:
        for name, data in contents.items():
            wheel.writestr(name, data)
    with pytest.raises(ValueError, match="identity"):
        checker().check_distributions(distributions)


@pytest.mark.parametrize("target", ["PKG-INFO", "pyproject.toml"])
@pytest.mark.parametrize("field", ["identity", "licence"])
def test_source_header_or_project_mismatch_is_rejected(distributions, target, field):
    archive = next(distributions.glob("*.tar.gz"))
    with tarfile.open(archive) as source:
        members = [
            (member, source.extractfile(member).read() if member.isfile() else None)
            for member in source.getmembers()
        ]
    with tarfile.open(archive, "w:gz") as source:
        for member, content in members:
            if member.name == f"tays-{VERSION}/{target}":
                if field == "identity":
                    content = content.replace(VERSION.encode(), b"0.0.1", 1)
                else:
                    content = content.replace(b"AGPL-3.0-only", b"Invalid", 1)
                member.size = len(content)
            source.addfile(member, io.BytesIO(content) if content is not None else None)
    with pytest.raises(ValueError, match=field):
        checker().check_distributions(distributions)


@pytest.fixture(scope="module")
def native_artifacts(tmp_path_factory):
    if any(shutil.which(tool) is None for tool in ("dpkg-deb", "rpmbuild", "rpm")):
        pytest.skip("native fixture tools required; CI quality job requires all three")
    root = tmp_path_factory.mktemp("native-artifacts")
    control = root / "deb" / "DEBIAN"
    control.mkdir(parents=True)
    (control / "control").write_text(
        f"Package: type-as-you-speak\nVersion: {VERSION}\nArchitecture: amd64\n"
        "Maintainer: Test <test@example.invalid>\nDescription: Public test fixture\n"
    )
    subprocess.run(
        ["dpkg-deb", "--build", str(control.parent), str(root / "valid.deb")],
        check=True,
        capture_output=True,
        timeout=30,
    )
    for profile, fedora, version in (
        ("rpm45", 45, VERSION),
        ("wrong-version", 45, "0.0.1"),
        ("wrong-release", 44, VERSION),
    ):
        top = root / profile
        (top / "SOURCES").mkdir(parents=True)
        (top / "SOURCES" / "fixture.txt").write_text(
            "Public release-validation fixture\n"
        )
        spec = top / "fixture.spec"
        spec.write_text(f"""Name: type-as-you-speak
Version: {version}
Release: 1.fc{fedora}
Summary: Public test fixture
License: AGPL-3.0-only
Source0: fixture.txt
%description
Public test fixture, no executable payload or package scriptlets.
%prep
%build
%install
mkdir -p %{{buildroot}}/usr/share/doc/type-as-you-speak
cp %{{SOURCE0}} %{{buildroot}}/usr/share/doc/type-as-you-speak/
%files
/usr/share/doc/type-as-you-speak/fixture.txt
""")
        subprocess.run(
            [
                "rpmbuild",
                "-ba",
                "--target",
                "x86_64",
                "--define",
                f"_topdir {top}",
                "--define",
                "_build_id_links none",
                str(spec),
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=90,
        )
    return root


@pytest.fixture
def release_bundle(distributions, native_artifacts):
    for distro in ("debian12", "debian13", "ubuntu24.04", "ubuntu26.04"):
        shutil.copy2(
            native_artifacts / "valid.deb",
            distributions / f"type-as-you-speak_{VERSION}_{distro}_amd64.deb",
        )
    for artifact in (native_artifacts / "rpm45").rglob("*.rpm"):
        shutil.copy2(artifact, distributions / artifact.name)
    for distro in (
        "debian12",
        "debian13",
        "ubuntu24.04",
        "ubuntu26.04",
        "fedora45",
    ):
        (distributions / f"{distro}-dependencies.cdx.json").write_text(
            '{"bomFormat":"CycloneDX"}'
        )
    # The one-step installer is attached to every release too (issue #270).
    shutil.copy2(ROOT / "install.sh", distributions / "install.sh")
    return distributions


def test_complete_release_bundle_accepts_real_native_headers(release_bundle):
    checker().check_release_assets(release_bundle)


@pytest.mark.parametrize(
    "mode", ["missing", "extra", "renamed-version", "renamed-arch", "symlink"]
)
def test_release_inventory_rejects_incomplete_or_unexpected_assets(
    release_bundle, mode
):
    package = next(release_bundle.glob("*debian12*.deb"))
    if mode == "missing":
        package.unlink()
    elif mode == "extra":
        (release_bundle / "unreviewed.txt").write_text("public fixture")
    elif mode == "symlink":
        target = release_bundle.parent / (release_bundle.name + "-external.deb")
        package.rename(target)
        package.symlink_to(target)
    else:
        part = VERSION if mode == "renamed-version" else "amd64"
        package.rename(package.with_name(package.name.replace(part, "unexpected")))
    with pytest.raises(ValueError, match="inventory"):
        checker().check_release_assets(release_bundle)


@pytest.mark.parametrize(
    "kind",
    [
        "deb-name",
        "deb-version",
        "deb-arch",
        "rpm-release",
        "source-rpm-release",
        "rpm-version",
        "source-rpm-version",
        "source-rpm-kind",
    ],
)
def test_mislabelled_native_package_headers_are_rejected(
    release_bundle, native_artifacts, kind
):
    if kind.startswith("deb-"):
        target = next(release_bundle.glob("*debian12*.deb"))
        control = release_bundle / "changed" / "DEBIAN"
        control.mkdir(parents=True)
        name = "foreign-app" if kind == "deb-name" else "type-as-you-speak"
        version = "0.0.1" if kind == "deb-version" else VERSION
        arch = "arm64" if kind == "deb-arch" else "amd64"
        (control / "control").write_text(
            f"Package: {name}\nVersion: {version}\nArchitecture: {arch}\n"
            "Maintainer: Test <test@example.invalid>\nDescription: Public wrong-header fixture\n"
        )
        subprocess.run(
            ["dpkg-deb", "--build", str(control.parent), str(target)],
            check=True,
            capture_output=True,
            timeout=30,
        )
        shutil.rmtree(control.parent)
    else:
        source = kind.startswith("source-rpm")
        suffix = "src" if source else "x86_64"
        target = next(release_bundle.glob(f"*.fc45.{suffix}.rpm"))
        if kind.endswith("version"):
            wrong = next((native_artifacts / "wrong-version").rglob(f"*.{suffix}.rpm"))
        elif kind.endswith("kind"):
            wrong = next(release_bundle.glob("*.fc45.x86_64.rpm"))
        else:
            wrong = next((native_artifacts / "wrong-release").rglob(f"*.{suffix}.rpm"))
        shutil.copyfile(wrong, target)
    with pytest.raises(ValueError, match="metadata"):
        checker().check_release_assets(release_bundle)


def test_installed_wheel_runs_without_source_checkout(distributions):
    checker().check_installed_wheel(distributions)


def test_installed_wheel_rejects_wrong_runtime_version(distributions):
    path = next(distributions.glob("*.whl"))
    with zipfile.ZipFile(path) as wheel:
        contents = {name: wheel.read(name) for name in wheel.namelist()}
    # Dial the shipped init back to an older version while keeping its real
    # shape, so the CLI still starts and reports: the identity comparison,
    # not an ImportError, must be what rejects the wheel.
    init = contents["type_as_you_speak/__init__.py"]
    contents["type_as_you_speak/__init__.py"] = re.sub(
        rb'__version__ = "[^"]+"', b'__version__ = "0.0.1"', init, count=1
    )
    assert contents["type_as_you_speak/__init__.py"] != init, "version rewrite missed"
    with zipfile.ZipFile(path, "w") as wheel:
        for name, data in contents.items():
            wheel.writestr(name, data)
    with pytest.raises(ValueError, match="Installed wheel identity"):
        checker().check_installed_wheel(distributions)


@pytest.mark.parametrize("setting", ["environment", "config"])
def test_wheel_smoke_ignores_pip_target_settings(
    distributions, tmp_path, monkeypatch, setting
):
    outside = tmp_path / "outside-venv"
    if setting == "environment":
        monkeypatch.setenv("PIP_TARGET", str(outside))
    else:
        config = tmp_path / "pip.conf"
        config.write_text(f"[global]\ntarget = {outside}\n")
        monkeypatch.setenv("PIP_CONFIG_FILE", str(config))
    checker().check_installed_wheel(distributions)
    assert not outside.exists()


def test_release_cli_rejects_python_only_inventory(distributions):
    result = subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts/check-dist.py"),
            "--release-assets",
            str(distributions),
        ],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode != 0
    assert "inventory" in result.stderr


def test_installed_native_layout_can_execute_its_saved_autostart_command(
    tmp_path, python_artifacts
):
    import os
    import zipfile

    private = tmp_path / "opt/type-as-you-speak/pydeps"
    with zipfile.ZipFile(next(python_artifacts.glob("*.whl"))) as wheel:
        wheel.extractall(private)
    binary = tmp_path / "usr/bin"
    binary.mkdir(parents=True)
    interpreter = binary / "python3"
    interpreter.symlink_to(sys.executable)
    launcher = binary / "tays"
    template = (
        (ROOT / "packaging/deb/build-deb.sh")
        .read_text()
        .split('cat > "$STAGE/usr/bin/tays" <<EOF\n', 1)[1]
        .split("\nEOF", 1)[0]
    )
    template = template.replace(
        "#!/usr/bin/python${PYVER}", f"#!{sys.executable}"
    ).replace("/opt/type-as-you-speak/pydeps", str(private))
    launcher.write_text(template + "\n")
    launcher.chmod(0o755)
    environment = {**os.environ, "PYTHONPATH": str(private)}
    result = subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts/check-autostart.py"),
            "--python",
            str(interpreter),
        ],
        cwd=tmp_path,
        env=environment,
        capture_output=True,
        text=True,
        timeout=40,
    )
    assert result.returncode == 0, result.stderr
    assert "Installed autostart launcher and opt-out verified" in result.stdout


def test_the_shared_desktop_entry_opens_the_monitor_window():
    """Issue #269: the app menu entry launches the Monitor window. Starting
    dictation from the menu would type into whatever window holds focus; the
    tray icon already offers start/stop."""
    text = (ROOT / "data/type-as-you-speak.desktop").read_text(encoding="utf-8")
    assert "Exec=tays monitor" in text
    assert "Exec=tays toggle" not in text


def test_one_canonical_icon_set():
    """Icon standardisation: one canonical folder — the package's icons/
    holds the coral app icon, the grey/red status pair (the Qt tray reads
    them directly, install.sh --applet copies the status pair into the
    hicolor theme, and every route's menu entry uses the bare name), the
    engines' vendor marks (#750: the logo beside each engine name and in
    the Help panel's vendor block), the device options' marks (#1058: the
    GPU vendors' silhouettes; #1066: the generic Auto and CPU marks;
    #1068: the CPU option's vendor list — Intel beside AMD) and the About
    page's link badges
    (#910: one small mark per project and donation link). data/icons
    keeps only the pre-rendered packaging PNGs; the applet bundles no
    icons of its own."""
    icons = sorted(
        path.name for path in (ROOT / "src/type_as_you_speak/icons").glob("*.svg")
    )
    assert icons == [
        "device-auto.svg",
        "device-cpu.svg",
        "link-github.svg",
        "link-issues.svg",
        "link-kofi.svg",
        "link-sponsor.svg",
        "type-as-you-speak-active.svg",
        "type-as-you-speak-idle.svg",
        "type-as-you-speak.svg",
        "vendor-amd.svg",
        "vendor-cohere.svg",
        "vendor-ibm.svg",
        "vendor-intel.svg",
        "vendor-nvidia.svg",
        "vendor-openai.svg",
    ]
    assert not (ROOT / "data/icons/type-as-you-speak.svg").exists()
    assert not (ROOT / "src/type_as_you_speak/data/applet/contents/icons").exists()
