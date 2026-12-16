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


@pytest.mark.parametrize("name", ["granite", "parakeet"])
@pytest.mark.parametrize("device", ["auto", "cpu"])
def test_failed_cpu_load_does_not_report_a_ready_device(
    monkeypatch, capsys, name, device
):
    """A failed forced or fallback load must leave session state untouched."""
    import importlib
    from types import SimpleNamespace

    from type_as_you_speak import runtime

    adapter = importlib.import_module(f"type_as_you_speak.{name}_asr")

    def fail(*args, **kwargs):
        raise OSError("missing processor")

    torch = SimpleNamespace(
        float32="float32", cuda=SimpleNamespace(is_available=lambda: False)
    )
    processor = SimpleNamespace(from_pretrained=fail)
    monkeypatch.setattr(adapter, "_packages", lambda: (torch, None, processor))
    monkeypatch.setattr(runtime, "CFG", {"device": device, "strict_offline": True})
    monkeypatch.setattr(runtime, "RUNTIME", {})
    with pytest.raises(OSError, match="missing processor"):
        engines.get(name).build()
    assert runtime.RUNTIME == {}
    assert "on cpu (float32)" not in capsys.readouterr().err
