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

import glob
import importlib
import importlib.util
import json
import os
import shlex
import subprocess
import sys

from . import __version__, console, gpus, privacy, runtime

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


# ---- the optional engine chain: one install command, one consent fixer ----
# The chain is the product's one-click surface (the GUI's Install system
# tools button) and now also the setup fixer's — one command builder both
# call. It lives here, not in the GUI module, so the CLI never imports Qt.

# Resolve the extra against the running release, including in an unseeded source venv.
# The venv path installs the [granite] extra: [parakeet] (#288) and
# [cohere] (#690) are the identical package set, so one spec serves all
# three torch-chain engines.
_GRANITE_SPEC = f"tays[granite]=={__version__}"

# Which wheels the install takes (measured 2026-12-15): the default PyPI
# torch wheel carries the CUDA chain (≈5.5 GB into the venv — nvidia libs
# 4.1 GB + triton 1.0 GB), while PyTorch's CPU index carries the same
# version ranges without any of it (≈1.3 GB, zero GPU packages — pip
# dry-run and real install verified; uv's --torch-backend auto does the
# same detection natively).
_CPU_INDEX_ARGS = ("--extra-index-url", "https://download.pytorch.org/whl/cpu")
_PCI_DEVICES = "/sys/bus/pci/devices"
_NVIDIA_VENDOR = "0x10de"


def _nvidia_card_absent() -> bool:
    """True when PCI enumeration ran and found no NVIDIA device. The scan
    is plain sysfs file reads — no lspci/nvidia-smi dependency, and
    driver-less (a machine whose driver is broken still enumerates, and
    the CUDA wheel is the right pick there too). Uncertain cases (no
    sysfs, read errors) read False: the GPU-capable command is the safe
    default — a missed GPU would strand the machine on CPU wheels until
    a reinstall, while a false GPU only costs disk."""
    if not os.path.isdir(_PCI_DEVICES):
        return False
    try:
        for path in glob.glob(os.path.join(_PCI_DEVICES, "*", "vendor")):
            with open(path, encoding="ascii") as handle:
                if handle.read().strip() == _NVIDIA_VENDOR:
                    return False
    except OSError:
        return False
    return True


def _takes_cpu_index(device: str) -> bool:
    """True when the install takes PyTorch's CPU index. The device
    choice decides where it can: 'cpu' always takes the CPU wheels,
    'cuda' always the GPU-capable ones — explicit intent wins. 'auto'
    and 'rocm' (the torch-chain engines have no ROCm torch path) fall
    back to PCI detection."""
    if device == "cpu":
        return True
    if device == "cuda":
        return False
    return _nvidia_card_absent()


class UvUnavailable(RuntimeError):
    """The route needs uv but it cannot be resolved (#994). The window
    turns this into a guided step with the exact install command — the
    button must never dead-end on a missing uv, and must never build a
    command the child cannot launch."""


def install_tools_command(
    device: str = "auto", *, force_torch: bool = False
) -> tuple[list[str], dict]:
    """Use a private target with distro Python and the app's own environment in a venv."""
    from .model_cache import native_tools_dir, resolve_uv

    privacy.configure_environment()
    target = native_tools_dir()
    use_uv = target is not None or importlib.util.find_spec("pip") is None
    if use_uv:
        # #994: resolve beyond PATH (a desktop launcher misses ~/.local/bin)
        # — and when uv is genuinely absent, say so instead of building a
        # command that fails at launch with a bare "uv" refusal.
        uv_path = resolve_uv()
        if uv_path is None:
            raise UvUnavailable
        command = [
            uv_path,
            "pip",
            "install",
            "--no-config",
            "--python",
            sys.executable,
            "--only-binary",
            ":all:",
        ]
    else:
        command = [sys.executable, "-m", "pip", "install"]
    if target is not None:
        # A fresh --target cannot resolve the installed app's extra. Tests check these against pyproject.
        command += [
            "--target",
            str(target),
            "transformers[torch]>=5.27,<6",
            "torch>=2.15,<3",
            "torchaudio>=2.11.1,<3",
        ]
        if force_torch:
            command += [
                "--reinstall-package",
                "torch",
                "--reinstall-package",
                "torchaudio",
            ]
        elif _takes_cpu_index(device):
            command += ["--torch-backend", "cpu"]
    elif force_torch:
        # A plain install would leave the already-satisfied CPU build in place.
        command += ["--reinstall-package", "torch"] if use_uv else ["--force-reinstall"]
        command.append("torch>=2.15,<3")
    else:
        command.append(_GRANITE_SPEC)
        if _takes_cpu_index(device):
            command += ["--torch-backend", "cpu"] if use_uv else list(_CPU_INDEX_ARGS)
    return command, privacy.python_environment()


def ensure_tools(*, assume_yes: bool = False) -> int:
    """The consent-gated fix for the optional engine chain (#1163). 0 when
    the shared torch chain is present, 1 when it is not — including a
    decline, which leaves the system exactly as it was and the sheet
    naming the gap, so a setup run never all-clears an engine that cannot
    run."""
    from . import torch_backend

    missing = torch_backend.missing_deps()
    if not missing:
        return 0
    print()
    print(console.section("Optional engine tools — what is missing:"))
    print(
        console.miss_line(
            f"the shared torch chain ({', '.join(missing)}) — Granite, "
            "Parakeet and Cohere need it"
        )
    )
    print()
    print(console.section("The fix — every command is printed before it runs:"))
    try:
        command, environment = install_tools_command(
            str(runtime.CFG.get("device") or "auto")
        )
    except UvUnavailable:
        command = None
    if command is not None:
        print(
            console.plan_line(
                "install the shared chain into the app's own environment",
                runs=True,
            )
        )
        print("  " + console.paint(" ".join(shlex.quote(a) for a in command), "dim"))
    if command is None:
        print(
            console.fail_note(
                "uv cannot be resolved — install uv, then rerun `tays setup` "
                "(the GUI's Install system tools button prints the same "
                "command when the chain is missing)."
            )
        )
        return 1
    if not assume_yes:
        if not sys.stdin.isatty():
            print(
                "\n  Non-interactive run: nothing was changed. Apply the fix with "
                "`tays setup --fix-tools`, or run the command above yourself."
            )
            return 1
        try:
            answer = input(console.paint("Apply this fix now?", "bold") + " [y/N] ")
        except EOFError:
            answer = ""
        if answer.strip().lower() not in ("y", "yes"):
            print(
                "\n  Left unchanged — nothing was installed. The three torch "
                "engines keep their missing-tools state; the GUI's Install "
                "system tools button or `uv sync --locked --extra gui --extra "
                "<engine>` installs the chain."
            )
            return 1
    print()
    print(console.section("Applying the fix:"))
    print(
        console.plan_line(
            "install the shared chain into the app's own environment", runs=True
        )
    )
    try:
        completed = subprocess.run(command, env=environment, check=False)
    except (OSError, subprocess.SubprocessError):
        print(
            console.fail_note(
                "the install could not be launched — rerun `tays setup` after "
                "fixing the error above"
            )
        )
        return 1
    if completed.returncode != 0:
        print(
            console.fail_note(
                "the install failed — the command above is the manual remedy"
            )
        )
        return 1
    print(console.ok_line("engine tools installed"))
    return 0
