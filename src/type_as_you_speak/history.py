# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""The opt-in local transcript history (#409; SQLite store #740).

A SQLite database under $XDG_DATA_HOME/type-as-you-speak/history.db —
one row per dictation, text-only: never audio, never which application
received it, no session identifiers. Owner-only permissions (directory
0700, file 0600), purge-on-access retention, and the delete controls.

A legacy plain-JSONL store (history.jsonl) is imported once on first
access (#740 migration): while the database is empty and the legacy file
still exists, its well-shaped lines are inserted and the database becomes
authoritative — the legacy file is then no longer read. The import is the
migration path for existing installs; it deletes nothing.

Nothing here logs entry content — the privacy contract the rest of the
codebase keeps for transcripts applies to the history too.
"""

import json
import os
import sqlite3
import time

from .xdg import xdg_base

_APP_DIR = "type-as-you-speak"
_DB_NAME = "history.db"
_LEGACY_NAME = "history.jsonl"
_RETENTION_DAYS = {"7d": 7, "30d": 30}
_DAY_S = 86400.0

_CREATE = (
    "CREATE TABLE IF NOT EXISTS entries ("
    "id INTEGER PRIMARY KEY AUTOINCREMENT, "
    "ts REAL NOT NULL, text TEXT NOT NULL)"
)


def retention_days(value) -> int | None:
    """How long an entry may live under ``value``; ``None`` = keep
    everything. An unknown value never deletes user data — it keeps
    everything, the same safe direction as the rest of the config."""
    if isinstance(value, str):
        return _RETENTION_DAYS.get(value.strip().lower())
    return None


def store_path():
    """The SQLite store: $XDG_DATA_HOME/type-as-you-speak/history.db (the
    XDG default $HOME/.local/share when the variable is unset)."""
    return xdg_base("XDG_DATA_HOME", ".local", "share") / _APP_DIR / _DB_NAME


def _legacy_path():
    """The pre-SQLite plain-JSONL store, imported once on first access."""
    return xdg_base("XDG_DATA_HOME", ".local", "share") / _APP_DIR / _LEGACY_NAME


def _connect() -> sqlite3.Connection:
    """Open (creating if needed) the store owner-only: directory 0700,
    file 0600 — a pre-existing loose file is tightened on the connect."""
    path = store_path()
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    path.parent.chmod(0o700)
    conn = sqlite3.connect(path)
    os.chmod(path, 0o600)
    conn.execute(_CREATE)
    return conn


def _valid_legacy_line(line: str) -> tuple[float, str] | None:
    """(ts, text) from one legacy JSONL line, or None if it is not the
    contract shape (numeric timestamp, non-blank text; a hand-edited
    file's extra keys are dropped, the shape stays the contract)."""
    line = line.strip()
    if not line:
        return None
    try:
        obj = json.loads(line)
    except ValueError:
        return None
    if not isinstance(obj, dict):
        return None
    ts, text = obj.get("ts"), obj.get("text")
    if isinstance(ts, bool) or not isinstance(ts, (int, float)):
        return None
    if not isinstance(text, str) or not text.strip():
        return None
    return float(ts), text


def _migrate_legacy(conn: sqlite3.Connection) -> None:
    """Import a legacy JSONL store once, while the database is empty.
    An unreadable legacy store is treated as empty, never fatal; the
    import never runs twice (the empty-db guard), so entries are never
    duplicated."""
    legacy = _legacy_path()
    if not legacy.exists():
        return
    if conn.execute("SELECT 1 FROM entries LIMIT 1").fetchone():
        return
    try:
        raw = legacy.read_text(encoding="utf-8")
    except (OSError, ValueError):
        return
    for line in raw.splitlines():
        parsed = _valid_legacy_line(line)
        if parsed is not None:
            conn.execute("INSERT INTO entries (ts, text) VALUES (?, ?)", parsed)
    conn.commit()


def _purge(conn: sqlite3.Connection, retention, now: float | None) -> None:
    """Drop entries older than the retention period (purge-on-access, no
    timer). ``None`` days (off / unknown) keeps everything."""
    days = retention_days(retention)
    if days is None:
        return
    cutoff = (time.time() if now is None else now) - days * _DAY_S
    conn.execute("DELETE FROM entries WHERE ts < ?", (cutoff,))
    conn.commit()


def append(text: str, *, now: float | None = None, retention: str = "off") -> bool:
    """Record one finalised session text. Whitespace-only text is never
    stored (a session that produced nothing has nothing to review).
    Returns whether anything was written."""
    if not isinstance(text, str) or not text.strip():
        return False
    conn = _connect()
    _migrate_legacy(conn)
    conn.execute(
        "INSERT INTO entries (ts, text) VALUES (?, ?)",
        (time.time() if now is None else now, text),
    )
    _purge(conn, retention, now)
    conn.commit()
    conn.close()
    return True


def entries(retention: str = "off", *, now: float | None = None) -> list[dict]:
    """The store's entries, oldest-first — applying the retention policy
    (purge-on-access). A missing store reads empty and is never created
    by a read; a legacy store is imported on first access."""
    if not store_path().exists() and not _legacy_path().exists():
        return []
    conn = _connect()
    _migrate_legacy(conn)
    _purge(conn, retention, now)
    rows = conn.execute(
        "SELECT ts, text FROM entries ORDER BY ts ASC, id ASC"
    ).fetchall()
    conn.close()
    return [{"ts": ts, "text": text} for ts, text in rows]


def delete_at(index: int) -> bool:
    """Remove the entry at ``index`` (0 = oldest, tie-broken by insert
    order). Out-of-range or a missing store: ``False``, nothing written."""
    if not store_path().exists():
        return False
    conn = _connect()
    row = conn.execute(
        "SELECT id FROM entries ORDER BY ts ASC, id ASC LIMIT 1 OFFSET ?", (index,)
    ).fetchone()
    if row is None:
        conn.close()
        return False
    conn.execute("DELETE FROM entries WHERE id = ?", (row[0],))
    conn.commit()
    conn.close()
    return True


def delete_all() -> None:
    """Remove the whole store — the database and any legacy store, so a
    later read cannot resurrect entries. A missing store is a no-op, not
    an error; a real failure raises for the caller to report."""
    for path in (store_path(), _legacy_path()):
        try:
            path.unlink()
        except FileNotFoundError:
            pass
