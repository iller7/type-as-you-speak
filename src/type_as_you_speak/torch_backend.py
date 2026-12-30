# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""Shared optional PyTorch setup. Import heavy dependencies only inside the worker."""

from contextlib import contextmanager
import os
from pathlib import Path
import sys

from . import engines, runtime, session_log, system
from .model_cache import ModelToolsError, ModelValidationError, native_tools_dir

DEPENDENCIES = ("torch", "transformers", "torchaudio")


def missing_deps() -> list[str]:
    """Check the shared native target or the active environment without importing any optional tools."""
    import importlib.util
    from importlib.machinery import PathFinder

    target = native_tools_dir()
    if target and target.is_dir():
        return [
            name
            for name in DEPENDENCIES
            if PathFinder.find_spec(name, [str(target)]) is None
        ]
    missing = []
    for name in DEPENDENCIES:
        try:
            found = importlib.util.find_spec(name) is not None
        except (ImportError, ValueError):
            found = False
        if not found:
            missing.append(name)
    return missing


def cpu_torch_build() -> bool:
    """Detect the CPU-only wheel by metadata. Unknown builds must remain eligible for CUDA."""
    import importlib.metadata

    target = native_tools_dir()
    if target and target.is_dir():
        dist = next(
            importlib.metadata.distributions(path=[str(target)], name="torch"), None
        )
        return bool(dist and dist.version.endswith("+cpu"))
    try:
        return importlib.metadata.version("torch").endswith("+cpu")
    except importlib.metadata.PackageNotFoundError:
        return False


def tools_path() -> str | None:
    """The bundled tools directory when one exists (the private install
    target), else None — the active environment serves the chain."""
    target = native_tools_dir()
    return str(target) if target and target.is_dir() else None


def insert_tools_path(path: str) -> None:
    """Put the bundled tools directory ahead of site-packages — the rule
    ``import_tools`` follows, shared with the #909 toolchain proof child so
    both routes resolve the very same installation."""
    if path in sys.path:
        return
    index = next(
        (
            i
            for i, entry in enumerate(sys.path)
            if Path(entry).name in {"site-packages", "dist-packages"}
        ),
        len(sys.path),
    )
    sys.path.insert(index, path)


@contextmanager
def import_tools(missing_error, hint):
    """Keep bundled packages first, skip .pth hooks and distinguish absent tools from a broken install."""
    # Hub kernels can contact the Hub even with local_files_only. Disable them before importing Transformers.
    os.environ["USE_HUB_KERNELS"] = "NO"
    path = tools_path()
    if path:
        if missing_deps():
            raise missing_error(hint())
        insert_tools_path(path)
    try:
        import torch
        import torchaudio  # noqa: F401 — both engines require the complete shared installation

        yield torch
    except ImportError as error:
        missing = isinstance(error, ModuleNotFoundError) and error.name in DEPENDENCIES
        failure = missing_error if missing else engines.ModelSetupError
        raise failure(hint()) from error


def _load(packages, repo, device, dtype):
    # Cache-only regardless of strict_offline: unchecking it disables the
    # process guard, not the Hub. Downloads happen only via explicit
    # commands (tays download / setup), never at dictation time.
    _, model_class, processor_class = packages
    processor = processor_class.from_pretrained(repo, local_files_only=True)
    model = model_class.from_pretrained(
        repo, device_map=device, dtype=dtype, local_files_only=True
    )
    model.eval()
    return processor, model


def validate_snapshot(directory: Path, packages, missing_error) -> bool:
    """Return False for file-only prefetch. A broken installation or snapshot must still fail."""
    try:
        tools = packages()
    except missing_error:
        return False
    except Exception as error:
        raise ModelToolsError from error
    try:
        _load(tools, str(directory), "cpu", tools[0].float32)
        return True
    except Exception as error:
        raise ModelValidationError from error


def build_model(
    *, name, display_name, repo, label, packages, bundle, cache_error, cache_message
):
    """Try CUDA in auto mode. Only report the selected device after a successful load."""
    torch = packages[0]
    device = str(runtime.CFG.get("device")).lower()

    def load(device_map, dtype):
        try:
            processor, model = _load(packages, repo, device_map, dtype)
        except Exception as error:
            # Transformers can wrap a Hub cache miss in an OSError. Loads are
            # cache-only, so a Hub-shaped error is always a missing cache.
            if any(
                type(cause).__name__
                in (
                    "LocalEntryNotFoundError",
                    "EntryNotFoundError",
                    "RepositoryNotFoundError",
                )
                for cause in (error, error.__cause__)
            ):
                raise cache_error(cache_message()) from error
            raise
        return bundle(torch, processor, model)

    if device != "cpu":
        try:
            if not torch.cuda.is_available():
                raise RuntimeError("no CUDA device visible to torch")
            result = load("cuda:0", torch.bfloat16)
        except cache_error:
            raise
        except Exception as error:
            detail = engines.error_detail(error)
            system._log_line(f"{name} GPU failure: {detail}")
            if device == "cuda":
                raise engines.ModelSetupError(
                    f"device=cuda was requested but the {display_name} model could "
                    f"not load on the GPU ({type(error).__name__}). Check the "
                    "NVIDIA driver and that CUDA torch is installed in the "
                    f"[{name}] extra's environment."
                ) from error
            session_log.log(
                f"{name}: GPU unavailable ({engines.crash_fingerprint(error)}) — cpu"
            )
            # The log is not the only surface (#909): the session the user
            # watches must say out loud that it runs on CPU, once.
            system._notify_cpu_fallback(detail)
        else:
            session_log.log(f"{name} model: {label} on cuda (bfloat16)")
            runtime.RUNTIME.update(model=label, device="cuda")
            return result

    result = load("cpu", torch.float32)
    forced = " [device=cpu]" if device == "cpu" else ""
    session_log.log(f"{name} model: {label} on cpu (float32){forced}")
    runtime.RUNTIME.update(model=label, device="cpu")
    return result
