# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""Non-typing checks shared by the source installer and tays setup."""

import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile


def client_supported() -> bool:
    """ydotool connects before printing help. Ask for the type options without passing text or connecting a modern client to the desktop."""
    try:
        with (
            tempfile.TemporaryDirectory(prefix="tays-input-") as directory,
            socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as sink,
        ):
            path = str(Path(directory) / "socket")
            sink.bind(path)
            result = subprocess.run(
                ["ydotool", "type"],
                env={
                    **os.environ,
                    "YDOTOOL_SOCKET": path,
                    "XDG_RUNTIME_DIR": directory,
                },
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                timeout=3,
            )
    except (OSError, subprocess.TimeoutExpired):
        return False
    required = (b"--file=", b"--escape=", b"--key-delay=", b"--key-hold=")
    return result.returncode == 0 and all(flag in result.stdout for flag in required)


def daemon_reachable() -> bool:
    """Check the selected datagram socket without sending an input event."""
    runtime = os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
    path = os.environ.get("YDOTOOL_SOCKET", f"{runtime}/.ydotool_socket")
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as client:
            client.settimeout(1)
            client.connect(path)
    except OSError:
        return False
    return True


if __name__ == "__main__":
    checks = {"client": client_supported, "socket": daemon_reachable}
    if len(sys.argv) != 2 or sys.argv[1] not in checks:
        sys.exit("Expected client or socket")
    sys.exit(0 if checks[sys.argv[1]]() else 1)
