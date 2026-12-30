# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""Speech readback (#441): the optional spoken confirmation of dictation.

The session STASHES the last delivered segment (``set_pending``); the
lifecycle FIRES it (``fire``) once the session process is done — after the
pid is removed and the output duck is fully restored, so the readback never
fights the duck and only plays at the user's normal volume. The split is
deliberate (design decision in #441): the duck restore runs in cmd_start's
finally, and a child spawned inside the session would race its ramp.

The route is the desktop's already-present speech-dispatcher stack, via
``spd-say`` in pipe mode (``spd-say -e``): the text rides the child's
STDIN only — never argv, never environment, never a file, never logs (the
session log carries char counts only, the existing contract). Pipe mode has
been documented since the Debian 11 era and is present in the current
release. Two guards complete the contract:

- SSIP injection: pipe mode interprets a line starting with ``!-!`` as a
  raw daemon command. Dictated segments are always a single line (text.norm
  collapses every whitespace run), so the only vector is a segment that
  literally begins with that marker — it is neutralised with a leading
  space before it rides the pipe.
- Strict offline (#441, the deliberate deviation from the text hook): the
  hook runs arbitrary user code and is refused under strict mode. The
  readback runs a fixed local toolchain — under strict mode the inherited
  seccomp guard denies the child's network sockets (EPERM) while local
  AF_UNIX speech-dispatcher IPC stays, so network synthesis is structurally
  impossible. The child inherits the session environment as-is: it is a
  fixed system binary that must integrate with the user's configured audio
  stack; the privacy boundary here is the stdin-only text channel, not env
  minimisation. Dictated text never rides in the environment.

Graceful degradation: a machine without ``spd-say`` simply does not speak
(the config warning names the key), and a dry run never spawns anything —
the same no-side-effects convention as ducking and notifications."""

import shutil
import subprocess
from typing import IO, cast

from . import engines, runtime, session_log, system

_pending: str | None = None


def set_pending(text: str) -> None:
    """Stash the last delivered segment for readback. Gated on the config
    key (runtime.SPEECH_READBACK): off means nothing is ever stored. The
    session only stores — firing belongs to the lifecycle, after the duck
    is restored."""
    global _pending
    if not runtime.SPEECH_READBACK:
        return
    _pending = text


def fire() -> None:
    """Spawn the detached ``spd-say`` pipe-mode child with the stashed
    text and consume the stash. Fire-and-forget: the session process never
    lingers on synthesis (the clipboard-restore helper's shape, #429).
    Called once per session by cmd_start, after the duck restore, and only
    on the delivered (exit 0) path. Never raises: every failure is logged
    as an exception type or a count — never the text."""
    global _pending
    text, _pending = _pending, None
    if text is None:
        return
    if system._dry():
        session_log.log("readback skipped (dry run)")
        return
    exe = shutil.which("spd-say")
    if exe is None:
        # No speech stack on this machine: readback simply does not sound.
        session_log.log("readback skipped: spd-say not found")
        return
    payload = text
    if payload.startswith("!-!"):
        # A leading "!-!" line would be read as a raw SSIP daemon command;
        # a leading space neutralises the marker without changing what the
        # listener hears.
        payload = " " + payload
    try:
        child = subprocess.Popen(
            [exe, "-e"],
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            text=True,
            start_new_session=True,
        )
    except Exception as e:
        session_log.log(f"readback launch failed: {engines.crash_fingerprint(e)}")
        return
    try:
        # stdin=PIPE guarantees the pipe; typeshed still types Popen.stdin
        # as IO[str] | None (it cannot narrow on the PIPE argument).
        stdin = cast(IO[str], child.stdin)
        stdin.write(payload + "\n")
        stdin.close()
    except Exception as e:
        session_log.log(f"readback handoff failed: {engines.crash_fingerprint(e)}")
        return
    session_log.log(f"readback handed off ({len(text)} chars)")
