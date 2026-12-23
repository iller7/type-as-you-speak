# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""The opt-in local transcript history (#409).

A plain JSONL file under $XDG_DATA_HOME/type-as-you-speak/ — one
``{"ts": ..., "text": ...}`` object per line. Text only: never audio, never
which application received the text, no session identifiers. The file is
the user's to inspect, like any other plain-text file.

Contract:
  * Opt-in — the session hook only calls :func:`append` when the user
    enabled the feature; this module never decides on its own.
  * Owner-only permissions — the directory is 0700, the file 0600, and a
    pre-existing loose file is tightened on the next write.
  * Purge-on-access retention — :data:`_RETENTION_DAYS` entries older than
    the configured period are dropped on the next store access. No timer,
    no background process: the store is only ever touched when the app
    writes or reads it.
  * Damage-tolerant — a malformed line is dropped on the next read (and
    the rewrite leaves a clean store behind). A read never creates the
    file; an unreadable file is treated as empty, never fatal.

Nothing here logs entry content — the privacy contract the rest of the
codebase keeps for transcripts applies to the history too.
"""

import json
import os
import tempfile
import time
from pathlib import Path

_APP_DIR = "type-as-you-speak"
_STORE_NAME = "history.jsonl"
_RETENTION_DAYS = {"7d": 7, "30d": 30}
_DAY_S = 86400.0


def retention_days(value) -> int | None:
    """How long an entry may live under ``value``; ``None`` = keep
    everything. An unknown value never deletes user data — it keeps
    everything, the same safe direction as the rest of the config."""
    if isinstance(value, str):
        return _RETENTION_DAYS.get(value.strip().lower())
    return None


def store_path() -> Path:
    """The history file: $XDG_DATA_HOME/type-as-you-speak/history.jsonl
    (the XDG default $HOME/.local/share when the variable is unset)."""
    xdg = os.environ.get("XDG_DATA_HOME", "").strip()
    if not xdg:
        xdg = os.path.join(os.path.expanduser("~"), ".local", "share")
    return Path(xdg) / _APP_DIR / _STORE_NAME


def _valid_entry(obj) -> dict | None:
    """One store object, validated to the exact shape: a numeric timestamp
    and non-blank text, nothing else kept (a hand-edited file may carry
    extra keys — they are dropped, the shape stays the contract)."""
    if not isinstance(obj, dict):
        return None
    ts, text = obj.get("ts"), obj.get("text")
    if isinstance(ts, bool) or not isinstance(ts, (int, float)):
        return None
    if not isinstance(text, str) or not text.strip():
        return None
    return {"ts": ts, "text": text}


def _parse(path: Path) -> tuple[list[dict], bool]:
    """(entries, dirty) read from the store — no write. ``dirty`` marks
    lines a rewrite would drop (malformed JSON, wrong shape, blank), so
    the caller can leave a clean store behind on the next access."""
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return [], False
    except (OSError, ValueError):  # unreadable, or not valid UTF-8
        return [], True
    entries, dirty = [], False
    for line in raw.splitlines():
        if not line.strip():
            dirty = True
            continue
        try:
            obj = json.loads(line)
        except ValueError:
            dirty = True
            continue
        entry = _valid_entry(obj)
        if entry is None:
            dirty = True
            continue
        entries.append(entry)
    return entries, dirty


def _purge(
    entries: list[dict], retention, now: float | None
) -> tuple[list[dict], bool]:
    """(kept, changed) under the retention policy — ``None`` days keeps
    everything (``off`` and any unknown value alike)."""
    days = retention_days(retention)
    if days is None:
        return entries, False
    cutoff = (time.time() if now is None else now) - days * _DAY_S
    kept = [entry for entry in entries if entry["ts"] >= cutoff]
    return kept, len(kept) != len(entries)


def _write_entries(path: Path, entries: list[dict]) -> None:
    """Atomically rewrite the store: temp file in the same directory +
    rename, so a concurrent reader never sees a partial file. The temp
    file is created owner-only (0600) and the directory 0700 — an
    existing loose file is tightened by the replace."""
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    path.parent.chmod(0o700)
    body = "".join(json.dumps(entry, ensure_ascii=False) + "\n" for entry in entries)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            prefix=".history-",
            delete=False,
        ) as stream:
            temporary = Path(stream.name)
            stream.write(body)
        os.chmod(temporary, 0o600)
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass


def append(text: str, *, now: float | None = None, retention: str = "off") -> bool:
    """Record one finalised session text, oldest-first. Whitespace-only
    text is never stored (a session that produced nothing has nothing to
    review). Returns whether anything was written."""
    if not isinstance(text, str) or not text.strip():
        return False
    path = store_path()
    entries, _ = _parse(path)
    entries.append({"ts": time.time() if now is None else now, "text": text})
    entries, _ = _purge(entries, retention, now)
    _write_entries(path, entries)
    return True


def entries(retention: str = "off", *, now: float | None = None) -> list[dict]:
    """The store's entries, oldest-first — applying the retention policy
    (purge-on-access) and repairing the file when a read drops damage.
    A missing store reads empty and is never created by a read."""
    path = store_path()
    parsed, dirty = _parse(path)
    kept, purged = _purge(parsed, retention, now)
    if dirty or purged:
        _write_entries(path, kept)
    return kept


def delete_at(index: int) -> bool:
    """Remove the entry at ``index`` (0 = oldest). Out-of-range or a
    missing store: ``False``, nothing written."""
    path = store_path()
    parsed, _ = _parse(path)
    if not 0 <= index < len(parsed):
        return False
    del parsed[index]
    _write_entries(path, parsed)
    return True


def delete_all() -> None:
    """Remove the whole store. A missing store is a no-op, not an error;
    a real failure (permissions, disk) raises for the caller to report."""
    try:
        store_path().unlink()
    except FileNotFoundError:
        pass
