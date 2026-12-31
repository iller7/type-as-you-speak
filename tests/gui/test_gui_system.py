"""GUI system probing (gui_system.py): icon, HF cache path, model
availability, and GPU detection (NVIDIA/AMD/CTranslate2 count). Stubbed at
the subprocess/import boundary so no real GPU is queried. Name→repo
resolution is model_cache's alone (#805) — see test_model_cache.py."""

from types import SimpleNamespace

from type_as_you_speak import gui_system, model_cache


# ---- icon / HF cache ---------------------------------------------------------


def test_icon_is_found_in_the_package():
    assert gui_system._icon() is not None, (
        "the package's icons folder ships type-as-you-speak.svg"
    )


def test_hf_hub_dir_follows_the_cache_root(monkeypatch):
    import pathlib

    monkeypatch.setattr(model_cache, "cache_root", lambda: pathlib.Path("/tmp/hf"))
    assert gui_system._hf_hub_dir() == pathlib.Path("/tmp/hf")


# ---- model resolution + availability ----------------------------------------


def test_the_gui_does_not_guess_repos():
    # #805: one name→repo resolver lives in model_cache (the cache owner);
    # the GUI displays its answer or "unknown", never a guess of its own.
    # The convention-based guess (Systran/faster-whisper-<name>) must not
    # reappear in any GUI module — the download path refuses names it does
    # not know, so a guessed repo is a display the action cannot honour.
    from pathlib import Path

    import type_as_you_speak

    pkg = Path(type_as_you_speak.__file__).parent
    offenders = []
    for path in sorted(pkg.glob("gui*.py")) + [pkg / "monitor.py"]:
        src = path.read_text(encoding="utf-8")
        if "Systran/faster-whisper-" in src or "_model_repo" in src:
            offenders.append(path.name)
    assert not offenders, (
        f"the GUI must not guess or re-export a repo guesser: {offenders}"
    )


def test_model_available_checks_the_cache(monkeypatch):
    monkeypatch.setattr(
        model_cache,
        "cached_model_path",
        lambda name: ("/cache/" + name) if name == "small.en" else None,
    )
    assert gui_system._model_available("small.en") is True
    assert gui_system._model_available("large-v3") is False


def test_granite_available_checks_the_cache(monkeypatch):
    from type_as_you_speak import granite_asr

    monkeypatch.setattr(
        granite_asr,
        "cached_granite",
        lambda name: ("/cache/" + name) if name == "granite-speech-470m" else None,
    )
    assert gui_system._granite_available("granite-speech-470m") is True
    assert gui_system._granite_available("granite-speech-other") is False


def test_parakeet_available_checks_the_cache(monkeypatch):
    from type_as_you_speak import parakeet_asr

    monkeypatch.setattr(
        parakeet_asr,
        "cached_parakeet",
        lambda name: ("/cache/" + name) if name == "parakeet-tdt-0.6b-v3" else None,
    )
    assert gui_system._parakeet_available("parakeet-tdt-0.6b-v3") is True
    assert gui_system._parakeet_available("parakeet-tdt-other") is False


def test_cohere_available_checks_the_cache(monkeypatch):
    from type_as_you_speak import cohere_asr

    monkeypatch.setattr(
        cohere_asr,
        "cached_cohere",
        lambda name: ("/cache/" + name) if name == "2.0-nano" else None,
    )
    assert gui_system._cohere_available("2.0-nano") is True
    assert gui_system._cohere_available("2.0") is False


def test_any_model_cached_reads_every_engine(monkeypatch):
    """#1083 QA walk: the journey's first-run signal is the machine's
    cache, composed from the four availability checks — any engine's
    weights count (the multilingual twins are separate cache entries),
    and a machine with nothing cached reports first-run."""
    from type_as_you_speak import cohere_asr, granite_asr, gui_data, parakeet_asr

    cached: dict[str, set[str]] = {
        "whisper": set(),
        "granite": set(),
        "parakeet": set(),
        "cohere": set(),
    }

    def _stub(engine):
        return lambda name: f"/cache/{name}" if name in cached[engine] else None

    monkeypatch.setattr(model_cache, "cached_model_path", _stub("whisper"))
    monkeypatch.setattr(granite_asr, "cached_granite", _stub("granite"))
    monkeypatch.setattr(parakeet_asr, "cached_parakeet", _stub("parakeet"))
    monkeypatch.setattr(cohere_asr, "cached_cohere", _stub("cohere"))

    assert gui_system._any_model_cached() is False  # nothing cached anywhere
    cached["whisper"].add("small")  # the multilingual twin counts
    assert gui_system._any_model_cached() is True
    cached["whisper"].clear()
    cached["cohere"].add("2.0-nano")
    assert gui_system._any_model_cached() is True
    cached["cohere"].clear()
    # The torch engines' standard weights come from the engine modules'
    # own lists — the signal follows the truth, not a hardcoded name.
    cached["granite"].add(next(iter(gui_data._granite_sizes())))
    assert gui_system._any_model_cached() is True
    cached["granite"].clear()
    cached["parakeet"].add(next(iter(gui_data._parakeet_sizes())))
    assert gui_system._any_model_cached() is True


def test_gpu_count_reads_the_installed_ctranslate2(monkeypatch):
    import sys

    monkeypatch.setitem(
        sys.modules, "ctranslate2", SimpleNamespace(get_cuda_device_count=lambda: 2)
    )
    assert gui_system._gpu_count() == 2


def test_gpu_count_none_when_ctranslate2_is_missing(monkeypatch):
    import sys

    monkeypatch.setitem(sys.modules, "ctranslate2", None)  # forces ImportError
    assert gui_system._gpu_count() is None
