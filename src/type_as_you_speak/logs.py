# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""``tays logs``: read the bounded session log without hunting for it (#439).

The session log (``live.log`` in the XDG state dir) is the diagnostic record
of session lifecycles, engine fallbacks and crash fingerprints. It is private
by construction: engines classify failures through ``error_detail`` and
``crash_fingerprint`` (engines.py), so no raw backend text, speech or
hotwords ever reach it. This command only reads and prints what the log
already holds — it adds no new exposure, and it never writes: a missing log
is reported, not created.

The command works with the session stopped or running. ``--follow`` streams
appended lines like ``tail -f`` and degrades gracefully: a log that does not
exist yet is waited for, the bounded log's reset at a session start resumes
the stream from the beginning, and Ctrl-C ends the stream through main()'s
interrupt handling like every other blocking command.
"""

import argparse
import sys
import time
from pathlib import Path

from . import system

# The one-shot tail window; --lines overrides it.
DEFAULT_TAIL_LINES = 20
# Follow-mode poll interval: short enough to feel live, long enough to stay
# idle-cheap while no session is writing.
_FOLLOW_POLL_S = 0.25


def _positive_lines(text: str) -> int:
    """The argparse type for --lines: a positive line count."""
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"lines must be a number, got {text!r}")
    if value < 1:
        raise argparse.ArgumentTypeError("lines must be at least 1")
    return value


def _read_log(path: Path) -> bytes | None:
    """The log's current bytes, or None when it cannot be read (missing or
    unreadable). Decoding belongs to the callers: a line torn by a live
    session's write is replaced rather than raised on."""
    try:
        return path.read_bytes()
    except OSError:
        return None


def _tail_lines(data: bytes, count: int) -> list[str]:
    return data.decode("utf-8", errors="replace").splitlines()[-count:]


def cmd_logs(args) -> int:
    """``tays logs [--follow] [--lines N]`` — the bounded session log,
    first-class. Read-only and privacy-preserving: the log carries no raw
    backend text, speech or hotwords by construction, so printing it verbatim
    adds no exposure (issue #439)."""
    count = getattr(args, "lines", DEFAULT_TAIL_LINES)
    path = system._session_log()
    if getattr(args, "follow", False):
        return _follow_log(path, count)
    data = _read_log(path)
    if data is None:
        if path.exists():
            print(
                f"type-as-you-speak: cannot read the session log at {path}",
                file=sys.stderr,
            )
        else:
            print(
                "type-as-you-speak: no session log yet - run 'tays start' or "
                "'tays toggle' first",
                file=sys.stderr,
            )
        return 1
    for line in _tail_lines(data, count):
        print(line)
    return 0


def _follow_log(path: Path, count: int) -> int:
    """Stream the log like ``tail -F``: the tail window first, then every
    complete line the session appends, until interrupted. Graceful
    degradation (#439): a log that does not exist yet is waited for; the
    bounded log's reset (a new session truncating an over-large log) resumes
    the stream from the beginning; a replaced file restarts it. Ctrl-C
    propagates to main()'s handler."""
    data = _read_log(path)
    if data is None:
        if path.exists():
            print(
                f"type-as-you-speak: cannot read the session log at {path}",
                file=sys.stderr,
            )
            return 1
        data = b""  # No log yet: the loop waits for it to appear.
    for line in _tail_lines(data, count):
        print(line)
    sys.stdout.flush()
    # Resume streaming from the exact end of what was shown: the window read
    # and the offset come from one snapshot, so no line is printed twice or
    # skipped between the tail window and the stream.
    size = len(data)
    handle = None
    inode: int | None = None
    pending = b""
    waiting = False
    try:
        while True:
            try:
                stat = path.stat()
            except OSError:
                stat = None
            if stat is None:
                # Gone (or not created yet): drop the handle and wait.
                if handle is not None:
                    handle.close()
                    handle = None
                    inode = None
                    size = 0
                    pending = b""
                if not waiting:
                    print(
                        "type-as-you-speak: waiting for the session log to appear…",
                        file=sys.stderr,
                    )
                    waiting = True
                time.sleep(_FOLLOW_POLL_S)
                continue
            waiting = False
            if handle is None or stat.st_ino != inode:
                # First open, or the log was replaced underneath. An old
                # handle means replacement: restart from the beginning. The
                # clamp keeps a truncation racing the first open from
                # stranding the read position past EOF.
                if handle is not None:
                    handle.close()
                    size = 0
                    pending = b""
                size = min(size, stat.st_size)
                try:
                    handle = open(path, "rb")
                    handle.seek(size)
                except OSError:
                    handle = None
                    inode = None
                    pending = b""
                    time.sleep(_FOLLOW_POLL_S)
                    continue
                inode = stat.st_ino
            elif stat.st_size < size:
                # Truncated underneath us — the bounded log's reset at a new
                # session start: resume from the beginning.
                print(
                    "type-as-you-speak: the session log was truncated - "
                    "resuming from the start",
                    file=sys.stderr,
                )
                handle.seek(0)
                size = 0
                pending = b""
            if stat.st_size > size:
                chunk = handle.read(stat.st_size - size)
                size += len(chunk)
                if chunk:
                    # Hold the tail of an incomplete line back until its
                    # newline lands, so a torn write is never printed twice
                    # or half-shown.
                    parts = (pending + chunk).split(b"\n")
                    pending = parts.pop()
                    for line in parts:
                        print(line.decode("utf-8", errors="replace"))
                    sys.stdout.flush()
            time.sleep(_FOLLOW_POLL_S)
    finally:
        if handle is not None:
            handle.close()
