"""Check level processing without a window, Qt event loop or microphone."""

import pytest

from type_as_you_speak.monitor_state import WaveHistory, read_level


def test_repeated_sample_repaints_only_after_freeze():
    history = WaveHistory()
    assert history.push(15, 0.2, 15)
    assert not history.push(15, 0.2, 15)
    assert history.freeze()
    assert not history.freeze()
    assert history.push(15, 0.2, 15)
    assert history.samples == [(15, 0.2)]


def test_same_timestamp_replaces_level_and_keeps_six_seconds():
    history = WaveHistory()
    history.push(8, 0.4, 8)
    history.push(9, -1, 9)
    history.push(15, 0.2, 15)
    history.push(15, 1.5, 15)
    assert history.samples == [(9, 0), (15, 1)]


@pytest.mark.parametrize(
    "payload", ['{"ts": 50, "level": NaN}', "[]", "null", "bad data"]
)
def test_invalid_level_is_idle(monkeypatch, tmp_path, payload):
    from type_as_you_speak import monitor_state

    monkeypatch.setattr(monitor_state.time, "time", lambda: 50)
    path = tmp_path / "level.json"
    path.write_text(payload)
    assert read_level(path) is None
