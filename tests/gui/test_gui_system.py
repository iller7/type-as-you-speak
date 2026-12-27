"""GUI system probing (gui_system.py): icon, HF cache path, model-repo
resolution, model availability, and GPU detection (NVIDIA/AMD/CTranslate2
count). Stubbed at the subprocess/import boundary so no real GPU is queried."""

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


def test_model_repo_uses_faster_whisper_own_mapping():
    # large-v3-turbo is NOT a Systran repo — faster-whisper's table wins.
    assert gui_system._model_repo("large-v3-turbo") == (
        "mobiuslabsgmbh/faster-whisper-large-v3-turbo"
    )
    assert gui_system._model_repo("base.en") == "Systran/faster-whisper-base.en"


def test_model_repo_passes_a_full_owner_repo_through():
    assert gui_system._model_repo("myuser/mycustom-model") == "myuser/mycustom-model"


def test_model_repo_defaults_unknown_bare_names_to_systran():
    assert gui_system._model_repo("somecustom") == "Systran/faster-whisper-somecustom"


def test_model_repo_falls_back_when_the_mapping_import_fails(monkeypatch):
    import sys

    # A None entry in sys.modules halts the import with ImportError — the
    # same boundary trick the gpu_count tests use — so a broken
    # faster-whisper install lands in the except branch and still
    # resolves a repo instead of crashing the settings window.
    monkeypatch.setitem(sys.modules, "faster_whisper.utils", None)
    assert gui_system._model_repo("somecustom") == "Systran/faster-whisper-somecustom"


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


# ---- GPU detection -----------------------------------------------------------


def test_nvidia_gpu_reads_nvidia_smi(monkeypatch):
    monkeypatch.setattr(
        gui_system.subprocess,
        "run",
        lambda cmd, **kw: SimpleNamespace(stdout="NVIDIA GeForce RTX 5090\n"),
    )
    assert gui_system._nvidia_gpu() == "NVIDIA GeForce RTX 5090"


def test_nvidia_gpu_none_when_unavailable(monkeypatch):
    def _run(cmd, **kw):
        raise OSError("no nvidia-smi")

    monkeypatch.setattr(gui_system.subprocess, "run", _run)
    assert gui_system._nvidia_gpu() is None


def test_amd_gpu_prefers_the_lspci_bracket_name_over_rocm_smi(monkeypatch):
    # The APU field choice: rocm-smi's "Card Series" on an APU is the host
    # CPU's name, so the lspci bracket label — the GPU's own product name —
    # wins whenever lspci reports the card. Both outputs use the real
    # shapes from this machine's stack (fixture values).
    def _run(cmd, **kw):
        if cmd[0] == "rocm-smi":
            return SimpleNamespace(
                stdout="GPU[0]\t\t: Card Series:\t\t"
                "AMD Ryzen 7 9700X 8-Core Processor\n"
            )
        return SimpleNamespace(
            stdout=(
                "0e:00.0 VGA compatible controller: Advanced Micro Devices, "
                "Inc. [AMD/ATI] Granite Ridge [Radeon 610M] (rev c5)\n"
            )
        )

    monkeypatch.setattr(gui_system.subprocess, "run", _run)
    assert gui_system._amd_gpu() == "Radeon 610M"


def test_amd_gpu_reads_rocm_smi_when_lspci_is_absent(monkeypatch):
    # The fallback for a machine without lspci, in the tab-separated shape
    # rocm-smi 7.x prints (synthetic fixture in the verified format).
    def _run(cmd, **kw):
        if cmd[0] == "rocm-smi":
            return SimpleNamespace(
                stdout="GPU[0]\t\t: Card Series:\t\tAMD Radeon RX 7900 XTX\n"
            )
        raise OSError("no lspci")

    monkeypatch.setattr(gui_system.subprocess, "run", _run)
    assert gui_system._amd_gpu() == "AMD Radeon RX 7900 XTX"


def test_amd_gpu_reads_rocm_smi_when_lspci_lists_no_amd_card(monkeypatch):
    def _run(cmd, **kw):
        if cmd[0] == "rocm-smi":
            return SimpleNamespace(
                stdout="GPU[0]\t\t: Card Series:\t\tAMD Radeon RX 7900 XTX\n"
            )
        return SimpleNamespace(
            stdout="01:00.0 VGA compatible controller: Intel Corporation UHD\n"
        )

    monkeypatch.setattr(gui_system.subprocess, "run", _run)
    assert gui_system._amd_gpu() == "AMD Radeon RX 7900 XTX"


def test_amd_gpu_none_when_no_amd_controller(monkeypatch):
    def _run(cmd, **kw):
        if cmd[0] == "rocm-smi":
            raise OSError("no rocm-smi")
        return SimpleNamespace(
            stdout="01:00.0 VGA compatible controller: Intel Corporation UHD\n"
        )

    monkeypatch.setattr(gui_system.subprocess, "run", _run)
    assert gui_system._amd_gpu() is None


def test_amd_gpu_none_when_rocm_smi_is_unparseable_and_lspci_has_no_amd(monkeypatch):
    def _run(cmd, **kw):
        if cmd[0] == "rocm-smi":
            # It ran, but no "Card Series:" line to parse.
            return SimpleNamespace(stdout="ROCm System Management Tool\n")
        return SimpleNamespace(
            stdout="01:00.0 VGA compatible controller: Intel Corporation UHD\n"
        )

    monkeypatch.setattr(gui_system.subprocess, "run", _run)
    assert gui_system._amd_gpu() is None


def test_amd_gpu_none_when_both_detection_tools_fail(monkeypatch):
    def _run(cmd, **kw):
        raise OSError(f"no {cmd[0]}")

    monkeypatch.setattr(gui_system.subprocess, "run", _run)
    assert gui_system._amd_gpu() is None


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
