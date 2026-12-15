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


def test_download_routes_to_the_engine_provider(monkeypatch):
    """engines.download is the engine-aware entry behind `tays download`
    and the GUI Download button (issue #274 step 5): the engine name picks
    the download twin, an explicit model name crosses the boundary."""
    from type_as_you_speak import granite_asr, model_cache

    calls = []
    monkeypatch.setattr(
        model_cache,
        "download_command",
        lambda model, force=False: calls.append(("whisper", model, force)) or 0,
    )
    monkeypatch.setattr(
        granite_asr,
        "download_granite",
        lambda name, force=False: calls.append(("granite", name, force)) or 0,
    )
    assert engines.download("whisper", "small.en") == 0
    assert engines.download("granite", "470m", force=True) == 0
    assert calls == [("whisper", "small.en", False), ("granite", "470m", True)]


def test_register_makes_an_engine_resolvable(monkeypatch):
    provider = engines.EngineProvider(
        name="test-engine", has_word_timestamps=False, build=lambda: object()
    )
    monkeypatch.setitem(engines._PROVIDERS, "test-engine", provider)
    assert engines.get("test-engine") is provider
    assert "test-engine" in engines.names()
    assert provider.injects_hotwords is False  # the default: no prompt API
