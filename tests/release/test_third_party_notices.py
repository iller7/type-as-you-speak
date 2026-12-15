import importlib.util
import json
import hashlib
from pathlib import Path

import pytest


def checker():
    path = Path(__file__).resolve().parents[2] / "scripts/check-third-party-notices.py"
    spec = importlib.util.spec_from_file_location("third_party_notices", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def notices(tmp_path):
    root = tmp_path / "notices"
    root.mkdir()
    content = b"Synthetic upstream notice\n"
    (root / "LICENSE.txt").write_bytes(content)
    manifest = {
        "schema_version": 1,
        "components": [
            {
                "packages": {"example-library": "1.2.3"},
                "source": {
                    "repository": "https://github.com/example/library",
                    "commit": "a" * 40,
                    "tag": "v1.2.3",
                },
                "files": [
                    {
                        "path": "LICENSE.txt",
                        "source_path": "LICENSE",
                        "sha256": hashlib.sha256(content).hexdigest(),
                    }
                ],
            }
        ],
    }
    (root / "manifest.json").write_text(json.dumps(manifest))
    return root


def lock(tmp_path, version="1.2.3", name="example-library"):
    path = tmp_path / "uv.lock"
    path.write_text(f'[[package]]\nname = "{name}"\nversion = "{version}"\n')
    return path


def installed(root, name="example_library", version="1.2.3", directory=None):
    metadata = root / (directory or f"{name}-{version}.dist-info")
    metadata.mkdir(parents=True)
    (metadata / "METADATA").write_text(
        f"Metadata-Version: 2.1\nName: {name}\nVersion: {version}\n"
    )


def test_project_manifest_covers_bundled_notices_and_silero_model():
    directory = checker().DEFAULT_NOTICES
    components = json.loads((directory / "manifest.json").read_text())["components"]
    paths = {entry["path"] for c in components for entry in c["files"]}
    assert paths == {
        path.relative_to(directory).as_posix()
        for path in directory.glob("*/*.txt")
        if path.name != "README.pyav.txt"
    }
    assert {name for c in components for name in c["packages"]} == {
        "ctranslate2",
        "pyside6-essentials",
        "shiboken6",
        "av",
        "faster-whisper",
    }
    silero = next(c for c in components if "faster-whisper" in c["packages"])
    assert silero["asset"]["path"] == "faster_whisper/assets/silero_vad_v6.onnx"


def test_locked_versions_and_exact_notice_bytes_are_verified(notices, tmp_path):
    assert (
        checker().main(["--notices", str(notices), "--lock", str(lock(tmp_path))]) == 0
    )


def test_installed_check_uses_only_target_metadata_without_importing_code(
    notices, tmp_path
):
    target = tmp_path / "site-packages"
    installed(target)
    installed(target, name="unrelated", version="9.0")
    (target / "example_library.py").write_text(
        'raise AssertionError("must not import")'
    )
    assert checker().main(["--notices", str(notices), "--installed", str(target)]) == 0


@pytest.mark.parametrize(
    "version,name", [("1.2.4", "example-library"), ("1.2.3", "other")]
)
def test_dependency_changes_require_notice_review(notices, tmp_path, version, name):
    with pytest.raises(SystemExit, match="2"):
        checker().main(
            ["--notices", str(notices), "--lock", str(lock(tmp_path, version, name))]
        )


def test_installed_version_drift_is_rejected(notices, tmp_path):
    target = tmp_path / "site-packages"
    installed(target, version="1.2.4")
    with pytest.raises(SystemExit, match="2"):
        checker().main(["--notices", str(notices), "--installed", str(target)])


def test_duplicate_installed_metadata_cannot_hide_a_stale_version(notices, tmp_path):
    target = tmp_path / "site-packages"
    installed(target)
    installed(target, version="1.2.4")
    with pytest.raises(SystemExit, match="2"):
        checker().main(["--notices", str(notices), "--installed", str(target)])


@pytest.mark.parametrize("missing", [False, True], ids=["corrupt", "missing"])
def test_missing_or_corrupted_notice_fails(notices, tmp_path, missing):
    path = notices / "LICENSE.txt"
    if missing:
        path.unlink()
    else:
        path.write_text("Changed notice")
    with pytest.raises(SystemExit, match="2"):
        checker().main(["--notices", str(notices), "--lock", str(lock(tmp_path))])


@pytest.mark.parametrize("escape", ["../outside.txt", "symlink.txt", "/outside.txt"])
def test_notice_paths_cannot_escape_the_shipped_directory(notices, tmp_path, escape):
    outside = tmp_path / "outside.txt"
    outside.write_text("Synthetic upstream notice\n")
    (notices / "symlink.txt").symlink_to(outside)
    manifest = json.loads((notices / "manifest.json").read_text())
    manifest["components"][0]["files"][0]["path"] = escape
    (notices / "manifest.json").write_text(json.dumps(manifest))
    with pytest.raises(SystemExit, match="2"):
        checker().main(["--notices", str(notices), "--lock", str(lock(tmp_path))])


def test_empty_notice_manifest_cannot_pass(notices, tmp_path):
    (notices / "manifest.json").write_text('{"schema_version": 1, "components": []}')
    with pytest.raises(SystemExit, match="2"):
        checker().main(["--notices", str(notices), "--lock", str(lock(tmp_path))])


def test_mutable_source_reference_is_rejected(notices, tmp_path):
    manifest = json.loads((notices / "manifest.json").read_text())
    manifest["components"][0]["source"]["commit"] = "master"
    (notices / "manifest.json").write_text(json.dumps(manifest))
    with pytest.raises(SystemExit, match="2"):
        checker().main(["--notices", str(notices), "--lock", str(lock(tmp_path))])


def test_package_version_cannot_keep_the_previous_release_tag(notices, tmp_path):
    manifest = json.loads((notices / "manifest.json").read_text())
    manifest["components"][0]["source"]["tag"] = "v1.2.2"
    (notices / "manifest.json").write_text(json.dumps(manifest))
    with pytest.raises(SystemExit, match="2"):
        checker().main(["--notices", str(notices), "--lock", str(lock(tmp_path))])


def vendored_v2(tmp_path):
    root = tmp_path / "v2notices"
    root.mkdir()
    content = b"Synthetic codec notice (GPL-2.0)\n"
    (root / "codec-COPYING.txt").write_bytes(content)
    manifest = {
        "schema_version": 2,
        "components": [
            {
                "kind": "vendored",
                "packages": {"host-library": "2.0.0"},
                "source": {
                    "repository": "https://github.com/example/codec",
                    "commit": "b" * 40,
                    "tag": "master",
                },
                "files": [
                    {
                        "path": "codec-COPYING.txt",
                        "source_path": "COPYING",
                        "sha256": hashlib.sha256(content).hexdigest(),
                    }
                ],
            }
        ],
    }
    (root / "manifest.json").write_text(json.dumps(manifest))
    return root


def test_vendored_tag_is_independent_but_host_version_must_match(tmp_path):
    notices = vendored_v2(tmp_path)
    check = checker().main
    args = ["--notices", str(notices), "--lock"]
    assert check(args + [str(lock(tmp_path, "2.0.0", "host-library"))]) == 0
    with pytest.raises(SystemExit, match="2"):
        check(args + [str(lock(tmp_path, "2.1.0", "host-library"))])


def test_split_host_versions_require_exact_lock_and_one_installed_version(tmp_path):
    notices = vendored_v2(tmp_path)
    path = notices / "manifest.json"
    manifest = json.loads(path.read_text())
    manifest["schema_version"] = 3
    manifest["components"][0]["packages"]["host-library"] = ["1.9.0", "2.0.0"]
    path.write_text(json.dumps(manifest))
    args = ["--notices", str(notices)]
    check = checker().main
    locked = lock(tmp_path, "1.9.0", "host-library")
    with pytest.raises(SystemExit, match="2"):
        check(args + ["--lock", str(locked)])
    with locked.open("a") as stream:
        stream.write('[[package]]\nname = "host-library"\nversion = "2.0.0"\n')
    assert check(args + ["--lock", str(locked)]) == 0
    for version in ("1.9.0", "2.0.0", "2.1.0"):
        target = tmp_path / version
        installed(target, "host-library", version)
        if version == "2.1.0":
            with pytest.raises(SystemExit, match="2"):
                check(args + ["--installed", str(target)])
        else:
            assert check(args + ["--installed", str(target)]) == 0


def test_changed_bundled_model_requires_review_even_with_same_host_version(tmp_path):
    notices = vendored_v2(tmp_path)
    path = notices / "manifest.json"
    manifest = json.loads(path.read_text())
    manifest["schema_version"] = 3
    manifest["components"][0]["asset"] = {
        "path": "model.onnx",
        "sha256": hashlib.sha256(b"fixture").hexdigest(),
    }
    path.write_text(json.dumps(manifest))
    installed(tmp_path, "host-library", "2.0.0")
    args = ["--notices", str(notices), "--installed", str(tmp_path)]
    model = tmp_path / "model.onnx"
    model.write_bytes(b"fixture")
    assert checker().main(args) == 0
    model.write_bytes(b"changed")
    with pytest.raises(SystemExit, match="2"):
        checker().main(args)


def test_vendored_host_absent_requires_review(tmp_path):
    notices = vendored_v2(tmp_path)
    path = tmp_path / "uv.lock"
    path.write_text('[[package]]\nname = "unrelated"\nversion = "9.0"\n')
    with pytest.raises(SystemExit, match="2"):
        checker().main(["--notices", str(notices), "--lock", str(path)])


def test_vendored_kind_is_rejected_under_schema_version_1(tmp_path):
    notices = vendored_v2(tmp_path)
    manifest = json.loads((notices / "manifest.json").read_text())
    manifest["schema_version"] = 1
    (notices / "manifest.json").write_text(json.dumps(manifest))
    path = tmp_path / "uv.lock"
    path.write_text('[[package]]\nname = "host-library"\nversion = "2.0.0"\n')
    with pytest.raises(SystemExit, match="2"):
        checker().main(["--notices", str(notices), "--lock", str(path)])


def test_native_notice_check_rejects_pyav_even_at_a_reviewed_version(notices, tmp_path):
    installed(tmp_path)
    installed(tmp_path, name="av", version="19.0.2")
    with pytest.raises(SystemExit, match="2"):
        checker().main(["--notices", str(notices), "--installed", str(tmp_path)])
