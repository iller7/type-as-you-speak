# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""The dry-run contract (#794): DICTATE_DRY_RUN=1 runs the whole pipeline
but spawns nothing and notifies nothing — the same no-side-effects
convention as ducking and notifications (readback.py). system._dry() is
the single owner of the predicate's meaning."""

import subprocess
from pathlib import Path
from types import SimpleNamespace

from type_as_you_speak import autostart, runtime, system, typing


def test_notify_done_is_silent_in_dry_run(monkeypatch):
    # #794: notify_done used to hand-roll notify-send without the dry
    # guard, so `DICTATE_DRY_RUN=1 tays toggle` ran the whole pipeline and
    # fired a real desktop notification at session end.
    monkeypatch.setenv("DICTATE_DRY_RUN", "1")
    spawned = []
    monkeypatch.setattr(
        subprocess, "run", lambda *a, **k: spawned.append(a) or SimpleNamespace()
    )
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: spawned.append(a))
    typing.notify_done()
    typing.notify_undelivered()  # #796: the outcome signal is dry-guarded too
    assert spawned == [], "a dry run must spawn nothing, notifications included"


def test_notify_done_still_notifies_when_not_dry(monkeypatch):
    # The shared helper keeps the notification itself — including the
    # clipboard-fallback body (#429) — for real runs.
    # The fallback's global rides module state and an alphabetically
    # earlier test may have set it through the real code path (the
    # canary test's fallback leg) — pin the precondition so the suite
    # is order-independent (#1030).
    monkeypatch.setattr(typing, "_clip_last", None)
    monkeypatch.delenv("DICTATE_DRY_RUN", raising=False)
    monkeypatch.setattr(system.shutil, "which", lambda name: f"/usr/bin/{name}")
    calls = []
    monkeypatch.setattr(
        subprocess, "run", lambda cmd, **kw: calls.append(cmd) or SimpleNamespace()
    )
    typing.notify_done()
    assert calls and calls[0][0] == "notify-send"
    # #1157: the icon is the app's own installed name, never a
    # theme-dependent hard-code that degrades to a broken glyph.
    assert calls[0][4] == autostart.APP_ICON_NAME
    assert calls[0][5] == "Dictation"
    assert calls[0][6] == "Dictation finished."

    monkeypatch.setattr(typing, "_clip_last", True)
    monkeypatch.setattr(runtime, "CLIPBOARD_RESTORE_S", 30.0)
    typing.notify_done()
    assert calls[1][6].startswith("The text is on the clipboard")

    # #796: the non-delivery outcome reports itself honestly — no success
    # claim, fact-only body.
    typing.notify_undelivered()
    assert calls[2][5] == "Dictation"
    assert "without delivering" in calls[2][6]


def test_dry_predicate_has_one_owner():
    # system._dry() is the single definition of DICTATE_DRY_RUN semantics;
    # no other src module re-implements the predicate (#794 — the copies
    # are how notify_done lost the guard). Full-line comments may name the
    # variable; only code is scanned.
    src = Path(typing.__file__).parent
    offenders = []
    for path in sorted(src.rglob("*.py")):
        if path.name == "system.py":
            continue
        for lineno, line in enumerate(path.read_text().splitlines(), 1):
            if "DICTATE_DRY_RUN" in line and not line.lstrip().startswith("#"):
                offenders.append(f"{path.name}:{lineno}")
    assert not offenders, f"DICTATE_DRY_RUN belongs to system._dry(): {offenders}"
