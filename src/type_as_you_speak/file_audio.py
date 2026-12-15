# SPDX-License-Identifier: AGPL-3.0-only
"""Local file helper for the private Linux build of faster-whisper.

Live dictation already supplies NumPy samples and never goes through this helper.
"""

import os
import subprocess

import numpy as np

FFMPEG = "/usr/bin/ffmpeg"


def decode_audio(input_file, sampling_rate: int = 16000, split_stereo: bool = False):
    """Read a local audio path or binary stream into normalized float32 samples."""
    if not isinstance(sampling_rate, int) or sampling_rate <= 0:
        raise ValueError("Expected a positive sample rate")
    # Give the demuxer only a pipe. Neither the filename nor a nested playlist
    # can select an external URL. Keep FFmpeg reports and diagnostics private.
    command = [
        FFMPEG,
        "-nostdin",
        "-loglevel",
        "error",
        "-protocol_whitelist",
        "pipe",
        "-i",
        "pipe:0",
        "-map",
        "0:a:0",
        "-ac",
        "2" if split_stereo else "1",
        "-ar",
        str(sampling_rate),
        "-f",
        "s16le",
        "pipe:1",
    ]

    def decode(**source):
        return subprocess.run(
            command,
            **source,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env={k: v for k, v in os.environ.items() if k != "FFREPORT"},
            timeout=300,
        )

    try:
        if isinstance(input_file, (str, os.PathLike)):
            with open(input_file, "rb") as stream:
                result = decode(stdin=stream)
        else:
            result = decode(input=input_file.read())
    except (OSError, ValueError, subprocess.SubprocessError):
        # Do not attach a filename or a timeout's partial PCM to the error.
        result = None
    if result is None or result.returncode or not result.stdout:
        raise ValueError("Could not decode local audio")
    samples = np.frombuffer(result.stdout, dtype="<i2").astype(np.float32) / 32768.0
    if split_stereo:
        return samples[::2], samples[1::2]
    return samples
