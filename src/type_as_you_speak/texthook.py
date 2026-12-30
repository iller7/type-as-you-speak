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
session start and the hook is refused before it can spawn.

The child's environment is the minimal documented allowlist (design
question 3 in #456, settled 2026-12-23): PATH, HOME, LANG, every LC_*
locale variable and the hook's own DICTATE_TEXT_HOOK* overrides — the
rest of the application's environment stays with the application. The
child is not run through a shell, so no shell profile applies; the
script should use absolute paths for anything it calls itself.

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

from . import engines, offline, runtime, session_log

# The per-commit timeout bound (#456 decision Q2, settled 2026-12-23) is
# configurable via text_hook_timeout_s (default the implemented 30 s) and
# loaded into runtime like every other knob: runtime.TEXT_HOOK_TIMEOUT_S.
# There is NO automatic retry — a script that timed out will not succeed
# on retry, and retrying only delays the fall-back-to-original text.
#
# A rewritten segment is text, not a data dump: anything larger is treated
# as failed rather than typed into the user's field.
MAX_OUTPUT_BYTES = 64 * 1024

# The minimal, documented child-environment allowlist (#456 decision Q3):
# PATH (the hook finds its own helpers), HOME (user-owned state), LANG
# and every LC_* (locale), plus the hook's own DICTATE_TEXT_HOOK*
# overrides. Everything else the application inherits stays with the
# application; the dictation text itself rides stdin only.
_EXACT_ENV_ALLOWLIST = ("PATH", "HOME", "LANG")
_PREFIX_ENV_ALLOWLIST = ("LC_", "DICTATE_TEXT_HOOK")


def _child_env() -> dict[str, str]:
    """Build the hook child's environment from the documented allowlist.

    Rebuilt per spawn: the application's environment is never inherited
    wholesale, and the child is never run through a shell."""
    env = {
        name: os.environ[name] for name in _EXACT_ENV_ALLOWLIST if name in os.environ
    }
    env.update(
        {
            name: value
            for name, value in os.environ.items()
            if name.startswith(_PREFIX_ENV_ALLOWLIST)
        }
    )
    return env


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
        session_log.log("text hook refused under strict offline (original typed)")
        return text
    try:
        done = subprocess.run(
            [os.path.expanduser(hook)],
            input=text.encode(),
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=runtime.TEXT_HOOK_TIMEOUT_S,
            env=_child_env(),
            check=False,
        )
    except subprocess.TimeoutExpired as e:
        # Type-only logging throughout: an exception message can name the
        # private path, the script's output never belongs in a log.
        session_log.log(
            f"text hook timed out: {engines.crash_fingerprint(e)} (original typed)"
        )
        return text
    except Exception as e:
        session_log.log(
            f"text hook failed: {engines.crash_fingerprint(e)} (original typed)"
        )
        return text
    if done.returncode != 0:
        session_log.log(f"text hook exited {done.returncode} (original typed)")
        return text
    out = done.stdout or b""
    if len(out) > MAX_OUTPUT_BYTES:
        session_log.log("text hook output exceeded the cap (original typed)")
        return text
    try:
        rewritten = out.decode("utf-8")
    except UnicodeDecodeError as e:
        session_log.log(
            f"text hook failed: {engines.crash_fingerprint(e)} (original typed)"
        )
        return text
    # One trailing newline is the shell's line discipline, not content.
    if rewritten.endswith("\n"):
        rewritten = rewritten[:-1]
    if not rewritten.strip():
        session_log.log("text hook returned empty output (original typed)")
        return text
    return rewritten
