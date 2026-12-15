#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""Exercise installed typing against a private Unix socket, never an input device."""

import os
from pathlib import Path
import shutil
import socket
import struct
import tempfile
import threading

from type_as_you_speak import input_tools, runtime, system
from type_as_you_speak.typing import make_type


def main():
    client = shutil.which("ydotool")
    if client is None:
        raise SystemExit("Input helper missing")
    event = struct.Struct("@llHHi")  # Linux input_event: timeval, type, code, value.
    received = []
    stopped = threading.Event()
    with tempfile.TemporaryDirectory(prefix="tays-input-") as directory:
        root = Path(directory)
        # A user fallback must not shadow the launcher's selected package client.
        user_bin = root / "home" / ".local" / "bin"
        user_bin.mkdir(parents=True)
        competitor = user_bin / "ydotool"
        competitor.write_text("#!/bin/sh\nexit 1\n")
        competitor.chmod(0o700)
        os.environ["HOME"] = str(root / "home")
        system._ensure_path()
        selected = shutil.which("ydotool")
        if selected is None or Path(selected).resolve() != Path(client).resolve():
            raise RuntimeError("PATH restoration shadowed the installed input helper")
        (root / "ydotool").symlink_to(Path(client).resolve())
        # Only the selected client is available: fallback cannot touch a clipboard.
        os.environ["PATH"] = directory
        os.environ["YDOTOOL_SOCKET"] = str(root / "socket")
        os.environ.pop("DICTATE_DRY_RUN", None)
        runtime.TYPE_MS = 0
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as server:
            server.bind(os.environ["YDOTOOL_SOCKET"])
            if not input_tools.client_supported() or not input_tools.daemon_reachable():
                raise RuntimeError("Setup did not recognise the installed input helper")
            server.settimeout(0.1)

            def receive():
                while not stopped.is_set():
                    try:
                        received.append(server.recv(4096))
                    except socket.timeout:
                        continue

            receiver = threading.Thread(target=receive, daemon=True)
            receiver.start()
            try:
                # Cross the client's 128-byte read boundary; \n stays two characters.
                if not make_type()(r" a\nb" * 30):
                    raise RuntimeError("Installed input helper failed")
            finally:
                stopped.set()
                receiver.join(timeout=2)
            # Drain queued events after the client exits, without a timing sleep.
            server.setblocking(False)
            while True:
                try:
                    received.append(server.recv(4096))
                except BlockingIOError:
                    break
        key_downs = []
        for packet in received:
            for _, _, kind, code, value in event.iter_unpack(packet):
                if kind == 1 and value == 1:
                    key_downs.append(code)
        if key_downs != [57, 30, 43, 49, 48] * 30:
            raise RuntimeError("Installed input helper changed literal text")
    print(
        "Installed input helper: PATH priority and literal stdin verified; no input devices used"
    )


if __name__ == "__main__":
    main()
