# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""The GPU runtime fixer (issue #559): detect, plan, apply — with consent.
The contract under test: a detected card proves nothing about the runtime
libraries (#553), the fix installs only into the app's own environment,
every command is printed before it runs, AMD guidance is printed but never
executed, and declining — or a non-interactive run — leaves the environment
exactly as it was. A hybrid machine's AMD card is not the dictation GPU and
gets no remedy of its own. The probes are patched so the tests never touch
the real machine."""

import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

from type_as_you_speak import gpu_setup


def _state(**overrides):
    base = dict(
        nvidia=None,
        amd=None,
        amd_usable=False,
        runtime_present=True,
        venv_python=Path("/venv/bin/python"),
        native_package=False,
        uv=True,
        x86_64=True,
        # Non-empty by default: the install branch is the common case.
        # No-lock (fail-closed) tests pass lock_versions={} explicitly.
        lock_versions={"nvidia-cublas-cu12": "1.2.3"},
    )
    base.update(overrides)
    return gpu_setup.State(**base)


def _no_run(monkeypatch):
    """Make any subprocess call fail the test loudly."""

    def forbidden(*args, **kwargs):
        raise AssertionError(f"the GPU fixer ran a command without consent: {args}")

    monkeypatch.setattr(gpu_setup.subprocess, "run", forbidden)


def _record_run(monkeypatch, returncode=0, stderr=b""):
    """Record subprocess calls; return the list they landed in."""
    calls = []

    def fake_run(argv, **kwargs):
        calls.append(argv)
        return subprocess.CompletedProcess(argv, returncode, b"", stderr)

    monkeypatch.setattr(gpu_setup.subprocess, "run", fake_run)
    return calls


def _fake_detect(monkeypatch, initial, final=None):
    """detect() answers with initial first, then final (initial again when
    omitted) — the fixer re-probes after applying, it never assumes."""
    remaining = [initial] if final is None else [initial, final]

    def fake_detect():
        return remaining.pop(0) if len(remaining) > 1 else remaining[0]

    monkeypatch.setattr(gpu_setup, "detect", fake_detect)


def _stub_proof(monkeypatch, failures=(), loaded=0):
    """Pin the load proof's answer (#561) — the report tests test the
    report, never the host's site-packages."""

    def fake_prove():
        return list(failures), loaded

    monkeypatch.setattr(gpu_setup, "_prove_runtime_loads", fake_prove)


def _forbid_proof(monkeypatch):
    """The load proof must not run on a route that installs nothing."""

    def forbidden():
        raise AssertionError("the fixer ran the load proof without applying an install")

    monkeypatch.setattr(gpu_setup, "_prove_runtime_loads", forbidden)


def _stub_probes(
    monkeypatch,
    nvidia=None,
    amd=None,
    gpu_count=None,
    runtime=True,
    venv=None,
    uv=False,
    machine="x86_64",
    lock=None,
    prefix=None,
):
    """Patch every probe detect() runs, so the routing rules are tested
    against known answers and nothing reads the real machine."""
    monkeypatch.setattr(gpu_setup, "_nvidia_gpu", lambda: nvidia)
    monkeypatch.setattr(gpu_setup, "_amd_gpu", lambda: amd)
    monkeypatch.setattr(gpu_setup, "_gpu_count", lambda: gpu_count)
    monkeypatch.setattr(gpu_setup, "_venv_python", lambda: venv)
    monkeypatch.setattr(gpu_setup, "_lock_versions", lambda: lock or {})
    monkeypatch.setattr(gpu_setup.models, "cuda_runtime_present", lambda: runtime)
    monkeypatch.setattr(
        gpu_setup.shutil,
        "which",
        lambda name: "/usr/bin/uv" if uv else None,
    )
    monkeypatch.setattr(gpu_setup.platform, "machine", lambda: machine)
    if prefix is not None:
        monkeypatch.setattr(gpu_setup.sys, "prefix", prefix)


# ---- detection: the card probes, degraded and honest -----------------------


def test_nvidia_probe_reads_smi_then_proc(monkeypatch):
    # install.sh's probe, mirrored: nvidia-smi -L gates, the query names.
    monkeypatch.setattr(gpu_setup.shutil, "which", lambda name: "/usr/bin/nvidia-smi")
    results = {
        ("nvidia-smi", "-L"): subprocess.CompletedProcess([], 0, b"", b""),
        (
            "nvidia-smi",
            "--query-gpu=name",
            "--format=csv,noheader",
        ): subprocess.CompletedProcess([], 0, "NVIDIA GeForce RTX 5090\n", ""),
    }
    monkeypatch.setattr(
        gpu_setup.subprocess, "run", lambda argv, **kw: results[tuple(argv)]
    )
    assert gpu_setup._nvidia_gpu() == "NVIDIA GeForce RTX 5090"


def test_nvidia_probe_degrades_to_the_driver_proc_dir(monkeypatch):
    # No working smi (absent, or it fails): the driver's proc dir still
    # proves a card — install.sh's fallback, mirrored.
    monkeypatch.setattr(gpu_setup.shutil, "which", lambda name: None)
    monkeypatch.setattr(
        gpu_setup, "Path", lambda p: SimpleNamespace(is_dir=lambda: True)
    )
    assert gpu_setup._nvidia_gpu() == "NVIDIA GPU (driver present)"


def test_nvidia_probe_finds_nothing_without_a_card(monkeypatch):
    monkeypatch.setattr(gpu_setup.shutil, "which", lambda name: None)
    monkeypatch.setattr(
        gpu_setup, "Path", lambda p: SimpleNamespace(is_dir=lambda: False)
    )
    assert gpu_setup._nvidia_gpu() is None


def test_nvidia_probe_degrades_when_smi_fails(monkeypatch):
    # smi present but failing: the driver's proc dir still proves a card.
    monkeypatch.setattr(gpu_setup.shutil, "which", lambda name: "/usr/bin/nvidia-smi")
    monkeypatch.setattr(
        gpu_setup.subprocess,
        "run",
        lambda argv, **kw: subprocess.CompletedProcess(argv, 1, b"", b""),
    )
    monkeypatch.setattr(
        gpu_setup, "Path", lambda p: SimpleNamespace(is_dir=lambda: True)
    )
    assert gpu_setup._nvidia_gpu() == "NVIDIA GPU (driver present)"


def test_nvidia_probe_survives_a_raising_smi(monkeypatch):
    monkeypatch.setattr(gpu_setup.shutil, "which", lambda name: "/usr/bin/nvidia-smi")

    def boom(argv, **kwargs):
        raise OSError("smi is broken")

    monkeypatch.setattr(gpu_setup.subprocess, "run", boom)
    monkeypatch.setattr(
        gpu_setup, "Path", lambda p: SimpleNamespace(is_dir=lambda: False)
    )
    assert gpu_setup._nvidia_gpu() is None


def test_nvidia_probe_names_the_card_or_says_gpu(monkeypatch):
    # -L lists the card; the query names it — an empty name still means a
    # card is there.
    monkeypatch.setattr(gpu_setup.shutil, "which", lambda name: "/usr/bin/nvidia-smi")
    results = {
        ("nvidia-smi", "-L"): subprocess.CompletedProcess([], 0, b"", b""),
        (
            "nvidia-smi",
            "--query-gpu=name",
            "--format=csv,noheader",
        ): subprocess.CompletedProcess([], 0, "\n", ""),
    }
    monkeypatch.setattr(
        gpu_setup.subprocess, "run", lambda argv, **kw: results[tuple(argv)]
    )
    assert gpu_setup._nvidia_gpu() == "NVIDIA GPU"


def test_amd_probe_prefers_the_lspci_bracket_name(monkeypatch):
    # gui_system._amd_gpu mirrored. The APU field choice: rocm-smi's
    # "Card Series" on an APU is the host CPU's name, so the lspci bracket
    # label wins whenever lspci reports the card — even though the fixed
    # regex parses the Card Series line just fine. Both outputs use the
    # real shapes from this machine's stack (fixture values).
    def fake_run(argv, **kwargs):
        if argv[0] == "rocm-smi":
            return subprocess.CompletedProcess(
                argv,
                0,
                "GPU[0]\t\t: Card Series:\t\tAMD Ryzen 7 9700X 8-Core Processor\n",
                "",
            )
        return subprocess.CompletedProcess(
            argv,
            0,
            "01:00.0 VGA compatible controller: NVIDIA Corporation GB202 "
            "[GeForce RTX 5090] (rev a1)\n"
            "0e:00.0 VGA compatible controller: Advanced Micro Devices, "
            "Inc. [AMD/ATI] Granite Ridge [Radeon 610M] (rev c5)\n"
            "0e:00.1 Audio device: Advanced Micro Devices, Inc. [AMD/ATI] "
            "Granite Ridge HDMI/DP (rev c5)\n",
            "",
        )

    monkeypatch.setattr(gpu_setup.subprocess, "run", fake_run)
    # The AMD audio device is not a GPU; the bracket heuristic picks the
    # product name, not the vendor.
    assert gpu_setup._amd_gpu() == "Radeon 610M"


def test_amd_probe_reads_rocm_smi_when_lspci_is_absent(monkeypatch):
    # The fallback for a machine without lspci, in the tab-separated shape
    # rocm-smi 7.x prints (synthetic fixture in the verified format).
    def fake_run(argv, **kwargs):
        if argv[0] == "rocm-smi":
            return subprocess.CompletedProcess(
                argv, 0, "GPU[0]\t\t: Card Series:\t\tAMD Radeon RX 7900 XTX\n", ""
            )
        raise FileNotFoundError(2, "No such file or directory")

    monkeypatch.setattr(gpu_setup.subprocess, "run", fake_run)
    assert gpu_setup._amd_gpu() == "AMD Radeon RX 7900 XTX"


def test_amd_probe_finds_nothing_without_a_card(monkeypatch):
    def missing(argv, **kwargs):
        raise FileNotFoundError(2, "No such file or directory")

    monkeypatch.setattr(gpu_setup.subprocess, "run", missing)
    assert gpu_setup._amd_gpu() is None


def test_amd_probe_lspci_without_an_amd_gpu(monkeypatch):
    def fake_run(argv, **kwargs):
        if argv[0] == "rocm-smi":
            raise FileNotFoundError(2, "No such file or directory")
        return subprocess.CompletedProcess(
            argv,
            0,
            "01:00.0 VGA compatible controller: NVIDIA Corporation GB202 "
            "[GeForce RTX 5090] (rev a1)\n",
            "",
        )

    monkeypatch.setattr(gpu_setup.subprocess, "run", fake_run)
    assert gpu_setup._amd_gpu() is None


def test_gpu_count_reads_the_installed_build(monkeypatch):
    # The HIP layer: whatever the installed CTranslate2 reports — and an
    # unimportable build reads as None (cannot probe).
    class FakeBuild:
        @staticmethod
        def get_cuda_device_count():
            return 2

    monkeypatch.setitem(sys.modules, "ctranslate2", FakeBuild)
    assert gpu_setup._gpu_count() == 2

    class BrokenBuild:
        @staticmethod
        def get_cuda_device_count():
            raise RuntimeError("no HIP here")

    monkeypatch.setitem(sys.modules, "ctranslate2", BrokenBuild)
    assert gpu_setup._gpu_count() is None


def test_detect_amd_usable_follows_the_installed_build(monkeypatch):
    # AMD is the dictation GPU: the build must report it. None (cannot
    # probe) counts as usable — gui_settings_pages' rocm_ok rule, mirrored.
    _stub_probes(monkeypatch, amd="Radeon RX 7900 XTX", gpu_count=1)
    assert gpu_setup.detect().amd_usable is True
    _stub_probes(monkeypatch, amd="Radeon RX 7900 XTX", gpu_count=0)
    assert gpu_setup.detect().amd_usable is False
    _stub_probes(monkeypatch, amd="Radeon RX 7900 XTX", gpu_count=None)
    assert gpu_setup.detect().amd_usable is True


def test_detect_skips_the_amd_probe_on_a_hybrid_machine(monkeypatch):
    # A CUDA build active on the NVIDIA card does not cover AMD, and the
    # probe is waste on this route — the skip mirrors gui_system.
    _stub_probes(
        monkeypatch,
        nvidia="NVIDIA GeForce RTX 5090",
        amd="Radeon 610M",
        runtime=False,
    )

    def forbidden_count():
        raise AssertionError("the AMD probe ran on a hybrid machine")

    monkeypatch.setattr(gpu_setup, "_gpu_count", forbidden_count)
    state = gpu_setup.detect()
    assert state.amd_usable is False
    assert state.runtime_present is False


def test_detect_routes_the_environment(monkeypatch):
    _stub_probes(monkeypatch, uv=True, prefix="/home/user/app/.venv")
    state = gpu_setup.detect()
    assert state.uv is True
    assert state.x86_64 is True
    assert state.native_package is False

    _stub_probes(monkeypatch, uv=False, machine="aarch64", prefix="/usr")
    state = gpu_setup.detect()
    assert state.uv is False
    assert state.x86_64 is False
    assert state.native_package is True


def test_venv_python_is_the_apps_own_environment(tmp_path, monkeypatch):
    venv = tmp_path / "venv"
    (venv / "bin").mkdir(parents=True)
    (venv / "pyvenv.cfg").write_text("home = /usr/bin\n", encoding="utf-8")
    python = venv / "bin" / "python"
    python.write_text("#!/bin/sh\n", encoding="utf-8")
    monkeypatch.setattr(gpu_setup.sys, "prefix", str(venv))
    assert gpu_setup._venv_python() == python

    # No pyvenv.cfg: a distro package prefix — never the app's to install
    # into.
    bare = tmp_path / "bare"
    bare.mkdir()
    monkeypatch.setattr(gpu_setup.sys, "prefix", str(bare))
    assert gpu_setup._venv_python() is None


def test_lock_versions_reads_the_locked_cuda_extra(tmp_path, monkeypatch):
    # The lock is the single source of truth — never a hardcoded version.
    # Only the extra's exact names count: the lock also carries variants
    # outside it.
    (tmp_path / "uv.lock").write_text(
        """
[[package]]
name = "nvidia-cublas-cu12"
version = "1.2.3"

[[package]]
name = "nvidia-cudnn-cu12"
version = "4.5.6"

[[package]]
name = "nvidia-cuda-cupti-cu12"
version = "7.8.9"

[[package]]
name = "nvidia-cublas"
version = "10.11.12"
""",
        encoding="utf-8",
    )
    monkeypatch.setattr(gpu_setup, "_lock_roots", lambda: [tmp_path])
    assert gpu_setup._lock_versions() == {
        "nvidia-cublas-cu12": "1.2.3",
        "nvidia-cudnn-cu12": "4.5.6",
    }


def test_lock_versions_degrades_without_raising(tmp_path, monkeypatch):
    monkeypatch.setattr(gpu_setup, "_lock_roots", lambda: [tmp_path])
    assert gpu_setup._lock_versions() == {}  # no lockfile
    (tmp_path / "uv.lock").write_text("this is not TOML [[[\n", encoding="utf-8")
    assert gpu_setup._lock_versions() == {}  # corrupt: degrade, never raise


def test_lock_versions_ignores_locks_without_the_extra(tmp_path, monkeypatch):
    # A lock without the cuda extra's packages is not a pin source, and an
    # entry without a version pins nothing.
    (tmp_path / "uv.lock").write_text(
        """
[[package]]
name = "nvidia-cublas-cu12"

[[package]]
name = "other-package"
version = "1.0"
""",
        encoding="utf-8",
    )
    monkeypatch.setattr(gpu_setup, "_lock_roots", lambda: [tmp_path])
    assert gpu_setup._lock_versions() == {}


def test_lock_roots_follows_the_checkout_and_the_wiring(tmp_path, monkeypatch):
    # The package's own checkout first, then the wiring's checkout (a
    # snapshot install runs the checkout's environment), deduplicated.
    monkeypatch.setattr(gpu_setup, "__file__", str(tmp_path / "src" / "pkg" / "mod.py"))
    monkeypatch.setattr(gpu_setup.wiring, "read_wiring", lambda: None)
    assert gpu_setup._lock_roots() == []  # no pyproject.toml, no wiring
    wired = tmp_path / "wired"
    wired.mkdir()
    monkeypatch.setattr(
        gpu_setup.wiring,
        "read_wiring",
        lambda: {"checkout": str(wired)},
    )
    assert gpu_setup._lock_roots() == [wired.resolve()]
    # The wiring pointing at the package's own checkout: deduplicated.
    (tmp_path / "pyproject.toml").write_text("", encoding="utf-8")
    monkeypatch.setattr(
        gpu_setup.wiring, "read_wiring", lambda: {"checkout": str(tmp_path)}
    )
    assert gpu_setup._lock_roots() == [tmp_path.resolve()]


# ---- gaps: what counts as a gap, and the hybrid rule ------------------------


def test_gaps_cuda_runtime_is_the_nvidia_gap():
    state = _state(nvidia="NVIDIA GeForce RTX 5090", runtime_present=False)
    assert gpu_setup.gaps(state) == [
        "NVIDIA card detected but the CUDA runtime libraries are missing"
    ]
    assert gpu_setup.gaps(_state(nvidia="NVIDIA GeForce RTX 5090")) == []


def test_amd_gap_only_when_the_build_cannot_use_the_card():
    state = _state(amd="Radeon RX 7900 XTX", amd_usable=False)
    assert gpu_setup.gaps(state) == ["AMD card detected without a usable ROCm build"]
    assert gpu_setup.gaps(_state(amd="Radeon RX 7900 XTX", amd_usable=True)) == []


def test_a_hybrid_machines_amd_card_is_not_a_gap():
    # The dev box: the AMD iGPU beside the RTX is not the dictation GPU
    # (device = auto prefers CUDA) — no remedy of its own.
    state = _state(
        nvidia="NVIDIA GeForce RTX 5090",
        amd="Radeon 610M",
        amd_usable=False,
        runtime_present=False,
    )
    assert gpu_setup.amd_guidance_needed(state) is False
    assert gpu_setup.gaps(state) == [
        "NVIDIA card detected but the CUDA runtime libraries are missing"
    ]


def test_rocm_guidance_is_printed_steps_not_commands_to_run():
    steps = gpu_setup.rocm_guidance()
    assert len(steps) == 4
    assert any("rocm-python-wheels-Linux.zip" in s for s in steps)
    assert any('device = "rocm"' in s for s in steps)


# ---- planning: route-awareness, pinning, guidance ---------------------------


def test_install_argv_is_route_and_lock_aware():
    state = _state(
        nvidia="NVIDIA GeForce RTX 5090",
        runtime_present=False,
        venv_python=Path("/venv/bin/python"),
        lock_versions={"nvidia-cublas-cu12": "1.2.3", "nvidia-cudnn-cu12": "4.5.6"},
    )
    assert gpu_setup._install_argv(state) == [
        "uv",
        "pip",
        "install",
        "--python",
        "/venv/bin/python",
        "nvidia-cublas-cu12==1.2.3",
        "nvidia-cudnn-cu12==4.5.6",
        "nvidia-cuda-runtime-cu12",
        "nvidia-cuda-nvrtc-cu12",
    ]


def test_plan_installs_into_the_apps_own_environment_when_it_can():
    state = _state(
        nvidia="NVIDIA GeForce RTX 5090",
        runtime_present=False,
        lock_versions={"nvidia-cublas-cu12": "1.2.3"},
    )
    steps = gpu_setup.plan(state)
    assert len(steps) == 1
    assert steps[0].argv is not None
    assert steps[0].argv[:5] == [
        "uv",
        "pip",
        "install",
        "--python",
        "/venv/bin/python",
    ]


def test_plan_fails_closed_when_no_lock_is_findable():
    # No lockfile -> no unpinned install. The plan is guidance only: the
    # locked source installer routes are the remedy.
    state = _state(
        nvidia="NVIDIA GeForce RTX 5090", runtime_present=False, lock_versions={}
    )
    steps = gpu_setup.plan(state)
    assert len(steps) == 1
    assert steps[0].argv is None
    assert "no uv.lock found" in steps[0].what
    assert "unpinned" in steps[0].what
    assert "install.sh --cuda" in steps[0].what


def test_plan_without_uv_prints_the_command_instead_of_running():
    state = _state(nvidia="NVIDIA GeForce RTX 5090", runtime_present=False, uv=False)
    steps = gpu_setup.plan(state)
    assert len(steps) == 1
    assert steps[0].argv is None
    assert "uv is not on PATH" in steps[0].what
    assert len(steps[0].commands) == 1
    assert steps[0].commands[0].startswith("uv pip install --python /venv/bin/python")


def test_plan_route_awareness_for_venv_less_routes():
    # A distro package prefix: the app installs into its own environment
    # only, never into /usr.
    native = _state(
        nvidia="NVIDIA GeForce RTX 5090",
        runtime_present=False,
        venv_python=None,
        native_package=True,
    )
    steps = gpu_setup.plan(native)
    assert len(steps) == 1
    assert steps[0].argv is None
    assert "distro package prefix" in steps[0].what
    assert "/usr" in steps[0].what
    # An environment whose python could not be located: nowhere to install.
    unknown = _state(
        nvidia="NVIDIA GeForce RTX 5090",
        runtime_present=False,
        venv_python=None,
        native_package=False,
    )
    steps = gpu_setup.plan(unknown)
    assert "could not locate" in steps[0].what
    # Neither route ever builds a command around a missing python.
    assert "None" not in steps[0].what


def test_plan_non_x86_64_is_guidance():
    state = _state(
        nvidia="NVIDIA GeForce RTX 5090", runtime_present=False, x86_64=False
    )
    steps = gpu_setup.plan(state)
    assert len(steps) == 1
    assert steps[0].argv is None
    assert "x86-64" in steps[0].what


def test_plan_amd_step_is_guidance_only():
    state = _state(amd="Radeon RX 7900 XTX", amd_usable=False)
    steps = gpu_setup.plan(state)
    assert len(steps) == 1
    assert steps[0].argv is None
    assert steps[0].commands == gpu_setup.rocm_guidance()


def test_plan_hybrid_has_no_amd_step():
    state = _state(
        nvidia="NVIDIA GeForce RTX 5090",
        amd="Radeon 610M",
        amd_usable=False,
        runtime_present=False,
        lock_versions={"nvidia-cublas-cu12": "1.2.3"},
    )
    steps = gpu_setup.plan(state)
    assert len(steps) == 1  # only the CUDA install
    assert all("AMD" not in s.what for s in steps)


# ---- consent: decline, non-interactive, apply, fail --------------------------


def test_ready_gpu_is_a_no_op(monkeypatch, capsys):
    _no_run(monkeypatch)
    _fake_detect(monkeypatch, _state())
    assert gpu_setup.ensure_gpu() == 0
    assert "nothing to fix" in capsys.readouterr().out


def test_declining_changes_nothing(monkeypatch, capsys):
    _no_run(monkeypatch)
    _fake_detect(
        monkeypatch,
        _state(
            nvidia="NVIDIA GeForce RTX 5090",
            runtime_present=False,
            lock_versions={"nvidia-cublas-cu12": "1.2.3"},
        ),
    )
    monkeypatch.setattr(gpu_setup.sys, "stdin", SimpleNamespace(isatty=lambda: True))
    monkeypatch.setattr("builtins.input", lambda prompt="": "n")
    assert gpu_setup.ensure_gpu() == 1
    out = capsys.readouterr().out
    # The exact command was printed before the question ...
    assert "uv pip install --python /venv/bin/python nvidia-cublas-cu12==1.2.3" in out
    # ... and declining leaves the remedy visible, the environment as it was.
    assert "Left unchanged" in out
    assert "CPU fallback" in out


def test_the_default_answer_is_no(monkeypatch, capsys):
    _no_run(monkeypatch)
    _fake_detect(
        monkeypatch,
        _state(nvidia="NVIDIA GeForce RTX 5090", runtime_present=False),
    )
    monkeypatch.setattr(gpu_setup.sys, "stdin", SimpleNamespace(isatty=lambda: True))
    monkeypatch.setattr("builtins.input", lambda prompt="": "")
    assert gpu_setup.ensure_gpu() == 1
    assert "Left unchanged" in capsys.readouterr().out


def test_an_eof_at_the_prompt_is_a_decline(monkeypatch, capsys):
    _no_run(monkeypatch)
    _fake_detect(
        monkeypatch,
        _state(nvidia="NVIDIA GeForce RTX 5090", runtime_present=False),
    )
    monkeypatch.setattr(gpu_setup.sys, "stdin", SimpleNamespace(isatty=lambda: True))

    def eof(prompt=""):
        raise EOFError

    monkeypatch.setattr("builtins.input", eof)
    assert gpu_setup.ensure_gpu() == 1
    assert "Left unchanged" in capsys.readouterr().out


def test_noninteractive_run_prints_the_commands_and_stops(monkeypatch, capsys):
    _no_run(monkeypatch)
    _fake_detect(
        monkeypatch,
        _state(nvidia="NVIDIA GeForce RTX 5090", runtime_present=False),
    )
    monkeypatch.setattr(gpu_setup.sys, "stdin", SimpleNamespace(isatty=lambda: False))
    assert gpu_setup.ensure_gpu() == 1
    out = capsys.readouterr().out
    assert "Non-interactive run" in out
    assert "tays setup --fix-gpu" in out


def test_consent_applies_the_printed_install(monkeypatch, capsys):
    calls = _record_run(monkeypatch)
    _stub_proof(monkeypatch, loaded=4)
    locked = {"nvidia-cublas-cu12": "1.2.3"}
    _fake_detect(
        monkeypatch,
        _state(
            nvidia="NVIDIA GeForce RTX 5090",
            runtime_present=False,
            lock_versions=locked,
        ),
        _state(
            nvidia="NVIDIA GeForce RTX 5090", runtime_present=True, lock_versions=locked
        ),
    )
    assert gpu_setup.ensure_gpu(assume_yes=True) == 0
    out = capsys.readouterr().out
    # Everything that ran was printed first ...
    assert "$ uv pip install --python /venv/bin/python nvidia-cublas-cu12==1.2.3" in out
    # ... and exactly the locked install ran — into the app's own python.
    assert calls == [
        [
            "uv",
            "pip",
            "install",
            "--python",
            "/venv/bin/python",
            "nvidia-cublas-cu12==1.2.3",
            "nvidia-cudnn-cu12",
            "nvidia-cuda-runtime-cu12",
            "nvidia-cuda-nvrtc-cu12",
        ]
    ]
    assert "CUDA runtime installed and loads (4 libraries)" in out


def test_a_failed_step_stops_the_plan(monkeypatch, capsys):
    calls = _record_run(
        monkeypatch, returncode=1, stderr=b"error: no matching distribution\n"
    )
    _fake_detect(
        monkeypatch,
        _state(nvidia="NVIDIA GeForce RTX 5090", runtime_present=False),
    )
    assert gpu_setup.ensure_gpu(assume_yes=True) == 1
    out = capsys.readouterr().out
    assert "the fix stopped here" in out
    assert len(calls) == 1


def test_a_guidance_only_route_never_runs_anything(monkeypatch, capsys):
    _no_run(monkeypatch)
    _fake_detect(
        monkeypatch,
        _state(
            nvidia="NVIDIA GeForce RTX 5090",
            runtime_present=False,
            venv_python=None,
            native_package=True,
        ),
    )
    assert gpu_setup.ensure_gpu(assume_yes=True) == 1
    out = capsys.readouterr().out
    assert "distro package prefix" in out
    assert "still missing" in out


def test_amd_guidance_is_printed_even_with_consent(monkeypatch, capsys):
    # The app never performs the ROCm install for you: consent applies the
    # steps it can run, and the manual ones stay printed.
    _no_run(monkeypatch)
    _fake_detect(monkeypatch, _state(amd="Radeon RX 7900 XTX", amd_usable=False))
    assert gpu_setup.ensure_gpu(assume_yes=True) == 1
    out = capsys.readouterr().out
    assert "rocm-python-wheels-Linux.zip" in out
    assert "ROCm is manual" in out


def test_the_final_report_verdicts_a_usable_amd_card(monkeypatch, capsys):
    # The guidance route never runs anything, but the re-detect is honest:
    # if the user fixed the build in another terminal meanwhile, the final
    # report says so — and the gaps are gone.
    _no_run(monkeypatch)
    _fake_detect(
        monkeypatch,
        _state(amd="Radeon RX 7900 XTX", amd_usable=False),
        _state(amd="Radeon RX 7900 XTX", amd_usable=True),
    )
    assert gpu_setup.ensure_gpu(assume_yes=True) == 0
    out = capsys.readouterr().out
    assert "the installed build reports GPU access" in out


def test_the_final_report_stays_silent_about_a_hybrid_amd_card(monkeypatch, capsys):
    calls = _record_run(monkeypatch)
    _stub_proof(monkeypatch, loaded=1)
    _fake_detect(
        monkeypatch,
        _state(
            nvidia="NVIDIA GeForce RTX 5090",
            amd="Radeon 610M",
            amd_usable=False,
            runtime_present=False,
        ),
        _state(
            nvidia="NVIDIA GeForce RTX 5090",
            amd="Radeon 610M",
            amd_usable=False,
            runtime_present=True,
        ),
    )
    assert gpu_setup.ensure_gpu(assume_yes=True) == 0
    out = capsys.readouterr().out
    # The iGPU beside the dictation GPU gets no verdict of any kind.
    assert "AMD" not in out
    assert len(calls) == 1  # only the CUDA install ran


def test_the_final_report_names_the_cpu_fallback_when_no_card_remains(
    monkeypatch, capsys
):
    # The re-detect is honest: if no card is there any more, the report
    # says so — CPU fallback, device = auto.
    _record_run(monkeypatch)
    _fake_detect(
        monkeypatch,
        _state(nvidia="NVIDIA GeForce RTX 5090", runtime_present=False),
        _state(),
    )
    assert gpu_setup.ensure_gpu(assume_yes=True) == 0
    assert "no GPU detected" in capsys.readouterr().out


def test_answering_yes_applies_the_printed_plan(monkeypatch, capsys):
    calls = _record_run(monkeypatch)
    _stub_proof(monkeypatch, loaded=1)
    locked = {"nvidia-cublas-cu12": "1.2.3"}
    _fake_detect(
        monkeypatch,
        _state(
            nvidia="NVIDIA GeForce RTX 5090",
            runtime_present=False,
            lock_versions=locked,
        ),
        _state(
            nvidia="NVIDIA GeForce RTX 5090",
            runtime_present=True,
            lock_versions=locked,
        ),
    )
    monkeypatch.setattr(gpu_setup.sys, "stdin", SimpleNamespace(isatty=lambda: True))
    monkeypatch.setattr("builtins.input", lambda prompt="": "y")
    assert gpu_setup.ensure_gpu() == 0
    assert len(calls) == 1
    assert "Applying the fix" in capsys.readouterr().out


def test_no_lock_route_installs_nothing(monkeypatch, capsys):
    # Fail closed (#574): without a lockfile the plan is guidance only —
    # ensure_gpu runs nothing and reports the runtime still missing.
    calls = _record_run(monkeypatch)
    _stub_proof(monkeypatch, loaded=1)
    _fake_detect(
        monkeypatch,
        _state(
            nvidia="NVIDIA GeForce RTX 5090", runtime_present=False, lock_versions={}
        ),
        _state(
            nvidia="NVIDIA GeForce RTX 5090", runtime_present=False, lock_versions={}
        ),
    )
    assert gpu_setup.ensure_gpu(assume_yes=True) == 1
    out = capsys.readouterr().out
    assert "no uv.lock found" in out
    assert "CUDA runtime still missing" in out
    assert calls == []


def test_the_colour_plan_prints_runs_and_guidance(monkeypatch, capsys):
    # The colour plan glyphs: → with its painted command for a runnable
    # step, · with its painted guidance commands beside it.
    monkeypatch.setenv("FORCE_COLOR", "1")
    runnable = gpu_setup.Step(what="install it", argv=["uv", "pip", "install", "x"])
    guidance = gpu_setup.Step(what="do that yourself", commands=["echo hi"])
    gpu_setup._print_plan_step(runnable)
    gpu_setup._print_plan_step(guidance)
    out = capsys.readouterr().out
    assert "→" in out
    assert "·" in out
    assert "uv pip install x" in out
    assert "echo hi" in out


def test_the_colour_plan_runs_through_the_whole_fix(monkeypatch, capsys):
    # The colour plan glyphs and the painted command; the plain markers
    # stay for every other stream. (Guidance glyphs are covered by
    # test_the_colour_plan_prints_runs_and_guidance.)
    monkeypatch.setenv("FORCE_COLOR", "1")
    _record_run(monkeypatch)
    _stub_proof(monkeypatch, loaded=1)
    _fake_detect(
        monkeypatch,
        _state(nvidia="NVIDIA GeForce RTX 5090", runtime_present=False),
        _state(nvidia="NVIDIA GeForce RTX 5090", runtime_present=True),
    )
    assert gpu_setup.ensure_gpu(assume_yes=True) == 0
    out = capsys.readouterr().out
    assert "→" in out  # the install step: runnable glyph


def test_run_step_survives_launch_errors_and_silent_failures(monkeypatch, capsys):
    # A launch error (no uv on PATH at run time, a killed process) and a
    # silent non-zero exit both stop the plan — the preview was already
    # printed.
    monkeypatch.setenv("FORCE_COLOR", "1")
    step = gpu_setup.Step(what="install it", argv=["uv", "pip", "install", "x"])

    def boom(argv, **kwargs):
        raise OSError("no such binary")

    monkeypatch.setattr(gpu_setup.subprocess, "run", boom)
    assert gpu_setup._run_step(step) is False
    out = capsys.readouterr().out
    assert "could not run" in out
    assert "uv pip install x" in out  # printed before it ran

    monkeypatch.setattr(
        gpu_setup.subprocess,
        "run",
        lambda argv, **kw: subprocess.CompletedProcess(argv, 1, b"", b""),
    )
    assert gpu_setup._run_step(step) is False
    assert "exited with 1" in capsys.readouterr().out


# --- the load proof (#561): an applied install's verdict must prove the
# runtime loads, not merely that its files exist.


def test_an_applied_install_proves_the_runtime_loads(monkeypatch, capsys):
    _record_run(monkeypatch)
    _stub_proof(monkeypatch, loaded=4)
    _fake_detect(
        monkeypatch,
        _state(nvidia="NVIDIA GeForce RTX 5090", runtime_present=False),
        _state(nvidia="NVIDIA GeForce RTX 5090", runtime_present=True),
    )
    assert gpu_setup.ensure_gpu(assume_yes=True) == 0
    out = capsys.readouterr().out
    assert "installed and loads (4 libraries)" in out
    # The file-presence wording is gone: the verdict proves loading.
    assert "libraries resolve" not in out


def test_a_library_that_fails_to_load_is_named_and_exits_nonzero(monkeypatch, capsys):
    _record_run(monkeypatch)
    _stub_proof(
        monkeypatch,
        failures=["libcudnn.so.9: libgomp.so.1: cannot open shared object file"],
        loaded=3,
    )
    _fake_detect(
        monkeypatch,
        _state(nvidia="NVIDIA GeForce RTX 5090", runtime_present=False),
        _state(nvidia="NVIDIA GeForce RTX 5090", runtime_present=True),
    )
    assert gpu_setup.ensure_gpu(assume_yes=True) == 1
    out = capsys.readouterr().out
    assert "failed to load" in out
    assert "libcudnn.so.9: libgomp.so.1: cannot open shared object file" in out
    # No success claim rides a failed proof.
    assert "installed and loads" not in out
    assert "libraries resolve" not in out


def test_an_applied_install_without_wheel_libraries_skips_the_proof(
    monkeypatch, capsys
):
    # Nothing sits in this environment's site-packages (e.g. a system CUDA
    # package appeared between the prompt and the re-detect): the file
    # verdict stands and the report says the proof was skipped.
    _record_run(monkeypatch)
    monkeypatch.setattr(gpu_setup, "_installed_runtime_libs", lambda: [])
    _fake_detect(
        monkeypatch,
        _state(nvidia="NVIDIA GeForce RTX 5090", runtime_present=False),
        _state(nvidia="NVIDIA GeForce RTX 5090", runtime_present=True),
    )
    assert gpu_setup.ensure_gpu(assume_yes=True) == 0
    out = capsys.readouterr().out
    assert "libraries resolve" in out
    assert "load proof skipped" in out


def test_a_declined_fix_proves_nothing(monkeypatch, capsys):
    # Declining leaves the environment exactly as it was — and no proof
    # runs: there is nothing that was installed to prove.
    _no_run(monkeypatch)
    _forbid_proof(monkeypatch)
    monkeypatch.setattr(gpu_setup.sys, "stdin", SimpleNamespace(isatty=lambda: True))
    monkeypatch.setattr("builtins.input", lambda prompt="": "n")
    _fake_detect(
        monkeypatch,
        _state(nvidia="NVIDIA GeForce RTX 5090", runtime_present=False),
    )
    assert gpu_setup.ensure_gpu() == 1
    assert "Left unchanged" in capsys.readouterr().out


def test_a_guidance_only_route_keeps_the_file_verdict(monkeypatch, capsys):
    # The distro-prefix route installs nothing; if the runtime appears by
    # other means the report keeps the file-presence wording — no proof.
    _no_run(monkeypatch)
    _forbid_proof(monkeypatch)
    _fake_detect(
        monkeypatch,
        _state(
            nvidia="NVIDIA GeForce RTX 5090",
            runtime_present=False,
            venv_python=None,
            native_package=True,
        ),
        _state(nvidia="NVIDIA GeForce RTX 5090", runtime_present=True),
    )
    assert gpu_setup.ensure_gpu(assume_yes=True) == 0
    assert "CUDA runtime libraries resolve" in capsys.readouterr().out


def _fake_site(monkeypatch, root):
    """site.getsitepackages() answers with the synthetic root."""
    monkeypatch.setattr(
        gpu_setup, "site", SimpleNamespace(getsitepackages=lambda: [str(root)])
    )


def _write_lib(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"")


def test_installed_runtime_libs_enumerates_in_preload_order(monkeypatch, tmp_path):
    # The cuda extra's four library directories, in models._preload_nvidia's
    # order (cublas, cudart, nvrtc first; cudnn last) — not creation order.
    _fake_site(monkeypatch, tmp_path)
    for rel in (
        "nvidia/cudnn/lib/libcudnn.so.9",
        "nvidia/cuda_nvrtc/lib/libnvrtc.so.12",
        "nvidia/cuda_runtime/lib/libcudart.so.12",
        "nvidia/cublas/lib/libcublas.so.12",
    ):
        _write_lib(tmp_path / rel)
    _write_lib(tmp_path / "nvidia" / "cublas" / "lib" / "README.txt")
    libs = gpu_setup._installed_runtime_libs()
    assert [lib.name for lib in libs] == [
        "libcublas.so.12",
        "libcudart.so.12",
        "libnvrtc.so.12",
        "libcudnn.so.9",
    ]


def test_installed_runtime_libs_deduplicates_soname_symlinks(monkeypatch, tmp_path):
    # A soname symlink and its versioned twin are one physical library.
    _fake_site(monkeypatch, tmp_path)
    real = tmp_path / "nvidia" / "cublas" / "lib" / "libcublas.so.12.9.1.4"
    _write_lib(real)
    (tmp_path / "nvidia" / "cublas" / "lib" / "libcublas.so.12").symlink_to(real)
    libs = gpu_setup._installed_runtime_libs()
    assert [lib.name for lib in libs] == ["libcublas.so.12"]


def test_installed_runtime_libs_skips_missing_and_empty_directories(
    monkeypatch, tmp_path
):
    _fake_site(monkeypatch, tmp_path)
    _write_lib(tmp_path / "nvidia" / "cublas" / "lib" / "libcublas.so.12")
    (tmp_path / "nvidia" / "cudnn" / "lib").mkdir(parents=True)  # empty
    libs = gpu_setup._installed_runtime_libs()
    assert [lib.name for lib in libs] == ["libcublas.so.12"]


def test_installed_runtime_libs_survives_an_unknown_site_packages(monkeypatch):
    def boom():
        raise ValueError("no site packages here")

    monkeypatch.setattr(gpu_setup, "site", SimpleNamespace(getsitepackages=boom))
    assert gpu_setup._installed_runtime_libs() == []


def test_prove_runtime_loads_loads_each_library_once_and_reports_failures(
    monkeypatch, tmp_path
):
    _fake_site(monkeypatch, tmp_path)
    for rel in (
        "nvidia/cublas/lib/libcublas.so.12",
        "nvidia/cuda_runtime/lib/libcudart.so.12",
        "nvidia/cuda_runtime/lib/libcudart.so.12.9.1.4",
    ):
        _write_lib(tmp_path / rel)
    loaded_paths = []

    class FakeCtypes:
        RTLD_GLOBAL = 0x100

        @staticmethod
        def CDLL(path, mode=None):
            loaded_paths.append((path, mode))
            if path.endswith("libcudart.so.12"):
                raise OSError("libcuda.so.1: cannot open shared object file")

    monkeypatch.setattr(gpu_setup, "ctypes", FakeCtypes)
    failures, loaded = gpu_setup._prove_runtime_loads()
    # The failing library is named with its exact error; the two that
    # load (cublas, the versioned twin) count.
    assert loaded == 2
    assert failures == ["libcudart.so.12: libcuda.so.1: cannot open shared object file"]
    # cublas first, the soname before its versioned twin, RTLD_GLOBAL like
    # the build-time preload.
    assert [path for path, _ in loaded_paths] == [
        str(tmp_path / "nvidia" / "cublas" / "lib" / "libcublas.so.12"),
        str(tmp_path / "nvidia" / "cuda_runtime" / "lib" / "libcudart.so.12"),
        str(tmp_path / "nvidia" / "cuda_runtime" / "lib" / "libcudart.so.12.9.1.4"),
    ]
    assert all(mode == FakeCtypes.RTLD_GLOBAL for _, mode in loaded_paths)
