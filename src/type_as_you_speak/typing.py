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


def collapse_ws(text):
    """Collapse whitespace runs to single spaces and strip trailing space —
    the exact transform the keystroke path applies before injection. A
    LEADING space is preserved: commit() prepends one to separate this chunk
    from whatever was already typed. (" ".join(text.split()) would strip it
    and glue the chunks together — the 2026-11-22 "missing spaces" bug.)
    Replace-at-end (#468) records the typed span through this same function,
    so the expected span is byte-exact what the field received."""
    return re.sub(r"\s+", " ", text).rstrip()


def _inject(args, text=None, timeout=30):
    """Run a ydotool command (optionally feeding `text` on stdin). True on
    success; the failure log carries the exception type only — never the
    text (the logging contract: counts, never content)."""
    try:
        subprocess.run(
            args,
            input=text.encode() if text is not None else None,
            timeout=timeout,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=True,
        )
        return True
    except Exception as e:
        runtime._log(f"ydotool failed: {type(e).__name__}")
        return False


def type_exact(text):
    """Type `text` verbatim for the replace-at-end path (#468): no whitespace
    collapse, no paren-only refusal and — above all — NO clipboard fallback.
    Text that lands on the clipboard instead of the field is catastrophic
    after the replace path deleted the span. Empty text is one Backspace
    (KEY_BACKSPACE press+release): the gesture that deletes the AT-SPI
    selection the replace path just landed. Returns True on injection."""
    if os.environ.get("DICTATE_DRY_RUN") == "1":
        runtime._log(f"dry-run exact type: {len(text)} chars")
        return True
    runtime_dir = os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
    os.environ.setdefault("YDOTOOL_SOCKET", f"{runtime_dir}/.ydotool_socket")
    if not text:
        return _inject(["ydotool", "key", "14:1", "14:0"])
    delay = str(runtime.TYPE_MS)
    # Typing the whole final transcript can legitimately run for minutes (a
    # long session at the default pacing); scale the timeout with the text
    # and keep a generous floor. A kill mid-type leaves a partial field —
    # the replace path's post-verify catches that (D4).
    timeout = max(30.0, 4 * len(text) * runtime.TYPE_MS / 1000)
    return _inject(
        [
            "ydotool",
            "type",
            "--key-delay",
            delay,
            "--key-hold",
            delay,
            "--file=-",
            "--escape=0",
        ],
        text,
        timeout=timeout,
    )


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
        # The collapse preserves a leading space (see collapse_ws).
        text = collapse_ws(text)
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
