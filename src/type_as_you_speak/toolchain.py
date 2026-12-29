# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""Prove the torch-chain toolchain instead of presuming it (#909).

Presence (``find_spec``) says a wheel is installed; it never proved that the
chain imports, that the torch build matches the Device choice, or that CUDA
is visible and executable to the installed torch. The proof runs in a child
process: importing torch inside the UI or the doctor process would carry its
runtime into surfaces that must stay light, and a child that crashes here is
a category, not a dead window. The child prints exactly one sentinel line;
every consumer reads the same categories, and a verdict that never arrives
is ``CAT_PROBE_FAILED`` — a proof mechanism that cannot run proves nothing,
and says so.

No GPU is required to run the proof: on a CPU-only machine the honest answer
("CUDA not visible to torch") is itself a proven state, and the categories
are fixed strings — never a backend message (#784's rule).
"""

import importlib
import json
import subprocess
import sys

from . import gpus, privacy

PROBE_FLAG = "TAYS-TOOLCHAIN-PROBE"
PROBE_TIMEOUT_S = 120

# The verdict categories — one fixed vocabulary the surfaces share (the
# notification, the install button's named gap, the doctor line). The
# wording follows FailureKind's house style: a category reads as a phrase
# inside a sentence, never as a code.
CAT_OK = "ok"
CAT_MISSING = "missing dependency"
CAT_BROKEN = "broken install"
CAT_CPU_BUILD = "CPU-only torch build"
CAT_CUDA_HIDDEN = "CUDA not visible to torch"
CAT_CUDA_FAILED = "CUDA test computation failed"
CAT_PROBE_FAILED = "proof could not run"

# Devices that demand a GPU proof outright; "auto" demands one unless the
# card probe is certain there is none, and "cpu" is imports-only.
GPU_DEVICES = ("cuda", "rocm")


def _verdict(category: str, **fields) -> dict:
    """The verdict shape every route returns: one category plus the facts
    the proof established (None where the proof never asked)."""
    verdict = {
        "category": category,
        "missing": [],
        "cpu_build": None,
        "cuda_visible": None,
        "cuda_executable": None,
    }
    verdict.update(fields)
    return verdict


def _import_chain():
    """Import the shared chain the way the session does — the bundled tools
    directory ahead of site-packages, heavy libraries only here (in the
    child, never in the calling surface). Returns
    ``(modules, missing, error)``: ``missing`` names the dependencies that
    are absent, ``error`` the first failure that is not a plain absence (a
    broken install raises beyond ``ModuleNotFoundError``)."""
    from . import torch_backend

    path = torch_backend.tools_path()
    if path:
        torch_backend.insert_tools_path(path)
    modules, missing, error = {}, [], None
    for name in torch_backend.DEPENDENCIES:
        try:
            modules[name] = importlib.import_module(name)
        except ModuleNotFoundError as e:
            if e.name in torch_backend.DEPENDENCIES:
                missing.append(name)
            elif error is None:
                error = e
        except Exception as e:  # a broken install raises beyond ModuleNotFound
            if error is None:
                error = e
    return modules, missing, error


def _cuda_check(torch):
    """``(visible, executable)`` — whether torch sees the card and whether a
    small test computation actually runs on it. Either probe raising reads
    as not-proven, never as a crash of the whole proof (#784: a failed probe
    is never read as a healthy one)."""
    try:
        visible = bool(torch.cuda.is_available())
    except Exception:
        return False, False
    if not visible:
        return False, False
    try:
        tensor = torch.ones(4, device="cuda")
        executable = float(tensor.sum()) == 4.0
    except Exception:
        return True, False
    return True, executable


def probe(device: str) -> dict:
    """The verdict for a configured device: the chain's imports always, and
    CUDA visibility/executability when the device demands a GPU — explicit
    ``cuda``/``rocm`` always, ``auto`` unless the card probe is certain
    there is none (an uncertain probe demands the proof too — #784), and a
    forced ``cpu`` never touches the card."""
    device = str(device).lower()
    modules, missing, error = _import_chain()
    if missing:
        return _verdict(CAT_MISSING, missing=sorted(missing))
    if error is not None:
        return _verdict(CAT_BROKEN)
    torch = modules["torch"]
    cpu_build = str(getattr(torch, "__version__", "")).endswith("+cpu")
    demanded = device in GPU_DEVICES or (
        device == "auto" and gpus.probe_nvidia().state is not gpus.ProbeState.NONE
    )
    if not demanded:
        return _verdict(CAT_OK, cpu_build=cpu_build)
    if cpu_build:
        return _verdict(CAT_CPU_BUILD, cpu_build=True)
    visible, executable = _cuda_check(torch)
    if not visible:
        return _verdict(CAT_CUDA_HIDDEN, cpu_build=False, cuda_visible=False)
    if not executable:
        return _verdict(
            CAT_CUDA_FAILED,
            cpu_build=False,
            cuda_visible=True,
            cuda_executable=False,
        )
    return _verdict(CAT_OK, cpu_build=False, cuda_visible=True, cuda_executable=True)


def probe_main(device: str) -> int:
    """The child's entry point: print the one verdict line and exit 0. A
    crash before the print is the parent's ``CAT_PROBE_FAILED``, by design —
    the channel carries the verdict or says nothing."""
    print(f"{PROBE_FLAG} {json.dumps(probe(device))}", flush=True)
    return 0


_PROBE_CODE = (
    "import sys; from type_as_you_speak import toolchain; "
    "raise SystemExit(toolchain.probe_main(sys.argv[1]))"
)


def probe_command(device: str) -> tuple[list[str], dict]:
    """The child command and its private environment — the same route the
    download and install children take, policy environment included."""
    privacy.configure_environment()
    return (
        [sys.executable, "-c", _PROBE_CODE, str(device)],
        privacy.python_environment(),
    )


def parse_verdict(stdout) -> dict | None:
    """The verdict from the child's output, or None when it printed none (a
    crash, a kill, a timeout). Only the sentinel line counts — torch's
    import chatter never becomes a verdict."""
    for line in (stdout or "").splitlines():
        line = line.strip()
        if not line.startswith(PROBE_FLAG):
            continue
        try:
            verdict = json.loads(line[len(PROBE_FLAG) :].strip())
        except ValueError:
            return None
        if isinstance(verdict, dict) and verdict.get("category"):
            return verdict
    return None


def run_proof(device: str, *, timeout: float = PROBE_TIMEOUT_S) -> dict:
    """The synchronous proof — ``tays doctor`` and the tests. Never raises:
    a proof mechanism that cannot run returns ``CAT_PROBE_FAILED`` and says
    so, so a broken child degrades the report instead of killing it."""
    command, environment = probe_command(device)
    try:
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=timeout,
            env=environment,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return _verdict(CAT_PROBE_FAILED)
    if completed.returncode != 0:
        return _verdict(CAT_PROBE_FAILED)
    return parse_verdict(completed.stdout) or _verdict(CAT_PROBE_FAILED)
