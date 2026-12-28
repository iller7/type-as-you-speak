"""The engine registry — the seam the config `engine` key resolves through."""

import pytest

from type_as_you_speak import engines


def test_get_imports_a_lazy_engine_module_on_request(monkeypatch):
    """Name resolution falls back to the lazy import: a valid config name
    the registry has not loaded yet resolves by importing its engine module
    — the package-relative form, so the sibling resolves against the package
    (the registry module itself is not a package)."""
    import importlib
    from types import SimpleNamespace

    calls = []

    def fake_import(name, package=None):
        calls.append((name, package))
        # What the engine module's own registration does: put the provider
        # in the registry so the lookup that follows finds it.
        engines._PROVIDERS["granite"] = engines.EngineProvider(
            name="granite", has_word_timestamps=False, build=lambda: object()
        )
        return SimpleNamespace(__name__=name)

    # The lazy path only runs while the engine is unregistered: a registry
    # copy without granite (monkeypatch restores the real one).
    unregistered = {k: v for k, v in engines._PROVIDERS.items() if k != "granite"}
    monkeypatch.setattr(engines, "_PROVIDERS", unregistered)
    monkeypatch.setattr(importlib, "import_module", fake_import)

    provider = engines.get("granite")
    assert calls == [(".granite_asr", "type_as_you_speak")]
    assert provider is unregistered["granite"]


def test_get_prefers_a_registered_engine_over_the_lazy_import(monkeypatch):
    """Fallback ordering: a registered name resolves directly — the lazy
    import only runs for a valid name the registry has not loaded yet."""
    import importlib

    def fail_import(*args, **kwargs):
        pytest.fail("a registered engine must not trigger a lazy import")

    monkeypatch.setattr(importlib, "import_module", fail_import)
    assert engines.get("whisper") is engines._PROVIDERS["whisper"]


def test_names_lists_registered_engines_before_the_lazy_ones(monkeypatch):
    """The names() fallback ordering: registered providers first (in
    registration order), then the lazy-only names; a name that is both
    registered and lazy lists once, at its registered position."""
    monkeypatch.setattr(
        engines, "_LAZY_MODULES", {"lazy-b": "b_mod", "lazy-a": "a_mod"}
    )
    monkeypatch.setattr(
        engines, "_PROVIDERS", {"whisper": object(), "lazy-b": object()}
    )
    assert engines.names() == ("whisper", "lazy-b", "lazy-a")


def test_unknown_engine_error_says_none_when_the_registry_is_empty(monkeypatch):
    """The unknown-engine error lists what is registered — or states that
    there are none when the registry holds nothing at all."""
    monkeypatch.setattr(engines, "_PROVIDERS", {})
    monkeypatch.setattr(engines, "_LAZY_MODULES", {})
    with pytest.raises(KeyError, match=r"registered: none\)"):
        engines.get("ghost")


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


def test_download_refuses_an_engine_without_a_download_path(monkeypatch):
    """An engine that declares no download path refuses `tays download`
    with a clear KeyError instead of silently succeeding."""
    monkeypatch.setitem(
        engines._PROVIDERS,
        "no-download",
        engines.EngineProvider(
            name="no-download", has_word_timestamps=False, build=lambda: object()
        ),
    )
    with pytest.raises(KeyError, match="has no download path"):
        engines.download("no-download")


def test_whisper_warmup_consumes_the_segment_generator():
    """The throwaway warmup decode must actually decode (#553):
    faster-whisper's transcribe() returns a (generator, info) pair and
    CTranslate2 loads its GPU runtime libraries at the first inference —
    an unconsumed generator runs no inference at all, so a broken runtime
    passes the warmup untouched."""
    from types import SimpleNamespace

    from type_as_you_speak import runtime

    decoded = []

    def transcribe(audio, **kwargs):
        def segments():
            decoded.append((len(audio), kwargs.get("language")))
            yield SimpleNamespace(text="", start=0.0, end=0.0, words=[])

        return segments(), None

    engines.get("whisper").warmup(SimpleNamespace(transcribe=transcribe))
    assert decoded == [(runtime.SR * 2, runtime.LANG)]


def test_failure_categories_are_one_vocabulary_with_one_string_form():
    """#799: the classification is a single point — ``classify_error``
    returns the vocabulary member and ``error_detail`` is its string form.
    A consumer branching on the member cannot be broken by a reworded
    category, and this battery pins every member to its documented string:
    the wording is user-facing and must not drift by accident."""
    from type_as_you_speak.engines import FailureKind, classify_error, error_detail

    assert {member.value for member in FailureKind} == {
        "not cached",
        "permission denied",
        "missing dependency",
        "missing file",
        "insufficient memory",
        "GPU runtime library missing or unloadable",
        "device unavailable",
        "backend failure",
    }
    cases = [
        (PermissionError("no"), FailureKind.PERMISSION),
        (ImportError("no module"), FailureKind.DEPENDENCY),
        (FileNotFoundError("no file"), FailureKind.FILE),
        (MemoryError(), FailureKind.MEMORY),
        (RuntimeError("CUDA out of memory"), FailureKind.MEMORY),
        # The realistic #553 first-inference message: the precise pattern
        # wins over the generic device tokens it also carries.
        (
            RuntimeError("Library libcublas.so.12 is not found or cannot be loaded"),
            FailureKind.RUNTIME_LIBRARY,
        ),
        (RuntimeError("CUDA driver version is insufficient"), FailureKind.DEVICE),
        (RuntimeError("boom"), FailureKind.BACKEND),
    ]
    for error, kind in cases:
        assert classify_error(error) is kind
        # The string form IS the member's value — one wording, one owner.
        assert error_detail(error) == kind.value
    # Every member is reachable through the classifier except the one the
    # setup ladder assigns itself (models.py owns the hint constant whose
    # identity marks a cache miss).
    assert {classify_error(error) for error, _ in cases} == set(FailureKind) - {
        FailureKind.NOT_CACHED
    }
