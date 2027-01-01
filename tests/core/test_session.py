import os
import signal
from types import SimpleNamespace
import json
import sys

import numpy as np
import pytest

from type_as_you_speak import engine, state_files


def segment(text="Hello world.", end=0.8):
    parts = text.split()
    width = end / len(parts)
    return SimpleNamespace(
        text=text,
        start=0.0,
        end=end,
        words=[
            SimpleNamespace(word=w, start=i * width, end=(i + 1) * width)
            for i, w in enumerate(parts)
        ],
    )


@pytest.fixture
def session(monkeypatch, tmp_path):
    clock = SimpleNamespace(now=1000.0)
    monkeypatch.setattr(engine.session, "time", SimpleNamespace(time=lambda: clock.now))
    monkeypatch.setattr(engine.runtime, "CHUNK_S", 1.0)
    monkeypatch.setattr(engine.runtime, "TRANSCRIBE_EVERY_S", 100000.0)
    monkeypatch.setattr(engine.runtime, "MIN_PENDING_S", 0.7)
    monkeypatch.setattr(engine.runtime, "MAX_PENDING_S", 8.0)
    monkeypatch.setattr(engine.runtime, "MAX_SESSION_S", 600.0)
    # Pin the commit-timing knobs too: they shape every round/commit decision
    # below, and load_config() reads the developer's real config file — the
    # suite must behave identically on every machine (and on CI, which has
    # none). Values are the config defaults.
    monkeypatch.setattr(engine.runtime, "COMMIT_LAG_S", 1.2)
    monkeypatch.setattr(engine.runtime, "SILENCE_COMMIT_S", 1.0)
    monkeypatch.setattr(engine.runtime, "VAD_THRESHOLD", 0.5)
    monkeypatch.setattr(engine.runtime, "LANG", "en")
    monkeypatch.setattr(engine.runtime, "HOTWORDS", "")
    monkeypatch.setattr(engine.runtime, "HOTWORD_ENTRIES", [])
    # Same story for the cleanup globals (#454): default off, so the suite
    # never depends on the developer's config.
    monkeypatch.setattr(engine.runtime, "CLEANUP_TEXT", False)
    monkeypatch.setattr(engine.runtime, "CLEANUP_FILLERS", ["um", "uh", "erm"])
    monkeypatch.setattr(engine.runtime, "CLEANUP_RULES", [])
    # The cleanup model (#455) is likewise off by default: the pass must
    # never run — and never depend on the developer's config — in the suite.
    monkeypatch.setattr(engine.runtime, "CLEANUP_MODEL", False)
    # Same for the substitution table (#457): empty by default, tests opt in.
    monkeypatch.setattr(engine.runtime, "REPLACEMENTS", [])
    # Same for the voice-command table (#430): the feature is always-on by
    # default in production, but the suite pins it off with an empty table —
    # tests opt in — so no test ever depends on the built-in vocabulary or
    # the developer's commands file.
    monkeypatch.setattr(engine.runtime, "VOICE_COMMANDS", False)
    monkeypatch.setattr(engine.runtime, "VOICE_COMMAND_TABLE", {})
    # Same for the user text hook (#456): off by default — tests opt in — so
    # no test ever spawns the developer's real hook executable.
    monkeypatch.setattr(engine.runtime, "TEXT_HOOK", "")
    # Same for the speech readback (#441): off by default — tests opt in — so
    # no test ever spawns the developer's real speech stack.
    monkeypatch.setattr(engine.runtime, "SPEECH_READBACK", False)
    # Transcript history (#409) is opt-in and off for the suite: no test may
    # write to the developer's real data directory, whatever their config.
    monkeypatch.setattr(engine.runtime, "TRANSCRIPT_HISTORY", False)
    monkeypatch.setattr(engine.runtime, "HISTORY_RETENTION", "off")
    # The real stop-flag shape (#458): "cancel" rides alongside "flag" and is
    # set by SIGUSR1 (``tays cancel``).
    monkeypatch.setattr(engine.runtime, "STOPS", {"flag": False, "cancel": False})
    monkeypatch.setattr(
        engine.runtime, "RUNTIME", {"model": "base.en", "device": "cuda"}
    )
    # Pin the engine too: the suite must not depend on the developer's config
    # or on which engines happen to be registered on this machine.
    monkeypatch.setattr(engine.runtime, "ENGINE", "whisper")
    monkeypatch.setattr(engine.models, "_preload_nvidia", lambda: None)
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    monkeypatch.setattr(
        engine.runtime, "WHISPER_HALLUCINATION_TAILS", ["thanks for watching"]
    )
    # Replace-at-end (#468) talks to the desktop a11y bus: keep it out of the
    # suite by default — dedicated tests opt in.
    monkeypatch.setattr(engine.runtime, "REPLACE_AT_END", False)
    notified, typed, decoded, ready, phases, round_states = [], [], [], [], [], []
    undelivered = []
    monkeypatch.setattr(
        engine.typing,
        "notify_ready",
        lambda: ready.append(engine.runtime.RUNTIME["state"]),
        raising=False,
    )
    monkeypatch.setattr(engine.typing, "notify_done", lambda: notified.append(True))
    # #796: the outcome signal for a session that heard speech but delivered
    # nothing. raising=False keeps the fixture usable before the signal exists.
    monkeypatch.setattr(
        engine.typing,
        "notify_undelivered",
        lambda: undelivered.append(True),
        raising=False,
    )
    # #869: the outcome signal for a source that died before any speech
    # arrived — the "start speaking now" promise answered instead of ending
    # in permanent silence.
    source_notified = []
    monkeypatch.setattr(
        engine.typing,
        "notify_session_failed",
        lambda body: source_notified.append(body),
        raising=False,
    )
    # #961: the outcome signal for the consecutive-round-failure streak —
    # the session stopping on a streak that will not clear. The stub keeps
    # the tests hermetic (no spawn), like every other outcome signal.
    round_notified = []
    monkeypatch.setattr(
        engine.typing,
        "notify_round_failures",
        lambda count: round_notified.append(count),
        raising=False,
    )
    monkeypatch.setattr(
        engine.typing,
        "make_type",
        lambda: lambda t: typed.append(t) or True,
    )

    def vad(audio):
        blocks = np.asarray(audio).reshape(-1, 512)
        return (np.max(np.abs(blocks), axis=1) > 0).astype(np.float32)

    monkeypatch.setattr(engine.models, "get_vad", lambda: vad)

    def run(
        chunks=None,
        decode=None,
        stop=False,
        cancel=0,
        src="",
        buffered=None,
    ):
        chunks = iter(
            chunks if chunks is not None else [np.ones(16000, dtype=np.float32)]
        )
        reads = 0

        def read_chunk(**kwargs):
            nonlocal reads
            reads += 1
            phases.append(engine.runtime.RUNTIME.get("state"))
            clock.now += 1
            if stop:
                engine._on_signal(None, None)
            if cancel and reads >= cancel:
                # ``tays cancel`` (#458) delivers SIGUSR1 to the session.
                engine._on_signal(signal.SIGUSR1, None)
            return next(chunks, None)

        reader = SimpleNamespace(
            read_chunk=read_chunk,
            close=lambda: None,
            # The pacing hook lives on the reader (#804): the fake mirrors
            # its rule — file source plus DICTATE_REALTIME — so the tests
            # drive it the way they always have.
            is_realtime=bool(src) and bool(os.environ.get("DICTATE_REALTIME")),
            describe=lambda: "drain=EOF, buf=0b, thread_alive=False",
            # #1159: the real reader buffers the trailing utterance the
            # loop has not read yet; drain_buffer pops it at teardown. The
            # fake mirrors that with the ``buffered`` tail (None = empty).
            drain_buffer=(lambda: buffered) if buffered is not None else (lambda: None),
        )

        def transcribe(audio, **kwargs):
            if not kwargs.get("word_timestamps"):
                return iter(()), None
            round_states.append(engine.runtime.RUNTIME.get("state"))
            decoded.append(kwargs)
            return (decode(audio, kwargs) if decode else iter([segment()])), None

        monkeypatch.setattr(
            engine.models, "build_model", lambda: SimpleNamespace(transcribe=transcribe)
        )
        return engine.run_session(reader)

    return SimpleNamespace(
        run=run,
        clock=clock,
        typed=typed,
        notified=notified,
        undelivered=undelivered,
        source_notified=source_notified,
        round_notified=round_notified,
        decoded=decoded,
        ready=ready,
        phases=phases,
        round_states=round_states,
    )


def test_eof_flushes_pending_words(session):
    assert session.run() == 0
    assert session.typed == ["Hello world."]


def test_live_state_publishes_the_active_lag(session, tmp_path, monkeypatch):
    monkeypatch.setattr(engine.runtime, "COMMIT_LAG_S", 3.5)
    assert session.run() == 0
    live = json.loads((tmp_path / "type-as-you-speak" / "live.json").read_text())
    assert live["commit_lag_s"] == 3.5


def test_commit_also_buffers_the_transcript(session, tmp_path):
    # Capture panel: every committed word is also written to the transcript
    # state file (a full snapshot) — exactly the text that was typed — so the
    # applet can show it live and offer it for edit/copy once the session ends.
    assert session.run() == 0
    transcript = tmp_path / "type-as-you-speak" / "transcript.json"
    payload = json.loads(transcript.read_text())
    assert payload["text"] == "Hello world."
    assert "ts" in payload


def test_session_end_replace_is_a_no_op_when_nothing_diverged(session, monkeypatch):
    # #468: the typed stream and the committed transcript stay identical in
    # today's pipeline (refused chunks are never typed; cleanup runs before
    # typing), so an ordinary session's replace-at-end hook must be a no-op —
    # no bus access, no re-typing (design point 3).
    monkeypatch.setattr(engine.runtime, "REPLACE_AT_END", True)
    recorded = []
    monkeypatch.setattr(
        engine.session.atspi,
        "replace_span",
        lambda e, f, sender: recorded.append((e, f)) or "replaced",
    )
    assert session.run() == 0
    assert recorded == []


def test_session_end_replace_fires_on_divergence(session, monkeypatch):
    # The guarantee lives in the wiring: if the committed transcript ever
    # diverges from what was typed, the hook replaces the recorded typed
    # span with the final text. Today's pipeline keeps the two identical —
    # force divergence by marking every norm() result (norm also runs on
    # the committed line after the typed chunk is recorded, so the
    # committed side carries one more marker than the typed side). The
    # finalise pass is pinned out: it has its own test below, and the
    # forced divergence would otherwise run through its norm call too.
    monkeypatch.setattr(engine.runtime, "REPLACE_AT_END", True)
    monkeypatch.setattr(engine.session.text, "norm", lambda s: s + "!")
    monkeypatch.setattr(engine.session.text, "finalise_transcript", lambda t: t)
    recorded = []
    monkeypatch.setattr(
        engine.session.atspi,
        "replace_span",
        lambda e, f, sender: recorded.append((e, f)) or "replaced",
    )
    assert session.run() == 0
    assert len(recorded) == 1
    expected, final = recorded[0]
    # The recorded span is exactly what the keystroke path received…
    assert expected == session.typed[-1]
    # …and the committed side diverged by exactly one norm marker.
    assert final == expected + "!"


def test_session_end_finalise_pass_feeds_replace_at_end(session, monkeypatch, tmp_path):
    # #468: per-segment cleaning runs on each decode in isolation, so a stock
    # phrase split across two commits ("thanks for" | "watching") is clean in
    # every chunk yet present in the joined transcript. The whole-text
    # finalise pass at session end catches it, republishes the capture panel,
    # and replace-at-end swaps the finalised text into the field.
    monkeypatch.setattr(engine.runtime, "TRANSCRIBE_EVERY_S", 0.5)
    monkeypatch.setattr(engine.runtime, "COMMIT_LAG_S", 0.1)
    monkeypatch.setattr(engine.runtime, "REPLACE_AT_END", True)
    recorded = []
    monkeypatch.setattr(
        engine.session.atspi,
        "replace_span",
        lambda e, f, sender: recorded.append((e, f)) or "replaced",
    )
    logs = []
    monkeypatch.setattr(engine.session_log, "log", lambda msg: logs.append(msg))
    results = iter(
        [
            segment("that is all thanks for"),
            segment("that is all thanks for", end=0.9),
            segment("watching", end=1.3),
        ]
    )
    assert (
        session.run(
            chunks=[np.ones(16000, dtype=np.float32)] * 2,
            decode=lambda *_: iter([next(results)]),
        )
        == 0
    )
    # The live typing carried the stock phrase (each chunk looked clean on
    # its own); the finalised transcript does not — that divergence is the
    # swap replace-at-end delivers.
    assert len(recorded) == 1
    expected, final = recorded[0]
    assert expected == "that is all thanks for watching"
    assert final == "that is all"
    # The capture panel is republished with the finalised text (the D4
    # notification for a failed swap points there), and the log records the
    # change by char count only — never content.
    payload = json.loads(
        (tmp_path / "type-as-you-speak" / "transcript.json").read_text()
    )
    assert payload["text"] == "that is all"
    assert any("finalise" in m for m in logs)
    assert not any("watching" in m or "thanks" in m for m in logs)


# ---- cleanup-model pass (#455): session-end, opt-in, fail-safe -------------------


def _cleanup_model_session(session, monkeypatch, reply):
    """Common wiring: the pass enabled, replace-at-end on, the model's
    clean_transcript stubbed to `reply`, and the log captured."""
    monkeypatch.setattr(engine.runtime, "TRANSCRIBE_EVERY_S", 0.5)
    monkeypatch.setattr(engine.runtime, "COMMIT_LAG_S", 0.1)
    monkeypatch.setattr(engine.runtime, "REPLACE_AT_END", True)
    monkeypatch.setattr(engine.runtime, "CLEANUP_MODEL", True)
    monkeypatch.setattr(engine.session.cleanup_model, "FEATURE_ENABLED", True)
    monkeypatch.setattr(
        engine.session.cleanup_model, "clean_transcript", lambda t: reply
    )
    recorded = []
    monkeypatch.setattr(
        engine.session.atspi,
        "replace_span",
        lambda e, f, sender: recorded.append((e, f)) or "replaced",
    )
    logs = []
    monkeypatch.setattr(engine.session_log, "log", lambda msg: logs.append(msg))
    return recorded, logs


def test_session_end_cleanup_model_pass_feeds_replace_at_end(
    session, monkeypatch, tmp_path
):
    # #455: the opt-in pass rewrites the finalised transcript after the
    # session ends and before the swap — the cleaned text is what
    # replace-at-end delivers, and the capture panel is republished with it.
    recorded, logs = _cleanup_model_session(
        session, monkeypatch, ("Hello world!", None)
    )
    assert session.run() == 0
    assert len(recorded) == 1
    expected, final = recorded[0]
    assert expected == "Hello world."  # what was typed live
    assert final == "Hello world!"  # what the pass delivered
    payload = json.loads(
        (tmp_path / "type-as-you-speak" / "transcript.json").read_text()
    )
    assert payload["text"] == "Hello world!"
    # Privacy: the change is logged by char count only — never content.
    assert any("cleanup-model" in m for m in logs)
    assert not any("Hello" in m for m in logs)


def test_session_end_cleanup_model_failure_keeps_the_finalised_text(
    session, monkeypatch
):
    # Fail-safe: any rejection or failure (here: a length-ratio rejection)
    # keeps the finalised transcript — the typed text stands, no swap
    # divergence, and the log names the reason category only.
    recorded, logs = _cleanup_model_session(
        session, monkeypatch, (None, "length-ratio")
    )
    assert session.run() == 0
    assert session.typed == ["Hello world."]
    assert recorded == []  # no divergence: nothing to swap
    assert any("cleanup-model" in m and "length-ratio" in m for m in logs)
    assert not any("Hello" in m for m in logs)


def test_session_end_cleanup_model_stays_out_when_disabled(session, monkeypatch):
    # Default off: the pass never runs, whatever the transcript looks like.
    calls = []
    monkeypatch.setattr(
        engine.session.cleanup_model,
        "clean_transcript",
        lambda t: calls.append(t) or (None, None),
    )
    assert session.run() == 0
    assert calls == []


def test_session_end_cleanup_model_disabled_flag_ignores_the_config(
    session, monkeypatch
):
    # Temporarily disabled (FEATURE_ENABLED ships as False): even with the
    # config key on, the pass must never run, and the log says the config
    # value was ignored. This pins the shipped disabled state — the future
    # revisit that re-enables the feature flips the flag, not this test.
    calls = []
    monkeypatch.setattr(
        engine.session.cleanup_model,
        "clean_transcript",
        lambda t: calls.append(t) or (None, None),
    )
    monkeypatch.setattr(engine.runtime, "CLEANUP_MODEL", True)
    logs = []
    monkeypatch.setattr(engine.session_log, "log", lambda msg: logs.append(msg))
    assert session.run() == 0
    assert calls == []
    assert any("cleanup-model" in m and "ignored" in m for m in logs)


def test_session_end_history_records_the_final_text(session, monkeypatch):
    # #409: with the opt-in on, the session's final text — the same
    # finalised transcript the swap delivers — reaches the store with the
    # configured retention.
    recorded = []
    monkeypatch.setattr(
        engine.session.history,
        "append",
        lambda text, **kw: recorded.append((text, kw)),
    )
    monkeypatch.setattr(engine.runtime, "TRANSCRIPT_HISTORY", True)
    monkeypatch.setattr(engine.runtime, "HISTORY_RETENTION", "90d")
    assert session.run() == 0
    assert recorded == [("Hello world.", {"retention": "90d"})]


def test_session_end_history_failure_never_fails_the_session(session, monkeypatch):
    # The store write is best-effort (#409): a failed write is logged with
    # the cause identifier (#957: the type plus the frame positions, never
    # content), and the session still completes.
    logs = []
    monkeypatch.setattr(engine.session_log, "log", lambda msg: logs.append(msg))

    def boom(text, **kw):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(engine.session.history, "append", boom)
    monkeypatch.setattr(engine.runtime, "TRANSCRIPT_HISTORY", True)
    assert session.run() == 0
    assert session.typed == ["Hello world."]
    assert any("history: store write failed (OSError @" in m for m in logs)


def test_a_cancelled_session_never_reaches_the_history_store(session, monkeypatch):
    # #409: a discarded dictation is never stored — cancel returns before
    # the history phase.
    recorded = []
    monkeypatch.setattr(
        engine.session.history, "append", lambda text, **kw: recorded.append(text)
    )
    monkeypatch.setattr(engine.runtime, "TRANSCRIPT_HISTORY", True)
    assert session.run(cancel=1) == 3
    assert recorded == []


def test_silence_never_decodes_or_types(session):
    assert session.run(chunks=[np.zeros(16000, dtype=np.float32)]) == 3
    assert session.typed == []
    assert session.decoded == []


@pytest.mark.parametrize("leading_chunks", [0, 3])
@pytest.mark.parametrize("trailing_chunks", [0, 3])
def test_speech_trim_keeps_bounded_context_without_inventing_samples(
    session, monkeypatch, leading_chunks, trailing_chunks
):
    monkeypatch.setattr(engine.runtime, "PREROLL_S", 4.0)
    silence = np.zeros(16384, dtype=np.float32)
    speech = np.full(16384, 0.5, dtype=np.float32)
    decoded = []

    def decode(audio, kwargs):
        decoded.append(audio.copy())
        return iter(())

    assert (
        session.run(
            chunks=[silence] * leading_chunks + [speech] + [silence] * trailing_chunks,
            decode=decode,
        )
        == 3
    )
    assert len(decoded) == 1
    positions = np.flatnonzero(decoded[0])
    np.testing.assert_array_equal(decoded[0][positions], speech)
    leading = int(positions[0])
    trailing = len(decoded[0]) - int(positions[-1]) - 1
    if leading_chunks:
        assert 6400 <= leading <= 16000  # 400 ms context plus the bounded onset search.
    else:
        assert leading == 0
    if trailing_chunks:
        assert 6400 <= trailing <= 6912  # 400 ms context plus VAD frame rounding.
    else:
        assert trailing == 0


def test_context_padding_does_not_promote_a_short_blip_to_speech(session):
    silence = np.zeros(16000, dtype=np.float32)
    blip = np.full(3200, 0.5, dtype=np.float32)
    assert session.run(chunks=[silence, blip, silence]) == 3
    assert session.decoded == []
    assert session.typed == []


def test_context_padding_does_not_bypass_minimum_decode_duration(session, monkeypatch):
    monkeypatch.setattr(engine.runtime, "MIN_PENDING_S", 1.5)
    silence = np.zeros(16384, dtype=np.float32)
    speech = np.full(16384, 0.5, dtype=np.float32)
    assert session.run(chunks=[silence, speech, silence]) == 3
    assert session.decoded == []
    assert session.typed == []


def test_stop_signal_flushes_pending_words_without_completion_notification(session):
    assert session.run(stop=True) == 0
    assert session.typed == ["Hello world."]
    assert session.notified == []


def test_stop_flushes_the_buffered_tail_into_the_final_commit(session):
    # #1159: the stop arrived while the trailing utterance was still in the
    # reader's buffer — the loop exited on the stop flag before reading it,
    # and close() froze the reader without draining. The teardown flushes
    # the buffer into the final commit instead of tearing the tail down.
    seen = []

    def decode(audio, kwargs):
        seen.append(len(audio))
        return iter([segment("Hello world.")])

    chunk = np.ones(16000, dtype=np.float32)
    tail = np.ones(16000, dtype=np.float32) * 2.0
    assert session.run(chunks=[chunk], buffered=tail, decode=decode, stop=True) == 0
    # The final round's main decode covered the flushed tail, not just what
    # the loop read (the whisper path then tail-recovers the uncommitted rest).
    assert len(chunk) + len(tail) in seen
    assert session.typed == ["Hello world."]


def test_failed_input_does_not_report_a_successful_session(session, monkeypatch):
    monkeypatch.setattr(engine.typing, "make_type", lambda: lambda _: False)
    assert session.run() == 3
    assert session.typed == []
    # #796: speech was heard and nothing reached the field — the outcome
    # signal fires; the success signal never does.
    assert session.notified == []
    assert session.undelivered == [True]


def test_source_death_before_speech_notifies_the_ready_promise(session):
    # #869: the session was told "start speaking now"; the source died
    # before any speech arrived (the empty chunk sequence is the immediate
    # EOF). Permanent silence after that promise is the #858 class — the
    # reason rides the surface: the reader's type-only facts (#804).
    assert session.run(chunks=[]) == 3
    assert session.typed == []
    assert len(session.source_notified) == 1
    assert "drain=EOF" in session.source_notified[0]
    # Neither the success nor the undelivered signal fires: no speech was
    # ever heard.
    assert session.notified == []
    assert session.undelivered == []


def test_user_stop_without_speech_stays_quiet(session):
    # #796's quiet exit belongs to intentional non-use: pressing the key
    # again without speaking notifies nothing — including the source-death
    # signal (#869): the user knows they stopped.
    session.run(chunks=[], stop=True)
    assert session.source_notified == []
    assert session.notified == []
    assert session.undelivered == []


def test_holder_death_reports_non_delivery_not_completion(session, monkeypatch):
    # #796: the resident holder dies mid-session on an engine without an
    # in-process fallback (whisper's ladder is the only one today). The
    # session ends having heard speech and delivered nothing: it must
    # report the outcome, never claim "Dictation finished.".
    def _gone(*args, **kwargs):
        raise RuntimeError("holder gone")  # type only is ever logged

    monkeypatch.setattr(engine.models, "_load_model", _gone)
    assert session.run(decode=_gone) == 3
    assert session.typed == []
    assert session.notified == []
    assert session.undelivered == [True]


def test_silent_session_ends_without_either_signal(session):
    # #796: nothing was said and nothing delivered — there is no outcome
    # to report; the session ends quietly (the log and the exit code carry
    # the fact).
    assert session.run(chunks=[np.zeros(16000, dtype=np.float32)]) == 3
    assert session.notified == []
    assert session.undelivered == []


def test_delivered_session_still_announces_completion(session):
    # The delivered path is untouched by #796: words typed → the done
    # signal fires, and the outcome signal stays quiet.
    assert session.run() == 0
    assert session.typed == ["Hello world."]
    assert session.notified == [True]
    assert session.undelivered == []


def test_hallucination_only_decode_is_not_typed(session):
    assert session.run(decode=lambda *_: iter([segment("Thanks for watching!")])) == 3
    assert session.typed == []


def test_missing_word_timestamps_do_not_type_unverified_segment_text(session):
    item = segment()
    item.words = None
    assert session.run(decode=lambda *_: iter([item])) == 3
    assert session.typed == []


def test_streaming_commits_preserve_spaces_and_strip_prompt_echo(session, monkeypatch):
    monkeypatch.setattr(engine.runtime, "TRANSCRIBE_EVERY_S", 0.5)
    monkeypatch.setattr(engine.runtime, "COMMIT_LAG_S", 0.1)
    # Three readings for the three rounds: round 1 sets the baseline; the
    # mid round confirms "Hello" (gate: it was in the previous reading) and
    # commits it, holding "world."; the final round re-reads the overlapping
    # tail — covering the whole region so no further tail-recovery decode is
    # needed — primed with the committed "Hello".
    results = iter(
        [segment("Hello"), segment("Hello world.", end=0.9), segment("world.", end=1.3)]
    )
    assert (
        session.run(
            chunks=[np.ones(16000, dtype=np.float32)] * 2,
            decode=lambda *_: iter([next(results)]),
        )
        == 0
    )
    assert session.typed == ["Hello", " world."]
    assert session.decoded[2]["initial_prompt"] == "Hello"


@pytest.mark.parametrize("lazy", [False, True], ids=["call-error", "iterator-error"])
def test_inference_failure_retries_on_cpu_without_typing_partial_results(
    session, monkeypatch, lazy
):
    def fail(*_):
        if not lazy:
            raise RuntimeError("GPU unavailable")

        def segments():
            yield segment("Partial GPU output")
            raise RuntimeError("GPU unavailable during iteration")

        return segments()

    def cpu_transcribe(audio, **kwargs):
        return iter([segment("Recovered words.")]), None

    cpu = SimpleNamespace(transcribe=cpu_transcribe)
    monkeypatch.setitem(
        sys.modules,
        "faster_whisper",
        SimpleNamespace(WhisperModel=lambda *a, **kw: cpu),
    )
    assert session.run(decode=fail) == 0
    assert session.typed == ["Recovered words."]
    assert engine.runtime.RUNTIME["device"] == "cpu"
    assert engine.runtime.RUNTIME["model"] == "small.en"
    state = json.loads(state_files.live_state_file().read_text())
    assert (state["model"], state["device"]) == ("small.en", "cpu")


@pytest.mark.parametrize(
    "failure", [RuntimeError("model failed"), ValueError("bad audio")]
)
def test_engine_failure_closes_reader_restores_audio_and_clears_state(
    monkeypatch, failure
):
    cleaned = []
    monkeypatch.setattr(
        engine.runtime, "CFG", {**engine.runtime.CFG, "strict_offline": False}
    )
    monkeypatch.setattr(engine.signal, "signal", lambda *a: None)
    # main() prepares the model before capture on every path — let that phase
    # succeed so the test's failure (raised inside run_session) is what the
    # cleanup contract has to survive.
    monkeypatch.setattr(engine.models, "_preload_nvidia", lambda: None)
    monkeypatch.setattr(engine.models, "build_model", lambda: SimpleNamespace())
    monkeypatch.setattr(engine.models, "get_vad", lambda: None)
    monkeypatch.setattr(
        engine.audio,
        "AudioReader",
        # main() passes the validated input device (#431); the stub accepts
        # it without exercising it — the cleanup contract is what's pinned.
        lambda *a, **kw: SimpleNamespace(close=lambda: cleaned.append("reader")),
    )

    def fail(*args, **kwargs):
        raise failure

    monkeypatch.setattr(engine.session, "run_session", fail)
    monkeypatch.setattr(
        engine.typing.subprocess, "run", lambda cmd, **kw: cleaned.append(cmd[0])
    )
    monkeypatch.setattr(
        engine.state_files, "clear_live_state", lambda: cleaned.append("state")
    )
    with pytest.raises(type(failure), match=str(failure)):
        engine.main()
    assert cleaned == ["reader", "state"]


def test_silence_never_announces_listening(session):
    # #579: only a VAD-positive chunk flips ready -> listening; #649: the
    # warm, waiting state before speech is "ready", not "preparing";
    # #774: the one go-ahead announcement fires at preparation end (state
    # "ready") and the listening flip itself is silent.
    silence = np.zeros(16000, dtype=np.float32)
    session.run(chunks=[silence, silence])
    assert session.ready == ["ready"]
    assert engine.runtime.RUNTIME["state"] == "ready"
    session.run(chunks=[silence, np.ones(16000, dtype=np.float32)])
    # Speech flips the state — but silently: no "listening" entry ever
    # appears in the announcement record.
    assert engine.runtime.RUNTIME["state"] == "listening"
    assert session.ready == ["ready", "ready"]


def test_warmup_runs_while_preparing_then_the_session_is_ready(session, monkeypatch):
    # #649: the VAD warm loop runs while the published state is still
    # "preparing" (the model is not up yet); once warmup is done the state
    # flips to "ready" — before the first chunk is even read.
    seen = []

    def vad(audio):
        seen.append(engine.runtime.RUNTIME.get("state"))
        return np.zeros(1, dtype=np.float32)

    monkeypatch.setattr(engine.models, "get_vad", lambda: vad)
    session.run(chunks=[np.ones(16000, dtype=np.float32)])
    # The three warm-loop scores run pre-ready; the chunk's own VAD score
    # runs post-ready. Every read_chunk records the state, including the
    # EOF read that ends the loop.
    assert seen[:3] == ["preparing", "preparing", "preparing"]
    assert seen[3] == "ready"
    assert session.phases == ["ready", "ready"]


def test_decode_rounds_publish_the_processing_phase(session):
    # #452: while a transcription round runs, live.json says "processing",
    # not "listening"; between rounds it returns to listening.
    assert session.run() == 0
    assert session.round_states == ["processing"]
    assert engine.runtime.RUNTIME["state"] == "listening"


def test_listening_requires_first_audio_and_is_silent(session):
    session.run(chunks=[np.ones(16000, dtype=np.float32)] * 2)
    # #649: the first chunk is read in "ready" (warm, waiting); the flip to
    # "listening" lands on that first VAD-positive chunk (#579), so the
    # second chunk and the EOF read already see "listening".
    assert session.phases == ["ready", "listening", "listening"]
    # #774: the flip is silent — the only announcement is the preparation-end
    # go-ahead, which fired while the state was still "ready".
    assert session.ready == ["ready"]


def test_capture_eof_never_announces_listening(session):
    assert session.run(chunks=[]) == 3
    # #774: the go-ahead fired at preparation end; EOF with no speech never
    # flips to listening.
    assert session.ready == ["ready"]
    # #649: EOF with no speech still ends in "ready" — the model was up.
    assert engine.runtime.RUNTIME["state"] == "ready"


def test_stop_during_capture_does_not_announce_listening(session):
    session.run(stop=True)
    # #774: preparation completed, so the go-ahead fired — but the stop flag
    # blocks the listening flip: no "listening" entry in the record.
    assert session.ready == ["ready"]
    assert engine.runtime.RUNTIME["state"] == "ready"


def test_stop_during_model_preparation_does_not_open_capture(monkeypatch):
    monkeypatch.setattr(
        engine.runtime, "CFG", {**engine.runtime.CFG, "strict_offline": True}
    )
    monkeypatch.setattr(engine.runtime, "STOPS", {"flag": False, "cancel": False})
    monkeypatch.setattr(engine._offline, "enforce", lambda: None)
    monkeypatch.setattr(engine.signal, "signal", lambda *a: None)
    monkeypatch.setattr(engine.models, "_preload_nvidia", lambda: None)
    monkeypatch.setattr(engine.state_files, "clear_live_state", lambda: None)
    monkeypatch.setattr(engine.state_files, "write_live_state", lambda: None)
    monkeypatch.setattr(
        engine.models, "build_model", lambda: engine._on_signal(None, None)
    )
    monkeypatch.setattr(engine.models, "get_vad", lambda: None)
    monkeypatch.setattr(
        engine.audio, "AudioReader", lambda: pytest.fail("capture after stop")
    )
    assert engine.main() == 3


@pytest.mark.parametrize(
    "device,env,expected",
    [
        # The audio server's own choice.
        ("default", {}, "audio source: mic"),
        # A named source the audio server lists passes through untouched.
        (
            "alsa_input.analog-stereo",
            {},
            "audio source: mic (alsa_input.analog-stereo)",
        ),
        # A DICTATE_WAV recording replaces the microphone entirely.
        ("default", {"DICTATE_WAV": "/synthetic/fixture.wav"}, "audio source: file"),
    ],
)
def test_session_start_announces_the_audio_source_and_returns_the_session_code(
    monkeypatch, capsys, device, env, expected
):
    """The completion side of the start contract: main() announces where the
    session reads audio from, hands the prepared model/vad pair to the
    session loop, and the loop's exit code is the process's exit code —
    cleanup (reader, live state) runs on the way out either way."""
    closed = []
    monkeypatch.setattr(
        engine.runtime, "CFG", {**engine.runtime.CFG, "strict_offline": True}
    )
    monkeypatch.setattr(engine._offline, "enforce", lambda: None)
    # The real stop-flag shape (#458): nothing flags a stop in this test.
    monkeypatch.setattr(engine.runtime, "STOPS", {"flag": False, "cancel": False})
    monkeypatch.setattr(engine.signal, "signal", lambda *a: None)
    monkeypatch.delenv("DICTATE_WAV", raising=False)  # not a config key
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(engine.models, "_preload_nvidia", lambda: None)
    prepared_model = SimpleNamespace()
    monkeypatch.setattr(engine.models, "build_model", lambda: prepared_model)
    prepared_vad = SimpleNamespace()
    monkeypatch.setattr(engine.models, "get_vad", lambda: prepared_vad)
    monkeypatch.setattr(engine.devices, "resolve_input", lambda cfg: device)
    monkeypatch.setattr(engine.devices, "list_sources", lambda: [device])
    monkeypatch.setattr(
        engine.audio,
        "AudioReader",
        lambda **kw: SimpleNamespace(close=lambda: closed.append("reader")),
    )
    monkeypatch.setattr(
        engine.state_files, "clear_live_state", lambda: closed.append("state")
    )
    seen = {}

    def run(reader, prepared=None):
        seen["prepared"] = prepared
        return 0

    monkeypatch.setattr(engine.session, "run_session", run)
    assert engine.main() == 0
    assert closed == ["reader", "state"]  # cleanup on the normal way out
    assert seen["prepared"] == (prepared_model, prepared_vad)
    assert expected in capsys.readouterr().err


def test_empty_audio_chunks_do_not_announce_listening(session):
    assert session.run(chunks=[np.array([], dtype=np.float32)]) == 3
    # #774: the go-ahead fired at preparation end; an empty chunk never
    # flips to listening (chunk.size == 0 → continue, then EOF).
    assert session.ready == ["ready"]


def test_stop_during_typing_setup_never_announces_listening(session, monkeypatch):
    def stop_before_capture():
        engine._on_signal(None, None)
        return lambda _: True

    monkeypatch.setattr(engine.typing, "make_type", stop_before_capture)
    assert session.run() == 3
    assert session.ready == []
    assert session.phases == []


def test_nothing_types_until_words_finalise(session, monkeypatch):
    # Nothing is typed until words finalise (cross the commit lag), and what
    # is typed is never rewritten — words land once, append-only.
    monkeypatch.setattr(engine.runtime, "TRANSCRIBE_EVERY_S", 0.5)
    monkeypatch.setattr(engine.runtime, "COMMIT_LAG_S", 100.0)
    readings = ["the", "the line", "the line and", "the line and jobs", "the 7 jobs"]
    ends = [1.0, 2.0, 3.0, 4.0, 3.9]  # words must stay inside the region
    results = iter(segment(r, end=e) for r, e in zip(readings, ends))
    status = session.run(
        chunks=[np.ones(16000, dtype=np.float32)] * 4,
        decode=lambda *_: iter([next(results)]),
    )
    assert status == 0
    assert session.typed == ["the 7 jobs"]


def test_append_only_first_reading_is_held(session, monkeypatch):
    # #120: a word commits only once it has survived a re-decode. The first
    # reading sets the baseline (nothing typed); the confirming second reading
    # commits the whole stable prefix.
    monkeypatch.setattr(engine.runtime, "TRANSCRIBE_EVERY_S", 0.5)
    monkeypatch.setattr(engine.runtime, "COMMIT_LAG_S", 0.1)
    readings = [
        "the line and jobs",  # 1: baseline — held
        "the line and jobs",  # 2: confirmed — commits
        "jobs",  # 3: final tail (echo of committed — dropped)
    ]
    ends = [1.0, 1.0, 0.8]
    results = iter(segment(r, end=e) for r, e in zip(readings, ends))
    status = session.run(
        chunks=[np.ones(16000, dtype=np.float32)] * 2,
        decode=lambda *_: iter([next(results)]),
    )
    assert status == 0
    assert session.typed == ["the line and jobs"]


def test_append_only_revised_word_holds_until_confirmed(session, monkeypatch):
    # The #120 case in miniature: the model flips "match" -> "mesh" between
    # passes. The stable prefix commits when the second reading confirms it,
    # but the disputed word must never commit alongside its older variant —
    # it waits until it itself has survived a re-decode.
    monkeypatch.setattr(engine.runtime, "TRANSCRIBE_EVERY_S", 0.5)
    monkeypatch.setattr(engine.runtime, "COMMIT_LAG_S", 0.1)
    readings = [
        "I was thinking about the Newcastle match",  # 1: baseline — held
        "I was thinking about the Newcastle mesh last",  # 2: prefix commits; "mesh" holds
        "mesh last",  # 3: final — "mesh" now confirmed
    ]
    ends = [1.0, 1.0, 0.8]
    results = iter(segment(r, end=e) for r, e in zip(readings, ends))
    status = session.run(
        chunks=[np.ones(16000, dtype=np.float32)] * 2,
        decode=lambda *_: iter([next(results)]),
    )
    assert status == 0
    # No blend: the disputed word did not land with the prefix, and the old
    # variant ("match") never landed either.
    assert session.typed[0] == "I was thinking about the Newcastle"
    assert "mesh" not in session.typed[0]
    assert "match" not in " ".join(session.typed)


def test_append_only_final_round_takes_unconfirmed_words(session, monkeypatch):
    # The final pass (commit_lag = 0) bypasses the confirmation gate: whatever
    # the model reads at the end of the sentence is what lands — progress
    # over purity, even for a word that never survived a re-decode.
    monkeypatch.setattr(engine.runtime, "TRANSCRIBE_EVERY_S", 0.5)
    monkeypatch.setattr(engine.runtime, "COMMIT_LAG_S", 0.1)
    readings = [
        "the quick brown fox",  # 1: baseline — held
        "the quick brown fox",  # 2: final pass — taken whole
    ]
    ends = [1.0, 1.0]
    results = iter(segment(r, end=e) for r, e in zip(readings, ends))
    status = session.run(
        chunks=[np.ones(16000, dtype=np.float32)],
        decode=lambda *_: iter([next(results)]),
    )
    assert status == 0
    assert session.typed == ["the quick brown fox"]


def test_append_only_force_bypasses_the_gate(session, monkeypatch):
    # A reading that churns forever (no word ever survives a re-decode) would
    # otherwise hold the session up: the max-pending guard force-commits the
    # current best reading whole, so progress is never blocked by the gate.
    monkeypatch.setattr(engine.runtime, "TRANSCRIBE_EVERY_S", 0.5)
    monkeypatch.setattr(engine.runtime, "COMMIT_LAG_S", 0.1)
    monkeypatch.setattr(engine.runtime, "MAX_PENDING_S", 3.0)  # trip the guard quickly
    readings = [
        "alpha beta",  # 1: baseline — held
        "gamma delta",  # 2: churn — held
        "alpha beta",  # 3: churn — held
        "gamma delta",  # 4: pending exceeds the guard — force commit
        "delta",  # 5: final read (echo of committed — dropped)
        "delta",  # 6: tail-recovery decode of the same (echo — stripped)
    ]
    ends = [1.0] * 6
    results = iter(segment(r, end=e) for r, e in zip(readings, ends))
    status = session.run(
        chunks=[np.ones(16000, dtype=np.float32)] * 4,
        decode=lambda *_: iter([next(results)]),
    )
    assert status == 0
    assert session.typed == ["gamma delta"]


def test_short_onset_round_keeps_a_word_in_progress(session, monkeypatch):
    # #124: the first round fires on the first VAD chunk, when the buffer is
    # pre-roll silence plus a short onset. If that onset carries < 0.5s of
    # VAD-0.5 speech, silence_bounds returns None — and while the speaker is
    # still talking (speech < 1s old) the buffer must be KEPT, not dropped:
    # the first word is still arriving. Dropping it here is what lost the
    # first word. Chunks are 10 VAD frames (0.32s): c1 is a soft onset that
    # triggers capture (mean VAD 0.5), c2 leaves the total region at 0.47s
    # (below the guard) — the moment the old code discarded "The".
    monkeypatch.setattr(engine.runtime, "CHUNK_S", 0.32)
    monkeypatch.setattr(engine.runtime, "MIN_PENDING_S", 0.5)
    monkeypatch.setattr(engine.runtime, "TRANSCRIBE_EVERY_S", 0.5)
    monkeypatch.setattr(engine.runtime, "COMMIT_LAG_S", 0.1)
    frame = 512
    c1 = np.concatenate(
        [np.zeros(5 * frame), np.full(5 * frame, 0.5, dtype=np.float32)]
    )
    c2 = np.concatenate(
        [np.full(8 * frame, 0.5, dtype=np.float32), np.zeros(2 * frame)]
    )
    c3 = np.full(10 * frame, 0.5, dtype=np.float32)

    def decode(audio, kwargs):
        dur = len(audio) / 16000
        return iter([segment("The quick fox.", end=dur)])

    status = session.run(chunks=[c1, c2, c3], decode=decode)
    assert status == 0
    # The first word survived the short-onset round and was committed.
    assert session.typed == ["The quick fox."]


def test_short_onset_stale_silence_is_still_dropped(session, monkeypatch):
    # The keep is only for speech in progress: a blip that never grows is
    # stale silence — the original drop still applies (dead buffers are not
    # re-scanned forever), and it types nothing.
    monkeypatch.setattr(engine.runtime, "CHUNK_S", 0.32)
    monkeypatch.setattr(engine.runtime, "MIN_PENDING_S", 0.5)
    monkeypatch.setattr(engine.runtime, "TRANSCRIBE_EVERY_S", 0.5)
    frame = 512
    c1 = np.concatenate(
        [
            np.zeros(5 * frame, dtype=np.float32),
            np.full(5 * frame, 0.5, dtype=np.float32),
        ]
    )
    silence = np.zeros(10 * frame, dtype=np.float32)
    status = session.run(chunks=[c1, silence, silence])
    assert status == 3
    assert session.typed == []
    assert session.decoded == []  # never fed to the model


def _frames(spec):
    """Build (arr, probs) from (n_frames, rms, vad_prob) blocks. A 512-sample
    block per frame; rms is the per-sample amplitude, vad_prob the per-frame
    VAD score. Used to exercise session._onset_head deterministically."""
    arr = []
    probs = []
    for n, rms, prob in spec:
        arr.append(np.full(512 * n, rms, dtype=np.float32))
        probs.extend([prob] * n)
    return np.concatenate(arr), np.asarray(probs, dtype=np.float32)


def test_onset_head_preserves_a_soft_first_word():
    # [20 silence][10 soft onset (below the 0.5 VAD threshold)][10 speech].
    # The first VAD-speech frame is 30; the legacy 16ms back-off (30*512 - 256)
    # lands *inside* the onset (10240..15359) and splits the word. The onset
    # head must stop at the silence/onset boundary, keeping the onset whole.
    arr, probs = _frames([(20, 0.0, 0.0), (10, 0.01, 0.3), (10, 0.05, 0.9)])
    onset_start = 20 * 512
    legacy = 30 * 512 - 256
    assert legacy > onset_start  # sanity: the legacy trim really did clip it
    head = engine.session._onset_head(arr, probs)
    assert head < onset_start  # stops before the onset, not inside it
    assert head < legacy  # preserves more than the legacy 16ms back-off


def test_onset_head_still_trims_long_leading_silence():
    # The walk-back is capped: when the pre-speech region is soft all the way
    # back, it must not be kept wholesale (a long silent head makes Whisper
    # hallucinate). A tight cap bounds the back-off to exactly `max_keep_s`.
    arr, probs = _frames([(20, 0.0, 0.0), (10, 0.01, 0.3), (10, 0.05, 0.9)])
    head = engine.session._onset_head(arr, probs, max_keep_s=0.1)
    assert head == 30 * 512 - int(0.1 * 16000)


def test_onset_head_speech_at_the_start_is_untouched():
    # No leading silence at all (speech from frame 0): the head stays at 0 and
    # the walk-back has nothing to back through.
    arr, probs = _frames([(10, 0.05, 0.9)])
    assert engine.session._onset_head(arr, probs) == 0


def test_onset_head_sharp_onset_stops_at_the_silence_boundary():
    # A sharp onset (silence straight to speech, no soft attack) backs off to
    # the silence boundary — it keeps a hair of pre-speech but never cuts the
    # word, and never reaches into a long silence.
    arr, probs = _frames([(20, 0.0, 0.0), (10, 0.05, 0.9)])
    head = engine.session._onset_head(arr, probs)
    assert head < 20 * 512  # at or before the speech start, not inside it
    assert head > 0  # and did not walk back into the silence


def _presence_vad(audio):
    """Deterministic VAD: a 512-sample frame is speech if it contains a non-zero sample."""
    blocks = np.asarray(audio).reshape(-1, 512)
    return (np.max(np.abs(blocks), axis=1) > 0).astype(np.float32)


def test_span_has_speech_keeps_a_word_whose_span_straddles_silence():
    # Three speech frames followed by seven silent frames: mean 0.3 would drop the genuine last word, but peak 1.0 preserves it.
    frame = 512
    span = np.concatenate(
        [
            np.full(3 * frame, 0.5, dtype=np.float32),
            np.zeros(7 * frame, dtype=np.float32),
        ]
    )
    assert np.mean(_presence_vad(span)) < 0.5  # sanity: the mean is below threshold
    assert np.max(_presence_vad(span)) >= 0.5  # ...but the span contains speech
    assert (
        engine.text.span_has_speech(_presence_vad, span, 0.0, len(span) / 16000) is True
    )


def test_span_has_speech_still_drops_a_word_invented_over_silence():
    # A word invented over pure silence must still be dropped.
    silence = np.zeros(10 * 512, dtype=np.float32)
    assert (
        engine.text.span_has_speech(_presence_vad, silence, 0.0, len(silence) / 16000)
        is False
    )


def test_guard_trailing_keeps_the_real_last_word_after_a_pause():
    # Whisper's final timestamp extends "it" into trailing silence; the genuine word must survive.
    frame = 512
    sr = 16000
    audio = np.zeros(18 * frame, dtype=np.float32)
    audio[: 12 * frame] = 0.5  # so(4) be(4) it-speech(4), then 6 silence frames
    words = [
        SimpleNamespace(word="so", start=0.0, end=4 * frame / sr),
        SimpleNamespace(word="be", start=4 * frame / sr, end=8 * frame / sr),
        SimpleNamespace(word="it", start=8 * frame / sr, end=18 * frame / sr),
    ]
    kept = engine.text.guard_trailing(words, audio, _presence_vad)
    assert [w.word for w in kept] == ["so", "be", "it"]


def test_guard_trailing_still_drops_a_hallucination_over_silence():
    # Keep the real words and drop the closing word invented over silence.
    frame = 512
    sr = 16000
    audio = np.zeros(18 * frame, dtype=np.float32)
    audio[: 8 * frame] = 0.5  # so(4) be(4), then 10 pure-silence frames ("hi")
    words = [
        SimpleNamespace(word="so", start=0.0, end=4 * frame / sr),
        SimpleNamespace(word="be", start=4 * frame / sr, end=8 * frame / sr),
        SimpleNamespace(word="hi", start=8 * frame / sr, end=18 * frame / sr),
    ]
    kept = engine.text.guard_trailing(words, audio, _presence_vad)
    assert [w.word for w in kept] == ["so", "be"]


def _spoken_session(pairs):
    """One segment whose words are the (word, start, end) pairs."""
    return SimpleNamespace(
        text=" ".join(w for w, _s, _e in pairs),
        start=0.0,
        end=max(e for _w, _s, e in pairs),
        words=[SimpleNamespace(word=w, start=s, end=e) for w, s, e in pairs],
    )


def test_mid_stream_hallucination_over_a_pause_is_not_typed(session, capsys):
    # #470: speech, a pause, then more speech — a stock phrase the model
    # invents over the pause (mid-stream, NOT trailing) must never reach the
    # field; the real words around it must survive.
    frame = 512
    audio = np.zeros(36 * frame, dtype=np.float32)
    audio[: 10 * frame] = 0.5  # burst 1 (frames 0-9), pause (10-25), burst 2 (26-35)
    audio[26 * frame :] = 0.5
    seg = _spoken_session(
        [
            ("hello", 0.0, 0.4),  # burst 1 — genuine
            ("thank", 0.55, 0.67),  # pause — invented
            ("you", 0.67, 0.79),  # pause — invented
            ("world", 0.9, 1.12),  # burst 2 — genuine
        ]
    )
    assert session.run(chunks=[audio], decode=lambda *_: iter([seg])) == 0
    assert session.typed == ["hello world"]
    assert capsys.readouterr().err.count("word gate: dropped") == 2


def test_long_trailing_hallucination_run_is_not_typed(session, capsys):
    # #470: speech, then a long pause the model fills with a three-word
    # stock phrase — more than the old two-word tail guard could drop.
    frame = 512
    audio = np.zeros(46 * frame, dtype=np.float32)
    audio[: 24 * frame] = 0.5  # 0.75 s of speech, then silence
    seg = _spoken_session(
        [
            ("so", 0.0, 0.3),  # genuine
            ("be", 0.3, 0.6),  # genuine
            ("thank", 0.78, 0.9),  # invented over the pause
            ("you", 0.9, 1.02),  # invented
            ("now", 1.02, 1.14),  # invented
        ]
    )
    assert session.run(chunks=[audio], decode=lambda *_: iter([seg])) == 0
    assert session.typed == ["so be"]
    assert capsys.readouterr().err.count("word gate: dropped") == 3


# ---- fallback model, commit-gate details and tail recovery ----------------------


def test_cpu_fallback_model_serves_every_later_round(session, monkeypatch):
    # A GPU transcribe failure engages the CPU fallback once; every later
    # round must decode with the fallback model instead of retrying the GPU.
    monkeypatch.setattr(engine.runtime, "TRANSCRIBE_EVERY_S", 1.0)
    gpu_calls = []

    def fail_gpu(*_):
        gpu_calls.append(True)
        raise RuntimeError("GPU unavailable")

    cpu_calls = []

    def cpu_transcribe(audio, **kwargs):
        cpu_calls.append(True)
        return iter([segment("Hello world.", end=0.8)]), None

    monkeypatch.setitem(
        sys.modules,
        "faster_whisper",
        SimpleNamespace(
            WhisperModel=lambda *a, **kw: SimpleNamespace(transcribe=cpu_transcribe)
        ),
    )
    assert (
        session.run(chunks=[np.ones(16000, dtype=np.float32)] * 2, decode=fail_gpu) == 0
    )
    assert session.typed == ["Hello world."]
    assert engine.runtime.RUNTIME["device"] == "cpu"
    assert gpu_calls == [True], "only the failing round may touch the GPU model"
    assert len(cpu_calls) >= 2, (
        "the round after the fallback and the final flush must use it"
    )


def test_repetition_loop_with_an_unloadable_cpu_fallback_stays_on_the_session_model(
    session, monkeypatch
):
    # #870: the tripwire's CPU fallback is a best-effort upgrade, not a
    # precondition. Under strict offline small.en is cached only if the
    # user downloaded it; a cache miss there used to crash the session
    # mid-dictation (the call site was unguarded) and discard the pending
    # audio. The refusal is logged and the session continues: this round's
    # loop is stripped by clean_hallucinations at commit, so the genuine
    # words deliver and the session completes.
    frame = 512
    audio = np.zeros(46 * frame, dtype=np.float32)
    audio[: 24 * frame] = 0.5  # 0.75 s of speech, then silence
    # A degenerate decode: one genuine word, then a locked run — the
    # signature has_repetition_loop trips on (min_run=3), and
    # clean_hallucinations drops the whole run at commit.
    seg = _spoken_session(
        [
            ("hello", 0.0, 0.3),
            ("the", 0.35, 0.47),
            ("the", 0.47, 0.59),
            ("the", 0.59, 0.71),
        ]
    )

    def refuse(*_a, **_kw):
        raise RuntimeError("private-sentinel")

    monkeypatch.setitem(
        sys.modules,
        "faster_whisper",
        SimpleNamespace(WhisperModel=refuse),
    )
    term = []
    monkeypatch.setattr(engine.session_log, "log", term.append)
    assert session.run(chunks=[audio], decode=lambda *_: iter([seg])) == 0
    # The genuine word delivers; the loop never reaches the field.
    assert session.typed == ["hello"]
    assert session.notified == [True]  # delivery completed
    assert session.undelivered == []
    assert session.source_notified == []
    # The refusal is logged — the type name only, never the raw message.
    assert any("cpu fallback refused" in line for line in term)
    assert not any("private-sentinel" in line for line in term)


def test_hyphen_join_and_whitespace_words_commit_as_one_word(session, monkeypatch):
    # "open" + "-source" must join into "open-source" (a hyphen-leading word
    # continues the previous part), and a whitespace-only word is skipped —
    # all inside the same stable reading.
    monkeypatch.setattr(engine.runtime, "TRANSCRIBE_EVERY_S", 1.0)
    words = [
        SimpleNamespace(word="open", start=0.0, end=0.15),
        SimpleNamespace(word="-source", start=0.15, end=0.3),
        SimpleNamespace(word=" ", start=0.3, end=0.45),
    ]

    def decode(audio, kwargs):
        return iter(
            [SimpleNamespace(text="open -source", start=0.0, end=0.45, words=words)]
        )

    assert session.run(decode=decode) == 0
    assert session.typed == ["open-source"]


@pytest.mark.parametrize(
    ("word", "expected"),
    [
        ("World", ["Hello", " world"]),
        (".World", ["Hello", " World"]),
    ],
    ids=["lowercase-continuation", "strip-leading-punctuation"],
)
def test_continuation_fixes_apply_to_mid_sentence_commits(
    session, monkeypatch, word, expected
):
    # Whisper treats every decode as a new sentence: it capitalises the first
    # word and prepends stray punctuation. Mid-sentence, a committed text
    # without terminal punctuation must get the continuation fixed: leading
    # ".!?" stripped, and a capital first word lowercased. A reading that is
    # only punctuation strips to nothing and commits nothing.
    monkeypatch.setattr(engine.runtime, "TRANSCRIBE_EVERY_S", 1.0)
    readings = [
        segment("Hello", end=0.8),
        segment("Hello", end=0.8),
        segment(word, end=0.8),
        segment(word, end=0.8),
    ]
    calls = []

    def decode(audio, kwargs):
        calls.append(True)
        return iter([readings[min(len(calls) - 1, len(readings) - 1)]])

    ones = np.ones(16000, dtype=np.float32)
    zeros = np.zeros(16000, dtype=np.float32)
    # speech (held by the gate) -> pause commits "Hello" -> speech again:
    # the continuation round is where the fixes must apply.
    assert session.run(chunks=[ones, zeros, zeros, ones, zeros], decode=decode) == 0
    assert session.typed == expected


def test_tail_recovery_retranscribes_the_untranscribed_tail(session):
    # The decode stopped before the audio did: with VAD-certified speech in
    # the tail, re-transcribe it primed with what we have and commit the union.
    def decode(audio, kwargs):
        if kwargs.get("initial_prompt"):
            return iter([segment("world", end=0.3)])
        return iter([segment("Hello", end=0.2)])

    assert session.run(decode=decode) == 0
    assert session.typed == ["Hello world"]


def test_tail_transcribe_error_keeps_the_committed_part(session, monkeypatch, capsys):
    # A failing tail re-transcription must not lose what was already decoded:
    # log the error type and commit the part we have.
    def decode(audio, kwargs):
        if kwargs.get("initial_prompt"):
            raise RuntimeError("tail decode failed")
        return iter([segment("Hello", end=0.2)])

    def broken_model(*a, **kw):
        raise OSError("no fallback model")

    monkeypatch.setitem(
        sys.modules, "faster_whisper", SimpleNamespace(WhisperModel=broken_model)
    )
    assert session.run(decode=decode) == 0
    assert session.typed == ["Hello"]
    assert "tail transcribe error: OSError" in capsys.readouterr().err


def test_silent_tail_is_consumed_without_redecoding(session, capsys):
    # VAD-certified silence in the tail: re-decoding it is exactly how whisper
    # hallucinates a closing word over a pause — consume it instead.
    first = np.concatenate(
        [np.ones(8480, dtype=np.float32), np.zeros(16000 - 8480, dtype=np.float32)]
    )
    second = np.zeros(16000, dtype=np.float32)
    third = np.concatenate(
        [np.ones(800, dtype=np.float32), np.zeros(9600 - 800, dtype=np.float32)]
    )

    def decode(audio, kwargs):
        return iter([segment("Hello", end=0.5)])

    assert session.run(chunks=[first, second, third], decode=decode) == 0
    assert session.typed == ["Hello"]
    assert "tail silent" in capsys.readouterr().err


def test_tail_recovery_drops_a_mid_phrase_echo(session, capsys):
    # A primed decode over a near-silent tail can re-emit a middle chunk of
    # the committed text (#474). strip_echo misses it — the echo is not
    # aligned at the prompt tail — so typing it would duplicate words
    # already on screen. The re-echo must be dropped, nothing extra typed.
    def decode(audio, kwargs):
        if kwargs.get("initial_prompt"):
            return iter([segment("beta gamma delta", end=0.36)])
        return iter([segment("alpha beta gamma delta epsilon", end=0.6)])

    ones = np.ones(16000, dtype=np.float32)
    assert session.run(chunks=[ones, ones], decode=decode) == 0
    assert session.typed == ["alpha beta gamma delta epsilon"]
    assert "tail re-echo dropped" in capsys.readouterr().err


def test_tail_recovery_keeps_genuine_words_after_a_dropped_echo(session, capsys):
    # Mixed recovery: the decode re-echoed a committed run and then produced
    # a genuinely new word — only the new word may be typed.
    def decode(audio, kwargs):
        if kwargs.get("initial_prompt"):
            return iter([segment("beta gamma omega", end=0.36)])
        return iter([segment("alpha beta gamma delta epsilon", end=0.6)])

    ones = np.ones(16000, dtype=np.float32)
    assert session.run(chunks=[ones, ones], decode=decode) == 0
    assert session.typed == ["alpha beta gamma delta epsilon omega"]
    err = capsys.readouterr().err
    assert "tail re-echo dropped" in err
    assert "tail recovered: 5 chars" in err


def test_gpu_fallback_reason_names_the_exception_class(session, monkeypatch, capsys):
    # Diagnosability (#474): the fallback log names the exception class —
    # never its message, which could carry user data.
    def fail_gpu(*_):
        raise ValueError("cuda error detail")

    def cpu_transcribe(audio, **kwargs):
        return iter([segment("Hello world.", end=0.8)]), None

    monkeypatch.setitem(
        sys.modules,
        "faster_whisper",
        SimpleNamespace(
            WhisperModel=lambda *a, **kw: SimpleNamespace(transcribe=cpu_transcribe)
        ),
    )
    assert (
        session.run(chunks=[np.ones(16000, dtype=np.float32)] * 2, decode=fail_gpu) == 0
    )
    err = capsys.readouterr().err
    assert "GPU transcribe failed (ValueError)" in err
    assert "cuda error detail" not in err


def test_max_session_time_ends_the_session(session, monkeypatch, capsys):
    # The hard session cap must end the session even while audio keeps
    # arriving, and say why in the log.
    monkeypatch.setattr(engine.runtime, "MAX_SESSION_S", 2.0)
    zeros = np.zeros(16000, dtype=np.float32)
    assert session.run(chunks=[zeros] * 5) == 3
    assert session.typed == []
    assert "max session time reached" in capsys.readouterr().err


def test_realtime_file_playback_is_paced_like_a_live_mic(session, monkeypatch):
    # DICTATE_WAV + DICTATE_REALTIME paces file playback at chunk rate, so
    # the round/commit logic behaves realistically in test mode.
    monkeypatch.setenv("DICTATE_REALTIME", "1")
    slept = []
    monkeypatch.setattr(
        engine.session,
        "time",
        SimpleNamespace(time=lambda: session.clock.now, sleep=slept.append),
    )
    zeros = np.zeros(16000, dtype=np.float32)
    assert session.run(chunks=[zeros], src="synthetic.wav") == 3
    assert slept == [engine.runtime.CHUNK_S]


def test_pending_audio_without_vad_speech_never_reaches_the_model(session, monkeypatch):
    # A chunk can pass the session VAD gate while the decode-side speech
    # threshold (0.5) finds no speech frames at all: silence_bounds returns
    # None and the buffer is dropped without ever being decoded.
    monkeypatch.setattr(engine.runtime, "VAD_THRESHOLD", 0.2)
    monkeypatch.setattr(
        engine.models,
        "get_vad",
        lambda: (
            lambda audio: np.full(np.asarray(audio).size // 512, 0.3, dtype=np.float32)
        ),
    )
    assert session.run() == 3
    assert session.typed == []
    assert session.decoded == []


def test_round_survives_a_failure_that_outlives_the_fallback(
    session, monkeypatch, capsys
):
    # If even the CPU fallback model cannot be built, the round must not kill
    # the session: log the error type, keep the session alive, type nothing.
    def fail(*_):
        raise RuntimeError("GPU unavailable")

    def broken_model(*a, **kw):
        raise OSError("no fallback model")

    monkeypatch.setitem(
        sys.modules, "faster_whisper", SimpleNamespace(WhisperModel=broken_model)
    )
    assert session.run(decode=fail) == 3
    assert session.typed == []
    assert "transcribe error: OSError" in capsys.readouterr().err


def test_transcribe_failure_logs_the_cause_identifier_not_the_message(
    session, monkeypatch, capsys
):
    # #957: the mid-session failure lines carry the cause identifier (the
    # type plus the frame positions, engines.crash_fingerprint) — the
    # 2026-12-28 burst left only the class name, so the cause was
    # undiagnosable from the log. The privacy contract holds: the
    # exception's message content never rides the log line.
    def fail(*_):
        raise RuntimeError("round failure")

    def broken_model(*a, **kw):
        raise RuntimeError("SECRET-TOKEN must not reach the log")

    monkeypatch.setitem(
        sys.modules, "faster_whisper", SimpleNamespace(WhisperModel=broken_model)
    )
    assert session.run(decode=fail) == 3
    err = capsys.readouterr().err
    line = next(m for m in err.splitlines() if "transcribe error:" in m)
    assert "RuntimeError @" in line
    assert "SECRET-TOKEN" not in err


def test_persistent_round_failures_stop_the_session_and_notify_once(
    session, monkeypatch, capsys
):
    # #961: a streak of discarded rounds must not run silent forever —
    # the 2026-12-28 burst ran 19 failed rounds with no signal at all.
    # At the threshold the session answers the go-ahead promise once
    # (product-authored facts only, #784/#378) and stops through the
    # user's own stop flag, so finalisation keeps what was said.
    monkeypatch.setattr(engine.runtime, "TRANSCRIBE_EVERY_S", 1.0)

    def fail(*_):
        raise RuntimeError("SECRET backend detail must not ride the surface")

    def no_fallback(*_a, **_kw):
        # The streak's shape is BOTH paths failing (the burst's): the
        # CPU fallback build fails too, so every round is discarded.
        raise OSError("no fallback model")

    monkeypatch.setattr(engine.models, "_load_model", no_fallback)

    chunks = [np.ones(16000, dtype=np.float32) for _ in range(10)]
    rc = session.run(chunks=chunks, decode=fail)

    assert rc == 3  # nothing typed: the session stopped before committing
    assert session.round_notified == [3]  # exactly once, at the threshold
    assert "SECRET" not in capsys.readouterr().err
    assert engine.runtime.STOPS["flag"] is True  # the user's own stop flag


def test_a_successful_round_resets_the_failure_streak(session, monkeypatch):
    # #961: the counter counts CONSECUTIVE failures — one successful
    # round ends the streak. Pinned with the shape a broken reset would
    # fail: two failures, a success, two more failures — five calls,
    # never three in a row, so the session must run to its end.
    monkeypatch.setattr(engine.runtime, "TRANSCRIBE_EVERY_S", 1.0)
    calls = []

    def flaky(audio, kwargs):
        calls.append(1)
        if len(calls) in (1, 2, 4, 5):
            raise RuntimeError("hiccup")
        return iter([segment()])

    def no_fallback(*_a, **_kw):
        # The failures' shape: no CPU sibling to heal them — every
        # failing round is discarded, and the streak counts those.
        raise OSError("no fallback model")

    monkeypatch.setattr(engine.models, "_load_model", no_fallback)

    chunks = [np.ones(16000, dtype=np.float32) for _ in range(12)]
    rc = session.run(chunks=chunks, decode=flaky)

    assert len(calls) >= 5  # the streak-reset path actually ran
    assert session.round_notified == []
    assert engine.runtime.STOPS["flag"] is False
    assert rc == 0  # the successful rounds committed text


def test_onset_head_logs_the_trim_decision():
    # The head-trim log is the first-word-drop diagnostic: it must report the
    # decision inputs (first VAD frame, floor, threshold, onset, kept lead-in)
    # and the lead-in RMS profile — and say "pre none" when there is no
    # pre-speech region.
    arr, probs = _frames([(20, 0.0, 0.0), (10, 0.01, 0.3), (10, 0.05, 0.9)])
    lines = []
    head = engine.session._onset_head(arr, probs, log=lines.append)
    assert head < 30 * 512  # same decision as the unlogged call
    assert len(lines) == 2
    assert "first=frame 30" in lines[0]
    assert "floor=" in lines[0] and "thr=" in lines[0]
    assert "onset=frame" in lines[0] and "lead_in=" in lines[0]
    assert "capped=False" in lines[0]
    assert "pre max=" in lines[1] and "lead-in rms[" in lines[1]

    speech_only = _frames([(10, 0.05, 0.9)])
    lines2 = []
    engine.session._onset_head(speech_only[0], speech_only[1], log=lines2.append)
    assert "pre none" in lines2[1]


@pytest.mark.parametrize("failure", [RuntimeError, ValueError, OSError])
def test_startup_sanitises_backend_failures_before_capture(
    monkeypatch, capsys, failure
):
    monkeypatch.setattr(engine.runtime, "CFG", {"strict_offline": False})
    monkeypatch.setattr(engine.runtime, "RUNTIME", {})
    monkeypatch.setattr(engine.signal, "signal", lambda *args: None)
    monkeypatch.setattr(engine.models, "_preload_nvidia", lambda: None)

    def broken():
        raise failure("PRIVATE")

    monkeypatch.setattr(engine.models, "build_model", broken)
    monkeypatch.setattr(
        engine.audio, "AudioReader", lambda: pytest.fail("capture opened")
    )
    assert engine.main() == 2
    error = capsys.readouterr().err
    assert "PRIVATE" not in error
    assert failure.__name__ in error


def test_warmup_failure_is_logged_never_swallowed(session, monkeypatch):
    # A warmup decode failure must not vanish silently (#553): the session
    # still runs — dictation is never lost to the warmup — but the failure
    # rides the system log as the exception type plus the classified cause.
    from type_as_you_speak import engines, system

    lines = []
    monkeypatch.setattr(system, "_log_line", lines.append)

    def boom(model):
        raise RuntimeError("Library libcublas.so.12 is not found or cannot be loaded")

    monkeypatch.setattr(engines._PROVIDERS["whisper"], "warmup", boom)
    assert session.run() == 0
    assert session.typed == ["Hello world."]
    assert any(
        "warmup failed (RuntimeError: GPU runtime library missing or unloadable)"
        in line
        for line in lines
    )


def test_vad_warm_loop_passes_frame_aligned_input(session, monkeypatch):
    # The warm VAD loop must feed Silero frame multiples (#645): the VAD
    # scores in 512-sample frames and asserts a frame-multiple input, and
    # runtime.SR (16000) is not one (16000 % 512 = 128). An unpadded warm
    # array raised on every session — VAD never warmed (the first real
    # chunk paid the onset cost, #116) and a failure-looking line logged
    # each time. The real scoring paths (_speech_prob/_silence_bounds)
    # already pad; the warm loop must too.
    from type_as_you_speak import system

    lengths = []

    def strict_vad(audio):
        lengths.append(len(audio))
        assert len(audio) % 512 == 0  # Silero's frame-multiple contract
        blocks = np.asarray(audio).reshape(-1, 512)
        return (np.max(np.abs(blocks), axis=1) > 0).astype(np.float32)

    monkeypatch.setattr(engine.models, "get_vad", lambda: strict_vad)
    lines = []
    monkeypatch.setattr(system, "_log_line", lines.append)

    assert session.run() == 0
    assert session.typed == ["Hello world."]
    # The warm loop runs before the session loop: the first three calls
    # are the warm ones.
    warm = lengths[:3]
    assert len(warm) == 3
    assert all(n % 512 == 0 for n in warm)
    assert not any("warmup failed" in line for line in lines)


def test_whisper_reordering_never_commits_a_contradictory_prefix(session, monkeypatch):
    monkeypatch.setattr(engine.runtime, "TRANSCRIBE_EVERY_S", 0.5)
    monkeypatch.setattr(engine.runtime, "COMMIT_LAG_S", 0.1)
    readings = iter(
        [
            segment("one two", end=0.8),
            segment("two one one", end=1.5),
            segment("one two three", end=2),
        ]
    )
    assert (
        session.run(
            chunks=[np.ones(16000, dtype=np.float32)] * 2,
            decode=lambda *_: iter([next(readings)]),
        )
        == 0
    )
    assert session.typed == ["one two three"]


@pytest.mark.parametrize("prompt_echo", [False, True])
def test_whisper_partial_cut_preserves_onset_of_next_word(
    session, monkeypatch, prompt_echo
):
    """The next word starts 60 ms before Whisper's estimated end of the stable prefix."""
    monkeypatch.setattr(engine.runtime, "TRANSCRIBE_EVERY_S", 0.5)
    monkeypatch.setattr(engine.runtime, "COMMIT_LAG_S", 1.0)
    speech = np.ones(32000, dtype=np.float32)
    speech[15040:15360] = 0.25
    windows = []

    def decode(audio, kwargs):
        windows.append(len(audio))
        if not kwargs.get("initial_prompt"):
            return iter([segment("we may", end=min(2.0, len(audio) / 16000))])
        echo = "we " if prompt_echo else ""
        first = "may " if np.any(audio == 0.25) else ""
        return iter(
            [segment(echo + first + "use what we know", end=len(audio) / 16000)]
        )

    assert session.run(chunks=np.split(speech, 2), decode=decode) == 0
    # Keep the stable prefix, the short onset and the genuine second occurrence.
    assert session.typed == ["we", " may use what we know"]
    assert windows == [16000, 32000, 17600]


def test_whisper_complete_commit_does_not_replay_its_tail(session, monkeypatch):
    monkeypatch.setattr(engine.runtime, "TRANSCRIBE_EVERY_S", 0.5)
    monkeypatch.setattr(engine.runtime, "COMMIT_LAG_S", 0.2)
    speech = np.ones(32000, dtype=np.float32)
    speech[12000:12800] = 0.25

    def decode(audio, kwargs):
        if not kwargs.get("initial_prompt"):
            return iter([segment("ready", end=0.8)])
        tail = "extra" if np.any(audio == 0.25) else "next"
        return iter([segment(tail, end=len(audio) / 16000)])

    assert session.run(chunks=np.split(speech, 2), decode=decode) == 0
    assert session.typed == ["ready", " next"]


def test_partial_prompt_echo_keeps_the_unconfirmed_onset(session, monkeypatch):
    monkeypatch.setattr(engine.runtime, "TRANSCRIBE_EVERY_S", 0.5)
    monkeypatch.setattr(engine.runtime, "COMMIT_LAG_S", 1.0)
    speech = np.ones(64000, dtype=np.float32)
    speech[15040:15360] = 0.25
    readings = iter(
        [
            segment("we may", end=1.0),
            segment("we may", end=2.0),  # Only "we" crosses the lag.
            segment("we may", end=0.4),
            segment("we might", end=0.4),  # Only the echo is stable.
        ]
    )

    def decode(audio, kwargs):
        reading = next(readings, None)
        if reading is not None:
            return iter([reading])
        first = "may " if np.any(audio == 0.25) else ""
        return iter([segment(first + "try again", end=len(audio) / 16000)])

    assert session.run(chunks=np.split(speech, 4), decode=decode) == 0
    assert session.typed == ["we", " may try again"]


# ---- honest delivery reporting and startup warnings (#418) ----------------------


def test_copied_fallback_commits_as_copied_not_typed(session, monkeypatch, capsys):
    # When ydotool fails and the clipboard fallback succeeds, the session
    # must report "copied" — never "typed" — and still exit 0: clipboard
    # delivery is legitimate, the summary just has to say which it was.
    monkeypatch.setattr(engine.typing, "make_type", lambda: lambda t: "copied")
    assert session.run() == 0
    err = capsys.readouterr().err
    assert "copied (+12 chars)" in err
    assert "typed (+12 chars)" not in err
    assert "typed_any=False copied_any=True" in err


def test_copied_session_hands_the_clipboard_to_the_restore_helper(session, monkeypatch):
    # #429: a session that delivered via the clipboard fallback must end
    # with the handoff — the detached helper restores the previous
    # clipboard after the session process exits. Copy-on-end stays off so
    # the handoff is the surface under test; its interaction with the
    # end-of-session copy is pinned by
    # test_copy_on_end_delivery_cancels_the_restore (#920).
    monkeypatch.setattr(engine.runtime, "COPY_ON_END", False)
    monkeypatch.setattr(engine.typing, "make_type", lambda: lambda t: "copied")
    scheduled = []
    monkeypatch.setattr(
        engine.typing, "schedule_clipboard_restore", lambda: scheduled.append(True)
    )
    assert session.run() == 0
    assert scheduled == [True]


def test_typed_session_never_schedules_a_clipboard_restore(session, monkeypatch):
    # The keystroke path never touches the clipboard, so there is nothing
    # to preserve or restore (#429).
    scheduled = []
    monkeypatch.setattr(
        engine.typing, "schedule_clipboard_restore", lambda: scheduled.append(True)
    )
    assert session.run() == 0
    assert scheduled == []


def test_copy_on_end_copies_the_final_transcript(session, monkeypatch):
    # #920: opted in, the final transcript is copied to the clipboard at
    # session end — the text stays there.
    monkeypatch.setattr(engine.runtime, "COPY_ON_END", True)
    copied = []
    monkeypatch.setattr(
        engine.typing, "copy_for_end", lambda t: copied.append(t) or True
    )
    assert session.run() == 0
    assert len(copied) == 1
    assert copied[0].strip()  # the final committed text, not empty


def test_copy_on_end_off_never_copies(session, monkeypatch):
    # Opted out (#1030 — the default is ON): nothing is copied
    # automatically; the clipboard keeps whatever the user had.
    monkeypatch.setattr(engine.runtime, "COPY_ON_END", False)
    copied = []
    monkeypatch.setattr(
        engine.typing, "copy_for_end", lambda t: copied.append(t) or True
    )
    assert session.run() == 0
    assert copied == []


def test_copy_on_end_delivery_cancels_the_restore(session, monkeypatch):
    # #429 x #920: when the copy-on-end copy delivered, the clipboard is
    # meant to hold the dictation text — the restore helper must not undo
    # it, even though the fallback copied mid-session.
    monkeypatch.setattr(engine.typing, "make_type", lambda: lambda t: "copied")
    monkeypatch.setattr(engine.runtime, "COPY_ON_END", True)
    monkeypatch.setattr(engine.typing, "copy_for_end", lambda t: True)
    scheduled = []
    monkeypatch.setattr(
        engine.typing, "schedule_clipboard_restore", lambda: scheduled.append(True)
    )
    assert session.run() == 0
    assert scheduled == []


def test_copy_on_end_off_names_the_switch_at_session_end(monkeypatch):
    # #1030: at the moment of loss — the session ended and the text did
    # not reach the clipboard — the notification names the one switch
    # that answers the expectation ("it is not automatically added to
    # the copy buffer"). The on-default case's body is unchanged: the
    # text is on the clipboard anyway.
    import subprocess

    from type_as_you_speak import runtime, system, typing

    # The fallback's global rides module state: a copied-session test
    # earlier in the file sets it through the real code path, and this
    # test asserts the body — pin the precondition (the session fixture's
    # own philosophy: the suite must not depend on what ran before it).
    monkeypatch.setattr(typing, "_clip_last", None)
    monkeypatch.delenv("DICTATE_DRY_RUN", raising=False)
    monkeypatch.setattr(system.shutil, "which", lambda name: f"/usr/bin/{name}")
    calls = []
    monkeypatch.setattr(
        subprocess, "run", lambda cmd, **kw: calls.append(cmd) or SimpleNamespace()
    )

    monkeypatch.setattr(runtime, "COPY_ON_END", False)
    typing.notify_done()
    body = calls[0][6]
    assert "Copy the final text to the clipboard when dictation ends" in body, (
        "the loss moment does not name the switch — #1030"
    )
    assert "Typing/Stability" in body, "the notification does not say where"

    monkeypatch.setattr(runtime, "COPY_ON_END", True)
    typing.notify_done()
    assert calls[1][6] == "Dictation finished."


def test_warn_output_tools_names_both_missing_tools(monkeypatch):
    # A session with neither ydotool nor pactl must say so at startup: the
    # degradation is visible, not silent. Each line names the tool and
    # points at `tays setup`, whose install hints match the packages the
    # tools actually ship in.
    monkeypatch.delenv("DICTATE_DRY_RUN", raising=False)
    logs = []
    monkeypatch.setattr(engine.session_log, "log", logs.append)
    monkeypatch.setattr(engine.session.shutil, "which", lambda name: None)
    engine.session._warn_output_tools()
    assert len(logs) == 2
    assert any("ydotool" in line and "tays setup" in line for line in logs)
    assert any("pactl" in line and "tays setup" in line for line in logs)


def test_warn_output_tools_is_silent_when_both_tools_exist(monkeypatch):
    monkeypatch.delenv("DICTATE_DRY_RUN", raising=False)
    logs = []
    monkeypatch.setattr(engine.session_log, "log", logs.append)
    monkeypatch.setattr(engine.session.shutil, "which", lambda name: f"/usr/bin/{name}")
    engine.session._warn_output_tools()
    assert logs == []


def test_warn_output_tools_stays_silent_in_dry_run(monkeypatch):
    # Dry run neither types nor ducks, so missing output tools are not a
    # degradation worth reporting.
    monkeypatch.setenv("DICTATE_DRY_RUN", "1")
    logs = []
    monkeypatch.setattr(engine.session_log, "log", logs.append)
    monkeypatch.setattr(engine.session.shutil, "which", lambda name: None)
    engine.session._warn_output_tools()
    assert logs == []


# ---- tier-1 cleanup hook in commit() (#454) -------------------------------------


def _enable_cleanup(monkeypatch, fillers=None, rules=None):
    monkeypatch.setattr(engine.runtime, "CLEANUP_TEXT", True)
    monkeypatch.setattr(
        engine.runtime,
        "CLEANUP_FILLERS",
        ["um", "uh", "erm"] if fillers is None else fillers,
    )
    monkeypatch.setattr(engine.runtime, "CLEANUP_RULES", [] if rules is None else rules)


def test_cleanup_off_types_text_as_spoken(session):
    # The fixture pins CLEANUP_TEXT=False: the developer's config must not
    # decide whether the suite passes. (end=2.5s: realistic word pacing —
    # trim_fast_tail drops stamps under 0.1s/word before commit ever sees
    # them, and an 8-word segment needs the room.)
    session.run(
        decode=lambda *_: iter([segment("I want to go um to the store", end=2.5)])
    )
    assert session.typed == ["I want to go um to the store"]


def test_cleanup_on_drops_fillers_before_typing(session, monkeypatch):
    _enable_cleanup(monkeypatch)
    session.run(
        decode=lambda *_: iter([segment("I want to go um to the store", end=2.5)])
    )
    assert session.typed == ["I want to go to the store"]


def test_cleanup_resolves_self_correction_before_typing(session, monkeypatch):
    _enable_cleanup(monkeypatch)
    session.run(
        decode=lambda *_: iter([segment("the red one — I mean the blue one", end=2.5)])
    )
    assert session.typed == ["the blue one"]


def test_cleanup_emptied_segment_advances_the_audio(session, monkeypatch):
    # commit() returning False means "typing failed — keep the audio and
    # retry": a cleanup-emptied segment must NOT take that path, or the same
    # chunk would be re-read forever. The contract: audio advances, nothing
    # typed (exit 3 = "nothing typed", the same as a silent session).
    _enable_cleanup(monkeypatch)
    assert session.run(decode=lambda *_: iter([segment("Um.", end=2.5)])) == 3
    assert session.typed == []
    # The chunk was decoded exactly once — no retry loop.
    assert len(session.decoded) == 1


# ---- substitutions (#457) -------------------------------------------------------


def test_replacements_apply_to_typed_text(session, monkeypatch):
    monkeypatch.setattr(
        engine.runtime, "REPLACEMENTS", [("js", "JavaScript"), ("node js", "Node.js")]
    )
    session.run(
        decode=lambda *_: iter([segment("use js for the node js app", end=2.5)])
    )
    assert session.typed == ["use JavaScript for the Node.js app"]


def test_replacements_run_after_cleanup(session, monkeypatch):
    # The recorded pipeline order: guards -> cleanup -> replacements ->
    # commit. The fillers go first; the substitution then acts on the
    # cleaned text ("js" survives cleanup, "um" does not).
    _enable_cleanup(monkeypatch)
    monkeypatch.setattr(engine.runtime, "REPLACEMENTS", [("js", "JavaScript")])
    session.run(decode=lambda *_: iter([segment("use um js", end=2.5)]))
    assert session.typed == ["use JavaScript"]


def test_replacements_emptied_segment_advances_the_audio(session, monkeypatch):
    # Same contract as a cleanup wipe: a removal-only table that empties the
    # segment advances the audio (commit returns True, no retry loop) and
    # types nothing — exit 3, like a silent session.
    monkeypatch.setattr(engine.runtime, "REPLACEMENTS", [("hm", "")])
    assert session.run(decode=lambda *_: iter([segment("hm", end=2.5)])) == 3
    assert session.typed == []
    assert len(session.decoded) == 1


# ---- voice commands (#430): whole-utterance matching ---------------------------


def _enable_voice_commands(monkeypatch, entries=()):
    """Pin the feature on with a table built from `entries` on top of the
    built-ins — the production shape, minus the developer's config file."""
    from type_as_you_speak import commands

    monkeypatch.setattr(engine.runtime, "VOICE_COMMANDS", True)
    monkeypatch.setattr(
        engine.runtime, "VOICE_COMMAND_TABLE", commands.build_table(entries)
    )


def _record_key_events(monkeypatch, fail=False):
    """Replace the injection backend's key-event path with a recorder."""
    sent = []

    def send(combos):
        sent.append(list(combos))
        return not fail

    monkeypatch.setattr(engine.typing, "send_key_events", send)
    return sent


def test_voice_command_sends_key_events_not_text(session, monkeypatch):
    # "paste" as a whole utterance is Ctrl+V through the injection backend —
    # never the word "paste" typed into the field. Exit 3 = nothing TYPED
    # (the exit code stays text-centric); the log carries the fact — counts,
    # never the phrase (pinned below).
    _enable_voice_commands(monkeypatch)
    sent = _record_key_events(monkeypatch)
    assert session.run(decode=lambda *_: iter([segment("paste", end=0.8)])) == 3
    assert sent == [[(29, 47)]]  # ctrl pressed, v pressed+released, ctrl released
    assert session.typed == []


def test_voice_command_log_carries_counts_never_the_phrase(session, monkeypatch):
    _enable_voice_commands(monkeypatch)
    _record_key_events(monkeypatch)
    logs = []
    monkeypatch.setattr(engine.session_log, "log", logs.append)
    session.run(decode=lambda *_: iter([segment("select all", end=0.8)]))
    command_lines = [line for line in logs if line.startswith("voice command")]
    assert len(command_lines) == 1
    assert "select all" not in command_lines[0]
    assert "key events" in command_lines[0]


def test_voice_command_embedded_phrase_stays_dictation(session, monkeypatch):
    # Whole-utterance matching: a command phrase INSIDE a sentence is
    # dictation, never a command ("I said delete that file" must not fire).
    _enable_voice_commands(monkeypatch)
    sent = _record_key_events(monkeypatch)
    session.run(decode=lambda *_: iter([segment("I said delete that file", end=1.6)]))
    assert sent == []
    assert session.typed == ["I said delete that file"]


def test_voice_command_runs_after_cleanup(session, monkeypatch):
    # The recorded pipeline order: guards -> cleanup -> replacements ->
    # voice commands -> injection. The filler goes first; the cleaned
    # utterance then matches the command.
    _enable_cleanup(monkeypatch)
    _enable_voice_commands(monkeypatch)
    sent = _record_key_events(monkeypatch)
    session.run(decode=lambda *_: iter([segment("um paste", end=1.6)]))
    assert sent == [[(29, 47)]]
    assert session.typed == []


def test_voice_command_off_types_everything(session, monkeypatch):
    # The toggle off: the phrase is typed as ordinary dictation.
    sent = _record_key_events(monkeypatch)
    session.run(decode=lambda *_: iter([segment("paste", end=0.8)]))
    assert sent == []
    assert session.typed == ["paste"]


def test_voice_command_user_entry_overrides_built_in(session, monkeypatch):
    # The user's table wins on the normalised phrase: "paste" is no longer
    # the built-in Ctrl+V.
    _enable_voice_commands(monkeypatch, entries=[("Paste", "ctrl+shift+v")])
    sent = _record_key_events(monkeypatch)
    session.run(decode=lambda *_: iter([segment("PASTE", end=0.8)]))
    assert sent == [[(29, 42, 47)]]  # ctrl+shift+v


def test_voice_command_injection_failure_keeps_the_audio(session, monkeypatch):
    # A failed key-event injection follows the failed-type contract: the
    # audio is kept for the retry, and the phrase is NEVER typed as text as
    # a fallback. The fake model emits the segment once, so the retry finds
    # nothing new; what matters is that nothing was typed and no second
    # decode consumed the segment as dictation.
    _enable_voice_commands(monkeypatch)
    _record_key_events(monkeypatch, fail=True)
    session.run(decode=lambda *_: iter([segment("paste", end=0.8)]))
    assert session.typed == []


def test_voice_command_commits_no_text(session, monkeypatch, tmp_path):
    # A command segment commits nothing: the capture panel never sees the
    # phrase (transcript.json is written on commits only), the committed
    # text stays empty — and the decode prompt, built from committed words,
    # never carries a command phrase to the model. The privacy suite pins
    # the prompt invariant end-to-end; here the shape is the contract.
    _enable_voice_commands(monkeypatch)
    _record_key_events(monkeypatch)
    session.run(decode=lambda *_: iter([segment("paste", end=0.8)]))
    assert session.typed == []
    assert not (tmp_path / "type-as-you-speak" / "transcript.json").exists()


# ---- user text hook (#456): rewrite before injection -------------------------------


def _enable_text_hook(monkeypatch, rewrite):
    """Pin the hook on: a configured path (never spawned here — the rewrite
    itself is faked) plus the fake. The slot contract under test is the
    wiring, not the spawn: texthook's own suite pins that."""
    monkeypatch.setattr(engine.runtime, "TEXT_HOOK", "/synthetic/rewrite.sh")
    monkeypatch.setattr(engine.session.texthook, "rewrite", rewrite)


def test_text_hook_rewrites_before_typing(session, monkeypatch):
    # The slot: the hook acts on the committed segment immediately before
    # injection — what is typed is the hook's reply, not the raw words.
    _enable_text_hook(monkeypatch, lambda t: f"<{t}>")
    session.run(decode=lambda *_: iter([segment("Hello world.", end=0.8)]))
    assert session.typed == ["<Hello world.>"]


def test_text_hook_receives_post_cleanup_text(session, monkeypatch):
    # The recorded pipeline order: guards -> cleanup -> replacements ->
    # voice commands -> hook -> commit. The hook sees the FINAL dictation
    # text: fillers dropped, substitutions applied.
    _enable_cleanup(monkeypatch)
    monkeypatch.setattr(engine.runtime, "REPLACEMENTS", [("js", "JavaScript")])
    seen = []

    def rewrite(t):
        seen.append(t)
        return t.upper()

    _enable_text_hook(monkeypatch, rewrite)
    session.run(decode=lambda *_: iter([segment("use um js", end=2.5)]))
    assert seen == ["use JavaScript"]
    assert session.typed == ["USE JAVASCRIPT"]


def test_voice_command_never_reaches_the_hook(session, monkeypatch):
    # A command-matched utterance commits no text and is not dictation:
    # the whole utterance goes out as key events, and the hook never sees
    # the phrase.
    _enable_voice_commands(monkeypatch)
    _record_key_events(monkeypatch)
    seen = []
    _enable_text_hook(monkeypatch, lambda t: seen.append(t) or t)
    session.run(decode=lambda *_: iter([segment("paste", end=0.8)]))
    assert seen == []
    assert session.typed == []


def test_text_hook_off_leaves_the_text_untouched(session, monkeypatch):
    # The fixture pins TEXT_HOOK="" — off means the text goes out exactly
    # as recognised, and no hook module call happens at all.
    def explode(t):
        raise AssertionError("the hook must not run when it is off")

    monkeypatch.setattr(engine.session.texthook, "rewrite", explode)
    session.run(decode=lambda *_: iter([segment("Hello world.", end=0.8)]))
    assert session.typed == ["Hello world."]


# ---- cancel (#458): abort and discard, never inject --------------------------------


def test_cancel_discards_pending_audio_and_types_nothing(
    session, tmp_path, monkeypatch
):
    # Cancel mid-flight: the loop breaks, the final commit is skipped, nothing
    # is typed and no completion notification goes out. Exit 3 = session
    # ended, nothing delivered (the stop twin still flushes — issue #458).
    logs = []
    monkeypatch.setattr(engine.session_log, "log", logs.append)
    assert session.run(cancel=1) == 3
    assert session.typed == []
    assert session.notified == []
    assert not (tmp_path / "type-as-you-speak" / "window.request").exists()
    assert not (tmp_path / "type-as-you-speak" / "transcript.json").exists()
    # Fact-only discard line — counts, never content.
    cancel_lines = [line for line in logs if line.startswith("cancel:")]
    assert len(cancel_lines) == 1
    assert "Hello" not in cancel_lines[0]


def test_cancel_during_decode_injects_nothing(session, monkeypatch):
    # The race the commit guard exists for: cancel lands while the session is
    # still processing a chunk, and the round that follows decodes and reaches
    # commit() after the signal. It must inject nothing — not just skip the
    # final flush. (Without the guard this types "Hello world." — the session
    # still exits 3, so the typed-list assertion is what catches it.)
    monkeypatch.setattr(engine.runtime, "TRANSCRIBE_EVERY_S", 0.5)
    assert session.run(chunks=[np.ones(16000, dtype=np.float32)] * 2, cancel=2) == 3
    assert session.typed == []


def test_cancel_keeps_the_typed_record_in_type_as_you_speak_mode(
    session, tmp_path, monkeypatch
):
    # One round commits "Hello world." — typed into the document, which
    # cancel cannot un-type — then cancel lands: nothing further is injected
    # and transcript.json keeps the record of what was typed (the same
    # contract system._remove_pid keeps for the Monitor).
    monkeypatch.setattr(engine.runtime, "TRANSCRIBE_EVERY_S", 0.5)
    chunks = [np.ones(16000, dtype=np.float32)] * 3
    assert session.run(chunks=chunks, cancel=3) == 3
    assert session.typed == ["Hello world."]
    transcript = json.loads(
        (tmp_path / "type-as-you-speak" / "transcript.json").read_text()
    )
    assert transcript["text"] == "Hello world."


def test_cancel_during_the_final_round_discards_too(session, tmp_path, monkeypatch):
    # The narrow stop→cancel race (#458 review): the loop ends (audio source
    # exhausted) while cancel has NOT landed yet, and SIGUSR1 arrives during
    # the final decode. The commit guard refuses the final injection and the
    # re-check after the final round discards the pending audio (exit 3).
    #
    # Deterministic choreography on the fixture clock (cadence 0.5, +1/read,
    # COMMIT_LAG_S 1.2): decode 1 is the first round — no previous reading to
    # confirm against, so nothing commits; decode 2's limit is 0.8s (2.0s
    # buffered − 1.2 lag) and the words end at 0.8 and match the first
    # reading, so "Hello world." is typed; the source then ends, so decode 3
    # is the final round (lag 0.0) — the only decode left, and the one
    # cancel lands in. Its uncovered tail (0.4s) stays under the 0.7s
    # tail-recovery threshold, so no fourth decode competes.
    monkeypatch.setattr(engine.runtime, "TRANSCRIBE_EVERY_S", 0.5)
    logs = []
    monkeypatch.setattr(engine.session_log, "log", logs.append)
    decodes = []

    def decode(audio, kwargs):
        decodes.append(1)
        if len(decodes) == 3:
            # The final round's decode is in flight: cancel lands here.
            engine._on_signal(signal.SIGUSR1, None)
        return iter([segment()])

    chunks = [np.ones(16000, dtype=np.float32)] * 2
    assert session.run(chunks=chunks, decode=decode) == 3
    assert len(decodes) == 3  # two commit rounds, then the final (cancelled)
    # Cancel cannot un-type what decode 2 already delivered; the final round
    # injected nothing and cancel outranks the normal completion (exit 3).
    assert session.typed == ["Hello world."]
    cancel_lines = [line for line in logs if line.startswith("cancel:")]
    assert len(cancel_lines) == 1
    assert "Hello" not in cancel_lines[0]  # fact-only: counts, never content


# ---- transcript history hook (#409) ------------------------------------------


def _history_file(tmp_path):
    return tmp_path / "data" / "type-as-you-speak" / "history.db"


def test_history_off_by_default_records_nothing(session, monkeypatch, tmp_path):
    # Opt-in (#409): with the feature off the session must never touch the
    # data directory — whatever happens there belongs to the developer.
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    assert session.run() == 0
    assert not _history_file(tmp_path).exists()


def test_history_on_records_the_final_committed_text(session, monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setattr(engine.runtime, "TRANSCRIPT_HISTORY", True)
    assert session.run() == 0
    from type_as_you_speak import history

    entries = history.entries()
    # The store's whole contract: the session's final text, timestamped.
    assert [e["text"] for e in entries] == ["Hello world."]
    assert set(entries[0]) == {"ts", "text"}


def test_history_skips_a_cancelled_session(session, monkeypatch, tmp_path):
    # Cancel (#458) discards the session's final text — the history must not
    # keep what the user explicitly threw away.
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setattr(engine.runtime, "TRANSCRIPT_HISTORY", True)
    assert session.run(cancel=1) == 3
    assert not _history_file(tmp_path).exists()


# ---- speech readback stash (#441) ------------------------------------------------


def _enable_readback(monkeypatch):
    """Opt the session in to the readback stash and keep it clean. The
    session only STASHES — cmd_start fires after the duck is restored
    (pinned in tests/core/test_readback.py)."""
    from type_as_you_speak import readback

    readback._pending = None
    monkeypatch.setattr(engine.runtime, "SPEECH_READBACK", True)
    return readback


def test_delivered_session_stashes_the_last_segment_for_readback(session, monkeypatch):
    # #441: the opt-in readback confirms the LAST delivered utterance — the
    # session stashes it at delivery time; cmd_start fires it after the duck.
    readback = _enable_readback(monkeypatch)
    assert session.run() == 0
    assert readback._pending == "Hello world."


def test_readback_stash_tracks_the_last_delivered_segment(session, monkeypatch):
    # Two committed segments: the stash holds the LAST one, not the whole
    # transcript — a confirmation, not a monologue (#441 design point 2).
    # The commit rhythm mirrors the finalise-pass test above: one reading
    # per round, two chunks, the last reading committed by the final round.
    readback = _enable_readback(monkeypatch)
    monkeypatch.setattr(engine.runtime, "TRANSCRIBE_EVERY_S", 0.5)
    monkeypatch.setattr(engine.runtime, "COMMIT_LAG_S", 0.1)
    readings = iter(
        [
            segment("first part", end=0.8),
            segment("first part", end=0.9),
            segment("second part", end=1.3),
        ]
    )
    assert (
        session.run(
            chunks=[np.ones(16000, dtype=np.float32)] * 2,
            decode=lambda *_: iter([next(readings)]),
        )
        == 0
    )
    # The second commit carries the usual join space; the stash holds the
    # segment WITHOUT it — the readback speaks the words, not the glue.
    assert session.typed == ["first part", " second part"]
    assert readback._pending == "second part"


def test_copied_delivery_stashes_for_readback(session, monkeypatch):
    # Clipboard delivery is legitimate delivery — it gets the same
    # confirmation as typing (#441).
    readback = _enable_readback(monkeypatch)
    monkeypatch.setattr(engine.typing, "make_type", lambda: lambda t: "copied")
    assert session.run() == 0
    assert readback._pending == "Hello world."


def test_cancelled_session_never_stashes_readback(session, monkeypatch):
    # Cancel (#458) discards the session — there is nothing to confirm.
    readback = _enable_readback(monkeypatch)
    assert session.run(cancel=1) == 3
    assert readback._pending is None


def test_voice_command_session_never_stashes_readback(session, monkeypatch):
    # A voice command delivers key events — no text was committed, so
    # there is nothing to read back (#441).
    _enable_voice_commands(monkeypatch)
    _record_key_events(monkeypatch)
    readback = _enable_readback(monkeypatch)
    assert session.run(decode=lambda *_: iter([segment("paste", end=0.8)])) == 3
    assert readback._pending is None


def test_cleanup_wipe_never_stashes_readback(session, monkeypatch):
    # Cleanup dropped the whole segment: nothing was delivered, nothing
    # speaks (#441).
    _enable_cleanup(monkeypatch)
    readback = _enable_readback(monkeypatch)
    assert session.run(decode=lambda *_: iter([segment("Um.", end=2.5)])) == 3
    assert readback._pending is None


def test_replacement_wipe_never_stashes_readback(session, monkeypatch):
    # A removals-only table drops the whole segment: same contract.
    readback = _enable_readback(monkeypatch)
    monkeypatch.setattr(engine.runtime, "REPLACEMENTS", [("hm", "")])
    assert session.run(decode=lambda *_: iter([segment("hm", end=2.5)])) == 3
    assert readback._pending is None


def test_round_policy_constants_have_one_owner():
    # #800: the three round functions copy-pasted the first-round hold and
    # unnamed literals (the 512-sample VAD frame grid, the 0.4 s decoder
    # pad, the 80-sample drop slack, the 1.0 s first-speech window). The
    # hold is one implementation; the constants are named in their owners
    # (runtime/text) — the bare literals must not return to session.py.
    import ast
    import re
    from pathlib import Path

    from type_as_you_speak import session as session_mod
    from type_as_you_speak import text

    src = Path(session_mod.__file__).read_text(encoding="utf-8")
    holds = re.findall(
        r"last_speech is not None\s+and\s+now - stream\.last_speech <", src
    )
    assert len(holds) == 1, "the first-round hold has exactly one implementation"
    offenders = []
    for node in ast.walk(ast.parse(src)):
        if not isinstance(node, ast.Constant) or isinstance(node.value, bool):
            continue
        value = node.value
        if isinstance(value, int) and value in (512, 80):
            offenders.append(f"session.py:{node.lineno}: {value}")
        elif isinstance(value, float) and value == 0.4:
            offenders.append(f"session.py:{node.lineno}: {value}")
    assert not offenders, (
        "round policy constants belong to their owners "
        f"(runtime.VAD_FRAME / DROP_SLACK_SAMPLES / DECODER_PAD_S): {offenders}"
    )
    # The pad-to-frame idiom exists once (text.pad_to_vad_frames).
    tsrc = Path(text.__file__).read_text(encoding="utf-8")
    assert tsrc.count("np.concatenate") == 1, (
        "the pad-to-frame idiom lives in pad_to_vad_frames only"
    )


def test_run_session_carries_no_dead_clock_parameter():
    # #807: the t0 clock was threaded through engine and session but never
    # read — it implied a timing contract that doesn't exist (the session
    # clock is run_session's own time.time()). The signature stays honest.
    import inspect

    from type_as_you_speak import session

    assert list(inspect.signature(session.run_session).parameters) == [
        "reader",
        "prepared",
    ]


# ---- the streaming loop (#700): chunk accounting -----------------------------


def test_stream_loop_counts_the_eof_tail_honestly(session):
    """#871: the loop credited every chunk a full runtime.CHUNK_S, so the
    EOF-tail partial buffer (audio.py can deliver fewer than CHUNK_BYTES
    samples when the source ends mid-chunk, #795) over-counted the pending
    duration — up to a whole chunk of phantom audio feeding the round
    gates. The honest duration is what the retention paths already compute
    (keep.size / runtime.SR); full chunks are bit-identical either way."""
    rt = engine.runtime
    stream = engine.session._Stream()
    # _prepare_session normally sets this before the loop runs; this test
    # enters the loop directly.
    rt.RUNTIME["state"] = "ready"
    full = int(rt.CHUNK_S * rt.SR)  # the fixture pins CHUNK_S = 1.0
    tail = 1600  # 0.1 s — a source that ends mid-chunk
    chunks = [np.ones(full, dtype=np.float32), np.ones(tail, dtype=np.float32)]

    def read_chunk(**kwargs):
        return chunks.pop(0) if chunks else None

    reader = SimpleNamespace(
        read_chunk=read_chunk, is_realtime=False, describe=lambda: "test source"
    )

    def vad(audio):
        return np.ones(1, dtype=np.float32)  # every chunk is speech

    rounds = []
    engine.session._stream_loop(
        reader, stream, vad, lambda *a, **k: rounds.append(a), 1000.0
    )
    assert stream.source_ended == "test source"
    assert len(stream.pending) == 2
    assert stream.pending_dur == pytest.approx((full + tail) / rt.SR)
    # The fixture pins TRANSCRIBE_EVERY_S far out: no round fires, so this
    # is about the accounting, not delivery.
    assert not rounds


# ---- whisper round: pure punctuation (#894) -------------------------------


def test_pure_punctuation_decode_advances_the_region(session, monkeypatch):
    """#894's acceptance choreography: a decode that reduces to pure
    punctuation must not re-read the same region every round. Round one
    confirms the reading (the #120 gate holds a region's first reading —
    nothing committed, nothing dropped, but the reading becomes the
    baseline); round two gates it, the punctuation-only text cleans to
    empty, and the drop path advances the region (pending/pending_dur
    shrink, nothing typed); round three decodes the shorter region, not
    the identical audio.

    Recorded ruling: the issue's mechanism claim — pure punctuation
    surviving clean_hallucinations into the continuation-fix return — is
    unreachable. clean_hallucinations ends with "nothing but punctuation
    survived the stripping" -> "", so punctuation-only text always lands
    in the hallucination-only branch above it, which advances. This test
    passes against unfixed master: the behaviour the issue wanted is the
    behaviour the code already has. It pins that behaviour against
    regressions in either branch."""
    rt = engine.runtime
    stream = engine.session._Stream()
    stream.committed = "hello world"
    audio = np.ones(int(2.0 * rt.SR), dtype=np.float32)
    stream.pending = [audio]
    stream.pending_dur = 2.0

    def vad(arr):
        # Every padded frame is speech: the region is speech-certified end
        # to end and every word's span carries VAD evidence.
        return np.ones((len(arr) + rt.VAD_FRAME - 1) // rt.VAD_FRAME, dtype=np.float32)

    seg = SimpleNamespace(
        text=".",
        start=0.0,
        end=0.4,
        words=[SimpleNamespace(word=".", start=0.1, end=0.3)],
    )
    decoded = []

    def fake_transcribe(stream_, model, segment, prompt, source="main"):
        decoded.append(segment)
        return [seg], None

    monkeypatch.setattr(engine.session, "_transcribe_whisper", fake_transcribe)
    prepared = (None, vad, SimpleNamespace(injects_hotwords=False), None)

    engine.session._round_whisper(stream, prepared, 0.5, 1000.0)
    # Round one: the gate holds the first reading (#120) — nothing
    # committed, nothing dropped; the reading is now the baseline.
    assert stream.pending_dur == pytest.approx(2.0)
    assert stream.prev_reading == ["."]

    engine.session._round_whisper(stream, prepared, 0.5, 1000.5)
    # Round two: the reading gates, the punctuation-only text cleans to
    # empty, and the hallucination-only drop advances the region.
    assert stream.pending_dur < 2.0
    assert stream.committed == "hello world"  # nothing typed

    engine.session._round_whisper(stream, prepared, 0.5, 1001.0)
    # The next round decodes a different — shorter — region, not the
    # identical audio: the issue's "re-decodes every round" cannot happen.
    assert len(decoded) == 3
    assert len(decoded[2]) < len(decoded[1])
