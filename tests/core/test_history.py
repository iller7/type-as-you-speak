"""The opt-in transcript history store (#409): a plain JSONL file under
$XDG_DATA_HOME/type-as-you-speak/, owner-only permissions, text-only
entries, retention purge and the delete controls.

Synthetic fixtures only — the suite never writes real transcripts, and
the store contract itself is the guard: entries carry a timestamp and
text, nothing else (no audio, no target-app metadata)."""

import json
import os
from pathlib import Path

import pytest

from type_as_you_speak import history


DAY = 86400.0


@pytest.fixture
def store(monkeypatch, tmp_path):
    """Point XDG_DATA_HOME at a temp dir; return the store file path."""
    data = tmp_path / "data"
    monkeypatch.setenv("XDG_DATA_HOME", str(data))
    return data / "type-as-you-speak" / "history.jsonl"


def _lines(path):
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


# ---- storage location and permissions ---------------------------------------


def test_append_creates_the_store_owner_only(store):
    history.append("hello")
    assert store.is_file()
    assert store.stat().st_mode & 0o777 == 0o600
    assert store.parent.stat().st_mode & 0o777 == 0o700


def test_append_fixes_a_pre_existing_loose_file(store):
    store.parent.mkdir(parents=True)
    store.write_text("")
    os.chmod(store, 0o644)
    history.append("hello")
    assert store.stat().st_mode & 0o777 == 0o600


def test_store_follows_xdg_data_home(store, monkeypatch, tmp_path):
    # The fixture already moved XDG_DATA_HOME; the store must live there,
    # never in the real ~/.local/share.
    assert history.store_path() == store
    history.append("hello")
    assert list((tmp_path / "data" / "type-as-you-speak").iterdir()) == [store]


@pytest.mark.parametrize("xdg", ["unset", "", "   "])
def test_store_uses_the_xdg_default_without_data_home(monkeypatch, tmp_path, xdg):
    # No usable XDG_DATA_HOME: the store falls back to the XDG default
    # ~/.local/share. HOME is pinned to a temp dir, so the real home is
    # never consulted (and a blank value counts as unset).
    if xdg == "unset":
        monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    else:
        monkeypatch.setenv("XDG_DATA_HOME", xdg)
    monkeypatch.setenv("HOME", str(tmp_path))
    assert history.store_path() == (
        tmp_path / ".local" / "share" / "type-as-you-speak" / "history.jsonl"
    )


# ---- entry shape: timestamp + text, nothing else -----------------------------


def test_entries_carry_timestamp_and_text_only(store):
    history.append("first dictation", now=1000.0)
    assert _lines(store) == [{"ts": 1000.0, "text": "first dictation"}]
    # The shape IS the privacy contract: no audio, no app metadata, no
    # session ids — a timestamp and the text.
    assert set(_lines(store)[0]) == {"ts", "text"}


def test_appends_stay_in_order(store):
    history.append("one", now=1.0)
    history.append("two", now=2.0)
    assert [e["text"] for e in history.entries()] == ["one", "two"]


def test_empty_text_is_never_stored(store):
    history.append("   ")
    assert not store.exists()


def test_unicode_survives_the_round_trip(store):
    history.append("café — naïve 你好", now=5.0)
    assert history.entries()[0]["text"] == "café — naïve 你好"


# ---- reads tolerate damage ---------------------------------------------------


def test_entries_skip_corrupt_lines(store):
    store.parent.mkdir(parents=True)
    store.write_text(
        '{"ts": 1.0, "text": "good"}\nnot json\n{"ts": "x", "text": 2}\n'
        '{"text": "no timestamp"}\n'
    )
    assert [e["text"] for e in history.entries()] == ["good"]


def test_a_read_repairs_the_store(store):
    # A corrupt line is dropped on access — the rewrite leaves a clean
    # store behind (purge-on-access, no timer).
    store.parent.mkdir(parents=True)
    store.write_text('{"ts": 1.0, "text": "good"}\ngarbage\n')
    assert len(history.entries()) == 1
    assert _lines(store) == [{"ts": 1.0, "text": "good"}]


def test_entry_validation_matrix(store):
    # A hand-edited file may carry anything; only the exact contract shape
    # (numeric timestamp, non-blank text) survives a read.
    store.parent.mkdir(parents=True)
    store.write_text(
        "\n".join(
            [
                '{"ts": 1.0, "text": "kept"}',
                '{"ts": 2.0, "text": "extra keys", "session": "dropped"}',
                "[1, 2]",
                '"a bare string"',
                "42",
                "null",
                '{"ts": true, "text": "a boolean is not a timestamp"}',
                '{"ts": 3.0, "text": "   "}',
                '{"ts": 4.0}',
                '{"ts": 5.0, "text": 6}',
            ]
        )
        + "\n"
    )
    kept = history.entries()
    # Only the two well-shaped objects survive; the extra key on the second
    # is dropped — the shape stays the contract.
    assert [e["text"] for e in kept] == ["kept", "extra keys"]
    assert kept[1] == {"ts": 2.0, "text": "extra keys"}
    assert _lines(store) == kept  # the read rewrote a clean store


def test_blank_lines_are_dropped_on_the_rewrite(store):
    store.parent.mkdir(parents=True)
    store.write_text('{"ts": 1.0, "text": "a"}\n\n   \n{"ts": 2.0, "text": "b"}\n\n')
    assert [e["text"] for e in history.entries()] == ["a", "b"]
    assert _lines(store) == [{"ts": 1.0, "text": "a"}, {"ts": 2.0, "text": "b"}]


def test_an_undecodable_store_reads_empty_and_leaves_a_clean_store(store):
    # Invalid UTF-8: an unreadable store is treated as empty, never fatal,
    # and the damaged read still leaves a clean store behind.
    store.parent.mkdir(parents=True)
    store.write_bytes(b'{"ts": 1.0, "text": "ok"}\n\xff\xfe not utf-8\n')
    assert history.entries() == []
    assert _lines(store) == []


def test_missing_store_reads_empty(store):
    assert history.entries() == []
    assert not store.exists()  # a read never creates the store


# ---- retention purge ----------------------------------------------------------


def _seed(store, ages_days, now=10000.0 * DAY):
    for i, age in enumerate(ages_days):
        history.append(f"entry {i}", now=now - age * DAY)
    return now


def test_retention_off_keeps_everything(store):
    now = _seed(store, [0, 400])
    assert len(history.entries("off", now=now)) == 2


def test_retention_7d_drops_older_entries_and_rewrites(store):
    now = _seed(store, [1, 8])
    kept = history.entries("7d", now=now)
    assert [e["text"] for e in kept] == ["entry 0"]
    assert _lines(store) == kept  # the purge rewrote the store


def test_retention_30d_keeps_within_the_period(store):
    now = _seed(store, [1, 29])
    assert len(history.entries("30d", now=now)) == 2


def test_retention_days_mapping_and_unknown_fallback():
    assert history.retention_days("off") is None
    assert history.retention_days("7d") == 7
    assert history.retention_days("30d") == 30
    # An unknown value never deletes user data — it keeps everything.
    assert history.retention_days("bogus") is None
    assert history.retention_days("") is None
    # A non-string value (a missing or mistyped config key) is unknown too.
    assert history.retention_days(None) is None
    assert history.retention_days(7) is None


# ---- delete controls ----------------------------------------------------------


def test_delete_at_removes_one_entry(store):
    _seed(store, [0, 1, 2])
    assert history.delete_at(1) is True
    assert [e["text"] for e in history.entries()] == ["entry 0", "entry 2"]
    assert store.stat().st_mode & 0o777 == 0o600  # the rewrite stays owner-only


def test_delete_at_out_of_range_is_a_noop(store):
    _seed(store, [0])
    assert history.delete_at(5) is False
    assert len(history.entries()) == 1


def test_delete_all_empties_the_store(store):
    _seed(store, [0, 1])
    history.delete_all()
    assert history.entries() == []
    assert not store.exists()


def test_delete_all_on_a_missing_store_is_a_noop(store):
    history.delete_all()  # must not raise


# ---- the feature never touches the network -----------------------------------


def test_the_module_has_no_network_surface():
    # Structural guard: the store module imports no network machinery.
    import type_as_you_speak.history as mod

    source = Path(mod.__file__).read_text(encoding="utf-8")
    for forbidden in ("socket", "urllib", "requests", "http.client"):
        assert forbidden not in source
