"""GPU detection — the one owner (gpus.py, #784).

The four surfaces used to answer "which GPU is present, and what is it
called" with four independent probes, each collapsing "probe failed"
into "no GPU" — a broken nvidia-smi or a missing lspci read as absence.
These tests pin the owner's contract: the three states per probe
failure mode (missing binary, nonzero exit, timeout), absence asserted
only by a working probe that saw nothing, and reasons that name the
tool and the failure kind — never the tool's stderr (it can carry
machine detail)."""

import subprocess
from types import SimpleNamespace

import pytest

from type_as_you_speak import gpus


@pytest.fixture(autouse=True)
def fresh_cache():
    # The owner caches per process; every test starts from no evidence.
    gpus.clear_cache()
    yield
    gpus.clear_cache()


def _run(monkeypatch, outcomes):
    """A subprocess.run stand-in keyed by the command's first word. An
    outcome is a returncode/stdout pair or an exception to raise."""
    calls = []

    def fake_run(argv, **kwargs):
        calls.append(argv[0])
        outcome = outcomes[argv[0]]
        if isinstance(outcome, BaseException):
            raise outcome
        returncode, stdout = outcome
        return SimpleNamespace(returncode=returncode, stdout=stdout, stderr="")

    monkeypatch.setattr(gpus.subprocess, "run", fake_run)
    return calls


LSPCI_AMD = (
    "03:00.0 VGA compatible controller: Advanced Micro Devices, Inc. "
    "[AMD/ATI] Radeon RX 7900 XTX [Radeon RX 7900 XTX]\n"
)
LSPCI_NO_AMD = "00:02.0 VGA compatible controller: Intel Corporation UHD Graphics\n"
ROCM_PRODUCT = "GPU[0] : Card Series: Radeon RX 7900 XTX\n"


# ---- NVIDIA probe: the three states per failure mode --------------------------


def test_nvidia_probe_found_from_a_working_probe(monkeypatch):
    _run(monkeypatch, {"nvidia-smi": (0, "NVIDIA GeForce RTX 5090\n")})
    result = gpus.probe_nvidia()
    assert result.state is gpus.ProbeState.FOUND
    assert result.name == "NVIDIA GeForce RTX 5090"
    assert result.reason is None


def test_nvidia_probe_none_is_a_working_probe_that_saw_nothing(monkeypatch):
    _run(monkeypatch, {"nvidia-smi": (0, "")})
    assert gpus.probe_nvidia().state is gpus.ProbeState.NONE


def test_nvidia_probe_missing_binary_is_unknown_not_absence(monkeypatch):
    # No nvidia-smi AND no loaded driver: the probe could not run —
    # absence cannot be claimed (the driver simply may not be loaded).
    _run(monkeypatch, {"nvidia-smi": FileNotFoundError(2, "no nvidia-smi")})
    monkeypatch.setattr(gpus, "_driver_dir_present", lambda: False)
    result = gpus.probe_nvidia()
    assert result.state is gpus.ProbeState.UNKNOWN
    assert "nvidia-smi" in result.reason
    assert result.name is None


def test_nvidia_probe_nonzero_exit_is_unknown(monkeypatch):
    _run(monkeypatch, {"nvidia-smi": (1, "")})
    monkeypatch.setattr(gpus, "_driver_dir_present", lambda: False)
    result = gpus.probe_nvidia()
    assert result.state is gpus.ProbeState.UNKNOWN
    assert "1" in result.reason  # the exit code, named


def test_nvidia_probe_timeout_is_unknown(monkeypatch):
    _run(monkeypatch, {"nvidia-smi": subprocess.TimeoutExpired("nvidia-smi", 5)})
    monkeypatch.setattr(gpus, "_driver_dir_present", lambda: False)
    assert gpus.probe_nvidia().state is gpus.ProbeState.UNKNOWN


def test_nvidia_probe_driver_dir_is_evidence_of_a_card(monkeypatch):
    # The loaded driver is independent evidence: a failed probe plus
    # /proc/driver/nvidia reports the card, never unknown (#784 keeps
    # gpu_setup's evidence rule).
    _run(monkeypatch, {"nvidia-smi": FileNotFoundError(2, "no nvidia-smi")})
    monkeypatch.setattr(gpus, "_driver_dir_present", lambda: True)
    result = gpus.probe_nvidia()
    assert result.state is gpus.ProbeState.FOUND
    assert "driver present" in result.name


def test_nvidia_probe_reasons_never_echo_the_tool_output(monkeypatch):
    # The reason names the tool and the failure kind only — a broken
    # tool's stderr can carry machine detail (#784's logging contract).
    _run(monkeypatch, {"nvidia-smi": (2, "some stderr-ish detail")})
    monkeypatch.setattr(gpus, "_driver_dir_present", lambda: False)
    result = gpus.probe_nvidia()
    assert result.state is gpus.ProbeState.UNKNOWN
    assert "some stderr-ish detail" not in (result.reason or "")


def test_nvidia_probe_is_cached_per_process(monkeypatch):
    calls = _run(monkeypatch, {"nvidia-smi": (0, "NVIDIA GeForce RTX 5090\n")})
    gpus.probe_nvidia()
    gpus.probe_nvidia()
    assert len(calls) == 1, "the 1 Hz status poll must not re-probe"
    gpus.clear_cache()
    gpus.probe_nvidia()
    assert len(calls) == 2


# ---- AMD probe: lspci first, rocm-smi the fallback -----------------------------


def test_amd_probe_found_from_lspci_takes_the_product_bracket(monkeypatch):
    _run(monkeypatch, {"lspci": (0, LSPCI_AMD)})
    result = gpus.probe_amd()
    assert result.state is gpus.ProbeState.FOUND
    assert result.name == "Radeon RX 7900 XTX"


def test_amd_probe_none_is_a_working_lspci_without_an_amd_line(monkeypatch):
    _run(monkeypatch, {"lspci": (0, LSPCI_NO_AMD)})
    assert gpus.probe_amd().state is gpus.ProbeState.NONE


def test_amd_probe_falls_back_to_rocm_smi_when_lspci_cannot_run(monkeypatch):
    _run(
        monkeypatch,
        {
            "lspci": FileNotFoundError(2, "no lspci"),
            "rocm-smi": (0, ROCM_PRODUCT),
        },
    )
    result = gpus.probe_amd()
    assert result.state is gpus.ProbeState.FOUND
    assert result.name == "Radeon RX 7900 XTX"


def test_amd_probe_both_tools_missing_is_unknown_not_absence(monkeypatch):
    _run(
        monkeypatch,
        {
            "lspci": FileNotFoundError(2, "no lspci"),
            "rocm-smi": FileNotFoundError(2, "no rocm-smi"),
        },
    )
    result = gpus.probe_amd()
    assert result.state is gpus.ProbeState.UNKNOWN
    assert "lspci" in result.reason and "rocm-smi" in result.reason


def test_amd_probe_working_rocm_smi_without_a_card_is_none(monkeypatch):
    _run(monkeypatch, {"lspci": (1, ""), "rocm-smi": (0, "no applicable devices\n")})
    assert gpus.probe_amd().state is gpus.ProbeState.NONE


def test_amd_probe_lspci_nonzero_plus_rocm_timeout_is_unknown(monkeypatch):
    _run(
        monkeypatch,
        {
            "lspci": (1, ""),
            "rocm-smi": subprocess.TimeoutExpired("rocm-smi", 8),
        },
    )
    result = gpus.probe_amd()
    assert result.state is gpus.ProbeState.UNKNOWN
    assert "lspci" in result.reason and "rocm-smi" in result.reason


# ---- the consumer convenience ------------------------------------------------


def test_found_flag_tracks_the_state():
    # Consumers gate on "a card was confirmed": one flag, one meaning.
    assert gpus.GpuProbe(gpus.ProbeState.FOUND, name="X").found is True
    assert gpus.GpuProbe(gpus.ProbeState.NONE).found is False
    assert gpus.GpuProbe(gpus.ProbeState.UNKNOWN, reason="r").found is False


# ---- the descriptive name (status-line decoration) -----------------------------


def test_gpu_name_prefers_nvidia_then_amd(monkeypatch):
    _run(
        monkeypatch,
        {
            "nvidia-smi": (0, "NVIDIA GeForce RTX 5090\n"),
            "lspci": (0, LSPCI_AMD),
        },
    )
    assert gpus.gpu_name() == "NVIDIA GeForce RTX 5090"
    gpus.clear_cache()
    _run(monkeypatch, {"nvidia-smi": (1, ""), "lspci": (0, LSPCI_AMD)})
    monkeypatch.setattr(gpus, "_driver_dir_present", lambda: False)
    assert gpus.gpu_name() == "Radeon RX 7900 XTX"
    gpus.clear_cache()
    _run(monkeypatch, {"nvidia-smi": (0, ""), "lspci": (0, LSPCI_NO_AMD)})
    assert gpus.gpu_name() is None
