"""Exercise the private faster-whisper build offline with a synthetic wheel."""

import hashlib
import importlib.util
from pathlib import Path
import runpy
from zipfile import ZipFile

import pytest
from wheel.wheelfile import WheelFile

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"


@pytest.fixture
def builder():
    spec = importlib.util.spec_from_file_location(
        "native_whisper", SCRIPTS / "native-whisper.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_native_build_preserves_assets_and_pins_rebuilt_wheel(tmp_path, builder):
    upstream = tmp_path / f"{builder.NAME}-py3-none-any.whl"
    info = f"{builder.NAME}.dist-info"
    helper = b"def pad_or_trim(array):\n    return array\n"
    with WheelFile(upstream, "w") as wheel:
        wheel.writestr("faster_whisper/audio.py", b"import av\n" + helper)
        wheel.writestr("faster_whisper/assets/test.onnx", b"fixture")
        wheel.writestr(f"{info}/LICENSE", b"original notice")
        wheel.writestr(
            f"{info}/WHEEL",
            b"Wheel-Version: 1.0\nRoot-Is-Purelib: true\nTag: py3-none-any\n",
        )
        wheel.writestr(
            f"{info}/METADATA",
            f"Metadata-Version: 2.1\nName: faster-whisper\nVersion: {builder.VERSION}\n"
            "Requires-Dist: av>=11\nRequires-Dist: tokenizers\n",
        )
    builder.SHA256 = hashlib.sha256(upstream.read_bytes()).hexdigest()
    pins = tmp_path / "requirements.txt"
    pins.write_text(
        f"faster-whisper=={builder.VERSION} --hash=sha256:{builder.SHA256}\n"
    )
    builder.prepare(tmp_path)

    (result,) = tmp_path.glob("*.whl")
    assert result.name == f"{builder.NAME}-1tays-py3-none-any.whl"
    digest = hashlib.sha256(result.read_bytes()).hexdigest()
    assert (
        pins.read_text()
        == f"faster-whisper=={builder.VERSION} --hash=sha256:{digest}\n"
    )
    with ZipFile(result) as wheel:
        assert wheel.read(f"{info}/LICENSE") == b"original notice"
        assert wheel.read("faster_whisper/assets/test.onnx") == b"fixture"
        audio = wheel.read("faster_whisper/audio.py")
        assert b"from type_as_you_speak.file_audio import decode_audio" in audio
        assert audio.endswith(helper)
        metadata = wheel.read(f"{info}/METADATA")
        assert b"Requires-Dist: av" not in metadata
        assert b"Requires-Dist: numpy" in metadata
        assert b"Requires-Dist: tokenizers" in metadata


def test_unreviewed_wheel_is_never_unpacked(tmp_path, builder):
    upstream = tmp_path / f"{builder.NAME}-py3-none-any.whl"
    upstream.write_bytes(b"unreviewed")
    with pytest.raises(ValueError, match="Review the faster-whisper wheel"):
        builder.prepare(tmp_path)


@pytest.mark.parametrize("name", ["av.libs", "libavcodec.so.62", "libx265-test.so.217"])
def test_smoke_rejects_private_libraries_without_package_metadata(tmp_path, name):
    (tmp_path / name).touch()
    with pytest.raises(ValueError, match="Unexpected bundled media library"):
        runpy.run_path(str(SCRIPTS / "check-native-audio.py"))["check"](tmp_path)
