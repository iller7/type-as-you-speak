# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""Local cache readiness and explicit, validated model downloads."""

import contextlib
import errno
import json
import os
from pathlib import Path
import re
import shutil
import sys
import threading
import time

from . import privacy
from .xdg import xdg_base

MODEL_FILES = [
    "config.json",
    "preprocessor_config.json",
    "model.bin",
    "tokenizer.json",
    "vocabulary.*",
]
# Workers distinguish partial success and tool failures. Keep the public CLI exit codes stable.
PREFETCHED = 5
TOOLS_FAILED = 6
CLI_STATUS = {PREFETCHED: 0, TOOLS_FAILED: 4}
VALIDATED_MESSAGE = "Model downloaded and validated for offline use."
DOWNLOAD_ERRORS = {
    TOOLS_FAILED: "Engine tools could not load. Repair the [granite]/[parakeet] extra in this environment and retry verification.",
    1: "Model download failed. Check connectivity, free disk space and the model name.",
    2: "Not enough disk space for the model. Free space in the model cache and retry.",
    3: "Model is unavailable or access was denied. Check the repository and Hub authentication.",
    4: "Model validation failed. Check memory, model compatibility and cache integrity. Repair Hub files with `tays download --force`, or replace invalid local files from a trusted source.",
}


class ModelToolsError(Exception):
    """Installed tools failed to initialise before weights could be checked."""


class ModelValidationError(Exception):
    """Files were downloaded but cannot establish a usable offline model."""


# The exception's CLASS NAME is always safe to surface. When a backend
# error names a missing library in transformers' own static phrasing
# ("requires the X library"), exactly that one word is echoed — the rest
# of any message may carry paths or tokens, and failure output must never
# echo payloads (the privacy contract the DOWNLOAD_ERRORS texts serve).
_MISSING_LIB = re.compile(r"requires the ([\w][\w.-]*) library")


def failure_cause_line(error: BaseException) -> str:
    """One line naming a download failure's cause — never its message:
    the exception's class name, plus the library name when a backend
    ImportError names one ("Missing dependency: torchaudio"). A
    ModelValidationError carries the real cause in __cause__."""
    cause = error
    if isinstance(error, ModelValidationError) and error.__cause__ is not None:
        cause = error.__cause__
    if isinstance(cause, ImportError):
        match = _MISSING_LIB.search(str(cause))
        if match:
            return f"Missing dependency: {match.group(1)} ({type(cause).__name__})"
    return f"Cause: {type(cause).__name__}"


def cache_root() -> Path:
    privacy.configure_environment()
    from huggingface_hub import constants

    return Path(constants.HF_HUB_CACHE)


# The hub's piped progress is file-count only (probe 2026-12-15: "Fetching
# 6 files" ticks when a file COMPLETES — a 2.4 GB Parakeet shard is silent
# for minutes, and the hub's byte-level bar never appears in piped, non-TTY
# output). The download child therefore measures its own honest signal —
# cache growth — and prints a heartbeat the settings window shows as a
# phase line. Numbers only, never a payload.
_PROGRESS_INTERVAL_S = 2.0


def _cache_bytes(root: Path) -> int:
    """Total bytes under root (files that vanish mid-walk are skipped)."""
    total = 0
    for dirpath, _dirs, files in os.walk(root):
        for name in files:
            try:
                total += os.lstat(os.path.join(dirpath, name)).st_size
            except OSError:
                pass
    return total


def _human_bytes(count: int) -> str:
    if count >= 1_000_000_000:
        return f"{count / 1e9:.2f} GB"
    if count >= 1_000_000:
        return f"{count / 1e6:.1f} MB"
    return f"{max(count, 0) // 1000} KB"


def heartbeat_line(grown_bytes: int, elapsed_s: float) -> str:
    """One heartbeat: bytes downloaded since the child started, and how
    long ago. The settings window's phase parser matches this shape."""
    minutes, seconds = divmod(int(elapsed_s), 60)
    return (
        f"Downloaded {_human_bytes(grown_bytes)} — {minutes:02d}:{seconds:02d} elapsed"
    )


@contextlib.contextmanager
def download_progress(interval: float = _PROGRESS_INTERVAL_S):
    """Wrap a download in a cache-growth heartbeat (see _PROGRESS_INTERVAL_S
    for why the hub's own piped output cannot serve). The daemon thread
    stops with the block; a slow walk can never outlive it by much."""
    root = cache_root()
    base = _cache_bytes(root)
    started = time.monotonic()
    stop = threading.Event()

    def report():
        while not stop.wait(interval):
            grown = _cache_bytes(root) - base
            print(heartbeat_line(max(grown, 0), time.monotonic() - started), flush=True)

    thread = threading.Thread(target=report, daemon=True)
    thread.start()
    try:
        yield
    finally:
        stop.set()
        thread.join(timeout=interval + 1.0)


def native_tools_dir() -> Path | None:
    """Per-ABI directory for the optional torch/transformers chain the granite
    and parakeet engines share (#288). Distro launchers use system Python, so
    the wheels stay separate for each Python ABI; virtual environments install
    the extra into their own site-packages and get None. Machines that
    installed the chain under the legacy granite/ name keep using it — the
    rename saves them a multi-GB re-download; a fresh install lands in
    tools/."""
    if sys.prefix != sys.base_prefix:
        return None
    base = xdg_base("XDG_DATA_HOME", ".local", "share") / "type-as-you-speak"
    legacy = base / "granite" / sys.implementation.cache_tag
    if not legacy.exists():
        return base / "tools" / sys.implementation.cache_tag
    return legacy


def resolve_uv() -> str | None:
    """Absolute path to uv, or None (#994). PATH first, then the well-known
    user locations a desktop launcher's PATH misses: pipx and the Astral
    installer both land in ~/.local/bin or ~/.cargo/bin, and the desktop
    session does not put them on PATH. A surface that must run uv (the
    tool-install button, the GPU fixer) resolves here first — it must not
    dead-end on a uv the machine has but cannot see."""
    found = shutil.which("uv")
    if found:
        return found
    for directory in (".local/bin", ".cargo/bin"):
        candidate = Path.home() / directory / "uv"
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate)
    return None


def model_repository(name: str) -> tuple[str, bool]:
    """The one name→repo resolver (#805): faster-whisper's own mapping
    first — names like large-v3-turbo resolve to their real owners, not a
    guessed convention — then a full 'owner/repo' passes through, and an
    unknown bare name is refused rather than guessed. Returns
    (repo, known): known says whether the repo is one of faster-whisper's
    own, which is what makes the download anonymous (token=False). The GUI
    displays this answer or "unknown"; it never guesses (the download
    path refuses what this resolver refuses)."""
    privacy.configure_environment()
    from faster_whisper.utils import _MODELS

    if name in _MODELS:
        return _MODELS[name], True
    if "/" in name:
        return name, name in _MODELS.values()
    raise ValueError("Unknown model")


def has_json_object(file: Path) -> bool:
    """Reject missing, oversized and malformed metadata before attempting a load."""
    try:
        return (
            file.is_file()
            and file.stat().st_size <= 64 * 1024 * 1024
            and isinstance(json.loads(file.read_text(encoding="utf-8")), dict)
        )
    except (OSError, ValueError, RecursionError):
        return False


def _has_model_files(directory: Path) -> bool:
    """Cheap presence/JSON check; loading still validates weights before use."""
    try:
        for name in ("model.bin", "config.json", "tokenizer.json"):
            file = directory / name
            if not file.is_file() or file.stat().st_size == 0:
                return False
        if not any(
            file.is_file() and file.stat().st_size > 0
            for file in (directory / "vocabulary.json", directory / "vocabulary.txt")
        ):
            return False
        for name in ("config.json", "tokenizer.json", "preprocessor_config.json"):
            file = directory / name
            if name == "preprocessor_config.json" and not file.exists():
                continue
            if not has_json_object(file):
                return False
        return True
    except (OSError, ValueError, UnicodeError, RecursionError):
        return False


def cached_model_path(name: str) -> Path | None:
    """Resolve the same local revision as inference without making a request.

    Fails safe by design (#807): a refused name, a hub error or any
    unexpected blow-up reports "not cached" — never an exception on the
    GUI's poll or the doctor's report. Every surface that asks agrees on
    the same answer, and the download path does not swallow, so a real
    corruption self-heals on the next download; the contract test in
    test_model_cache.py owns the decision."""
    privacy.configure_environment()
    try:
        directory = Path(name)
        if not directory.is_dir():
            from huggingface_hub import snapshot_download

            repo, _ = model_repository(name)
            directory = Path(
                snapshot_download(
                    repo,
                    cache_dir=str(cache_root()),
                    local_files_only=True,
                    allow_patterns=MODEL_FILES,
                    token=False,
                )
            )
        return directory if _has_model_files(directory) else None
    except Exception:
        return None


def _download_and_validate(name: str, force: bool) -> None:
    privacy.disable_inference_telemetry()
    from faster_whisper import WhisperModel
    from huggingface_hub import snapshot_download

    directory = Path(name)
    if directory.is_dir():
        if force:
            raise ValueError("A local directory has no remote repair source")
    else:
        repo, public = model_repository(name)
        with download_progress():
            directory = Path(
                snapshot_download(
                    repo,
                    cache_dir=str(cache_root()),
                    allow_patterns=MODEL_FILES,
                    force_download=force,
                    token=False if public else None,
                )
            )
    if not _has_model_files(directory):
        raise ModelValidationError
    try:
        # No secondary tokenizer/model download may happen during validation.
        WhisperModel(
            str(directory), local_files_only=True, device="cpu", compute_type="int8"
        )
    except Exception as error:
        raise ModelValidationError from error


def report_download_error(error: Exception) -> int:
    """Return the shared download exit code without logging exception payloads."""
    code = 1
    if isinstance(error, ModelToolsError):
        code = TOOLS_FAILED
    elif isinstance(error, ModelValidationError):
        code = 4
    elif isinstance(error, OSError) and error.errno in (
        errno.ENOSPC,
        getattr(errno, "EDQUOT", errno.ENOSPC),
    ):
        code = 2
    elif getattr(getattr(error, "response", None), "status_code", None) in (
        401,
        403,
        404,
    ):
        code = 3
    print(DOWNLOAD_ERRORS[code], file=sys.stderr)
    print(failure_cause_line(error), file=sys.stderr)
    return code


def download_command(name: str, *, force: bool = False) -> int:
    try:
        _download_and_validate(name, force)
    except Exception as error:
        return report_download_error(error)
    print(VALIDATED_MESSAGE)
    return 0
