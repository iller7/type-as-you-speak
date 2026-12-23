# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""Detached clipboard-restore helper (#429).

Launched by ``typing.schedule_clipboard_restore()`` at session end as a
short-lived child — ``python -m type_as_you_speak._cliprestore <delay>``
— because the restore must fire a timeout AFTER the session process has
exited, and the session must not linger (its live.pid flock would block
the next start). The helper waits out the delay, then — and only if the
clipboard still holds the text the dictation placed there — puts the
user's previous clipboard back.

Protocol (stdin, written by the parent before it exits):
    8-byte big-endian length + snapshot bytes
    8-byte big-endian length + dictated-text bytes
The snapshot travels on the pipe, never in argv, the environment or a
file (privacy contract: clipboard content never touches arguments or
logs). The helper is silent by design — its stdout/stderr are
/dev/null, and a failed restore leaves the machine exactly as the old
behaviour would have: the dictation text stays on the clipboard.
"""

import struct
import subprocess
import sys
import time

from . import typing as _typing


def read_payload(stream):
    """(snapshot, last) from the parent's length-prefixed stdin payload.
    Raises ValueError on a truncated payload — the caller treats any read
    failure as "nothing to restore"."""

    def _length():
        raw = stream.read(8)
        if len(raw) != 8:
            raise ValueError("truncated length prefix")
        return struct.unpack(">Q", raw)[0]

    def _body(n):
        raw = b""
        while len(raw) < n:
            chunk = stream.read(n - len(raw))
            if not chunk:
                raise ValueError("truncated payload")
            raw += chunk
        return raw

    snapshot = _body(_length())
    last = _body(_length())
    return snapshot, last


def restore(snapshot, last):
    """Put the snapshot back — but only while the clipboard still holds
    `last`, the text the dictation placed there (the unchanged-guard):
    anything the user (or another app) copied in the meantime wins, and
    the clipboard is left alone. Returns whether the restore happened."""
    try:
        current = subprocess.run(
            _typing._clipboard_read_args(),
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=5,
            check=True,
        ).stdout
    except Exception:
        return False  # clipboard unreadable: leave whatever is there alone
    if current != last:
        return False  # the clipboard changed since the dictation: guard fails
    try:
        subprocess.run(
            _typing._clipboard_args(),
            input=snapshot,
            timeout=10,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=True,
        )
        return True
    except Exception:
        return False


def main(argv=None, stdin=None):
    """The ``python -m`` entry point. Malformed launches (bad delay,
    truncated payload) never touch the clipboard."""
    argv = sys.argv[1:] if argv is None else argv
    stream = sys.stdin.buffer if stdin is None else stdin
    try:
        delay = float(argv[0])
    except (IndexError, ValueError):
        return 0
    try:
        snapshot, last = read_payload(stream)
    except Exception:
        return 0
    try:
        time.sleep(delay)
    except Exception:
        pass
    restore(snapshot, last)
    return 0


if __name__ == "__main__":
    sys.exit(main())
