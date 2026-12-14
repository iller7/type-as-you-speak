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


def test_model_available_checks_the_cache(monkeypatch):
    monkeypatch.setattr(
        model_cache,
        "cached_model_path",
        lambda name: ("/cache/" + name) if name == "small.en" else None,
    )
    assert gui_system._model_available("small.en") is True
    assert gui_system._model_available("large-v3") is False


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


def test_amd_gpu_reads_rocm_smi(monkeypatch):
    monkeypatch.setattr(
        gui_system.subprocess,
        "run",
        lambda cmd, **kw: SimpleNamespace(stdout="Card[0] - AMD Radeon RX 7900 XTX\n"),
    )
    assert gui_system._amd_gpu() == "AMD Radeon RX 7900 XTX"


def test_amd_gpu_falls_back_to_the_lspci_bracket_name(monkeypatch):
    def _run(cmd, **kw):
        if cmd[0] == "rocm-smi":
            raise OSError("no rocm-smi")
        return SimpleNamespace(
            stdout=(
                "01:00.0 VGA compatible controller: "
                "Advanced Micro Devices, Inc. [AMD/ATI] Radeon RX 7900 XTX [Radeon RX 7900 XTX]\n"
            )
        )

    monkeypatch.setattr(gui_system.subprocess, "run", _run)
    assert gui_system._amd_gpu() == "Radeon RX 7900 XTX"


def test_amd_gpu_none_when_no_amd_controller(monkeypatch):
    def _run(cmd, **kw):
        if cmd[0] == "rocm-smi":
            raise OSError("no rocm-smi")
        return SimpleNamespace(
            stdout="01:00.0 VGA compatible controller: Intel Corporation UHD\n"
        )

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
