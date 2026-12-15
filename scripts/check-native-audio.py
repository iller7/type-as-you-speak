"""Verify the installed Linux file decoder without audio hardware or model downloads."""

import io
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import wave

import numpy as np


def check(root: Path) -> None:
    for path in root.rglob("*"):
        if path.name in {"av", "av.libs"} or (
            path.name.startswith(
                ("libavcodec", "libavformat", "libavutil", "libx264", "libx265")
            )
            and ".so" in path.name
        ):
            raise ValueError(f"Unexpected bundled media library: {path.name}")

    from faster_whisper import decode_audio
    from type_as_you_speak.file_audio import decode_audio as native_decode

    if decode_audio is not native_decode or "av" in sys.modules:
        raise ValueError("Expected the system FFmpeg decoder without PyAV")

    data = io.BytesIO()
    samples = np.tile(np.array([[1000, -2000], [-3000, 4000]], dtype="<i2"), (512, 1))
    with wave.open(data, "wb") as wav:
        wav.setparams((2, 2, 16000, 0, "NONE", ""))
        wav.writeframes(samples.tobytes())
    data.seek(0)
    left, right = decode_audio(data, split_stereo=True)
    np.testing.assert_array_equal(left, samples[:, 0] / 32768.0)
    np.testing.assert_array_equal(right, samples[:, 1] / 32768.0)
    with TemporaryDirectory() as directory:
        path = Path(directory) / "fixture.wav"
        path.write_bytes(data.getvalue())
        mono = decode_audio(path, sampling_rate=8000)
    if mono.dtype != np.float32 or mono.shape != (512,):
        raise ValueError("Unexpected mono resampling result")
    print("Verified native system FFmpeg decoding without bundled PyAV or video codecs")


if __name__ == "__main__":
    check(Path("/opt/type-as-you-speak/pydeps"))
