# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""Output: type text into the focused window (ydotool with a clipboard
fallback), restore output volume, fire the ready/done desktop
notifications, and — for review mode (#459) — the best-effort focus
capture/reactivation the review surface needs."""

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

    if runtime.REVIEW_MODE:
        # Review mode (#459): the promise is different — nothing is typed
        # during the session; the words are held for review.
        _notify(
            "Listening…",
            "Speak now — your words are held for review; press the key again to stop.",
        )
    else:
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


# ---- review-mode focus helpers (#459) ----------------------------------------
# Best-effort window query/control on X11 via xdotool — an optional tool,
# picked the same way as the clipboard tool above (no new hard dependency).
# On Wayland the compositor owns stacking and focus and no generic query or
# control exists, so these return None/False and the review surface degrades
# honestly to the clipboard. The session captures the focused window at its
# end (that is the window the review text belongs to); the id is a number,
# never content, and is not logged.

_FOCUS_TIMEOUT_S = 2


def _on_x11() -> bool:
    """True for a plain X11 session. Mirrors _clipboard_args: WAYLAND_DISPLAY
    wins (under XWayland focus control is still the compositor's), then
    DISPLAY."""
    return bool(os.environ.get("DISPLAY")) and not os.environ.get("WAYLAND_DISPLAY")


def capture_focused_window() -> str | None:
    """Best-effort id of the window that has focus right now.

    None means reactivation is not possible (Wayland, or X11 without
    xdotool) and the caller must degrade to the clipboard."""
    if not _on_x11() or not shutil.which("xdotool"):
        return None
    try:
        proc = subprocess.run(
            ["xdotool", "getactivewindow"],
            capture_output=True,
            text=True,
            timeout=_FOCUS_TIMEOUT_S,
        )
        return proc.stdout.strip() or None
    except (OSError, subprocess.SubprocessError):
        return None


def reactivate_window(winid: str) -> bool:
    """Give focus back to `winid` (X11 best-effort via xdotool). False when
    reactivation is not available or failed — the caller degrades to the
    clipboard rather than typing into an unknown focused window.

    The exit status is what tells a gone window from a reactivated one:
    xdotool fails on a window id the server no longer knows. One limit is
    inherent to the tool and stays best-effort: an id *reused* by another
    live window still activates successfully — nothing can tell them
    apart."""
    if not winid or not _on_x11():
        return False
    try:
        proc = subprocess.run(
            ["xdotool", "windowactivate", winid],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=_FOCUS_TIMEOUT_S,
        )
        return proc.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False
