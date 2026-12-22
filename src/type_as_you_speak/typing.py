# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""Output: type text into the focused window (ydotool with a clipboard
fallback), restore output volume, fire the ready/done desktop
notifications."""

import os
import re
import shutil
import subprocess

from . import runtime


def _clipboard_args():
    """Command to place text on the system clipboard, chosen per desktop.

    Wayland -> `wl-copy` (wl-clipboard); X11 -> `xclip -selection clipboard`.
    If neither display env var is set (e.g. launched by a trimmed agent), pick
    whichever clipboard tool is actually installed."""
    if os.environ.get("WAYLAND_DISPLAY"):
        return ["wl-copy"]
    if os.environ.get("DISPLAY"):
        return ["xclip", "-selection", "clipboard"]
    if shutil.which("xclip"):
        return ["xclip", "-selection", "clipboard"]
    return ["wl-copy"]


def make_type():
    # DICTATE_DRY_RUN=1: run the whole pipeline (VAD, transcribe, commit,
    # hallucination filter) but log character counts instead of injecting
    # keystrokes — handy for testing without a display/mic or touching windows.
    dry = os.environ.get("DICTATE_DRY_RUN") == "1"
    if not dry:
        runtime_dir = os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
        os.environ.setdefault("YDOTOOL_SOCKET", f"{runtime_dir}/.ydotool_socket")

    def _run(args, text):
        if dry:
            runtime._log(f"dry-run type: {len(text)} chars")
            return "typed"
        try:
            subprocess.run(
                args,
                input=text.encode(),
                timeout=30,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=True,
            )
            return "typed"
        except Exception as e:
            runtime._log(f"ydotool failed: {type(e).__name__}")
            return False

    # Result contract (#418): "typed" = keystrokes injected (or a dry run),
    # "copied" = delivered via the clipboard fallback, False = nothing
    # delivered. Truthiness is preserved — but callers must not report
    # "copied" as typed: the text sits on the clipboard, not in the focused
    # window.
    def _type(text, delay):
        # Collapse whitespace runs to single spaces — but PRESERVE a leading
        # space: commit() prepends one to separate this chunk from whatever
        # was already typed. (" ".join(text.split()) would strip it and glue
        # the chunks together — the 2026-11-22 "missing spaces" bug.)
        text = re.sub(r"\s+", " ", text).rstrip()
        core = text.lstrip()
        if not core or re.fullmatch(r"\(.*\)", core):
            return False
        # Keep speech off argv and prevent backslashes from becoming key escapes.
        if (
            _run(
                [
                    "ydotool",
                    "type",
                    "--key-delay",
                    str(delay),
                    "--key-hold",
                    str(delay),
                    "--file=-",
                    "--escape=0",
                ],
                text,
            )
            == "typed"
        ):
            return "typed"
        try:
            subprocess.run(
                _clipboard_args(),
                input=text.encode(),
                timeout=10,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=True,
            )
            runtime._log("copied to clipboard instead")
            return "copied"
        except Exception as e2:
            runtime._log(f"clipboard fallback failed: {type(e2).__name__}")
            return False

    def type_text(text):
        return _type(text, runtime.TYPE_MS)

    return type_text


def notify_ready():
    from .cli import _notify

    _notify(
        "Listening…",
        "Speak now — it types as you talk; press the key again to stop.",
    )


def notify_done():
    try:
        subprocess.run(
            [
                "notify-send",
                "-a",
                "type-as-you-speak",
                "-i",
                "audio-microphone",
                "Dictation",
                "Dictation finished.",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=5,
        )
    except Exception:
        pass
