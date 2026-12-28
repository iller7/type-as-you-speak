# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""Complete the GPU runtime path: detect, plan, apply — with consent.

Issue #559: a detected card proves nothing. CTranslate2 dlopens
``libcublas.so.12`` at the first decode, not at model load (#553), so a
machine with an NVIDIA GPU but no runtime libraries fails mid-session — or
falls back to CPU when the config allows it. The locked source installer's
``--cuda`` profile ships the libraries, but a development checkout
(``make setup`` installs only the gui extra) and the pipx route land on CPU
without them. This module owns the fix on every route, mirroring
input_setup's consent pattern:

1. Detect — the card (NVIDIA via ``nvidia-smi`` / ``/proc/driver/nvidia``,
   mirroring install.sh; AMD via ``rocm-smi`` / ``lspci``, mirroring
   gui_system), whether the runtime CTranslate2 dlopens resolves
   (``models.cuda_runtime_present``), and the install route (the app's own
   virtualenv vs a distro package prefix).
2. Plan — the exact ``uv pip install`` into the app's environment (versions
   pinned from uv.lock when it is findable), or the guidance for what the
   app cannot own (a distro package prefix, a missing uv, a non-x86-64
   host, AMD/ROCm).
3. Apply only on consent. Declining — or a non-interactive run — leaves the
   environment exactly as it was; the CPU fallback (``device = auto``) keeps
   working and the printed commands remain the manual remedy.
4. Prove the load (#561) — after an applied install the report dlopens the
   installed libraries before claiming success: a file-presence check is
   not a verdict, and a wheel that fails to load is named there, not
   discovered mid-first-decode.

The AMD path is guidance only: the standard pip CTranslate2 wheel is
CUDA/CPU only, and a ROCm build is a separate, experimental install the app
never performs for you (the system ROCm stack belongs to the distribution).
Nothing here touches the strict-offline dictation process — this is an
explicit, consented setup action, like ``tays download`` and
``tays setup --fix-input``.
"""

from __future__ import annotations

import ctypes
import platform
import re
import shlex
import shutil
import site
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

from . import console, models, wiring

# The locked `cuda` extra's packages (pyproject.toml, Linux x86_64 gated):
# CTranslate2's current Linux wheels require CUDA 12 and cuDNN 9, and these
# four wheels are transitively closed — installing them is the extra.
CUDA_EXTRA_PACKAGES = (
    "nvidia-cublas-cu12",
    "nvidia-cudnn-cu12",
    "nvidia-cuda-runtime-cu12",
    "nvidia-cuda-nvrtc-cu12",
)

# The download is large (the cublas wheel alone is ~0.6 GB per uv.lock), so
# the install step gets a generous timeout — longer than the input fixer's.
INSTALL_TIMEOUT = 1800


@dataclass
class State:
    """What the detection found — read-only facts, no decisions."""

    nvidia: str | None  # short name of an NVIDIA card, None when absent
    amd: str | None  # short name of an AMD card (rocm-smi, then lspci)
    amd_usable: bool  # the installed CTranslate2 build can use the AMD card
    runtime_present: bool  # models.cuda_runtime_present() — libcublas.so.12 resolves
    venv_python: Path | None  # the app environment's own python; None when
    # this process runs from a distro package prefix or an unknown env
    native_package: bool  # running from a distro package prefix (/usr)
    uv: bool  # uv is on PATH
    x86_64: bool  # the locked cuda extra's platform gate
    lock_versions: dict[str, str]  # pinned versions when a lockfile is found


@dataclass
class Step:
    """One planned action. ``argv`` None means guidance only — never run.
    ``commands`` are the exact manual commands printed with a guidance
    step (uninstall.py's Guidance pattern, folded in)."""

    what: str
    argv: list[str] | None = None
    commands: list[str] = field(default_factory=list)


def _nvidia_gpu() -> str | None:
    """An NVIDIA card, if one is present — install.sh's probe, mirrored:
    ``nvidia-smi -L`` first (with the card name from the query), then the
    driver's proc filesystem. Every probe degrades instead of raising."""
    if shutil.which("nvidia-smi"):
        try:
            listed = subprocess.run(
                ["nvidia-smi", "-L"], capture_output=True, timeout=8
            )
            if listed.returncode == 0:
                named = subprocess.run(
                    ["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"],
                    capture_output=True,
                    text=True,
                    timeout=8,
                )
                lines = named.stdout.splitlines()
                if lines and lines[0].strip():
                    return lines[0].strip()
                return "NVIDIA GPU"
        except (OSError, subprocess.TimeoutExpired):
            pass
    if Path("/proc/driver/nvidia").is_dir():
        return "NVIDIA GPU (driver present)"
    return None


def _amd_gpu() -> str | None:
    """A short name for an AMD GPU, if one is present — gui_system._amd_gpu
    mirrored, not imported (that module pulls PySide6 at module level, which
    is unsafe in a CLI/headless context). lspci first, rocm-smi fallback in
    the shape rocm-smi 7.x prints; the field-choice rationale lives in
    gui_system's docstring."""
    try:
        out = subprocess.run(
            ["lspci"], capture_output=True, text=True, timeout=5
        ).stdout
        for line in out.splitlines():
            if re.search(r"VGA|3D controller|Display controller", line) and re.search(
                r"AMD|ATI", line
            ):
                name = line.split(":", 2)[-1].strip()
                brackets = re.findall(r"\[([^\]]+)\]", name)
                return brackets[-1] if brackets else name
    except Exception:
        pass
    try:
        out = subprocess.run(
            ["rocm-smi", "--showproductname"], capture_output=True, text=True, timeout=8
        ).stdout
        m = re.search(r"GPU\[\d+\]\s*:\s*Card Series:\s*(.+)", out)
        if m:
            return m.group(1).strip()
    except Exception:
        pass
    return None


def _gpu_count() -> int | None:
    """GPUs the INSTALLED CTranslate2 build can actually use (via the HIP
    layer this covers ROCm too) — gui_system._gpu_count mirrored. 0 = no
    usable GPU with this build; None = ctranslate2 not importable."""
    try:
        import ctranslate2

        return int(ctranslate2.get_cuda_device_count())
    except Exception:
        return None


def _venv_python() -> Path | None:
    """The app environment's own python, when this process runs inside a
    virtualenv (a checkout .venv, an install snapshot, pipx, uv tool). None
    for a distro package prefix — the app must never install into /usr."""
    prefix = Path(sys.prefix)
    if not (prefix / "pyvenv.cfg").is_file():
        return None
    python = prefix / "bin" / "python"
    return python if python.exists() else None


def _lock_roots() -> list[Path]:
    """Where to look for uv.lock: this process's checkout (the package sits
    under the repo root), then the source checkout the wiring records (a
    snapshot install runs the checkout's environment). Deduplicated, in
    order."""
    roots: list[Path] = []
    checkout_root = Path(__file__).resolve().parents[2]
    if (checkout_root / "pyproject.toml").is_file():
        roots.append(checkout_root)
    state = wiring.read_wiring()
    if state and state.get("checkout"):
        wired = Path(state["checkout"]).resolve()
        if wired not in roots:
            roots.append(wired)
    return roots


def _lock_versions() -> dict[str, str]:
    """The pinned versions of the locked `cuda` extra, parsed from uv.lock
    when the lockfile is findable. Empty when no lockfile is findable — the
    plan then refuses to install unpinned and says so. Never a hardcoded
    version: the lock is the single source of truth."""
    import tomllib

    for root in _lock_roots():
        lock = root / "uv.lock"
        if not lock.is_file():
            continue
        try:
            data = tomllib.loads(lock.read_text(encoding="utf-8"))
        except (OSError, tomllib.TOMLDecodeError):
            continue
        versions: dict[str, str] = {}
        for package in data.get("package", []):
            name = package.get("name")
            if name in CUDA_EXTRA_PACKAGES:
                version = package.get("version")
                if version:
                    versions[name] = version
        if versions:
            return versions
    return {}


def detect() -> State:
    """Probe the GPU runtime path. Read-only: every probe degrades instead
    of raising. The CTranslate2 probe runs only when an AMD card is present
    and no NVIDIA card takes precedence (importing it otherwise would be
    waste on the common routes)."""
    nvidia = _nvidia_gpu()
    amd = _amd_gpu()
    amd_usable = False
    if amd and not nvidia:
        # gui_settings_pages' rocm_ok rule, mirrored: the build must report
        # the GPU (None = cannot probe, treated as usable there too), and a
        # CUDA build active on an NVIDIA card does not cover AMD.
        count = _gpu_count()
        amd_usable = count is None or count > 0
    return State(
        nvidia=nvidia,
        amd=amd,
        amd_usable=amd_usable,
        runtime_present=models.cuda_runtime_present(),
        venv_python=_venv_python(),
        native_package=Path(sys.prefix).is_relative_to(Path("/usr")),
        uv=shutil.which("uv") is not None,
        x86_64=platform.machine() == "x86_64",
        lock_versions=_lock_versions(),
    )


def amd_guidance_needed(state: State) -> bool:
    """True when the machine's dictation GPU is AMD and the installed
    CTranslate2 build cannot use it. An AMD card beside an NVIDIA one is
    not the dictation GPU (``device = auto`` prefers CUDA), so it gets no
    remedy of its own — the GUI disables its ROCm option on exactly such
    machines (gui_settings_pages' rocm_ok rule)."""
    return bool(state.amd) and not state.amd_usable and not state.nvidia


def gaps(state: State) -> list[str]:
    """Human-readable gaps the fixer can address (setup offers on any of
    these). An AMD card the installed build already uses — or one sitting
    beside the dictation GPU's NVIDIA card — is never a gap."""
    out: list[str] = []
    if state.nvidia and not state.runtime_present:
        out.append("NVIDIA card detected but the CUDA runtime libraries are missing")
    if amd_guidance_needed(state):
        out.append("AMD card detected without a usable ROCm build")
    return out


def rocm_guidance() -> list[str]:
    """The exact manual steps for an AMD GPU — verified against CTranslate2
    v4.9.1 (the pinned version) on 2026-12-24: the standard PyPI wheel is
    CUDA/CPU only; prebuilt ROCm wheels ship as
    ``rocm-python-wheels-Linux.zip`` on the project's releases page; RDNA 2/3
    (RX 6000/7000 series) are supported; upstream exposes the ROCm backend
    through the same ``device="cuda"`` API (HIP), which this app's config
    spells ``rocm``. AMD acceleration is experimental and unverified for
    this app (test-evidence.md) — printed guidance, never executed."""
    return [
        "1. Install your distribution's ROCm stack — follow your "
        "distribution's AMD GPU documentation (the app never runs system "
        "installs for you).",
        "2. Get a ROCm-enabled CTranslate2 build: prebuilt ROCm wheels ship "
        "as 'rocm-python-wheels-Linux.zip' on CTranslate2's GitHub releases "
        "page (RDNA 2/3 — RX 6000/7000 series). Install the wheel matching "
        "your CTranslate2 version into the app's environment.",
        '3. Point the app at it: set device = "rocm" in '
        "~/.config/type-as-you-speak/config.toml (the ROCm build is "
        "selected through the same device interface as CUDA — HIP).",
        "4. Verify with `tays doctor` and a real dictation. AMD "
        "acceleration is experimental and unverified for this app — record "
        "the hardware and the build's origin (test-evidence.md).",
    ]


def _install_argv(state: State) -> list[str]:
    """The exact uv invocation for the detected route: the app environment's
    own python and the four locked packages, pinned from uv.lock. Only
    called when a lock was found — the no-lock route is guidance-only."""
    argv = ["uv", "pip", "install", "--python", str(state.venv_python)]
    for name in CUDA_EXTRA_PACKAGES:
        version = state.lock_versions.get(name)
        argv.append(f"{name}=={version}" if version else name)
    return argv


def plan(state: State) -> list[Step]:
    """The path from this state to a working GPU runtime, in order.
    Guidance steps (argv None) are printed but never run."""
    steps: list[Step] = []
    if state.nvidia and not state.runtime_present:
        command = " ".join(shlex.quote(a) for a in _install_argv(state))
        if not state.x86_64:
            steps.append(
                Step(
                    what="the locked CUDA runtime targets Linux x86-64 (the "
                    "cuda extra's platform gate) — this machine is a "
                    "different architecture; install your distribution's "
                    "CUDA packages that provide libcublas.so.12 (see the GPU "
                    "runtime troubleshooting entry)",
                )
            )
        elif state.venv_python is None:
            where = (
                "running from a distro package prefix — the app installs "
                "into its own environment only, never into /usr"
                if state.native_package
                else "an environment whose own python the app could not "
                "locate — there is nowhere the app can install on this route"
            )
            steps.append(
                Step(
                    what=f"{where}; use your distribution's CUDA packages "
                    "that provide libcublas.so.12, or reinstall with the "
                    "locked source installer (see the GPU runtime "
                    "troubleshooting entry)",
                )
            )
        elif not state.uv:
            steps.append(
                Step(
                    what="uv is not on PATH — the app will not run the "
                    "install itself; install uv (docs/install-source.md "
                    "documents it) or run this yourself:",
                    commands=[command],
                )
            )
        elif not state.lock_versions:
            # Fail closed: without a lockfile the versions would be
            # unpinned "latest compatible", and the repair must never
            # silently install those. Guidance only — the locked routes
            # are the source installer and a development checkout.
            steps.append(
                Step(
                    what="no uv.lock found for this route — the app will not "
                    "install unpinned CUDA wheels. Reinstall with the locked "
                    "source installer (`./install.sh --cuda` from a source "
                    "checkout, or `uv sync --locked --extra gui --extra cuda` "
                    "in a development checkout), or use your distribution's "
                    "CUDA packages that provide libcublas.so.12 (see the GPU "
                    "runtime troubleshooting entry)"
                )
            )
        else:
            steps.append(
                Step(
                    what="install the locked CUDA runtime libraries into the "
                    "app's own environment",
                    argv=_install_argv(state),
                )
            )
    if amd_guidance_needed(state):
        steps.append(
            Step(
                what="AMD/ROCm — the app cannot install this for you: the "
                "standard PyPI wheel is CUDA/CPU only and the system ROCm "
                "stack belongs to your distribution. Exact manual steps "
                "(never run here):",
                commands=rocm_guidance(),
            )
        )
    return steps


def _runs(step: Step) -> bool:
    """True when the step runs a command (vs guidance)."""
    return step.argv is not None


def _command_preview(step: Step) -> str:
    assert step.argv is not None
    return " ".join(shlex.quote(a) for a in step.argv)


def _print_plan_step(step: Step) -> None:
    """One planned step before consent: what it does, and the exact command
    (or guidance) it carries — every command is printed before it runs."""
    if console.color_enabled():
        glyph = console.paint("→", "cyan") if _runs(step) else console.paint("·", "dim")
        print(f"  {glyph} {step.what}")
        if _runs(step):
            print(f"    {console.paint(_command_preview(step), 'dim')}")
        for command in step.commands:
            print(f"    {console.paint(command, 'dim')}")
    else:
        print(f"  [{'i' if not _runs(step) else '$'}] {step.what}")
        if _runs(step):
            print(f"       {_command_preview(step)}")
        for command in step.commands:
            print(f"       {command}")


def _run_step(step: Step) -> bool:
    """Run one planned step. Returns False on failure (the plan stops)."""
    assert step.argv is not None
    preview = _command_preview(step)
    if console.color_enabled():
        print(f"      {console.paint('$ ' + preview, 'dim')}")
    else:
        print(f"  $ {preview}")
    try:
        result = subprocess.run(
            step.argv,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=INSTALL_TIMEOUT,
        )
    except (OSError, subprocess.TimeoutExpired) as e:
        print(console.fail_note(f"could not run: {e}"))
        return False
    if result.returncode != 0:
        print(console.fail_note(f"exited with {result.returncode}"))
        err = result.stderr.decode(errors="replace").strip()
        if err:
            print(f"    {console.paint(err.splitlines()[0], 'dim')}")
        return False
    return True


# The load proof's library directories (#561), in the order
# models._preload_nvidia loads them (cublas, cudart, nvrtc first; cudnn
# last). Sonames track the package versions, so the directories are
# enumerated — never a hardcoded version list.
_LOAD_PROOF_DIRS = (
    "nvidia/cublas/lib",
    "nvidia/cuda_runtime/lib",
    "nvidia/cuda_nvrtc/lib",
    "nvidia/cudnn/lib",
)


def _installed_runtime_libs() -> list[Path]:
    """The CUDA libraries the installed wheels placed in this environment's
    site-packages — the set the load proof covers. The setup process and
    the install target are the same environment by construction
    (``_venv_python()`` is only non-None when this process runs inside that
    venv), so the proof runs in-process. Soname symlinks deduplicate by
    realpath, so each physical library loads once."""
    try:
        sp = site.getsitepackages()[0]
    except Exception:
        return []
    seen: set[Path] = set()
    libs: list[Path] = []
    for sub in _LOAD_PROOF_DIRS:
        libdir = Path(sp) / sub
        if not libdir.is_dir():
            continue
        for lib in sorted(libdir.glob("lib*.so*")):
            real = lib.resolve()
            if real not in seen:
                seen.add(real)
                libs.append(lib)
    return libs


def _prove_runtime_loads() -> tuple[list[str], int]:
    """dlopen every installed runtime library in preload order — the proof
    the fixer's verdict rests on (#561). Unlike models._preload_nvidia the
    OSError is not swallowed: a library that fails to load is a failure to
    report, not a silence. Returns (failure lines, loaded count)."""
    failures: list[str] = []
    loaded = 0
    for lib in _installed_runtime_libs():
        try:
            ctypes.CDLL(str(lib), mode=ctypes.RTLD_GLOBAL)
        except OSError as exc:
            failures.append(f"{lib.name}: {exc}")
        else:
            loaded += 1
    return failures, loaded


def ensure_gpu(*, assume_yes: bool = False) -> int:
    """The consent-gated fix path. 0 when the GPU runtime is ready (or no
    card needs one), 1 when it is not — including when the user declines or
    the route only allows guidance, which must leave the environment
    exactly as it was. After an applied install the verdict is a load
    proof, not a file-presence check (#561): a library that installs but
    fails to dlopen is named here, not discovered mid-first-decode."""
    state = detect()
    missing = gaps(state)
    if not missing:
        print(f"  {console.ok_mark()} GPU runtime is ready — nothing to fix")
        return 0

    steps = plan(state)
    print()
    print(console.section("GPU runtime — what is missing:"))
    for gap in missing:
        print(f"  {console.miss_mark()} {gap}")
    print()
    print(console.section("The fix — every command is printed before it runs:"))
    for step in steps:
        _print_plan_step(step)

    runnable = any(_runs(step) for step in steps)
    if runnable and not assume_yes:
        if not sys.stdin.isatty():
            print(
                "\n  Non-interactive run: nothing was changed. Apply the fix "
                "with `tays setup --fix-gpu`, or run the commands above "
                "yourself."
            )
            return 1
        try:
            answer = input(console.paint("Apply these fixes now?", "bold") + " [y/N] ")
        except EOFError:
            answer = ""
        if answer.strip().lower() not in ("y", "yes"):
            print(
                "\n  Left unchanged — nothing was installed. Dictation keeps "
                "working on the CPU fallback; the commands above are the "
                "manual remedy."
            )
            return 1

    if runnable:
        print()
        print(console.section("Applying the fix:"))
        for step in steps:
            if not _runs(step):
                if console.color_enabled():
                    print(f"  {console.paint('·', 'dim')} {step.what}")
                else:
                    print(f"  [i]  {step.what}")
                continue
            if console.color_enabled():
                print(f"  {console.paint('→', 'cyan')} {step.what}")
            else:
                print(f"  ->   {step.what}")
            if not _run_step(step):
                print()
                print(
                    console.fail_note(
                        "the fix stopped here — rerun `tays setup` after "
                        "fixing the error above"
                    )
                )
                return 1

    # Re-detect and report honestly: the card facts are re-probed, not
    # assumed from the plan.
    final = detect()
    print()
    print(console.section("GPU runtime after the fix:"))
    load_failed = False
    if final.nvidia and final.runtime_present:
        if runnable:
            # An install ran: the verdict must prove the runtime loads,
            # not merely that its files exist (#561) — a wheel that fails
            # to dlopen is reported here, not mid-first-decode.
            failures, loaded = _prove_runtime_loads()
            if failures:
                load_failed = True
                print(
                    f"  {console.miss_mark()} NVIDIA card — the installed "
                    "CUDA runtime failed to load; GPU decode will still "
                    "fail, the CPU fallback keeps working"
                )
                for line in failures:
                    print(f"    {console.paint(line, 'dim')}")
            elif loaded:
                print(
                    f"  {console.ok_mark()} NVIDIA card — CUDA runtime "
                    f"installed and loads ({loaded} librar"
                    f"{'y' if loaded == 1 else 'ies'})"
                )
            else:
                # Nothing sits in this environment's site-packages (e.g. a
                # system CUDA package appeared between the prompt and the
                # re-detect): the file verdict stands, the proof was
                # skipped — said so, never implied.
                print(
                    f"  {console.ok_mark()} NVIDIA card — CUDA runtime "
                    "libraries resolve (load proof skipped: no wheel "
                    "libraries in this environment)"
                )
        else:
            # Nothing was installed on this route: the file verdict.
            print(f"  {console.ok_mark()} NVIDIA card — CUDA runtime libraries resolve")
    elif final.nvidia:
        print(
            f"  {console.miss_mark()} NVIDIA card — CUDA runtime still missing "
            "(declined, guidance-only route, or a failed step); GPU decode "
            "fails honestly, the CPU fallback keeps working"
        )
    # An AMD card beside the dictation GPU's NVIDIA card stays silent: it
    # is not the dictation GPU and needs no remedy of its own.
    if amd_guidance_needed(final):
        print(
            f"  {console.info_mark()} AMD card — ROCm is manual; the steps "
            "above are the remedy (nothing was installed)"
        )
    elif final.amd and final.amd_usable:
        print(
            f"  {console.ok_mark()} AMD card — the installed build reports GPU access"
        )
    if not final.nvidia and not final.amd:
        print(f"  {console.ok_mark()} no GPU detected — CPU fallback (device = auto)")
    if load_failed:
        # The files are there but the runtime does not load: an honest
        # failure, never a success exit (#561).
        return 1
    return 0 if not gaps(final) else 1
