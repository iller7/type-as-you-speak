"""#909 deliverable 1: prove, don't presume — the torch-chain toolchain.

Presence (``find_spec``) says a wheel is installed; it never proved that
the chain imports, that the torch build matches the Device choice, or that
CUDA is visible and executable to the installed torch. The proof runs in a
child process and prints exactly one sentinel line; every consumer (the
Settings install button, ``tays doctor``) reads the same categories, and a
verdict that never arrives is ``CAT_PROBE_FAILED`` — a proof mechanism that
cannot run proves nothing, and says so.

Contracts pinned here: the category ladder (missing > broken > CPU build >
CUDA hidden > CUDA failed > ok), the device-demand rule (explicit GPU always
demands; auto demands unless the card probe is certain there is none; cpu is
imports-only), the verdict channel's noise resistance, and the synchronous
route's degradation. No GPU is needed: on a CPU-only machine the probe's
honest answer is "CUDA not visible", which is itself a proven state.
"""

import json
import sys
from types import SimpleNamespace

import pytest

from type_as_you_speak import gpus, toolchain


class FakeCuda:
    def __init__(self, visible=True, raises=False):
        self._visible = visible
        self._raises = raises

    def is_available(self):
        if self._raises:
            raise RuntimeError("driver mismatch")
        return self._visible


class FakeSum:
    """A tensor sum that answers ``float()`` like a real one — the special
    method is looked up on the type, so an instance attribute cannot play."""

    def __init__(self, value):
        self._value = value

    def __float__(self):
        return self._value


class FakeTorch:
    def __init__(self, version="2.9.0", cuda=None, op_raises=False):
        self.__version__ = version
        self.cuda = cuda if cuda is not None else FakeCuda()
        self._op_raises = op_raises

    def ones(self, *_args, **_kwargs):
        if self._op_raises:
            raise RuntimeError("no kernel for this architecture")
        return SimpleNamespace(sum=lambda: FakeSum(4.0))


def _modules(torch):
    """The chain as _import_chain returns it: all three deps present."""
    return {"torch": torch, "transformers": object(), "torchaudio": object()}


def _no_card(monkeypatch):
    monkeypatch.setattr(
        gpus, "probe_nvidia", lambda: gpus.GpuProbe(gpus.ProbeState.NONE)
    )


def _card(monkeypatch):
    monkeypatch.setattr(
        gpus,
        "probe_nvidia",
        lambda: gpus.GpuProbe(gpus.ProbeState.FOUND, "NVIDIA RTX 5090"),
    )


@pytest.fixture
def chain(monkeypatch):
    """Swap the child's import leg for a scripted answer."""

    def install(modules=None, missing=None, error=None):
        monkeypatch.setattr(
            toolchain,
            "_import_chain",
            lambda: (
                modules if modules is not None else {},
                missing or [],
                error,
            ),
        )

    return install


# ---- the category ladder --------------------------------------------------------


def test_a_dependency_that_does_not_import_is_missing(chain):
    chain(missing=["torch", "transformers"])
    verdict = toolchain.probe("cuda")
    assert verdict["category"] == toolchain.CAT_MISSING
    assert verdict["missing"] == ["torch", "transformers"]


def test_an_install_that_raises_beyond_absence_is_broken(chain):
    chain(error=RuntimeError("bad .pth hook"))
    assert toolchain.probe("auto")["category"] == toolchain.CAT_BROKEN


def test_a_cpu_build_under_an_explicit_gpu_is_named(chain, monkeypatch):
    chain(modules=_modules(FakeTorch(version="2.9.0+cpu")))
    verdict = toolchain.probe("cuda")
    assert verdict["category"] == toolchain.CAT_CPU_BUILD
    assert verdict["cpu_build"] is True


def test_a_cpu_build_under_auto_without_a_card_is_honest_not_a_gap(chain, monkeypatch):
    # No card (detection certain): the CPU wheels are exactly right — the
    # build flag is recorded, but the verdict stays ok.
    chain(modules=_modules(FakeTorch(version="2.9.0+cpu")))
    _no_card(monkeypatch)
    verdict = toolchain.probe("auto")
    assert verdict["category"] == toolchain.CAT_OK
    assert verdict["cpu_build"] is True


def test_a_cpu_build_under_auto_with_a_card_is_a_gap(chain, monkeypatch):
    # The card is there and the wheels are the CPU build: the session would
    # run on CPU while the machine waits for GPU — the proof names it.
    chain(modules=_modules(FakeTorch(version="2.9.0+cpu")))
    _card(monkeypatch)
    assert toolchain.probe("auto")["category"] == toolchain.CAT_CPU_BUILD


def test_cuda_that_is_not_visible_is_named(chain):
    chain(modules=_modules(FakeTorch(cuda=FakeCuda(visible=False))))
    verdict = toolchain.probe("cuda")
    assert verdict["category"] == toolchain.CAT_CUDA_HIDDEN
    assert verdict["cuda_visible"] is False
    assert verdict["cuda_executable"] is None


def test_a_driver_that_raises_on_visibility_reads_as_not_visible(chain):
    # #784's rule for the visibility flag: a failed probe is never read as
    # a healthy one — an exception here is the same answer as False.
    chain(modules=_modules(FakeTorch(cuda=FakeCuda(raises=True))))
    verdict = toolchain.probe("cuda")
    assert verdict["category"] == toolchain.CAT_CUDA_HIDDEN
    assert verdict["cuda_visible"] is False


def test_cuda_that_sees_but_cannot_compute_is_named(chain):
    chain(modules=_modules(FakeTorch(cuda=FakeCuda(visible=True), op_raises=True)))
    verdict = toolchain.probe("cuda")
    assert verdict["category"] == toolchain.CAT_CUDA_FAILED
    assert verdict["cuda_visible"] is True
    assert verdict["cuda_executable"] is False


def test_a_visible_and_executable_cuda_proves_ok(chain):
    chain(modules=_modules(FakeTorch()))
    verdict = toolchain.probe("cuda")
    assert verdict["category"] == toolchain.CAT_OK
    assert verdict["cpu_build"] is False
    assert verdict["cuda_visible"] is True
    assert verdict["cuda_executable"] is True


# ---- the device-demand rule ------------------------------------------------------


def test_a_forced_cpu_device_proves_imports_only(chain, monkeypatch):
    chain(modules=_modules(FakeTorch(version="2.9.0+cpu")))

    def boom():
        raise AssertionError("a forced CPU device must never probe the card")

    monkeypatch.setattr(gpus, "probe_nvidia", boom)
    verdict = toolchain.probe("cpu")
    assert verdict["category"] == toolchain.CAT_OK
    assert verdict["cuda_visible"] is None
    assert verdict["cuda_executable"] is None


def test_an_unknown_card_probe_still_demands_the_gpu(chain, monkeypatch):
    # #784: a failed detection is never read as "no card" — auto with an
    # uncertain probe proves the GPU path too (fail closed).
    chain(modules=_modules(FakeTorch(cuda=FakeCuda(visible=False))))
    monkeypatch.setattr(
        gpus,
        "probe_nvidia",
        lambda: gpus.GpuProbe(gpus.ProbeState.UNKNOWN, reason="sysfs unreadable"),
    )
    assert toolchain.probe("auto")["category"] == toolchain.CAT_CUDA_HIDDEN


def test_rocm_demands_the_gpu_too(chain):
    # The torch chain presents an AMD card through the same HIP "cuda"
    # device string — an explicit rocm choice demands the proof.
    chain(modules=_modules(FakeTorch(cuda=FakeCuda(visible=False))))
    assert toolchain.probe("rocm")["category"] == toolchain.CAT_CUDA_HIDDEN


# ---- the verdict channel ---------------------------------------------------------


def test_probe_main_prints_exactly_one_sentinel_line(chain, capsys):
    chain(modules=_modules(FakeTorch()))
    assert toolchain.probe_main("cuda") == 0
    out = capsys.readouterr().out
    lines = [line for line in out.splitlines() if line.strip()]
    assert len(lines) == 1
    assert lines[0].startswith(toolchain.PROBE_FLAG)
    verdict = json.loads(lines[0][len(toolchain.PROBE_FLAG) :])
    assert verdict["category"] == toolchain.CAT_OK


def test_parse_verdict_finds_the_sentinel_among_noise():
    stdout = (
        f"some torch chatter\n{toolchain.PROBE_FLAG} "
        + json.dumps({"category": toolchain.CAT_OK})
        + "\nmore chatter"
    )
    assert toolchain.parse_verdict(stdout) == {"category": toolchain.CAT_OK}


def test_parse_verdict_rejects_a_crash_more_than_a_verdict():
    assert toolchain.parse_verdict("Traceback...\n") is None
    assert toolchain.parse_verdict("") is None
    assert toolchain.parse_verdict(None) is None
    # A sentinel line that is not the verdict shape proves nothing.
    assert toolchain.parse_verdict(f"{toolchain.PROBE_FLAG} not json") is None
    assert toolchain.parse_verdict(f"{toolchain.PROBE_FLAG} [1, 2]") is None
    assert (
        toolchain.parse_verdict(f"{toolchain.PROBE_FLAG} " + json.dumps({"x": 1}))
        is None
    )


# ---- the synchronous route (doctor) ----------------------------------------------


def test_run_proof_degrades_when_the_child_cannot_run(monkeypatch):
    def boom(*_args, **_kwargs):
        raise OSError("no python here")

    monkeypatch.setattr(toolchain.subprocess, "run", boom)
    assert toolchain.run_proof("auto")["category"] == toolchain.CAT_PROBE_FAILED


def test_run_proof_degrades_on_a_nonzero_exit(monkeypatch):
    monkeypatch.setattr(
        toolchain.subprocess,
        "run",
        lambda *a, **k: SimpleNamespace(returncode=1, stdout=""),
    )
    assert toolchain.run_proof("auto")["category"] == toolchain.CAT_PROBE_FAILED


def test_run_proof_degrades_when_the_child_printed_no_verdict(monkeypatch):
    monkeypatch.setattr(
        toolchain.subprocess,
        "run",
        lambda *a, **k: SimpleNamespace(returncode=0, stdout="crashed early"),
    )
    assert toolchain.run_proof("auto")["category"] == toolchain.CAT_PROBE_FAILED


def test_run_proof_reads_the_childs_verdict(monkeypatch):
    stdout = f"{toolchain.PROBE_FLAG} " + json.dumps(
        {"category": toolchain.CAT_CUDA_HIDDEN, "cuda_visible": False}
    )
    monkeypatch.setattr(
        toolchain.subprocess,
        "run",
        lambda *a, **k: SimpleNamespace(returncode=0, stdout=stdout),
    )
    verdict = toolchain.run_proof("cuda")
    assert verdict["category"] == toolchain.CAT_CUDA_HIDDEN
    assert verdict["cuda_visible"] is False


def test_probe_command_carries_the_private_environment():
    command, environment = toolchain.probe_command("auto")
    assert command[0] == sys.executable
    assert command[1] == "-c"
    assert command[-1] == "auto"
    assert "toolchain" in command[2] and "probe_main" in command[2]
    # The download/install children's contract: the package parent stays
    # importable and the policy environment travels with the child.
    assert environment["PYTHONPATH"]
    assert environment.get("DO_NOT_TRACK") == "1"


# ---- the real child, end to end ---------------------------------------------------


def test_the_real_child_prints_a_wellformed_verdict():
    """One real subprocess, any machine: the verdict arrives on the channel,
    well-formed, with a category from the shared vocabulary. On a CPU-only
    runner the honest answer (missing tools or CUDA not visible) is itself a
    proven state — the contract under test is the channel, never the card."""
    verdict = toolchain.run_proof("auto", timeout=180)
    assert verdict["category"] in {
        toolchain.CAT_OK,
        toolchain.CAT_MISSING,
        toolchain.CAT_BROKEN,
        toolchain.CAT_CPU_BUILD,
        toolchain.CAT_CUDA_HIDDEN,
        toolchain.CAT_CUDA_FAILED,
    }
    assert isinstance(verdict["missing"], list)


# ---- the shared path rule (torch_backend helpers) ---------------------------------


def test_tools_path_and_insert_tools_path_share_the_session_rule(tmp_path, monkeypatch):
    from type_as_you_speak import torch_backend

    monkeypatch.setattr(torch_backend, "native_tools_dir", lambda: tmp_path)
    assert torch_backend.tools_path() == str(tmp_path)
    monkeypatch.setattr(torch_backend, "native_tools_dir", lambda: None)
    assert torch_backend.tools_path() is None

    # The insertion lands ahead of site-packages, once — the rule the
    # session's import_tools follows, so the proof resolves the same files.
    sys_path = list(sys.path)
    try:
        site = next(
            i for i, entry in enumerate(sys_path) if entry.endswith("site-packages")
        )
        torch_backend.insert_tools_path("/opt/bundled-tools")
        assert sys.path[site] == "/opt/bundled-tools"
        torch_backend.insert_tools_path("/opt/bundled-tools")
        assert sys.path.count("/opt/bundled-tools") == 1
    finally:
        sys.path[:] = sys_path


# ---- _import_chain: the child's import route ----------------------------------------


def _patch_chain_imports(monkeypatch, answers):
    """Pin the chain's imports: ``answers`` maps each dependency name to a
    module or an exception to raise. The tools-path rule is patched too —
    the test never touches the real sys.path."""
    from type_as_you_speak import torch_backend

    inserted = []
    monkeypatch.setattr(torch_backend, "tools_path", lambda: None)
    monkeypatch.setattr(
        torch_backend, "insert_tools_path", lambda path: inserted.append(path)
    )

    def fake_import(name):
        answer = answers[name]
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(toolchain.importlib, "import_module", fake_import)
    return inserted


def test_import_chain_returns_the_modules_when_everything_imports(monkeypatch):
    from type_as_you_speak import torch_backend

    _patch_chain_imports(
        monkeypatch,
        {"torch": object(), "transformers": object(), "torchaudio": object()},
    )
    modules, missing, error = toolchain._import_chain()
    assert set(modules) == set(torch_backend.DEPENDENCIES)
    assert missing == []
    assert error is None


def test_import_chain_names_the_absent_dependencies(monkeypatch):
    _patch_chain_imports(
        monkeypatch,
        {
            "torch": ModuleNotFoundError("No module named 'torch'", name="torch"),
            "transformers": object(),
            "torchaudio": object(),
        },
    )
    _modules, missing, error = toolchain._import_chain()
    assert missing == ["torch"]
    assert error is None


def test_import_chain_records_an_absence_that_is_not_a_dependency(monkeypatch):
    # torch IS installed but imports something else that isn't: a broken
    # install, not a plain absence — the error route, never "missing".
    _patch_chain_imports(
        monkeypatch,
        {
            "torch": ModuleNotFoundError("No module named 'semop'", name="semop"),
            "transformers": object(),
            "torchaudio": object(),
        },
    )
    _modules, missing, error = toolchain._import_chain()
    assert missing == []
    assert error is not None


def test_import_chain_records_any_other_import_failure(monkeypatch):
    # A load that raises beyond ModuleNotFoundError (an undefined symbol,
    # a mismatched wheel) is the same broken-install route.
    _patch_chain_imports(
        monkeypatch,
        {
            "torch": RuntimeError("undefined symbol: _ZN"),
            "transformers": object(),
            "torchaudio": object(),
        },
    )
    _modules, missing, error = toolchain._import_chain()
    assert missing == []
    assert error is not None


def test_import_chain_puts_the_bundled_tools_dir_ahead(monkeypatch, tmp_path):
    from type_as_you_speak import torch_backend

    inserted = _patch_chain_imports(
        monkeypatch,
        {"torch": object(), "transformers": object(), "torchaudio": object()},
    )
    monkeypatch.setattr(torch_backend, "tools_path", lambda: str(tmp_path))
    toolchain._import_chain()
    assert inserted == [str(tmp_path)]
