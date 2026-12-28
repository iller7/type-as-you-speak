import importlib.util
import json
import re
import subprocess
import tomllib
import shutil
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[2]
PROJECT_VERSION = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"][
    "version"
]


def release_module():
    path = ROOT / "scripts" / "check-release.py"
    assert path.exists(), "Release metadata needs a shared validator"
    spec = importlib.util.spec_from_file_location("release_check", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_release_please_extra_files_exist():
    """Every extra-files carrier must exist at the path release-please is
    told to bump. #634 moved applet/ and gnome-extension/ under
    src/type_as_you_speak/data/ without updating the config, so the
    0.13.0 release PR silently skipped both carriers and only failed in
    check-release.py. A stale path must fail here, on master, instead."""
    config = json.loads((ROOT / "release-please-config.json").read_text())
    entries = config["packages"]["."]["extra-files"]
    assert entries, "release-please must carry the version carriers"
    for entry in entries:
        assert (ROOT / entry["path"]).is_file(), (
            f"release-please extra-files path does not exist: {entry['path']}"
        )


def test_every_marker_carrier_is_declared_in_release_please_config():
    """Every tracked file carrying an ``x-release-please-*`` version marker
    must be declared in the release-please config's extra-files.

    The python strategy derives ``__init__.py`` paths from the pyproject
    project name (name and its ``-``→``_`` form, repo root and ``src/``),
    so the bump of ``src/type_as_you_speak/__init__.py`` only worked while
    the project name was ``type-as-you-speak``. The ``tays`` rename broke
    that name-to-module mapping and the 0.14.0 release PR silently stopped
    bumping the carrier (#760). A bump must never rely on that side
    effect: an undeclared marker looks like a carrier but is not bumped
    deterministically, so every marker file has to be declared."""
    config = json.loads((ROOT / "release-please-config.json").read_text())
    declared = {entry["path"] for entry in config["packages"]["."]["extra-files"]}
    marker = re.compile(rb"x-release-please-")
    tracked = subprocess.run(
        ["git", "ls-files", "-z"],
        cwd=ROOT,
        capture_output=True,
        check=True,
    ).stdout.split(b"\0")
    self_path = Path(__file__).resolve().relative_to(ROOT).as_posix()
    missing = []
    for raw in tracked:
        if not raw:
            continue
        relative = raw.decode()
        if relative == self_path:
            continue  # this test mentions the markers; it is not a carrier
        try:
            if not marker.search((ROOT / relative).read_bytes()):
                continue
        except OSError:
            continue
        if relative not in declared:
            missing.append(relative)
    assert not missing, (
        "version-marker files are not declared in release-please extra-files "
        "(the release PR will not bump them deterministically): " + ", ".join(missing)
    )


def test_repository_versions_agree():
    assert release_module().check_versions(ROOT) == PROJECT_VERSION


def test_wrong_tag_is_rejected():
    with pytest.raises(ValueError, match="tag"):
        release_module().check_versions(ROOT, f"v{PROJECT_VERSION}.invalid")


def test_packaging_version_drift_is_rejected(tmp_path):
    for name in [
        "pyproject.toml",
        "uv.lock",
        "src",
        "packaging",
        "data",
        "CHANGELOG.md",
    ]:
        source = ROOT / name
        target = tmp_path / name
        if source.is_dir():
            shutil.copytree(
                source, target, ignore=shutil.ignore_patterns("__pycache__")
            )
        else:
            shutil.copy(source, target)
    spec = tmp_path / "packaging/fedora/type-as-you-speak.spec"
    spec.write_text(
        re.sub(
            r"^Version:\s+\S+",
            f"Version: {PROJECT_VERSION}.invalid",
            spec.read_text(),
            flags=re.M,
        )
    )
    with pytest.raises(ValueError, match="Fedora"):
        release_module().check_versions(tmp_path)


def test_release_does_not_require_a_handwritten_changelog(monkeypatch):
    original = Path.read_text

    def read_text(path, *args, **kwargs):
        if path.name == "CHANGELOG.md":
            return "# Changelog\n\nSee the automatically generated GitHub releases.\n"
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", read_text)
    assert release_module().check_versions(ROOT) == PROJECT_VERSION


def test_flatpak_cannot_build_a_legacy_release(monkeypatch):
    import json

    original = Path.read_text

    def read_text(path, *args, **kwargs):
        text = original(path, *args, **kwargs)
        if path.name == "io.github.iller7.TypeAsYouSpeak.json":
            manifest = json.loads(text)
            manifest["modules"][-1]["sources"] = [
                {"type": "git", "url": "https://example.invalid/app", "tag": "v0.0.0"}
            ]
            return json.dumps(manifest)
        return text

    monkeypatch.setattr(Path, "read_text", read_text)
    with pytest.raises(ValueError, match="Flatpak.*current checkout"):
        release_module().check_versions(ROOT)


def test_root_lock_version_drift_is_rejected(monkeypatch):
    original = Path.read_text

    def read_text(path, *args, **kwargs):
        if path.name == "uv.lock":
            return (
                '[[package]]\nname = "type-as-you-speak"\n'
                f'version = "{PROJECT_VERSION}.invalid"\n'
                'source = { editable = "." }\n'
            )
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", read_text)
    with pytest.raises(ValueError, match="uv.lock"):
        release_module().check_versions(ROOT)


def minimal_aur_tree(tmp_path, dependencies, depends):
    """A minimal checkout for the AUR depends guard: pyproject + recipe."""
    (tmp_path / "packaging" / "aur").mkdir(parents=True)
    (tmp_path / "pyproject.toml").write_text(
        "[project]\n"
        'name = "type-as-you-speak"\n'
        'version = "0.0.0"\n'
        "dependencies = [\n" + "".join(f'  "{dep}",\n' for dep in dependencies) + "]\n"
    )
    (tmp_path / "packaging" / "aur" / "PKGBUILD.in").write_text(
        "pkgver=0.0.0\n"
        "depends=(\n" + "".join(f'  "{entry}"\n' for entry in depends) + ")\n"
    )
    return tmp_path


def test_aur_depends_cover_runtime_dependencies():
    assert release_module().check_aur_dependencies(ROOT) is None


def test_new_runtime_dependency_without_aur_entry_is_rejected(tmp_path):
    root = minimal_aur_tree(
        tmp_path,
        ["ctranslate2>=4.0,<5", "speech-utils>=1"],
        ["python-ctranslate2"],
    )
    with pytest.raises(ValueError, match="speech-utils"):
        release_module().check_aur_dependencies(root)


def test_mapped_aur_package_missing_from_depends_is_rejected(tmp_path):
    root = minimal_aur_tree(tmp_path, ["numpy>=2.3,<3"], ["python"])
    with pytest.raises(ValueError, match="python-numpy"):
        release_module().check_aur_dependencies(root)


def test_documented_exemption_skips_the_dependency(tmp_path, monkeypatch):
    module = release_module()
    monkeypatch.setitem(module.AUR_DEPENDENCY_EXEMPTIONS, "speech-utils", "tested")
    root = minimal_aur_tree(tmp_path, ["speech-utils>=1"], [])
    assert module.check_aur_dependencies(root) is None


def test_metainfo_has_a_default_screenshot_backed_by_a_repo_asset():
    """Issue #433: software centres show no imagery without a
    <screenshots> entry. The default screenshot must point at an asset
    that actually ships in the repo, so the entry cannot go stale."""
    tree = ET.parse(ROOT / "data/type-as-you-speak.metainfo.xml")
    shots = tree.getroot().findall("screenshots/screenshot")
    assert shots, "metainfo has no <screenshots> entry"
    defaults = [shot for shot in shots if shot.get("type") == "default"]
    assert defaults, "no screenshot marked type=default"
    image = defaults[0].findtext("image")
    assert image and image.startswith("https://"), image
    assert (ROOT / "docs/assets" / Path(image).name).is_file(), (
        f"screenshot image {image} has no file under docs/assets"
    )
    assert defaults[0].findtext("caption"), "default screenshot needs a caption"


def test_every_metainfo_screenshot_backed_by_a_repo_asset():
    """Issue #433: software centres prefer 2-3 screenshots, and every entry
    (not only the default) must point at an asset that actually ships in the
    repo, so none of them can go stale."""
    tree = ET.parse(ROOT / "data/type-as-you-speak.metainfo.xml")
    shots = tree.getroot().findall("screenshots/screenshot")
    assert len(shots) >= 2, "issue #433 prefers 2-3 screenshots"
    for shot in shots:
        image = shot.findtext("image")
        assert image and image.startswith("https://"), image
        assert (ROOT / "docs/assets" / Path(image).name).is_file(), (
            f"screenshot image {image} has no file under docs/assets"
        )
        assert shot.findtext("caption"), "every screenshot needs a caption"


def test_readme_shows_a_demo_of_the_monitor_window():
    """Issue #433: the README must carry a short demo (GIF) of the monitor
    window — toggle, speak, text appearing — not only the static settings
    screenshot."""
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "](docs/assets/dictation-demo.gif)" in readme


def test_readme_shows_the_settings_window():
    """Issue #433: the README carries no image at all; it must show the
    settings window from the same repo asset the metainfo uses."""
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "](docs/assets/settings-window.png)" in readme


@pytest.mark.parametrize("problem", ["wrong link", "missing link", "old description"])
def test_rejects_stale_appstream_notes(tmp_path, problem):
    source = ROOT / "data/type-as-you-speak.metainfo.xml"
    tree = ET.parse(source)
    current = tree.find("releases/release")
    if problem == "old description":
        ET.SubElement(current, "description").text = "Old release"
    elif problem == "missing link":
        current.remove(current.find("url"))
    else:
        current.find("url").text = "https://example.invalid/releases/tag/v0.0.1"
    path = tmp_path / source.name
    tree.write(path)
    with pytest.raises(ValueError, match="AppStream"):
        release_module().check_appstream(path, PROJECT_VERSION)
