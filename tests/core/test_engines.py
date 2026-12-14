"""The engine registry — the seam the config `engine` key resolves through."""

import pytest

from type_as_you_speak import engines


def test_whisper_is_the_first_registered_engine():
    assert "whisper" in engines.names()
    provider = engines.get("whisper")
    assert provider.has_word_timestamps is True
    assert provider.injects_hotwords is True  # whisper feeds hotwords into the decode
    assert provider.label() == "Whisper"


def test_get_unknown_engine_raises_a_clear_error():
    with pytest.raises(KeyError, match="unknown engine"):
        engines.get("not-an-engine")


def test_register_makes_an_engine_resolvable(monkeypatch):
    provider = engines.EngineProvider(
        name="test-engine", has_word_timestamps=False, build=lambda: object()
    )
    monkeypatch.setitem(engines._PROVIDERS, "test-engine", provider)
    assert engines.get("test-engine") is provider
    assert "test-engine" in engines.names()
    assert provider.injects_hotwords is False  # the default: no prompt API
