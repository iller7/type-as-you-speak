"""Prepare a private faster-whisper wheel for the Linux DEB and RPM builds."""

import argparse
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile

# Review the downstream change on each upgrade. pip has already verified the
# upstream wheel against uv.lock. This also pins the exact input to the patch.
VERSION = "1.2.1"
SHA256 = "79a66ad50688c0b794dd501dc340a736992a6342f7f95e5811be60b5224a26a7"
NAME = f"faster_whisper-{VERSION}"
BUILD = "1tays"


def wheel(*args):
    env = os.environ.copy()
    # Default to the timestamp of audio.py in the reviewed upstream wheel.
    env.setdefault("SOURCE_DATE_EPOCH", "1761910532")
    subprocess.run([sys.executable, "-m", "wheel", *args], check=True, env=env)


def prepare(directory: Path) -> None:
    original = directory / f"{NAME}-py3-none-any.whl"
    if hashlib.sha256(original.read_bytes()).hexdigest() != SHA256:
        raise ValueError("Review the faster-whisper wheel before adapting its decoder")
    if list(directory.glob("av-*.whl")):
        raise ValueError("Native wheelhouse must not contain PyAV")
    requirements = directory / "requirements.txt"
    pins = requirements.read_text()
    if pins.count(SHA256) != 1:
        raise ValueError("Expected exactly one reviewed faster-whisper hash")

    with tempfile.TemporaryDirectory() as temp:
        wheel("unpack", "--dest", temp, original)
        root = Path(temp) / NAME
        audio = root / "faster_whisper/audio.py"
        # Only the file decoder uses PyAV. Preserve the upstream array helper.
        _, marker, tail = audio.read_text().partition("def pad_or_trim(")
        metadata = root / f"{NAME}.dist-info/METADATA"
        content = metadata.read_text()
        dependency = "Requires-Dist: av>=11\n"
        if not marker or content.count(dependency) != 1:
            raise ValueError("Unexpected faster-whisper audio API or dependencies")
        audio.write_text(
            '"""Private Linux build using the application’s system FFmpeg decoder."""\n'
            "import numpy as np\n"
            "from type_as_you_speak.file_audio import decode_audio\n\n\n"
            + marker
            + tail
        )
        metadata.write_text(content.replace(dependency, "Requires-Dist: numpy\n"))
        wheel("pack", "--build-number", BUILD, "--dest-dir", directory, root)

    # Keep hash enforcement enabled during the offline install. Never publish
    # this downstream build on a Python index or edit the upstream lock.
    rebuilt = directory / f"{NAME}-{BUILD}-py3-none-any.whl"
    digest = hashlib.sha256(rebuilt.read_bytes()).hexdigest()
    requirements.write_text(pins.replace(SHA256, digest))
    original.unlink()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    prepare(parser.parse_args().directory)
