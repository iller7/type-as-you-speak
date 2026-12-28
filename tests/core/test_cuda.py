# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""Contract guards for the CUDA fact set (#785): cuda.py owns the wheel
family, the library directories and the preload sonames; these tests pin
the agreements between it, pyproject's cuda extra, the preload path and
the load proof, so a wheel-family move cannot drift silently."""

import ast
import re
import tomllib
from pathlib import Path

from type_as_you_speak import cuda

ROOT = Path(__file__).resolve().parents[2]

# The fact literals a surface must never re-declare outside the owner:
# sonames, wheel-family package names and wheel library directories.
_FACT = re.compile(
    r"lib(?:cublas|cudart|nvrtc)\.so\.\d+"
    r"|nvidia-(?:cublas|cudnn|cuda-runtime|cuda-nvrtc)-cu\d+"
    r"|nvidia/(?:cublas|cudnn|cuda_runtime|cuda_nvrtc)/lib"
)


def _pyproject_cuda_extra() -> list[str]:
    """The wheel names pyproject's cuda extra declares, specifiers and
    environment markers stripped."""
    data = tomllib.loads((ROOT / "pyproject.toml").read_text())
    return [
        re.split(r"[><=!~;\[ ]", entry, maxsplit=1)[0].strip()
        for entry in data["project"]["optional-dependencies"]["cuda"]
    ]


def _code_strings(tree: ast.AST) -> list[str]:
    """Every string constant the code itself declares — docstrings
    excluded (they carry the history and are prose, not facts)."""
    docstrings: set[int] = set()
    for node in ast.walk(tree):
        if not isinstance(
            node, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef
        ):
            continue
        body = node.body
        if (
            body
            and isinstance(body[0], ast.Expr)
            and isinstance(body[0].value, ast.Constant)
            and isinstance(body[0].value.value, str)
        ):
            docstrings.add(id(body[0].value))
    return [
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and id(node) not in docstrings
    ]


def test_owner_names_the_cu12_wheel_family():
    assert cuda.CUDA_PACKAGES == (
        "nvidia-cublas-cu12",
        "nvidia-cudnn-cu12",
        "nvidia-cuda-runtime-cu12",
        "nvidia-cuda-nvrtc-cu12",
    )


def test_pyproject_cuda_extra_matches_the_owner():
    # The extra and the fixer's install list must name the same wheels —
    # divergence means the fixer installs packages the lock never pins.
    assert _pyproject_cuda_extra() == list(cuda.CUDA_PACKAGES)


def test_load_proof_dirs_and_preload_order():
    # The proof enumerates every wheel directory (#561); the preload
    # dlopens cublas, cudart, nvrtc in that order — cuDNN is loaded by
    # CTranslate2 itself and never preloaded.
    assert cuda.LOAD_PROOF_DIRS == (
        "nvidia/cublas/lib",
        "nvidia/cuda_runtime/lib",
        "nvidia/cuda_nvrtc/lib",
        "nvidia/cudnn/lib",
    )
    assert cuda.PRELOAD_LIBS == (
        ("nvidia/cublas/lib", "libcublas.so.12"),
        ("nvidia/cuda_runtime/lib", "libcudart.so.12"),
        ("nvidia/cuda_nvrtc/lib", "libnvrtc.so.12"),
    )


def test_preload_coverage_is_load_proof_coverage():
    # Every library the preload dlopens lives in a directory the load
    # proof enumerates, and the probe's target is one of the preload
    # entries — the surfaces cannot disagree about what the runtime is.
    proof = set(cuda.LOAD_PROOF_DIRS)
    assert {libdir for libdir, _soname in cuda.PRELOAD_LIBS} <= proof
    assert (cuda.CUBLAS_LIBDIR, cuda.CUBLAS_SONAME) in cuda.PRELOAD_LIBS


def test_soname_majors_track_the_wheel_family():
    # The #781 drift class: a family move (cu12 -> cu13) whose sonames
    # stay behind. Every preloaded soname must carry the family's major.
    majors = {package.rsplit("-cu", 1)[1] for package in cuda.CUDA_PACKAGES}
    assert len(majors) == 1, cuda.CUDA_PACKAGES
    major = majors.pop()
    for _libdir, soname in cuda.PRELOAD_LIBS:
        assert soname.endswith(f".so.{major}"), soname


def test_no_cuda_fact_literal_outside_the_owner():
    # The acceptance criterion, enforced: sonames, wheel-family names and
    # wheel library directories live only in the owner module. Docstrings
    # and comments carry the history and are exempt.
    owner = Path(cuda.__file__)
    offenders = []
    for path in sorted(owner.parent.glob("*.py")):
        if path == owner:
            continue
        for text in _code_strings(ast.parse(path.read_text())):
            if _FACT.search(text):
                offenders.append(f"{path.name}: {text!r}")
    assert not offenders, "CUDA facts must be read from cuda.py:\n" + "\n".join(
        offenders
    )
