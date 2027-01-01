# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""The session state files: one owner for the session's protocol files —
live.pid, live.json, level.json/level.ini, transcript.json and the viewer
meter markers (#697, #798).

This is the app's inter-process display protocol: the session publishes on
the writer side, and the desktop surfaces — the monitor window, the pill,
the plasma applet and ``tays status`` — read. The contract lives here, in
one place:

- Writers are best-effort and atomic: temp file + ``os.replace`` into the
  0700 state dir, swallowing ``OSError``/``TypeError``/``ValueError`` and
  removing temp debris. A session must never die over a state-file hiccup.
- The transcript reader expires old snapshots on access (bounded display
  retention, not secure erasure), rechecking under the live lock so expiry
  cannot unlink a newer session's file or final commit.
- ``LevelPublisher`` owns the publish schedule: one drainer, a low-rate
  sample for status clients, and a faster plasma lane for viewers renewing
  a meter lease.
- ``PHASES`` is the phase vocabulary (#797): the state values every
  surface reads its words from, owned by the side that writes live.json.
- Every protocol filename is declared here (#798): surfaces call
  ``pid_file()``, ``level_file()``, ``plasma_level_file()``,
  ``meter_file(viewer)`` … instead of hand-rolling names. A drift-guard
  test (tests/core/test_state_files.py) keeps hand-written copies out of
  every other module.

These were private helpers wedged into ``runtime.py`` between the stop flag
and the GPU lookup — a shared protocol disguised as internals. ``runtime``
keeps the tunables and the shared mutable state; ``write_live_state`` reads
``runtime.RUNTIME`` through a lazy import so this module stays importable
without the config chain (hermetic tests, leaf dependencies).
"""

import json
import math
import os
import stat
import tempfile
import time
from pathlib import Path

from .xdg import xdg_base

# The phase vocabulary (#797): every state value the status contract can
# publish. Surfaces map these keys to their own words — gui_wave owns both
# word families — and nothing may invent a state outside this set or
# silently swallow one: the drift-guard tests
# (tests/gui/test_phase_vocabulary.py) pin every mirror to this set, from
# the state machine's assignments to the JS/QML desktop mirrors.
# PHASES_RUNNING is what a running session publishes; "stopped" is the
# not-running value the status contract adds.
PHASES = frozenset({"stopped", "preparing", "ready", "listening", "processing"})
PHASES_RUNNING = PHASES - {"stopped"}


def state_dir() -> Path:
    """The owner-only directory the protocol files live in.

    Pure — no mkdir: the writers create the directory with the 0700
    guarantee they need, and ``system._state_dir`` builds on this for the
    surfaces that require it to exist.
    """
    return xdg_base("XDG_STATE_HOME", ".local", "state") / "type-as-you-speak"


def live_state_file() -> Path:
    return state_dir() / "live.json"


def pid_file() -> Path:
    """The session's pid file — the lock ``tays start/stop/toggle`` guard
    (#798: one owner for the name; the lock mechanism stays in lifecycle)."""
    return state_dir() / "live.pid"


def config_last_written_file() -> Path:
    """The digest of the config the app last wrote, any instance (#1069):
    the cross-instance own-write record the settings window's conflict
    guard consults — a settle landing on another window is the app's own,
    never an external change. A digest, not the content: the config can
    hold inline hotwords, and no second copy of user data is made. The
    writer is settings_store."""
    return state_dir() / "config-last-written"


def tab_file() -> Path:
    """The Monitor window's active tab name (#1154): the pill guard at a
    dictation start skips the auto-launched pill only while the Live tab
    actually renders the surface — a Monitor open on another tab must not
    swallow the pill the checked setting promised. The writer is the
    Monitor's tab change; the reader is the start path's pill guard."""
    return state_dir() / "monitor.tab"


def read_live_state() -> dict | None:
    """The published runtime-state snapshot (what the session actually
    loaded: engine, device, phase...), or None when absent, unreadable or
    not a JSON object. Trust decisions (``status``' pid check) belong to
    the reader, not here."""
    try:
        snapshot = json.loads(live_state_file().read_text())
    except (OSError, ValueError):
        return None
    return snapshot if isinstance(snapshot, dict) else None


def write_live_state() -> None:
    """Publish ``runtime.RUNTIME`` (plus this process's pid) for the status
    surfaces. Best-effort: a failure publishes nothing and raises nothing."""
    from . import runtime

    temporary = None
    try:
        p = live_state_file()
        p.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        p.parent.chmod(0o700)
        state = {**runtime.RUNTIME, "pid": os.getpid()}
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=p.parent, prefix=".live-", delete=False
        ) as stream:
            temporary = Path(stream.name)
            json.dump(state, stream)
        os.replace(temporary, p)
    except (OSError, TypeError, ValueError):
        pass
    finally:
        if temporary is not None:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass


def clear_live_state() -> None:
    try:
        live_state_file().unlink()
    except OSError:
        pass


def level_file() -> Path:
    return state_dir() / "level.json"


def plasma_level_file() -> Path:
    """The plasma lane's INI twin of level.json — QtCore.Settings reads it
    directly (#798: the suffix knowledge lives with the name)."""
    return level_file().with_suffix(".ini")


def meter_file(viewer: str) -> Path:
    """A viewer's meter-renewal marker: the lease ``LevelPublisher`` reads
    and each viewer renews (#802: the name is defined once, on both sides
    of the protocol)."""
    return state_dir() / f"{viewer}.meter"


class LevelPublisher:
    """One drainer owns the schedule. Keep a low-rate sample for status clients."""

    def __init__(self):
        self.directory = level_file().parent
        self.next_check = self.next_status = self.next_plasma = 0.0
        self.monitor = self.pill = self.plasma = False

    def _requested(self, viewer: str, now: float) -> bool:
        try:
            marker = meter_file(viewer).lstat()
        except OSError:
            return False
        # Viewers renew every two seconds. Allow one missed renewal.
        return stat.S_ISREG(marker.st_mode) and -0.001 <= now - marker.st_mtime < 5.0

    def __call__(self, level: float) -> None:
        now = time.monotonic()
        if now >= self.next_check:
            wall = time.time()
            self.monitor = self._requested("monitor", wall)
            self.pill = self._requested("pill", wall)
            self.plasma = self._requested("plasma", wall)
            self.next_check = now + 0.25
        if self.monitor or self.pill or now >= self.next_status:
            write_level(level)
            self.next_status = now + 0.25
        if self.plasma and now >= self.next_plasma:
            write_level(level, plasma=True)
            self.next_plasma = now + 0.05


def write_level(level: float, *, plasma: bool = False) -> None:
    """Atomically publish amplitude and time. QtCore.Settings reads INI directly."""
    temporary = None
    try:
        p = level_file()
        if plasma:
            p = plasma_level_file()
        p.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        p.parent.chmod(0o700)
        payload = {"level": round(float(level), 4), "ts": round(time.time(), 3)}
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=p.parent, prefix=".level-", delete=False
        ) as stream:
            temporary = Path(stream.name)
            if plasma:
                stream.write(
                    f"[General]\nlevel={payload['level']}\nts={payload['ts']}\n"
                )
            else:
                json.dump(payload, stream)
        os.replace(temporary, p)
    except (OSError, TypeError, ValueError):
        pass
    finally:
        if temporary is not None:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass


def clear_level() -> None:
    for path in (level_file(), plasma_level_file()):
        try:
            path.unlink()
        except OSError:
            pass


def transcript_file() -> Path:
    return state_dir() / "transcript.json"


def write_transcript(text: str) -> None:
    """Atomically publish the full committed text of the current session.

    Written on every commit (``session.commit``) so the applet panel can show
    a live transcript of exactly what the engine has committed — the same text
    it types. Amplitude-only ``level.json`` is the sibling; this is the text.
    Temp + rename, so a concurrent reader never sees a partial file; the parent
    dir is 0700 like live.json, keeping the 0600 file owner-only. The content
    is never logged (the log is diagnostics-only); see the privacy contract.
    """
    temporary = None
    try:
        p = transcript_file()
        p.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        p.parent.chmod(0o700)
        payload = {"text": str(text), "ts": round(time.time(), 3)}
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=p.parent,
            prefix=".transcript-",
            delete=False,
        ) as stream:
            temporary = Path(stream.name)
            json.dump(payload, stream)
        os.replace(temporary, p)
    except (OSError, TypeError, ValueError):
        pass
    finally:
        if temporary is not None:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass


TRANSCRIPT_MAX_AGE_S = 3600


def read_transcript(path: Path | None = None) -> str:
    """Read the last session for up to one hour; expire the file on access.

    Physical deletion requires an app process to run. This is bounded display
    retention, not secure erasure or a background deletion service.

    ``path`` defaults to the canonical transcript file; the monitor's age
    pre-check and tests pass an explicit one.
    """
    if path is None:
        path = transcript_file()
    try:
        snapshot = path.read_text(encoding="utf-8")
        payload = json.loads(snapshot)
        stamp = float(payload["ts"] if "ts" in payload else path.stat().st_mtime)
        age = time.time() - stamp
        if not math.isfinite(age) or age < -60 or age >= TRANSCRIPT_MAX_AGE_S:
            from .lifecycle import _acquire_lock, _release_lock

            # Every engine writer owns live.lock. Recheck under that guard so
            # expiry cannot unlink a new session or final commit that replaced
            # the initial snapshot.
            lock = _acquire_lock("live.pid")
            if lock is not None:
                try:
                    if path.read_text(encoding="utf-8") == snapshot:
                        path.unlink(missing_ok=True)
                finally:
                    _release_lock(lock)
            return ""
        return str(payload.get("text", ""))
    except (OSError, ValueError, TypeError, AttributeError):
        return ""


def clear_transcript() -> None:
    try:
        transcript_file().unlink()
    except OSError:
        pass
