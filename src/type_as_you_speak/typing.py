# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""Output: type text into the focused window (ydotool with a clipboard
fallback), restore output volume, fire the ready/done desktop
notifications."""

import os
import re
import shutil
import struct
import subprocess
import sys
from collections.abc import Callable
from typing import IO, cast

from . import engines, runtime, session_log, system


def collapse_ws(text: str) -> str:
    """Collapse whitespace runs to single spaces and strip trailing space —
    the exact transform the keystroke path applies before injection. A
    LEADING space is preserved: commit() prepends one to separate this chunk
    from whatever was already typed. (" ".join(text.split()) would strip it
    and glue the chunks together — the 2026-11-22 "missing spaces" bug.)
    Replace-at-end (#468) records the typed span through this same function,
    so the expected span is byte-exact what the field received."""
    return re.sub(r"\s+", " ", text).rstrip()


def _inject(args: list[str], text: str | None = None, timeout: float = 30) -> bool:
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
        session_log.log(f"ydotool failed: {engines.crash_fingerprint(e)}")
        return False


def type_exact(text: str) -> bool:
    """Type `text` verbatim for the replace-at-end path (#468): no whitespace
    collapse, no paren-only refusal and — above all — NO clipboard fallback.
    Text that lands on the clipboard instead of the field is catastrophic
    after the replace path deleted the span. Empty text is one Backspace
    (KEY_BACKSPACE press+release): the gesture that deletes the AT-SPI
    selection the replace path just landed. Returns True on injection."""
    if system._dry():
        session_log.log(f"dry-run exact type: {len(text)} chars")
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


def key_event_count(combos: list[tuple[int, ...]]) -> int:
    """The ydotool event count for combos — each combo element presses and
    releases, so two events per element. The arithmetic lives with the
    injection backend (#807: the session loop's voice-command log and the
    dry-run log both ask here, never re-derive it)."""
    return sum(2 * len(combo) for combo in combos)


def send_key_events(combos: list[tuple[int, ...]]) -> bool:
    """Send key-event combos through the ydotool backend — the delivery
    path for voice commands (#430): each combo is (modifiers..., key);
    modifiers press first (canonical order), the key presses and releases,
    modifiers release in reverse — the order ydotool documents. Several
    combos are sent in order. No clipboard fallback exists for keystrokes:
    False means nothing was delivered (the session keeps the audio and
    retries, like a failed type). The log carries counts, never the
    command's content."""
    if not combos:
        return False
    if system._dry():
        events = key_event_count(combos)
        session_log.log(f"dry-run key events: {len(combos)} combo(s), {events} events")
        return True
    runtime_dir = os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
    os.environ.setdefault("YDOTOOL_SOCKET", f"{runtime_dir}/.ydotool_socket")
    args = ["ydotool", "key", "--key-delay", str(runtime.TYPE_MS)]
    for combo in combos:
        mods, key = combo[:-1], combo[-1]
        args += [f"{mod}:1" for mod in mods]
        args += [f"{key}:1", f"{key}:0"]
        args += [f"{mod}:0" for mod in reversed(mods)]
    return _inject(args)


def _clipboard_args() -> list[str]:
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


def _clipboard_read_args() -> list[str]:
    """Command that reads the current clipboard text — the read-side mirror
    of ``_clipboard_args()`` (#429 snapshot and restore guard)."""
    if os.environ.get("WAYLAND_DISPLAY"):
        return ["wl-paste", "--no-newline"]
    if os.environ.get("DISPLAY"):
        return ["xclip", "-selection", "clipboard", "-o"]
    if shutil.which("xclip"):
        return ["xclip", "-selection", "clipboard", "-o"]
    return ["wl-paste", "--no-newline"]


# Clipboard-fallback state (#429): the fallback overwrites the user's
# clipboard with dictated text, so before the session's first overwrite the
# previous clipboard is snapshotted and handed to a detached restore helper
# at session end. Module-level because the snapshot is taken inside
# make_type()'s closure while the handoff is driven from session.py;
# make_type() resets it once per session.
_clip_saved = None  # bytes of the previous clipboard; None = none taken
_clip_snapshot_done = False  # snapshot attempted this session (read or fail)
_clip_last = None  # last text the fallback placed on the clipboard


def _read_clipboard() -> bytes | None:
    """The current clipboard as bytes, or None when unreadable (#429
    snapshot). Best-effort by contract: the fallback copy must never fail
    because the snapshot read did — a missing tool, no display or a
    blocking reader on an empty clipboard (the short timeout bounds it)
    all mean "no snapshot, deliver anyway". The log carries the exception
    type only, never the content."""
    try:
        result = subprocess.run(
            _clipboard_read_args(),
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=2,
            check=True,
        )
        return result.stdout
    except Exception as e:
        session_log.log(
            f"clipboard snapshot read failed: {engines.crash_fingerprint(e)}"
        )
        return None


def make_type() -> Callable[[str], str | bool]:
    # DICTATE_DRY_RUN=1: run the whole pipeline (VAD, transcribe, commit,
    # hallucination filter) but log character counts instead of injecting
    # keystrokes — handy for testing without a display/mic or touching windows.
    dry = system._dry()
    if not dry:
        runtime_dir = os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
        os.environ.setdefault("YDOTOOL_SOCKET", f"{runtime_dir}/.ydotool_socket")

    # One clipboard-fallback state per session (#429): a new make_type()
    # starts from no snapshot, so state can never leak between sessions.
    global _clip_saved, _clip_snapshot_done, _clip_last
    _clip_saved = None
    _clip_snapshot_done = False
    _clip_last = None

    def _run(args: list[str], text: str) -> str | bool:
        if dry:
            session_log.log(f"dry-run type: {len(text)} chars")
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
            session_log.log(f"ydotool failed: {engines.crash_fingerprint(e)}")
            return False

    # Result contract (#418): "typed" = keystrokes injected (or a dry run),
    # "copied" = delivered via the clipboard fallback, False = nothing
    # delivered. Truthiness is preserved — but callers must not report
    # "copied" as typed: the text sits on the clipboard, not in the focused
    # window.
    def _type(text: str, delay: int) -> str | bool:
        global _clip_saved, _clip_snapshot_done, _clip_last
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
            if runtime.CLIPBOARD_RESTORE_S > 0 and not _clip_snapshot_done:
                # Snapshot the user's clipboard before the session's first
                # overwrite (#429) — and only while a restore is actually
                # scheduled, so the read never happens for nothing.
                _clip_snapshot_done = True
                _clip_saved = _read_clipboard()
            subprocess.run(
                _clipboard_args(),
                input=text.encode(),
                timeout=10,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=True,
            )
            session_log.log("copied to clipboard instead")
            _clip_last = text
            return "copied"
        except Exception as e2:
            session_log.log(
                f"clipboard fallback failed: {engines.crash_fingerprint(e2)}"
            )
            return False

    def type_text(text: str) -> str | bool:
        return _type(text, runtime.TYPE_MS)

    return type_text


def copy_for_end(text: str) -> bool:
    """The end-of-session copy (#920, on by default since #1030): place the
    finalised transcript on the clipboard unless the user opted out. The
    text rides stdin — never argv, the environment or a file, the contract
    the fallback copy keeps. No #429 snapshot/restore rides this path: the
    promise is that the text STAYS on the clipboard. Best-effort by
    contract — a missing tool or a failed copy is logged (exception type
    only) and never fails the session. Dry run never touches the
    clipboard; empty text is a no-op."""
    if system._dry() or not text.strip():
        return False
    try:
        subprocess.run(
            _clipboard_args(),
            input=text.encode(),
            timeout=10,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=True,
        )
    except Exception as e:
        session_log.log(f"copy-on-end failed: {engines.crash_fingerprint(e)}")
        return False
    session_log.log(f"copy-on-end: final transcript copied ({len(text)} chars)")
    return True


def notify_ready() -> None:
    """The go-ahead announcement (#774): fires at preparation end, when the
    session is genuinely ready to hear speech. The first-speech Listening
    prompt is gone — a first-speech prompt is noise."""
    from .cli import _notify

    _notify(
        "Dictation ready",
        "Start speaking now — it types as you talk; press the key again to stop.",
    )


# The failure-side copy (#858), shared by the notification and the log line
# so the two sinks cannot drift: one instruction, one implementation.
PREP_FAILED_SUMMARY = "Dictation session failed to prepare"
GENERIC_PREP_HINT = (
    "Check the engine tools and run `tays download` to verify the model."
)

# The failure-time offer (#970): a product-authored pointer under the
# diagnosis, so a broken session still produces a usable report. It names
# both submission surfaces — the GUI button and the CLI command — and rides
# the same no-raw-text contract as everything it accompanies: the pointer
# is copy, not diagnosis.
BUG_REPORT_POINTER = (
    "A bug report with your diagnostics is available: "
    "Settings → System → Submit bug report, or run `tays bug-report`."
)


def _notify_failure(summary: str, body: str) -> None:
    """The shared failure-side core (#858, generalised #869): notify, then
    guide the open Monitor window like every refused-or-dead surface (#288
    walk). system._notify's dry-run guard (#794) owns the no-spawn contract."""
    from . import lifecycle, system

    system._notify(summary, body)
    lifecycle._request_window_guidance()


def notify_prep_failed(error: BaseException) -> None:
    """The failure-side counterpart to notify_ready (#858): a session that
    dies during model preparation answers the "Preparing dictation…" promise
    itself — the dying child is the only surface that always hears about it
    (the launcher polls once at spawn; the tray discards its output).

    A ModelSetupError is application-authored and surface-safe by its own
    contract, so its text rides verbatim — it already carries the actionable
    instruction (#288 pattern). Anything else rides the classified category
    (#765/#799) with the product's generic instruction: raw backend text,
    paths and card names never ride the surface (#784). A dry run never
    notifies (#794) — system._notify's guard owns that."""
    from . import engines

    if isinstance(error, engines.ModelSetupError):
        body = str(error)
    else:
        body = (
            f"Model preparation failed ({engines.error_detail(error)}). "
            f"{GENERIC_PREP_HINT}"
        )
    _notify_failure(PREP_FAILED_SUMMARY, body)


# The non-prep death side (#869): every other death path answers the
# "Dictation ready — start speaking now" promise the same way.
SESSION_FAILED_SUMMARY = "Dictation session failed"


def notify_session_failed(body: str) -> None:
    """The failure-side counterpart to notify_ready, generalised beyond the
    prep window (#869): any death outside model preparation — a crash, the
    offline guard's refusal, an audio source that dies before any speech —
    answers the go-ahead promise itself, from the dying child (the launcher
    polls once at spawn; the tray discards its output; under a desktop
    shortcut the child's stderr goes nowhere — #861's sink routing).

    The body is a product-generated fact — a classified category (#799), the
    guard's own authored refusal, the reader's type-only facts (#804) —
    never raw backend text, paths or inputs (#784/#378, the contract
    notify_prep_failed keeps). #970: the product-authored bug-report
    pointer rides under the diagnosis, so every death path — crash, guard
    refusal, audio death — offers the report flow."""
    _notify_failure(SESSION_FAILED_SUMMARY, f"{body}\n\n{BUG_REPORT_POINTER}")


# The streak side (#961): a session whose rounds keep failing stops and
# answers the promise itself — the death paths (#869) cover a session
# that dies; this covers the one that lives while failing every round.
ROUND_FAILURES_SUMMARY = "Dictation session stopped"


def notify_round_failures(count: int) -> None:
    """The failure-side counterpart for the consecutive-round streak
    (#961): every round the session has tried failed to decode, so it
    stops — the go-ahead promise is answered once, from the session
    itself, instead of the streak running silent forever (the 2026-12-28
    burst). The body carries only product-authored facts (#784/#378):
    the streak count and where the cause identifiers live — the helper
    never receives backend text, so none can ride the surface. #970: the
    bug-report pointer rides under it too — a session that lives while
    failing every round is a broken session worth reporting. Like
    every failure surface, the open Monitor window is guided (#288
    walk) and a dry run never notifies (#794 — system._notify's guard
    owns it)."""
    _notify_failure(
        ROUND_FAILURES_SUMMARY,
        f"The session stopped after {count} consecutive rounds failed to "
        "decode. Check the session log for the cause identifiers.\n\n"
        f"{BUG_REPORT_POINTER}",
    )


def schedule_clipboard_restore() -> None:
    """Hand this session's clipboard fallback to the detached restore
    helper (#429), to run after the session process exits.

    The restore must fire a timeout after the last dictation, so it cannot
    run in the session process — which must not linger either (its
    live.pid flock blocks the next start). The helper is a short-lived
    detached child, the same pattern as `tays toggle`, never a thread.
    The snapshot travels on the child's stdin pipe — never in argv, the
    environment or a file (privacy contract: clipboard content never
    touches arguments or logs). The child inherits the strict-offline
    guard and does nothing when the clipboard no longer holds the
    dictation text by the time it fires. Calling this is best-effort and
    idempotent: a launch or handoff failure is logged (exception type
    only) and never fails the session.
    """
    global _clip_saved, _clip_last
    saved, _clip_saved = _clip_saved, None
    last, _clip_last = _clip_last, None
    if saved is None or not last or runtime.CLIPBOARD_RESTORE_S <= 0:
        return
    payload = (
        struct.pack(">Q", len(saved))
        + saved
        + struct.pack(">Q", len(last.encode()))
        + last.encode()
    )
    try:
        child = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "type_as_you_speak._cliprestore",
                str(runtime.CLIPBOARD_RESTORE_S),
            ],
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    except Exception as e:
        session_log.log(
            f"clipboard restore helper launch failed: {engines.crash_fingerprint(e)}"
        )
        return
    try:
        # stdin=PIPE guarantees the pipe; typeshed still types Popen.stdin
        # as IO[bytes] | None (it cannot narrow on the PIPE argument).
        stdin = cast(IO[bytes], child.stdin)
        stdin.write(payload)
        stdin.close()
    except Exception as e:
        session_log.log(
            f"clipboard restore helper handoff failed: {engines.crash_fingerprint(e)}"
        )


def notify_done() -> None:
    """Session-end notification. When this session delivered via the
    clipboard fallback (#429), the body must say so — the text is on the
    clipboard, not in the focused window — and mention that the previous
    clipboard comes back afterwards. When copy-on-end is off (#1030), the
    moment of loss — the session ended and the clipboard was never
    touched — names the switch that answers the expectation. Through the
    shared helper like notify_ready: a dry run never spawns anything,
    notifications included (#794 — the hand-rolled copy lost that
    guard)."""
    body = "Dictation finished."
    if _clip_last:
        body = "The text is on the clipboard — paste it where you need it."
        if runtime.CLIPBOARD_RESTORE_S > 0:
            body += " Your previous clipboard is restored afterwards."
    elif not runtime.COPY_ON_END:
        # #1030: name the switch at the moment of loss — the user's
        # expectation ("it is not automatically added to the copy buffer")
        # arises right here, and the one-switch answer is the checkbox's
        # own words plus where it lives.
        body += (
            ' The clipboard was not updated — turn on "Copy the final'
            ' text to the clipboard when dictation ends" (Settings →'
            " Typing/Stability) to carry the text there at session end."
        )
    from .cli import _notify

    _notify("Dictation", body)


def notify_undelivered() -> None:
    """Session-end outcome when the session heard speech but delivered
    nothing — the completion signal must never fire for it (#796): the
    resident holder can die on an engine without an in-process fallback,
    injection can fail, a reading can be dropped. Say what happened
    instead of claiming success; the reason is in the session log (type
    names and counts only). Through the shared helper: a dry run never
    spawns anything (#794)."""
    from .cli import _notify

    _notify("Dictation", "Dictation ended without delivering any text.")
