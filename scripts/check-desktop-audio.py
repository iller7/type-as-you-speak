# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""Exercise volume recovery and live FFmpeg capture on two private virtual outputs."""

import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

FIRST = "tays_first"
SECOND = "tays_second"


def pactl(*args):
    subprocess.run(["pactl", *args], check=True, timeout=4)


def check_recovery(root):
    from type_as_you_speak import system

    pactl("set-default-sink", FIRST)
    pactl("set-sink-volume", FIRST, "80%")
    pactl("set-sink-volume", SECOND, "30%")
    system._duck_on(os.getpid())
    if system._sink_volume_pct(FIRST) != 5:
        raise RuntimeError("Output did not fade to 5%")
    pactl("set-default-sink", SECOND)
    server = os.environ["PULSE_SERVER"]
    try:
        os.environ["PULSE_SERVER"] = f"unix:{root}/unavailable"
        system._duck_off()
        if system._read_duck_state() is None:
            raise RuntimeError("Lost recovery state during disconnection")
    finally:
        os.environ["PULSE_SERVER"] = server
    system._duck_off()
    if (system._sink_volume_pct(FIRST), system._sink_volume_pct(SECOND)) != (80, 30):
        raise RuntimeError("Volume did not follow the original output")
    if system._duck_state_file().exists():
        raise RuntimeError("Recovery file remained after a successful restore")
    pactl("set-sink-mute", SECOND, "1")
    system._duck_on(os.getpid())
    system._duck_off()
    if not system._sink_muted(SECOND):
        raise RuntimeError("A previously muted output was unmuted")
    print("PASS output switch, disconnect, retry and existing mute")


def check_capture():
    import numpy as np
    from type_as_you_speak import audio, runtime

    reader = audio.AudioReader()
    try:
        initial = reader.read_chunk(timeout_s=8)
        if initial is None or np.max(np.abs(initial)) > 0.001:
            raise RuntimeError("Expected silence from the private monitor")
        tone = 16000 * np.sin(2 * np.pi * 440 * np.arange(2 * runtime.SR) / runtime.SR)
        subprocess.run(
            [
                "paplay",
                "--raw",
                "--format=s16le",
                "--channels=1",
                f"--rate={runtime.SR}",
                f"--device={FIRST}",
            ],
            input=tone.astype("<i2").tobytes(),
            timeout=10,
            check=True,
        )
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            chunk = reader.read_chunk(timeout_s=2)
            if chunk is None:
                raise RuntimeError("Live capture stalled")
            if (
                chunk.nbytes != runtime.CHUNK_BYTES
                or chunk.dtype != np.float32
                or chunk.flags.writeable
                or not np.isfinite(chunk).all()
            ):
                raise RuntimeError("Invalid live audio chunk")
            if np.max(np.abs(chunk)) > 0.01:
                break
        else:
            raise RuntimeError("Synthetic tone did not reach FFmpeg")
    finally:
        reader.close()
    if (
        reader._proc.returncode is None
        or reader._thread.is_alive()
        or not reader._fh.closed
        or reader._drain_exit.startswith("read error")
    ):
        raise RuntimeError("Capture failed to shut down cleanly")
    print("PASS strict offline FFmpeg capture, synthetic onset and shutdown")


def main(root):
    if sys.platform != "linux" or os.getuid() == 0:
        raise RuntimeError("Run as an unprivileged Linux user")
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
    # Never discover a desktop server, physical source, user settings or WAV override.
    os.environ.clear()
    os.environ.update(
        HOME=str(root),
        PATH="/usr/bin:/bin",
        LC_ALL="C.UTF-8",
        XDG_RUNTIME_DIR=str(root),
        PULSE_RUNTIME_PATH=str(root),
        PULSE_SERVER=f"unix:{root}/native",
        DICTATE_INPUT=f"{FIRST}.monitor",
        DICTATE_DUCK_VOLUME_PCT="5",
        DICTATE_DUCK_RAMP_MS="0",
    )
    (root / ".config/pulse").mkdir(parents=True)
    (root / ".config/pulse/client.conf").write_text("autospawn = no\n")
    # -n skips default.pa, including its hardware discovery modules.
    server = subprocess.Popen(
        [
            "pulseaudio",
            "-n",
            "--daemonize=no",
            "--use-pid-file=no",
            "--exit-idle-time=-1",
            f"--load=module-native-protocol-unix socket={root}/native",
            f"--load=module-null-sink sink_name={FIRST} rate=16000 channels=1",
            f"--load=module-null-sink sink_name={SECOND} rate=16000 channels=1",
        ],
        stdin=subprocess.DEVNULL,
    )
    try:
        from type_as_you_speak import offline

        offline.enforce()
        for _ in range(50):
            if server.poll() is not None:
                raise RuntimeError("Private sound server exited")
            if (root / "native").exists():
                break
            time.sleep(0.1)
        else:
            raise RuntimeError("Private sound server did not start")
        check_recovery(root)
        check_capture()
    finally:
        server.terminate()
        try:
            server.wait(timeout=3)
        except subprocess.TimeoutExpired:
            server.kill()
            server.wait(timeout=3)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="tays-audio-", dir="/tmp") as directory:
        main(Path(directory))
