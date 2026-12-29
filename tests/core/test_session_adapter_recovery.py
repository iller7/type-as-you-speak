# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""#812: in-session recovery for the adapter engines. A transcribe failure
mid-session recovers through the ladder recorded on #812: first a zero-wait
reconnect probe to a respawned holder, else a one-shot CPU-forced local
rebuild of the SAME engine's model. Pending audio is retained across the
failure and the fallback re-decodes the same segment; when the fallback is
unavailable (uncached weights / missing extra) the session degrades to
today's honest non-delivery — never a download, never a crash.

These call the round functions directly (the test_session_wordless.py
drop-test shape) instead of running the full session loop: the ladder is
the unit under test, and the round's commit plumbing is already pinned by
the #288/#448 suites."""

from types import SimpleNamespace

import numpy as np
import pytest

from type_as_you_speak import runtime, session

# One second of speech-certified audio decodes to these words (region-
# relative timestamps, the #288 reading-script discipline).
WORDS = [
    SimpleNamespace(word="alpha", start=0.0, end=0.4),
    SimpleNamespace(word="beta", start=0.45, end=0.9),
]


def _vad(audio):
    blocks = np.asarray(audio).reshape(-1, 512)
    return (np.max(np.abs(blocks), axis=1) > 0).astype(np.float32)


def _stream():
    """One second of non-zero audio (every VAD frame hears speech) with
    recent speech, so the round reaches transcribe instead of holding."""
    stream = session._Stream()
    stream.pending = [np.full(16000, 0.5, dtype=np.float32)]
    stream.pending_dur = 1.0
    stream.last_speech = 1004.5
    return stream


@pytest.fixture
def env(monkeypatch, tmp_path):
    """Hermetic runtime for direct round calls: isolated state dir (the
    commit path writes live state and the transcript there), pinned
    delivery knobs, and a fake CFG the test shapes per scenario."""
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setattr(runtime, "_stop", {"flag": False, "cancel": False})
    monkeypatch.setattr(runtime, "CLEANUP_TEXT", False)
    monkeypatch.setattr(runtime, "REPLACEMENTS", {})
    monkeypatch.setattr(runtime, "VOICE_COMMANDS", False)
    monkeypatch.setattr(runtime, "TEXT_HOOK", None)
    monkeypatch.setattr(runtime, "SPEECH_READBACK", False)
    monkeypatch.setattr(runtime, "DEBUG_HEAD", False)
    # The harness's hermeticity contract (test_session_words_adapter.py):
    # the config-derived constants are pinned too, so no test depends on
    # the developer's machine (a min_pending_s above the script's 1 s of
    # audio would gate the round before the ladder is ever reached).
    monkeypatch.setattr(runtime, "ENGINE", "test-adapter")
    monkeypatch.setattr(runtime, "MIN_PENDING_S", 0.7)
    monkeypatch.setattr(runtime, "WHISPER_HALLUCINATION_TAILS", ["thanks for watching"])
    monkeypatch.setattr(
        runtime,
        "RUNTIME",
        {"engine": "test-adapter", "model": "fake", "device": "cuda"},
    )
    return monkeypatch


def test_words_round_reconnects_to_respawned_holder(env):
    # The session's holder died: the round's decode raised. The ladder's
    # first step is the zero-wait probe — a respawned holder answers, and
    # the retained segment re-decodes there. The local leg must NOT run.
    from type_as_you_speak import resident

    env.setattr(runtime, "CFG", {"resident_engine": True, "device": "cuda"})
    env.setattr(resident, "supported", lambda: True)
    probes = []
    fresh = SimpleNamespace(resident=True, transcribe_words=lambda audio: WORDS)

    def try_connect(engine=None):
        probes.append(engine)
        return fresh

    env.setattr(resident, "try_connect", try_connect)

    def build():
        raise AssertionError("the reconnect leg must not rebuild locally")

    class DeadHolder:
        resident = True

        def transcribe_words(self, audio):
            raise OSError("holder gone")  # only the type name may reach a log

    typed = []
    provider = SimpleNamespace(build=build, injects_hotwords=False)
    stream = _stream()
    prepared = session._Prepared(
        DeadHolder(), _vad, provider, lambda t: typed.append(t) or True
    )
    session._round_words(stream, prepared, commit_lag=0.0, now=1005.0)
    assert typed == ["alpha beta"]
    assert stream.committed == "alpha beta"
    assert probes == [runtime.ENGINE]
    # The fresh proxy replaces the dead one: later rounds ride it directly.
    assert stream.local_fallback is fresh


def test_words_round_builds_cpu_local_model_once(env):
    # No holder to reconnect to (feature off): the ladder builds the SAME
    # engine's model locally with the device forced to cpu, re-decodes the
    # retained segment, and restores the configured device afterwards.
    env.setattr(runtime, "CFG", {"device": "cuda"})
    built_at = []
    local = object()

    def build():
        built_at.append(runtime.CFG.get("device"))
        return local

    typed = []

    def transcribe_words(model, audio, prompt=None):
        if model is local:
            return WORDS
        raise RuntimeError("gpu decode died")  # the session's GPU model

    provider = SimpleNamespace(
        build=build,
        transcribe_words=transcribe_words,
        injects_hotwords=False,
    )
    stream = _stream()
    prepared = session._Prepared(
        object(), _vad, provider, lambda t: typed.append(t) or True
    )
    session._round_words(stream, prepared, commit_lag=0.0, now=1005.0)
    assert typed == ["alpha beta"]
    assert stream.local_fallback is local
    assert built_at == ["cpu"]  # the build saw the forced device
    assert runtime.CFG["device"] == "cuda"  # and the config was restored


def test_words_round_keeps_pending_when_fallback_unavailable(env):
    # Uncached weights / missing extra: the rebuild fails closed. The
    # session degrades to today's honest non-delivery — the audio stays
    # pending for a later round, nothing is typed, nothing crashes.
    env.setattr(runtime, "CFG", {"device": "cuda"})

    builds = []

    def build():
        builds.append(runtime.CFG.get("device"))
        raise FileNotFoundError("weights not cached")

    def transcribe_words(model, audio, prompt=None):
        raise RuntimeError("gpu decode died")

    typed = []
    provider = SimpleNamespace(
        build=build,
        transcribe_words=transcribe_words,
        injects_hotwords=False,
    )
    stream = _stream()
    prepared = session._Prepared(
        object(), _vad, provider, lambda t: typed.append(t) or True
    )
    session._round_words(stream, prepared, commit_lag=0.0, now=1005.0)
    assert builds == ["cpu"]  # the ladder DID run, with the device forced
    assert runtime.CFG["device"] == "cuda"  # and restored on the failure path
    assert typed == []
    assert len(stream.pending) == 1  # retained, not trimmed
    assert stream.local_fallback is None


def test_dead_cached_proxy_is_dropped_for_the_local_leg(env):
    # The holder died AGAIN after an earlier reconnect: the probe finds
    # nothing, so the stale cached proxy must not be handed back — the
    # ladder falls through to the one-shot local rebuild.
    from type_as_you_speak import resident

    env.setattr(runtime, "CFG", {"resident_engine": True, "device": "cuda"})
    env.setattr(resident, "supported", lambda: True)
    env.setattr(resident, "try_connect", lambda engine=None: None)
    local = object()
    typed = []
    provider = SimpleNamespace(
        build=lambda: local,
        transcribe_words=lambda model, audio, prompt=None: WORDS,
        injects_hotwords=False,
    )

    closed = []

    class DeadProxy:
        resident = True

        def transcribe_words(self, audio):
            raise OSError("holder died again")

        def close(self):
            closed.append(True)

    stream = _stream()
    stream.local_fallback = DeadProxy()  # stashed by an earlier recovery
    prepared = session._Prepared(
        DeadProxy(), _vad, provider, lambda t: typed.append(t) or True
    )
    session._round_words(stream, prepared, commit_lag=0.0, now=1005.0)
    assert typed == ["alpha beta"]
    assert stream.local_fallback is local  # the dead proxy was replaced
    assert closed == [True]  # and closed, not leaked


def test_reconnect_replaces_and_closes_the_stashed_proxy(env):
    # A holder loss with a respawn after an earlier reconnect: the fresh
    # proxy replaces the stashed one and closes it — the holder serves one
    # connection at a time, so the session keeps exactly one.
    from type_as_you_speak import resident

    env.setattr(runtime, "CFG", {"resident_engine": True, "device": "cuda"})
    env.setattr(resident, "supported", lambda: True)
    fresh = SimpleNamespace(resident=True, transcribe_words=lambda audio: WORDS)
    env.setattr(resident, "try_connect", lambda engine=None: fresh)

    closed = []

    class StaleProxy:
        resident = True

        def transcribe_words(self, audio):
            raise OSError("holder died")

        def close(self):
            closed.append(True)

    typed = []
    provider = SimpleNamespace(build=lambda: object(), injects_hotwords=False)
    stream = _stream()
    stream.local_fallback = StaleProxy()
    prepared = session._Prepared(
        StaleProxy(), _vad, provider, lambda t: typed.append(t) or True
    )
    session._round_words(stream, prepared, commit_lag=0.0, now=1005.0)
    assert typed == ["alpha beta"]
    assert stream.local_fallback is fresh
    assert closed == [True]


def test_cached_local_model_failure_does_not_redecode_or_rebuild(env):
    # The one-shot discipline: a failure WHILE the cached local model is
    # in use must not rebuild (once is once) nor re-decode the very object
    # that just failed — it logs and retries next round, as before #812.
    env.setattr(runtime, "CFG", {"device": "cuda"})
    builds = []
    local = object()
    typed = []

    def transcribe_words(model, audio, prompt=None):
        raise RuntimeError("local decode died")

    provider = SimpleNamespace(
        build=lambda: builds.append(1) or local,
        transcribe_words=transcribe_words,
        injects_hotwords=False,
    )
    stream = _stream()
    stream.local_fallback = local
    prepared = session._Prepared(
        object(), _vad, provider, lambda t: typed.append(t) or True
    )
    session._round_words(stream, prepared, commit_lag=0.0, now=1005.0)
    assert typed == []
    assert builds == []  # no second build
    assert stream.local_fallback is local  # the cache stays, not dropped
    assert len(stream.pending) == 1


def test_blob_round_recovers_with_cpu_local_model(env):
    # The wordless leg runs the same ladder: the blob decode fails, the
    # local rebuild re-decodes the retained segment, and the reading
    # commits (commit_lag=0 settles on the current reading at once).
    env.setattr(runtime, "CFG", {"device": "cuda"})
    local = object()

    def transcribe(model, audio, prompt=None):
        if model is local:
            return "alpha beta"
        raise RuntimeError("gpu decode died")

    typed = []
    provider = SimpleNamespace(
        build=lambda: local,
        transcribe=transcribe,
        injects_hotwords=False,
    )
    stream = _stream()
    prepared = session._Prepared(
        object(), _vad, provider, lambda t: typed.append(t) or True
    )
    session._round_blob(stream, prepared, commit_lag=0.0, now=1005.0)
    assert typed == ["alpha beta"]
    assert stream.local_fallback is local
