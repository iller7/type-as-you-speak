# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""The engine registry — the seam between config and the recognition engines.

Whisper registers here first; Granite Speech registered with its engine
PR (#279); Parakeet registered with its engine PR (#288, the #274
three-engine plan's step 4 resumed); Cohere Transcribe registered with
its engine PR (#690), and Qwen3-ASR has room when it is re-verified
(#205 stays parked). A provider declares:

  name                 the config value that selects it (`engine = "…"`)
  has_word_timestamps  True  → the word-level commit gate (#120)
                       False → the wordless re-decode-survival gate
  injects_hotwords     True  → the hotword-leak guard applies (only engines
                       that feed hotwords into the decode can re-emit them)
  build()              load the model; update runtime.RUNTIME (model/device)
  warmup(model)        one throwaway decode before capture opens
  transcribe(model, audio, prompt)
                       blob engines only: one text reading per call
  transcribe_words(model, audio, prompt)
                       adapter engines with word timestamps (#288): one
                       word-timestamped list per call (.word/.start/.end —
                       the shape the word gate consumes). Whisper has no
                       such field: it decodes through faster-whisper's own
                       segment API inside _round_whisper.
  label()              user-facing engine name
  download(model, force)
                       fetch weights so strict-offline dictation works
                       (model=None uses the engine's configured default)

The module imports nothing from the package at module level — engine
modules load lazily inside the methods below — so config.py can validate
the `engine` key against it without an import cycle.
"""

from dataclasses import dataclass
from enum import Enum
from pathlib import Path
import re
import traceback
from typing import Callable, Optional


class ModelSetupError(RuntimeError):
    """An application-authored setup hint safe to show in session diagnostics."""


def diagnostic_model(name: str) -> str:
    """Avoid displaying local paths, repository identifiers or terminal escapes."""
    return name if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", name) else "custom"


class FailureKind(Enum):
    """The failure categories the setup ladder distinguishes (#799): one
    vocabulary, owned next to the classifier. A consumer branches on the
    member, never on the formatted string — re-matching the text is how a
    reworded category silently changes the diagnosis. ``NOT_CACHED`` is
    the one member the classifier never returns: the setup ladder assigns
    it itself (models.py owns the hint constant whose identity marks a
    cache miss)."""

    NOT_CACHED = "not cached"
    PERMISSION = "permission denied"
    DEPENDENCY = "missing dependency"
    FILE = "missing file"
    MEMORY = "insufficient memory"
    RUNTIME_LIBRARY = "GPU runtime library missing or unloadable"
    DEVICE = "device unavailable"
    BACKEND = "backend failure"


def classify_error(error: BaseException) -> FailureKind:
    """The single classification point (#799): the isinstance checks and
    the backend-token matching happen here and nowhere else."""
    if isinstance(error, PermissionError):
        return FailureKind.PERMISSION
    if isinstance(error, ImportError):
        return FailureKind.DEPENDENCY
    if isinstance(error, FileNotFoundError):
        return FailureKind.FILE
    message = error.args[0] if error.args and type(error.args[0]) is str else ""
    hint = message[:512].casefold()
    if isinstance(error, MemoryError) or "out of memory" in hint:
        return FailureKind.MEMORY
    # CTranslate2's first-inference library-load message (#553): the precise
    # pattern wins over the generic device tokens — a libcudnn load failure
    # carries both "cudnn" and the pattern.
    if "is not found or cannot be loaded" in hint:
        return FailureKind.RUNTIME_LIBRARY
    if any(token in hint for token in ("cuda", "cudnn", "rocm")):
        return FailureKind.DEVICE
    return FailureKind.BACKEND


def error_detail(error: BaseException) -> str:
    """Classify locally. Never copy a backend message or path into the log.
    The string form of the classification (#799) — the wording lives in
    ``FailureKind``, so every surface reads the same category."""
    return classify_error(error).value


def crash_fingerprint(error: BaseException) -> str:
    """A payload-free record of a crash: the exception type and the code
    positions of its frames (file:line in function). No message text, no
    arguments, no content — identifiers only — so the private log regains
    root-cause ability (#288-style first-load walks) without anything a
    backend could carry (#378)."""
    frames = traceback.extract_tb(error.__traceback__) if error.__traceback__ else []
    spots = " | ".join(
        f"{Path(frame.filename).name}:{frame.lineno} in {frame.name}"
        for frame in frames
    )
    return f"{type(error).__name__} @ {spots}" if spots else type(error).__name__


@dataclass
class EngineProvider:
    name: str
    has_word_timestamps: bool
    build: Callable[[], object]
    warmup: Optional[Callable[[object], None]] = None
    transcribe: Optional[Callable[[object, object, Optional[str]], str]] = None
    label: Callable[[], str] = lambda: ""
    download: Optional[Callable[..., int]] = None
    # Capability: True when the engine feeds config hotwords into the decode
    # (whisper's `hotwords=` kwarg). The session's hotword-leak guard drops a
    # reading that names 3+ hotwords — that is prompt re-emission, a failure
    # mode only injection can produce. An engine without a prompt API
    # transcribes hotwords faithfully: naming them is genuine dictation, so
    # the guard must not fire there.
    injects_hotwords: bool = False
    # Adapter engines with word timestamps (#288): the session's word round
    # commits from the list this returns. Whisper leaves it None (it decodes
    # through faster-whisper's own segment API); blob engines leave it None
    # (no timestamps to adapt).
    transcribe_words: Optional[Callable[[object, object, Optional[str]], list]] = None


_PROVIDERS: dict = {}

# Engines that register on first use: the name is always valid in config (so
# `engine = "granite"` never silently falls back to whisper), but the engine
# module — and its heavy optional dependencies — load only when the engine is
# actually requested. A missing extra degrades at build() to an install hint.
_LAZY_MODULES = {
    "granite": "granite_asr",
    "parakeet": "parakeet_asr",
    "cohere": "cohere_asr",
}


def register(provider: EngineProvider) -> None:
    _PROVIDERS[provider.name] = provider


def names() -> tuple:
    known = list(_PROVIDERS)
    known += [n for n in _LAZY_MODULES if n not in _PROVIDERS]
    return tuple(known)


def get(name: str) -> EngineProvider:
    if name not in _PROVIDERS:
        module = _LAZY_MODULES.get(name)
        if module is not None:
            import importlib

            # The engine module is a SIBLING of this registry inside the
            # package, so resolve the relative import against the package
            # (__package__), not the registry module itself — __name__ is
            # "type_as_you_speak.engines", which is not a package, and
            # ".granite_asr" against it resolves to a module that does not
            # exist.
            importlib.import_module(f".{module}", __package__)
    try:
        return _PROVIDERS[name]
    except KeyError:
        known = ", ".join(names()) or "none"
        raise KeyError(f"unknown engine {name!r} (registered: {known})") from None


def download(engine: str, model: str | None = None, *, force: bool = False) -> int:
    """Fetch the weights for `engine` — the engine-aware entry point behind
    `tays download` and the GUI Download button (issue #274 step 5). An
    explicit model name overrides the engine's configured default for this
    download; None lets the provider fall back to it. Unknown engines raise
    KeyError like get()."""
    provider = get(engine)
    if provider.download is None:
        raise KeyError(f"engine {engine!r} has no download path")
    return provider.download(model, force=force)


def _register_whisper() -> None:
    """Whisper wraps the existing models.py functions — models.py itself is
    untouched; the registry is the only new seam."""

    def build():
        from . import models

        return models.build_model()

    def warmup(model):
        import numpy as np
        from . import runtime

        # Consume the segment generator (#553): faster-whisper's transcribe()
        # is lazy and CTranslate2 loads its GPU runtime libraries at the
        # first inference — an unconsumed tuple decodes nothing.
        segments, _info = model.transcribe(
            np.zeros(runtime.SR * 2, dtype=np.float32), language=runtime.LANG
        )
        list(segments)

    def download(model=None, force=False):
        from . import model_cache, runtime

        return model_cache.download_command(
            str(model or runtime.CFG["model_name"]), force=force
        )

    register(
        EngineProvider(
            name="whisper",
            has_word_timestamps=True,
            build=build,
            warmup=warmup,
            label=lambda: "Whisper",
            download=download,
            injects_hotwords=True,  # the session feeds config hotwords into the decode
        )
    )


_register_whisper()
