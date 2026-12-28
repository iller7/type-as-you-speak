# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""The CUDA fact set (#785): one owner for the wheel family the locked
`cuda` extra installs, the library directories those wheels fill, and the
sonames the preload dlopens.

CTranslate2's GPU path dlopens these libraries at the first inference, not
at model load (#553). Three surfaces must agree on what that runtime is:
the preload (models), the probe that gates the fixer's offer (#781: the
exact soname, never a generic lookup), and the fixer itself (gpu_setup —
the package list to install and the directories its load proof enumerates,
#561). Each surface used to carry its own copy, and a wheel-family move
left them drifting silently: the load proof adapts (it enumerates
directories) while the preload and the probe kept the old sonames — #781
was this class's first confirmed field failure. Every surface now reads
from here; tests/core/test_cuda.py pins the contracts — the pyproject
extra and the package list name the same family, the soname majors track
the family, and the preload's directories are load-proof directories.
"""

# The cublas library CTranslate2 dlopens at the first inference (#553) —
# the runtime probe's target, and the reason a generic libcublas lookup
# lied on a CUDA 13 host (#781).
CUBLAS_LIBDIR = "nvidia/cublas/lib"
CUBLAS_SONAME = "libcublas.so.12"

# One row per wheel of the locked `cuda` extra (pyproject.toml, Linux
# x86_64 gated): (pip package, the site-packages directory it fills, the
# soname the preload dlopens — None when the wheel is never preloaded;
# cuDNN is loaded by CTranslate2 itself). CTranslate2's current Linux
# wheels require CUDA 12 and cuDNN 9, and these four wheels are
# transitively closed — installing them is the extra.
CUDA_WHEELS: tuple[tuple[str, str, str | None], ...] = (
    ("nvidia-cublas-cu12", CUBLAS_LIBDIR, CUBLAS_SONAME),
    ("nvidia-cudnn-cu12", "nvidia/cudnn/lib", None),
    ("nvidia-cuda-runtime-cu12", "nvidia/cuda_runtime/lib", "libcudart.so.12"),
    ("nvidia-cuda-nvrtc-cu12", "nvidia/cuda_nvrtc/lib", "libnvrtc.so.12"),
)

# The wheel names: the fixer's install list and the lock-parser filter.
CUDA_PACKAGES: tuple[str, ...] = tuple(row[0] for row in CUDA_WHEELS)

# The directories the load proof enumerates (#561): the preloaded ones in
# preload order first (cublas, cudart, nvrtc), cuDNN last — the order
# models._preload_nvidia loads them in. Sonames track the package
# versions, so the proof enumerates the directories — never a hardcoded
# version list.
LOAD_PROOF_DIRS: tuple[str, ...] = tuple(
    [row[1] for row in CUDA_WHEELS if row[2]]
    + [row[1] for row in CUDA_WHEELS if not row[2]]
)

# The (directory, soname) pairs the preload dlopens, in load order.
PRELOAD_LIBS: tuple[tuple[str, str], ...] = tuple(
    (libdir, soname) for _package, libdir, soname in CUDA_WHEELS if soname is not None
)
