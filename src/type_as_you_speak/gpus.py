# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""GPU detection — the one owner of "which GPU is present, and what is it
called" (#784).

Four surfaces used to answer this with four independent probes (the
session's log name, the status line, the setup fixer's detection, the
settings window's device radios), each with its own fallbacks — and
every probe collapsed "probe failed" into "no GPU", so a broken
nvidia-smi or a missing lspci read as absence: the fixer's NVIDIA gate
dropped silently and doctor reported no GPU on machines that have one.

One owner now, with an explicit three-state result:

* ``FOUND`` — a working probe (or the loaded driver's evidence) saw the
  card; ``name`` is the card's name.
* ``NONE`` — a working probe ran and saw no card: absence is asserted.
* ``UNKNOWN`` — the probe failed (missing binary, nonzero exit,
  timeout): absence CANNOT be claimed; ``reason`` names the tool and
  the failure kind — never the tool's stderr, which can carry machine
  detail.

Probes are cached per process (the 1 Hz status poll must not re-run a
subprocess every second; a GPU does not come or go while an app runs).
The setup fixer clears the cache at ``detect()``'s entry so its
after-the-fix re-detection re-probes instead of reusing pre-fix
evidence. Callers that report presence read the state; callers that
only decorate a line take ``gpu_name()``."""

import enum
import re
import subprocess
from pathlib import Path
from typing import NamedTuple


class ProbeState(enum.Enum):
    """What a probe may conclude — failure is never absence."""

    FOUND = "found"
    NONE = "none"
    UNKNOWN = "unknown"


class GpuProbe(NamedTuple):
    state: ProbeState
    name: str | None = None  # the card's name when FOUND
    reason: str | None = None  # why UNKNOWN; None otherwise

    @property
    def found(self) -> bool:
        """A card was confirmed — the flag every consumer gate reads.
        NONE and UNKNOWN both read False, but only UNKNOWN carries a
        reason: consumers that REPORT must tell them apart."""
        return self.state is ProbeState.FOUND


_CACHE: dict[str, GpuProbe] = {}


def clear_cache() -> None:
    """Drop the per-process probe cache (tests; the fixer's re-detect)."""
    _CACHE.clear()


def _driver_dir_present() -> bool:
    """The loaded NVIDIA driver is independent evidence of a card, even
    when nvidia-smi cannot run (#784 keeps the fixer's evidence rule)."""
    return Path("/proc/driver/nvidia").is_dir()


def _nvidia_fallback(reason: str) -> GpuProbe:
    if _driver_dir_present():
        return GpuProbe(ProbeState.FOUND, name="NVIDIA GPU (driver present)")
    return GpuProbe(ProbeState.UNKNOWN, reason=reason)


def _probe_nvidia() -> GpuProbe:
    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"],
            capture_output=True,
            text=True,
            timeout=5,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        return _nvidia_fallback(f"nvidia-smi probe failed ({type(error).__name__})")
    if out.returncode != 0:
        return _nvidia_fallback(f"nvidia-smi exited {out.returncode}")
    lines = out.stdout.strip().splitlines()
    if lines and lines[0].strip():
        return GpuProbe(ProbeState.FOUND, name=lines[0].strip())
    # A working probe that saw no card: absence is asserted.
    return GpuProbe(ProbeState.NONE)


def _probe_amd() -> GpuProbe:
    try:
        out = subprocess.run(["lspci"], capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.TimeoutExpired) as error:
        lspci = f"lspci probe failed ({type(error).__name__})"
    else:
        if out.returncode == 0:
            for line in out.stdout.splitlines():
                if re.search(
                    r"VGA|3D controller|Display controller", line
                ) and re.search(r"AMD|ATI", line):
                    # lspci's bracket label is the GPU's own product name
                    # for discrete cards and APUs alike — rocm-smi's
                    # "Card Series" on an APU is the host CPU's name, so
                    # lspci is the primary and rocm-smi the fallback.
                    name = line.split(":", 2)[-1].strip()
                    brackets = re.findall(r"\[([^\]]+)\]", name)
                    return GpuProbe(
                        ProbeState.FOUND,
                        name=brackets[-1] if brackets else name,
                    )
            return GpuProbe(ProbeState.NONE)
        lspci = f"lspci exited {out.returncode}"
    # lspci could not run: rocm-smi is the fallback, parsed in the shape
    # rocm-smi 7.x prints.
    try:
        out = subprocess.run(
            ["rocm-smi", "--showproductname"],
            capture_output=True,
            text=True,
            timeout=8,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        return GpuProbe(
            ProbeState.UNKNOWN,
            reason=f"{lspci}; rocm-smi probe failed ({type(error).__name__})",
        )
    if out.returncode == 0:
        m = re.search(r"GPU\[\d+\]\s*:\s*Card Series:\s*(.+)", out.stdout)
        if m:
            return GpuProbe(ProbeState.FOUND, name=m.group(1).strip())
        return GpuProbe(ProbeState.NONE)
    return GpuProbe(
        ProbeState.UNKNOWN, reason=f"{lspci}; rocm-smi exited {out.returncode}"
    )


def probe_nvidia() -> GpuProbe:
    """The NVIDIA card's presence and name, three-state. Cached."""
    if "nvidia" not in _CACHE:
        _CACHE["nvidia"] = _probe_nvidia()
    return _CACHE["nvidia"]


def probe_amd() -> GpuProbe:
    """The AMD card's presence and name, three-state. Cached."""
    if "amd" not in _CACHE:
        _CACHE["amd"] = _probe_amd()
    return _CACHE["amd"]


def gpu_name() -> str | None:
    """The descriptive name for the status line (NVIDIA first, then AMD)
    — decoration only. A surface that REPORTS presence reads the
    three-state probes; a None here is not evidence of absence."""
    nvidia = probe_nvidia()
    if nvidia.state is ProbeState.FOUND:
        return nvidia.name
    amd = probe_amd()
    if amd.state is ProbeState.FOUND:
        return amd.name
    return None
