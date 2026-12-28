"""The opt-in transcript history store (#409; SQLite #740): a database under
$XDG_DATA_HOME/type-as-you-speak/, owner-only permissions, text-only entries,
retention purge, the delete controls, and a one-time import of a legacy
plain-JSONL store.

Synthetic fixtures only — the suite never writes real transcripts, and the
store contract itself is the guard: entries carry a timestamp and text,
nothing else (no audio, no target-app metadata)."""

import os
from pathlib import Path

import pytest

from type_as_you_speak import history

DAY = 86400.0


@pytest.fixture
def data(monkeypatch, tmp_path):
    """Point XDG_DATA_HOME at a temp dir; return the app-data directory."""
    d = tmp_path / "data"
    monkeypatch.setenv("XDG_DATA_HOME", str(d))
    return d


@pytest.fixture
def store(data):
    return data / "type-as-you-speak" / "history.db"


@pytest.fixture
def legacy(data):
    return data / "type-as-you-speak" / "history.jsonl"


# ---- storage location and permissions ---------------------------------------


def test_append_creates_the_store_owner_only(store):
    history.append("hello")
    assert store.is_file()
    assert store.stat().st_mode & 0o777 == 0o600
    assert store.parent.stat().st_mode & 0o777 == 0o700


def test_append_fixes_a_pre_existing_loose_file(store):
    store.parent.mkdir(parents=True)
    store.write_bytes(b"")
    os.chmod(store, 0o644)
    history.append("hello")
    assert store.stat().st_mode & 0o777 == 0o600


def test_store_follows_xdg_data_home(store, data):
    # The fixture already moved XDG_DATA_HOME; the store must live there,
    # never in the real ~/.local/share.
    assert history.store_path() == store
    history.append("hello")
    assert list(data.joinpath("type-as-you-speak").iterdir()) == [store]


@pytest.mark.parametrize("xdg", ["unset", "", "   "])
def test_store_uses_the_xdg_default_without_data_home(monkeypatch, tmp_path, xdg):
    if xdg == "unset":
        monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    else:
        monkeypatch.setenv("XDG_DATA_HOME", xdg)
    monkeypatch.setenv("HOME", str(tmp_path))
    assert history.store_path() == (
        tmp_path / ".local" / "share" / "type-as-you-speak" / "history.db"
    )


# ---- entry shape: timestamp + text, nothing else -----------------------------


def test_entries_carry_timestamp_and_text_only(store):
    history.append("first dictation", now=1000.0)
    # The shape IS the privacy contract: no audio, no app metadata, no
    # session ids — a timestamp and the text.
    assert history.entries() == [{"ts": 1000.0, "text": "first dictation"}]


def test_appends_stay_in_order(store):
    history.append("one", now=1.0)
    history.append("two", now=2.0)
    assert [e["text"] for e in history.entries()] == ["one", "two"]


def test_empty_text_is_never_stored(store):
    assert history.append("   ") is False
    assert not store.exists()


def test_unicode_survives_the_round_trip(store):
    history.append("café — naïve 你好", now=5.0)
    assert history.entries()[0]["text"] == "café — naïve 你好"


# ---- the legacy JSONL store is imported once --------------------------------


def _write_legacy(legacy, body):
    legacy.parent.mkdir(parents=True, exist_ok=True)
    legacy.write_text(body, encoding="utf-8")


def test_a_legacy_store_is_imported_on_first_read(legacy, store):
    _write_legacy(legacy, '{"ts": 1.0, "text": "good"}\n')
    assert [e["text"] for e in history.entries()] == ["good"]
    assert store.is_file()  # the database is now the store


def test_legacy_import_skips_malformed_lines(legacy):
    _write_legacy(
        legacy,
        '{"ts": 1.0, "text": "good"}\nnot json\n{"ts": "x", "text": 2}\n'
        '{"text": "no timestamp"}\n',
    )
    assert [e["text"] for e in history.entries()] == ["good"]


def test_legacy_import_drops_extra_keys(legacy):
    _write_legacy(legacy, '{"ts": 2.0, "text": "kept", "session": "dropped"}\n')
    assert history.entries() == [{"ts": 2.0, "text": "kept"}]


def test_legacy_import_never_runs_twice(legacy):
    _write_legacy(legacy, '{"ts": 1.0, "text": "once"}\n')
    history.entries()
    history.append("second", now=2.0)
    # The legacy file is no longer read once the database holds entries.
    assert [e["text"] for e in history.entries()] == ["once", "second"]


def test_an_undecodable_legacy_store_reads_empty(legacy):
    legacy.parent.mkdir(parents=True, exist_ok=True)
    legacy.write_bytes(b'{"ts": 1.0, "text": "ok"}\n\xff\xfe not utf-8\n')
    # Never fatal; the well-formed part still imports if decodable, else empty.
    assert isinstance(history.entries(), list)


def test_missing_store_reads_empty(store):
    assert history.entries() == []
    assert not store.exists()  # a read never creates the store


# ---- retention purge ----------------------------------------------------------


def _seed(ages_days, now=10000.0 * DAY):
    for i, age in enumerate(ages_days):
        history.append(f"entry {i}", now=now - age * DAY)
    return now


def test_retention_off_keeps_everything():
    now = _seed([0, 400])
    assert len(history.entries("off", now=now)) == 2


def test_retention_7d_drops_older_entries():
    now = _seed([1, 8])
    assert [e["text"] for e in history.entries("7d", now=now)] == ["entry 0"]


def test_retention_30d_keeps_within_the_period():
    now = _seed([1, 29])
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
    # _seed([2, 1, 0]): entry 0 is oldest, entry 2 newest; entries() reads
    # oldest-first, so delete_at(1) removes the middle one.
    _seed([2, 1, 0])
    assert history.delete_at(1) is True
    assert [e["text"] for e in history.entries()] == ["entry 0", "entry 2"]
    assert store.stat().st_mode & 0o777 == 0o600  # stays owner-only


def test_delete_at_out_of_range_is_a_noop():
    _seed([0])
    assert history.delete_at(5) is False
    assert len(history.entries()) == 1


def test_delete_all_empties_the_store(store, legacy):
    _seed([0, 1])
    _write_legacy(legacy, '{"ts": 1.0, "text": "leftover"}\n')
    history.delete_all()
    assert history.entries() == []
    assert not store.exists()
    assert not legacy.exists()  # a later read cannot resurrect entries


def test_delete_all_on_a_missing_store_is_a_noop():
    history.delete_all()  # must not raise


# ---- the feature never touches the network -----------------------------------


def test_the_module_has_no_network_surface():
    # Structural guard: the store module imports no network machinery.
    import type_as_you_speak.history as mod

    source = Path(mod.__file__).read_text(encoding="utf-8")
    for forbidden in ("socket", "urllib", "requests", "http.client"):
        assert forbidden not in source
