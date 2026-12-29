#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""Run a dictation session that types into the focused application.

Strict-offline enforcement and model preparation complete before microphone
capture starts. The session retranscribes recent audio and commits stable
words while retaining sentence context.

Set DICTATE_WAV=/path/to.wav to exercise the same chunk, VAD, flush and stop
logic using a recording instead of a microphone.

This module is now a thin facade over the focused submodules:

  runtime — every tunable + shared state (CFG, RUNTIME)
  state_files — the session state protocol (live.json / level.json / transcript.json)
  session_log — the [live] diagnostic log line
  text    — normalisation, hallucination stripping, word-level guards
  models  — model + VAD selection (GPU/CPU ladder, fallback)
  engines — the engine registry (config `engine` → provider)
  audio   — the pre-speech ring and the 16 kHz mono reader
  typing  — keystroke injection, notifications
  session — the streaming loop (run_session)

All of those names are re-exported here so ``import type_as_you_speak.engine``
and ``engine.<name>`` keep working (tests, tooling, back-compat).
"""

import os
import signal
import subprocess  # noqa: F401  (re-exported for engine.subprocess)
import sys
import threading  # noqa: F401  (re-exported for engine.threading)
import time  # noqa: F401  (re-exported for engine.time — the test clock patches it)

try:
    from . import config as _cfgmod
    from . import privacy as _privacy
    from . import offline as _offline
except ImportError:  # pragma: no cover — legacy direct-run fallback; a bare
    # file load cannot complete (the relative imports below need a package,
    # and these sibling modules shadow stdlib names like typing), so the
    # branch never yields a working module. The entry points are `tays` and
    # `python -m type_as_you_speak` (#510).
    import config as _cfgmod
    import privacy as _privacy
    import offline as _offline

from . import (
    __version__,
    devices,
    runtime,
    session_log,
    state_files,
    text,
    models,
    audio,
    typing,
    session,
    engines,
    system,
    resident,
    wiring,
)
from .runtime import (
    CFG,
    RUNTIME,
    _stop,
    load_tail_lines,
    load_hotwords,
    MODEL_NAME,
    ENGINE,
    LANG,
    TYPE_MS,
    CHUNK_S,
    VAD_THRESHOLD,
    PREROLL_S,
    TRANSCRIBE_EVERY_S,
    COMMIT_LAG_S,
    SILENCE_COMMIT_S,
    SILENCE_TIMEOUT_S,
    MIN_PENDING_S,
    MAX_PENDING_S,
    PROMPT_TAIL_WORDS,
    MAX_SESSION_S,
    PREBUF_CAP_S,
    NO_REPEAT_NGRAM_SIZE,
    CONDITION_ON_PREVIOUS_TEXT,
    HOTWORDS,
    HOTWORD_ENTRIES,
    SR,
    CHUNK_SAMPLES,
    CHUNK_BYTES,
    WHISPER_HALLUCINATION_TAILS,
    TAIL_SPEECH_FRACTION,
)
from .text import (
    norm,
    _wordkey,
    clean_hallucinations,
    has_repetition_loop,
    trim_fast_tail,
    span_has_speech,
    guard_trailing,
    speech_fraction,
    hotword_leak,
)
from .models import _preload_nvidia, _load_model, build_model, get_vad
from .audio import Preroll, AudioReader, _rms_to_level
from .typing import (
    _clipboard_args,
    make_type,
    notify_ready,
    notify_done,
    notify_session_failed,
)
from .session import _on_signal, run_session

# Public surface re-exported for back-compat (tests, tooling, `engine.<name>`).
# Declared so `from type_as_you_speak.engine import *` and the F401 check both
# treat these as intentional re-exports, not unused imports.
__all__ = [
    # owner modules
    "runtime",
    "session_log",
    "state_files",
    "text",
    "models",
    "audio",
    "typing",
    "session",
    "engines",
    # shared config / state (runtime)
    "CFG",
    "RUNTIME",
    "_stop",
    "load_tail_lines",
    "load_hotwords",
    "MODEL_NAME",
    "ENGINE",
    "LANG",
    "TYPE_MS",
    "CHUNK_S",
    "VAD_THRESHOLD",
    "PREROLL_S",
    "TRANSCRIBE_EVERY_S",
    "COMMIT_LAG_S",
    "SILENCE_COMMIT_S",
    "SILENCE_TIMEOUT_S",
    "MIN_PENDING_S",
    "MAX_PENDING_S",
    "PROMPT_TAIL_WORDS",
    "MAX_SESSION_S",
    "PREBUF_CAP_S",
    "NO_REPEAT_NGRAM_SIZE",
    "CONDITION_ON_PREVIOUS_TEXT",
    "HOTWORDS",
    "HOTWORD_ENTRIES",
    "SR",
    "CHUNK_SAMPLES",
    "CHUNK_BYTES",
    "WHISPER_HALLUCINATION_TAILS",
    "TAIL_SPEECH_FRACTION",
    # text
    "norm",
    "_wordkey",
    "clean_hallucinations",
    "has_repetition_loop",
    "trim_fast_tail",
    "span_has_speech",
    "guard_trailing",
    "speech_fraction",
    "hotword_leak",
    # models
    "_preload_nvidia",
    "_load_model",
    "build_model",
    "get_vad",
    # audio
    "Preroll",
    "AudioReader",
    "_rms_to_level",
    # typing
    "_clipboard_args",
    "make_type",
    "notify_ready",
    "notify_done",
    "notify_session_failed",
    # session
    "_on_signal",
    "run_session",
    # facade
    "main",
    # re-exported modules / stdlib
    "_cfgmod",
    "_privacy",
    "_offline",
    "subprocess",
    "threading",
]


def _session_input_device() -> str:
    """The capture source this session reads (#431): DICTATE_INPUT wins,
    then the config's input_device, then "default".

    A name the audio server does not list gets one warning at session
    start and falls back to the default — never silence. With no listing
    to check against (pactl missing, server down) the name passes
    through untouched: a false warning would be worse than ffmpeg's own
    error at capture time. A DICTATE_WAV file replaces the microphone
    entirely, so the device is irrelevant there — no probe, no warning.
    """
    device = devices.resolve_input(runtime.CFG)
    if os.environ.get("DICTATE_WAV") or device == "default":
        return device
    known = devices.list_sources()
    if known and device not in known:
        session_log.log(
            f"warning: input device '{device}' is not a capture source - "
            "using the default instead (`tays devices` lists the sources)"
        )
        return "default"
    return device


def _identity_line():
    """The session's install identity (#18-B, decision recorded on #18): the
    version, the build identity when there is one to carry (#911 — the short
    commit a source checkout runs, never a fabricated hash) and where this
    process's code lives, as the session log's first line. Every surface
    already discloses its install (#469); this attributes the session
    itself, so a checkout-vs-installed mismatch — the recorded
    tray-vs-applet shape, where one install honoured a feature the other
    lacked — is diagnosable from live.log alone, and two checkouts of the
    same tag are told apart by their commits. Facts only: the path, never
    content."""
    report = wiring.report()
    line = f"session: tays Dictation {__version__}"
    if report["build"]:
        line += f" · build {report['build']}"
    line += f" · install {report['install_path']}"
    if report["wiring_mismatch"]:
        line += f" · WARNING: source-first wiring points at {report['wired_checkout']}"
    return line


def _prepare_model(resident_model):
    """Load the engine's model before capture opens — the #858 surface.

    Both paths prepare here (strict-offline and not): the model must load,
    and any failure must surface, before capture opens. A missing engine
    extra ([granite]/[parakeet]) or uncached weights reaches the user as a
    logged exit 2 — and, since #858, as the failure-side notification that
    answers the "Preparing dictation…" promise: the dying child is the only
    surface that always hears about it (the launcher polls once at spawn;
    the tray discards its output). Returns the prepared pair, or None when
    preparation died (surfaced: logged + notified).
    """
    try:
        models._preload_nvidia()
        prepared = (
            resident_model
            if resident_model is not None
            else engines.get(runtime.ENGINE).build(),
            models.get_vad(),
        )
    except engines.ModelSetupError as error:
        session_log.log(str(error))
        typing.notify_prep_failed(error)
        return None
    except Exception as error:
        system._log_line(
            f"model preparation failure: {engines.error_detail(error)} "
            f"({engines.crash_fingerprint(error)})"
        )
        session_log.log(
            f"Model preparation failed ({type(error).__name__}). "
            f"{typing.GENERIC_PREP_HINT}"
        )
        typing.notify_prep_failed(error)
        return None
    return prepared


def main():
    session_log.log(_identity_line())
    if runtime.CFG.get("strict_offline"):
        try:
            _offline.enforce()
        except RuntimeError as error:
            session_log.log(str(error))
            # #869: the guard's refusal is product-authored text (offline.py's
            # own messages — system facts, never inputs), so it rides verbatim
            # like a ModelSetupError (#858); it still answers the
            # "Preparing dictation…" promise — never log-only.
            notify_session_failed(str(error))
            return 2
    runtime.RUNTIME.update(
        state="preparing",
        strict_offline=bool(runtime.CFG.get("strict_offline")),
        network_guard=_offline.active(),
    )
    signal.signal(signal.SIGTERM, session._on_signal)
    signal.signal(signal.SIGINT, session._on_signal)
    # SIGUSR1 = cancel (#458): same handler, but it also flags the discard so
    # the session throws pending audio and held text away instead of committing.
    signal.signal(signal.SIGUSR1, session._on_signal)

    # Optional resident engine (#427): when the feature is on (and the
    # platform supports it — flock + AF_UNIX + the process guard), a warm
    # holder serves the model through the proxy and no local load runs. A
    # cold holder means today's local load, exactly as before, plus a
    # best-effort detached spawn for the NEXT session: the probe never
    # blocks and never fails the session (the design's first rule).
    # Every engine may ride a warm holder (maintainer decision 2026-12-28,
    # recorded on #427): the holder announces the engine it loaded on the
    # fresh connection, and the probe refuses a mismatch (#769's guarantee,
    # engine-agnostic — a per-run --engine override must never meet a
    # holder whose model interface is another engine's). A refused or cold
    # holder falls through to the local load plus a best-effort spawn; the
    # flock makes a duplicate spawn exit quietly. runtime.ENGINE carries
    # the per-run override and is what THIS session decodes with.
    resident_model = None
    if runtime.CFG.get("resident_engine") and resident.supported():
        resident_model = resident.try_connect(runtime.ENGINE)
        if resident_model is None:
            resident.spawn_holder()
    # Both paths prepare through the #858 surface: the model must load, and
    # any failure surfaces — logged exit 2 plus the failure-side notification
    # that answers the "Preparing dictation…" promise — before capture opens.
    prepared = _prepare_model(resident_model)
    if prepared is None:
        return 2
    if runtime._stop["flag"]:
        return 3
    input_device = _session_input_device()
    reader = audio.AudioReader(input_device=input_device)
    if os.environ.get("DICTATE_WAV"):
        session_log.log("audio source: file")
    elif input_device == "default":
        session_log.log("audio source: mic")
    else:
        session_log.log(f"audio source: mic ({input_device})")
    exit_code = 3
    try:
        exit_code = session.run_session(reader, prepared=prepared)
    finally:
        reader.close()
        if resident_model is not None:
            # The connection drop starts the holder's idle countdown (#427):
            # the session owns the connection's lifecycle, end to end.
            resident_model.close()
        state_files.clear_live_state()
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
