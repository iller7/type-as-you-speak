"""Private native file decoder. No model, desktop, network or microphone."""

import io
import subprocess
import wave

import numpy as np
import pytest

from type_as_you_speak import file_audio


def test_input_cannot_be_interpreted_as_a_url_or_option(tmp_path, monkeypatch):
    monkeypatch.setenv("FFREPORT", "file=private-report")
    path = tmp_path / "-private.wav"
    path.write_bytes(b"fixture")

    def run(args, **options):
        assert args[0] == "/usr/bin/ffmpeg"
        assert args[args.index("-protocol_whitelist") + 1] == "pipe"
        assert args[args.index("-i") + 1] == "pipe:0"
        assert "private" not in str(args)
        assert options["stdin"].read() == b"fixture"
        assert "FFREPORT" not in options["env"]
        assert options["stderr"] == subprocess.DEVNULL
        return subprocess.CompletedProcess(args, 0, b"\0\x40\0\xc0")

    monkeypatch.setattr(subprocess, "run", run)
    left, right = file_audio.decode_audio(path, split_stereo=True)
    np.testing.assert_array_equal(left, [0.5])
    np.testing.assert_array_equal(right, [-0.5])


def test_file_like_input_remains_open_and_decode_errors_are_private(monkeypatch):
    source = io.BytesIO(b"private fixture")

    def fail(args, **options):
        assert options["input"] == source.getvalue()
        return subprocess.CompletedProcess(args, 1, b"partial")

    monkeypatch.setattr(subprocess, "run", fail)
    with pytest.raises(ValueError, match="^Could not decode local audio$"):
        file_audio.decode_audio(source)
    assert not source.closed


def test_path_and_timeout_errors_do_not_retain_private_data(tmp_path, monkeypatch):
    def timeout(args, **options):
        raise subprocess.TimeoutExpired(args, 300, output=b"partial audio")

    monkeypatch.setattr(subprocess, "run", timeout)
    for source in (tmp_path / "private.wav", io.BytesIO(b"private audio")):
        with pytest.raises(ValueError, match="^Could not decode local audio$") as exc:
            file_audio.decode_audio(source)
        assert exc.value.__context__ is None


def test_decode_pcm_with_system_ffmpeg(monkeypatch):
    import shutil

    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        pytest.skip("FFmpeg is required in native package checks")
    monkeypatch.setattr(file_audio, "FFMPEG", ffmpeg)
    data = io.BytesIO()
    samples = np.array([-32768, -1024, 0, 4096, 32767] * 100, dtype="<i2")
    with wave.open(data, "wb") as wav:
        wav.setparams((1, 2, 16000, 0, "NONE", ""))
        wav.writeframes(samples.tobytes())
    data.seek(0)
    result = file_audio.decode_audio(data)
    assert result.dtype == np.float32
    np.testing.assert_array_equal(result, samples / 32768.0)
