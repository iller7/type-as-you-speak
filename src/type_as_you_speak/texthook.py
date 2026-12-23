# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""The user text hook (#456): an opt-in, user-provided executable that
rewrites each committed dictation segment before it is injected.

The hook runs OUTSIDE the dictation process, as a short-lived child process
— the same shape as the detached clipboard-restore helper (#429): the
dictation text travels on the child's stdin pipe, never in argv, never as
an environment variable, never in a file; the rewritten text comes back on
stdout. The spawn gate fails closed on either signal — the saved
strict-offline preference or the live guard — so the hook never runs
inside a restricted process: under strict mode the guard is installed at
session start and the hook is refused before it can spawn. The child
inherits the application's environment (restricting it is design question
3 in #456, still open); the dictation text itself rides stdin only.

Strict offline refuses the hook (design decision recorded in #456): the
irreversible guard is installed only under strict mode and a session that
cannot install it never starts, so a running hook is always a non-strict
run — unchecking strict offline is the user's explicit choice, and the app
still ships no cloud service. The gate below still fails closed on either
signal (the saved preference or the live guard): a refused hook injects the
ORIGINAL text, never nothing.

Every failure path — timeout, spawn/exit failure, oversized output,
undecodable bytes, empty reply — injects the original text: a broken hook
must never cost the user their dictation. Logging carries exception types,
exit codes and counts only — never the dictated text, the script's output
or the configured path.
"""

import os
import subprocess

from . import offline, runtime

# A single commit is a short utterance; a hook that has not answered within
# this bound is treated as failed (the issue asks for ~30 s per commit).
TIMEOUT_S = 30.0
# A rewritten segment is text, not a data dump: anything larger is treated
# as failed rather than typed into the user's field.
MAX_OUTPUT_BYTES = 64 * 1024


def rewrite(text: str) -> str:
    """Run the configured hook on `text`; return the rewritten text.

    Returns the ORIGINAL text whenever the hook is off, refused or fails in
    any way — the caller can always inject what it has. `text` must be
    non-blank (the commit path guarantees it); blank input is returned as
    is, without spawning.
    """
    hook = runtime.TEXT_HOOK
    if not text.strip() or not hook:
        return text
    if runtime.CFG.get("strict_offline") or offline.active():
        # Decision 2 (#456): fail closed. The guard is only ever installed
        # under strict mode and a session without it never starts — but the
        # refusal must not depend on which of the two signals it sees.
        runtime._log("text hook refused under strict offline (original typed)")
        return text
    try:
        done = subprocess.run(
            [os.path.expanduser(hook)],
            input=text.encode(),
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=TIMEOUT_S,
            check=False,
        )
    except subprocess.TimeoutExpired as e:
        # Type-only logging throughout: an exception message can name the
        # private path, the script's output never belongs in a log.
        runtime._log(f"text hook timed out: {type(e).__name__} (original typed)")
        return text
    except Exception as e:
        runtime._log(f"text hook failed: {type(e).__name__} (original typed)")
        return text
    if done.returncode != 0:
        runtime._log(f"text hook exited {done.returncode} (original typed)")
        return text
    out = done.stdout or b""
    if len(out) > MAX_OUTPUT_BYTES:
        runtime._log("text hook output exceeded the cap (original typed)")
        return text
    try:
        rewritten = out.decode("utf-8")
    except UnicodeDecodeError as e:
        runtime._log(f"text hook failed: {type(e).__name__} (original typed)")
        return text
    # One trailing newline is the shell's line discipline, not content.
    if rewritten.endswith("\n"):
        rewritten = rewritten[:-1]
    if not rewritten.strip():
        runtime._log("text hook returned empty output (original typed)")
        return text
    return rewritten
