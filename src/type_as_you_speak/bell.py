"""One-shot session bell (#117).

An audible cue at the two moments tays changes the system audio state:
"ready" (a go-chime when dictation is live) and "done" (a chime when the
output volume is restored after a session). Played with paplay as a
one-shot, non-blocking, failure-swallowed call: a bell must never break a
session, and a missing player or file is a logged no-op.
"""
from __future__ import annotations

import subprocess
from pathlib import Path

_BUNDLED = Path(__file__).parent / "chimes"
_FILES = {"ready": "ready.wav", "done": "done.wav"}


def bundled(kind: str) -> Path:
    """The bundled chime file for `kind` ('ready' or 'done')."""
    return _BUNDLED / _FILES[kind]


def play(path, log=None) -> bool:
    """Start one-shot playback of a chime file.

    Never raises. Returns True if playback started. `log` (if given)
    receives one line either way — the bell outcome, not any audio content.
    """
    log = log or (lambda _msg: None)
    try:
        file = str(Path(path))
        if not Path(file).is_file():
            log(f"bell skipped: {file} not found")
            return False
        subprocess.Popen(["paplay", file],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        log(f"bell: playing {file}")
        return True
    except Exception as e:
        log(f"bell: playback failed ({type(e).__name__})")
        return False
