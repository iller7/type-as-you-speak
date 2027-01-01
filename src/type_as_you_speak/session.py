# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""The live dictation session: the streaming loop that retranscribes recent
audio and commits stable words while retaining sentence context.

Every tunable and helper the session uses is read through the owning module
(runtime / text / models / audio / typing / texthook) so tests can patch the
owner. The lifecycle's phases (#700) are module-level functions with
explicit inputs and outputs, behind the session's characterisation tests:
preparation (`_prepare_session`); the pure gating/text helpers
(`_speech_prob`, `_silence_bounds`, `_strip_echo`, `_already_on_screen`);
the delivery chain (`_commit_delivery`, `_advance_words`); the whisper
decode ladder (`_engage_cpu_fallback`, `_transcribe_whisper`); the main loop
(`_stream_loop`); and the three round engines (`_round_whisper`,
`_round_words`, `_round_blob`), which share one `_Stream` of mutable state
and read their engine dependencies from a `_Prepared`. Whole-dictation
finalisation, the cleanup-model pass and the transcript-history record are
extracted too (`_finalise_whole_transcript`, `_cleanup_model_pass`,
`_record_transcript_history`). `run_session` itself keeps the orchestration:
setup, the round dispatch, the phase-publishing wrapper and teardown.
"""

import os
import shutil
import signal
import time
from typing import NamedTuple

import numpy as np

from . import (
    atspi,
    runtime,
    session_log,
    state_files,
    text,
    models,
    audio,
    typing,
    engines,
    system,
)
from . import cleanup_model, commands, history, readback, texthook


_WHISPER_OVERLAP_S = 0.1

# #961: consecutive discarded rounds at which the session stops and
# answers its own promise once. A single transient failure (a GPU
# hiccup) must never kill a session, but a streak must not run silent
# forever either — the 2026-12-28 burst ran 19 failed rounds with no
# signal at all. Not a config knob: a product-safety decision.
_MAX_CONSECUTIVE_ROUND_FAILURES = 3


def _note_round_failure(stream, error):
    """One discarded round (#961): log the cause identifier (#957 — the
    crash fingerprint is identifiers only, never a message), count the
    streak, and at the threshold answer the go-ahead promise once —
    notify with product-authored facts only (#784/#378) — and stop the
    session through the same flag the user's stop key sets, so
    finalisation keeps what was said."""
    stream.consecutive_failures += 1
    session_log.log(f"transcribe error: {engines.crash_fingerprint(error)}")
    if stream.consecutive_failures == _MAX_CONSECUTIVE_ROUND_FAILURES:
        session_log.log(
            f"round failures: {stream.consecutive_failures} consecutive "
            "- stopping the session"
        )
        typing.notify_round_failures(stream.consecutive_failures)
        runtime.request_stop()


def _on_signal(signum, frame):
    # SIGINT/SIGTERM stop the session (finalise what was said); SIGUSR1 cancels
    # it (#458): break the loop as well, but flag the discard so the session
    # throws pending audio away instead of committing it.
    runtime.request_stop(cancel=signum == signal.SIGUSR1)


def _copy_on_end(committed):
    """Copy-on-end (#920, on by default since #1030): the end-of-session
    copy — the final transcript to the clipboard unless the user opted
    out. The gate is the config key alone (empty text is the mechanism's
    own no-op); the promise is that the text stays, so no #429
    snapshot/restore rides this path. Returns whether the clipboard now
    carries the final transcript."""
    if not runtime.COPY_ON_END:
        return False
    return typing.copy_for_end(committed)


def _replace_at_end(typed_span, committed, typed_any, copied_any, copied_for_end=False):
    """Replace-at-end (#468): swap the span typed live for the finalised
    transcript, silently — no window, no user action. Span-only and
    verified against the field before anything is touched; on anything but
    a clean replace the field stays exactly as typed and the user is told
    where the final text is (D4). Skips: toggle off, nothing typed,
    clipboard delivery (the copied text never entered the field), dry run,
    or no divergence — the typed stream and the committed transcript are
    the same text in the common case, and re-typing it would be redundant
    (design point 3). The no-divergence skip is logged (reason only, never
    content) so a session that ended without a replace is attributable in
    live.log.

    Copy-on-end (#920) changes the failure-side answer: when the final
    transcript is already on the clipboard the notification names it and no
    second surface opens; otherwise the pill fallback opens the pill with
    the transcript, so a session that placed nothing leaves the text
    reachable instead of silently nowhere."""
    if not (
        runtime.REPLACE_AT_END
        and typed_any
        and not copied_any
        and not system._dry()
        and typed_span
    ):
        return
    if typed_span == committed:
        session_log.log(
            "replace-at-end: skipped — final transcript matches the typed span"
        )
        return
    outcome = atspi.replace_span(typed_span, committed, typing.type_exact)
    if outcome == "replaced":
        session_log.log("replace-at-end: final transcript replaced the typed span")
        return
    session_log.log(f"replace-at-end: {outcome} — field left as typed")
    if copied_for_end:
        # #920: the clipboard carries the final transcript — name it.
        system._notify(
            "Dictation",
            "The final text could not be placed automatically — it is on "
            "your clipboard.",
        )
        return
    system._notify(
        "Dictation",
        "The final text could not be placed automatically — it is in "
        "the capture panel.",
    )
    # #920: nothing else carries the text — the pill is the surface
    # that does. The manual path (#917): the #834 auto guard must not
    # swallow it. Deferred import, as the failure-side helpers in
    # typing.py do: lifecycle is the CLI-side control plane.
    from . import lifecycle

    lifecycle.show_pill()


def _onset_head(
    arr, probs, sr=16000, max_keep_s=0.6, floor_mult=2.0, floor_abs=5e-4, log=None
):
    """Sample index of the speech-region head, backed off through the soft
    onset of the first word.

    A soft first syllable sits *below* the VAD speech threshold, so the old
    fixed 16ms back-off from the first VAD-speech frame landed *inside* the
    first word and split it (the consistent first-word drop). Instead, walk
    back from that frame through every frame whose RMS is above the noise
    floor — i.e. through the onset — and stop at the silence. The back-off is
    capped at `max_keep_s` so genuine leading silence is still trimmed:
    leaving a long silent head is what makes Whisper hallucinate a stock
    phrase.

    `log` is an optional callable; when given, the exact decision (first
    VAD-speech frame, noise floor/threshold, onset boundary, and the RMS
    profile of the lead-in kept) is logged — a diagnostic for first-word drops.
    Kept as a parameter (not a runtime read) so the function stays pure and
    its unit tests stay hermetic.
    """
    first = int(np.flatnonzero(probs >= 0.5)[0])
    n = len(arr) // runtime.VAD_FRAME
    rms = np.sqrt(
        np.mean(
            np.square(arr[: n * runtime.VAD_FRAME].reshape(n, runtime.VAD_FRAME)),
            axis=1,
        )
    )
    # Noise floor = the quiet baseline of the frames *before* the first
    # VAD-speech frame (the pre-roll silence, not the onset). A low percentile
    # so a few loud non-speech transients do not lift it; an absolute floor so
    # near-zero silence still reads as "below floor".
    pre = rms[:first]
    floor = float(np.percentile(pre, 25)) if pre.size else 0.0
    thr = max(floor * floor_mult, floor_abs)
    j = min(first, n - 1)
    while j > 0 and rms[j] > thr:
        j -= 1
    start = j * runtime.VAD_FRAME
    cap = int(max_keep_s * sr)
    capped = first * runtime.VAD_FRAME - start > cap
    if capped:
        start = first * runtime.VAD_FRAME - cap
    start = max(0, start)
    if log is not None:
        _log_onset_head(log, first, n, rms, floor, thr, j, start, capped, sr)
    return start


def _log_onset_head(log, first, n, rms, floor, thr, j, start, capped, sr):
    """Emit (via `log`) exactly what the head-trim feeds the model before the
    first solid word — the decision inputs and the RMS profile of the lead-in
    it keeps. A first-word drop is then attributable: a clean rising lead-in
    (blame the model), a flat low lead-in (blame lead-in noise the model
    hallucinates over), or a near-zero lead-in (blame the trim clipping the
    onset)."""
    fr = max(0, start // runtime.VAD_FRAME)
    lead_in_s = (first * runtime.VAD_FRAME - start) / sr
    pre = rms[:first]
    pre_desc = (
        f"pre max={pre.max():.1e} med={float(np.median(pre)):.1e} ({pre.size} frames)"
        if pre.size
        else "pre none"
    )
    lo, hi = fr, min(first + 6, n)
    trace = " ".join(f"{v:.1e}" for v in rms[lo:hi])
    log(
        f"head-trim: first=frame {first} ({first * runtime.VAD_FRAME / sr:.2f}s) floor={floor:.1e} "
        f"thr={thr:.1e} onset=frame {j} ({j * runtime.VAD_FRAME / sr:.2f}s) lead_in={lead_in_s:.2f}s "
        f"capped={capped}"
    )
    log(f"head-trim: {pre_desc}; lead-in rms[{lo}..{hi - 1}]: {trace}")


def _speech_prob(vad, chunk):
    """Mean VAD probability of a chunk, frame-aligned: Silero scores in 512
    samples and asserts a frame-multiple input, and runtime.SR (16000) is not
    one (16000 % 512 = 128), so a ragged tail is zero-padded (#645)."""
    probs = vad(text.pad_to_vad_frames(chunk))
    return float(np.mean(probs))


def _silence_bounds(vad, segment, min_speech_s=0.5):
    """Return the speech range before decoder-context padding, or None for silence and short regions."""
    arr = text.pad_to_vad_frames(segment)
    probs = np.asarray(vad(arr))
    speech = np.where(probs >= 0.5)[0]
    if len(speech) == 0:
        return None
    start = _onset_head(
        arr, probs, runtime.SR, log=session_log.log if runtime.DEBUG_HEAD else None
    )
    end = min(len(segment), int(speech[-1]) * runtime.VAD_FRAME + 768)
    if end - start < runtime.SR * min_speech_s:
        return None
    return start, end


def _gated_words(all_words, limit, prev_reading_words, commit_lag, force_commit):
    """Confirm only the ordered prefix of two readings of the same pending audio.

    Match each occurrence once, ignoring case and surrounding whitespace. A punctuation change, revision or word still inside the lag holds back the rest. Pause, final and forced rounds use the latest reading in full.
    """
    if commit_lag == 0.0 or force_commit:
        return all_words
    count = 0
    for word, previous in zip(all_words, prev_reading_words or ()):
        if not (
            0.0 <= word.end <= limit
            and word.word.strip().casefold() == previous.strip().casefold()
        ):
            break
        count += 1
    return all_words[:count]


def _word_parts(stable_words):
    """Join committed words into a list of text parts, shared by the word
    rounds: a word starting with "-" attaches to the previous one ("open" +
    "-source" -> "open-source"). The caller joins and normalises."""
    parts = []
    for w in stable_words:
        p = w.word.strip()
        if not p:
            continue
        if p.startswith("-") and parts:
            parts[-1] += p  # "open" + "-source" -> "open-source"
        else:
            parts.append(p)
    return parts


def _strip_echo(prompt_text, echo_text):
    """Drop leading words of `text` that merely repeat the prompt tail.
    Whisper primed with context either re-emits the prompt or skips over
    it — either way the repeated words are already typed, so strip them
    (largest overlap wins; a full re-echo strips to empty)."""
    words = echo_text.split()
    pw = [text._wordkey(x) for x in prompt_text.split()]
    fw = [text._wordkey(x) for x in words]
    if not pw or not fw:
        return echo_text
    for k in range(min(len(pw), len(fw)), 0, -1):
        if fw[:k] == pw[-k:]:
            return " ".join(words[k:])
    return echo_text


def _already_on_screen(committed, candidate):
    """True if `candidate`'s words appear as one contiguous run in the
    committed text — typing it would echo text the user already has
    (e.g. a later reading regressed to a span an earlier round already
    committed, and _strip_echo can't catch it because the echo isn't at
    the prompt tail)."""
    if not committed or not candidate:
        return False
    cw = [text._wordkey(w) for w in committed.split()]
    sw = [text._wordkey(w) for w in candidate.split()]
    if len(sw) > len(cw):
        return False
    return any(cw[i : i + len(sw)] == sw for i in range(len(cw) - len(sw) + 1))


def _warn_output_tools() -> None:
    """Surface output-side degradation at session start (#418): one log line
    per missing tool, naming it and pointing at `tays setup`, which checks
    both. The session still runs — the clipboard fallback is legitimate —
    but the degradation must be visible, not silent. Dry-run neither types
    nor ducks, so it never warns. Ducking has no off switch (a zero
    duck_volume_pct is the legacy hard mute), so a missing pactl always
    means background output cannot be ducked."""
    if system._dry():
        return
    if not shutil.which("ydotool"):
        session_log.log(
            "warning: ydotool not found - text will be copied to the "
            "clipboard instead of typed; install ydotool, then run tays setup"
        )
    if not shutil.which("pactl"):
        session_log.log(
            "warning: pactl not found - output will not be ducked while "
            "dictating; install pulseaudio-utils, then run tays setup"
        )


def _prepare_session(prepared=None):
    """Bring the session's engine up and publish the preparation
    transitions: build (or accept the caller's) model and VAD, warm both,
    move the published state from "preparing" to "ready", and hand back
    what every round closes over — model, VAD, engine provider and the
    typing path. (#700: the preparation phase of the dictation lifecycle,
    extracted behind the session's characterisation tests.)"""
    runtime.RUNTIME["state"] = "preparing"
    runtime.RUNTIME["commit_lag_s"] = runtime.COMMIT_LAG_S
    runtime.RUNTIME["engine"] = (
        runtime.ENGINE
    )  # status/GUI/applet report which engine this session runs
    state_files.write_live_state()

    provider = engines.get(runtime.ENGINE)
    if prepared is None:
        models._preload_nvidia()
        model = provider.build()
        vad = models.get_vad()
    else:
        model, vad = prepared
    state_files.write_live_state()  # status/GUI/applet can now report the exact device
    session_log.log(f"engine pid={os.getpid()}")
    configured_lag = float(runtime.CFG["commit_lag_s"])
    if runtime.COMMIT_LAG_S > configured_lag:
        session_log.log(
            f"commit_lag_s={configured_lag:.1f} is below the "
            f"{runtime.ENGINE} floor - using {runtime.COMMIT_LAG_S:.1f}s"
        )

    try:
        # A resident model (#427) already ran the throwaway decode at
        # holder-load time, before its socket existed: re-warming it
        # through the proxy would pay the warmup cost a second time.
        # The VAD warm loop below still runs — VAD is loaded locally
        # either way (the holder serves transcribe only, v1 scope).
        if provider.warmup is not None and not getattr(model, "resident", False):
            provider.warmup(model)
        # Warm the VAD model too: a cold first scoring on the first real
        # chunk is part of the onset-clip mechanism (#116). Silero scores
        # in 512-sample frames and asserts a frame-multiple input; SR
        # alone is not one (16000 % 512 = 128), so pad like
        # _speech_prob/_silence_bounds do (#645).
        rem = runtime.SR % runtime.VAD_FRAME
        warm_samples = runtime.SR if not rem else runtime.SR + (runtime.VAD_FRAME - rem)
        for _ in range(3):
            vad(np.zeros(warm_samples, dtype=np.float32))
    except Exception as e:
        # Never fatal — dictation still runs — but never silent either
        # (#553): the first real round pays the warmup cost, and a GPU
        # runtime failure here would otherwise go unreported (the
        # ladder's validation decode already names the library case).
        system._log_line(
            f"warmup failed ({type(e).__name__}: {engines.error_detail(e)})"
        )

    # Model up, VAD warm: the session waits for speech, and that is a
    # distinct publishable moment (#649) — the pill can say "ready, speak
    # now" before the user talks, so a slow first load never reads as an
    # endless "Preparing…". The listening transition (first VAD-positive
    # chunk, #579) stays silent.
    runtime.RUNTIME["state"] = "ready"
    state_files.write_live_state()
    type_text = typing.make_type()
    _warn_output_tools()
    # The go-ahead notification (#774): preparation is complete — model up,
    # VAD warm, typing ready — this is the moment the session can hear
    # speech. Gated on the stop flag like the done notification: a session
    # killed mid-preparation announces nothing.
    if not runtime.stop_requested():
        typing.notify_ready()
    return model, vad, provider, type_text


def _finalise_whole_transcript(committed):
    """Whole-dictation finalisation (#468): one last pass over the committed
    transcript before the swap decision. Per-segment cleaning runs on each
    decode in isolation, so it cannot see artifacts that span a commit
    boundary — a repetition loop split across two commits, a stock closing
    phrase cut mid-phrase, a trailing repeat broken at the boundary. The
    full transcript is where they become visible. When the pass changes
    the text, the capture panel is republished (a failed swap's D4 notice
    points there) and replace-at-end swaps the finalised version into the
    field. Identical to `committed` in the common case, so an ordinary
    session changes nothing."""
    finalised = text.finalise_transcript(committed)
    if finalised != committed:
        session_log.log(
            f"finalise: whole-text pass changed the transcript "
            f"({len(committed)} -> {len(finalised)} chars)"
        )
        state_files.write_transcript(finalised)
    return finalised


def _cleanup_model_pass(committed):
    """Cleanup-model pass (#455): the opt-in tier-2 rewrite of the finalised
    transcript, once the session is over and before the swap. The pass never
    blocks live typing (it runs after the last commit) and never raises into
    the session: clean_transcript returns (None, reason) on any rejection or
    failure and the finalised text stands. Logs carry char counts and reason
    categories only — never transcript content. The pass sits behind
    cleanup_model.FEATURE_ENABLED (temporarily off — see the flag's comment
    there)."""
    if runtime.CLEANUP_MODEL and not cleanup_model.FEATURE_ENABLED:
        session_log.log(
            "cleanup-model: temporarily disabled — cleanup_model config ignored"
        )
    elif cleanup_model.FEATURE_ENABLED and runtime.CLEANUP_MODEL:
        cleaned, reason = cleanup_model.clean_transcript(committed)
        if cleaned is not None and cleaned != committed:
            session_log.log(
                f"cleanup-model: session-end pass changed the transcript "
                f"({len(committed)} -> {len(cleaned)} chars)"
            )
            state_files.write_transcript(cleaned)
            return cleaned
        elif reason:
            session_log.log(f"cleanup-model: kept finalised transcript ({reason})")
    return committed


def _record_transcript_history(committed):
    """Transcript history (#409): the opt-in local record of the session's
    final text — the same finalised transcript the swap delivers. Text only,
    never audio; a cancelled session never gets here, so a
    discarded dictation is never stored. The write is best-effort: a failed
    store write is logged (type only, never content) and never fails the
    session."""
    if not runtime.TRANSCRIPT_HISTORY:
        return
    try:
        history.append(committed, retention=runtime.HISTORY_RETENTION)
    except OSError as exc:
        session_log.log(
            f"history: store write failed ({engines.crash_fingerprint(exc)})"
        )


class _Stream:
    """The mutable streaming state one session shares between its loop and
    its round phases (#700): each phase names the state it consumes and
    produces instead of closing over run_session's locals.

    pending is audio heard but not yet committed, re-transcribed each round;
    committed is everything typed so far and seeds the next transcription as
    context, so Whisper continues your sentence instead of restarting it.
    typed_span holds the exact strings the keystroke path injected (collapsed
    like typing.collapse_ws) — the dictated span replace-at-end (#468)
    verifies against the field; refused/clipboard chunks never enter it.
    """

    def __init__(self):
        self.pending = []
        self.pending_dur = 0.0
        self.committed = ""
        self.typed_span = ""
        self.typed_any = False
        self.copied_any = False
        # Gating baselines: prev_reading is the previous round's words for
        # the audio still pending (#120); prev_blob_reading is the wordless
        # gate's baseline; blob_advance_at is the last pending-trim time (the
        # retention window's floor).
        self.prev_reading = []
        self.prev_blob_reading = None
        self.blob_advance_at = 0.0
        # #961: consecutive discarded rounds — reset by any successful
        # decode; at the threshold the session notifies once and stops
        # (_note_round_failure).
        self.consecutive_failures = 0
        # Boundary re-transcription (#448): after a whole commit the region
        # tail (overlap_span samples) stays at the head of pending so the
        # next round re-hears the boundary in full; overlap_ext is that
        # round's gate baseline for the extension past the committed tail
        # (empty = no baseline yet).
        self.overlap_span = 0
        self.overlap_ext = []
        self.last_round_at = 0.0
        self.last_speech = None
        # The reader's type-only facts when the source ended (#869): the
        # outcome gate answers the "start speaking now" promise with them
        # when no speech arrived — a pre-speech source death is never
        # silent. A user stop leaves it unread (the gate is stop-gated).
        self.source_ended = None
        # The CPU fallback model, built once by whisper's fallback ladder.
        self.cpu_fallback = None
        # The adapter in-session fallback (#812): a reconnected holder or a
        # CPU-forced local rebuild of the same engine, built once; every
        # adapter round checks it before the resident/provider call.
        self.local_fallback = None


def _commit_delivery(stream, new_text, type_text):
    """Type brand-new words after everything committed so far."""
    if runtime.cancel_requested():
        # Cancel (#458) landed while a round was still decoding and this
        # commit is reached after the signal: inject nothing — the segment
        # is discarded with the rest of the pending audio. True (not False)
        # so the discard is not read as a failure that keeps and retries.
        return True
    new_text = text.norm(new_text)
    if not new_text:
        return False
    if runtime.CLEANUP_TEXT:
        cleaned = text.cleanup_dictation(
            new_text, runtime.CLEANUP_FILLERS, runtime.CLEANUP_RULES
        )
        if not cleaned:
            # Cleanup dropped the whole segment (a filler-only chunk, a
            # pure retraction). Nothing to type — but return True: False
            # means "typing failed, keep the audio and retry", and the
            # same chunk would be re-read forever. The audio advances.
            session_log.log("cleanup dropped a segment (nothing typed)")
            return True
        new_text = cleaned
    if runtime.REPLACEMENTS:
        # Replacements (#457): the user's substitution table acts on the
        # segment after cleanup and before the typing path, so each word
        # is substituted exactly once. Combined order: guards -> cleanup
        # -> replacements -> voice commands -> hook -> commit.
        replaced = text.apply_replacements(new_text, runtime.REPLACEMENTS)
        if not replaced.strip():
            # The table removed the whole segment (removals only). Same
            # contract as a cleanup wipe: nothing to deliver, but the
            # audio advances — False would mean "failed, keep and retry".
            session_log.log("replacements dropped a segment (nothing typed)")
            return True
        new_text = replaced
    if runtime.VOICE_COMMANDS:
        # Voice commands (#430): a segment that is EXACTLY a command
        # phrase — whole-utterance matching, after cleanup and
        # replacements — is delivered as key events through the
        # injection backend, never typed as text. An embedded phrase
        # never fires. The command never reaches the model as text
        # (committed stays untouched, so it never enters the decode
        # prompt either) and nothing leaves the process.
        combos = commands.match_command(new_text, runtime.VOICE_COMMAND_TABLE)
        if combos is not None:
            if typing.send_key_events(combos):
                events = typing.key_event_count(combos)
                session_log.log(f"voice command (+{events} key events)")
                # Delivered: the segment is consumed, the audio
                # advances — but nothing was typed, so the committed
                # text and the typed span stay as they were.
                return True
            # Injection failed: the same contract as a failed type —
            # keep the audio and retry. Never fall through to typing
            # the phrase as text.
            return False
    if runtime.TEXT_HOOK:
        # User text hook (#456): the FINAL dictation text — after guards,
        # cleanup, replacements and voice-command matching (a command-
        # matched utterance commits no text and never reaches the hook) —
        # goes through the user's own executable before injection. Any
        # hook failure injects the ORIGINAL text, so this slot can never
        # cost the user their dictation.
        new_text = texthook.rewrite(new_text)
    lead = " " if stream.committed else ""
    result = type_text(lead + new_text)
    if result == "copied":
        mode = "copied"
        stream.copied_any = True
    elif result:  # "typed" — a truthy result from a patched make_type stub
        mode = "typed"
        stream.typed_any = True
        # Record the dictated span exactly as the keystroke path saw it
        # (#468): same collapse _type applies before injection.
        stream.typed_span += typing.collapse_ws(lead + new_text)
    else:
        return False
    stream.committed = text.norm(stream.committed + lead + new_text)
    # Capture panel: publish the full committed text to the applet
    # (amplitude-only level.json is the sibling). Amplitude/text is
    # never logged — the log is diagnostics-only (char counts).
    state_files.write_transcript(stream.committed)
    session_log.log(f"{mode} (+{len(new_text)} chars)")
    # Speech readback (#441): stash the LAST delivered segment — the
    # session only stores; cmd_start fires it after the duck is fully
    # restored. Gated on the config key inside set_pending; the
    # voice-command, wipe and cancel paths never reach here, so they
    # never stash.
    readback.set_pending(new_text)
    return True


def _advance_words(stream, samples, drop, consumed):
    """Advance audio and its confirmation baseline together, only after accepting or discarding a region."""
    keep = samples[drop:]
    if keep.size >= 1600:
        stream.pending, stream.pending_dur = [keep], keep.size / runtime.SR
        stream.prev_reading = stream.prev_reading[consumed:]
    else:
        stream.pending, stream.pending_dur, stream.prev_reading = [], 0.0, []


class _Prepared(NamedTuple):
    """What _prepare_session brings up and every round reads (#700): the
    engine model, the VAD, the engine's provider and the typing path. A
    NamedTuple so each round phase unpacks its inputs explicitly instead
    of closing over run_session's locals."""

    model: object
    vad: object
    provider: engines.EngineProvider
    type_text: object


def _engage_cpu_fallback(stream, reason):
    """Build the CPU fallback model once; every round after this uses it.
    Triggers: a GPU transcribe exception (OOM), or the GPU decode produced
    a repetition loop (it degenerates under VRAM/compute contention — e.g.
    Ollama serving on the same GPU). small.en int8: good quality, and the
    CPU isn't the scarce resource here."""
    if stream.cpu_fallback is None:
        stream.cpu_fallback = models._load_model(
            "small.en", device="cpu", compute_type="int8"
        )
        runtime.RUNTIME.update(model="small.en", device="cpu")
        state_files.write_live_state()
        session_log.log(f"{reason} — cpu small.en for the rest of this session")


def _engage_adapter_fallback(stream, prepared, reason):
    """#812: the adapter engines' in-session recovery ladder, mirroring
    whisper's one-shot shape. The adapter models have no small CPU sibling,
    so the ladder is: first a zero-wait reconnect probe to a holder that
    respawned (resident.try_connect never raises and never blocks) — per
    failure, so a holder that dies again is recovered when it respawns. The
    probe can only answer while the session's own connection is dead — the
    holder serves one connection at a time — so a probe success always means
    the stashed proxy is gone, and the fresh one replaces it (the session
    keeps exactly one; the replaced proxy is closed). A transient
    holder-side error on a live connection therefore falls through to the
    local leg: considered — dropping the errored proxy is the recovery,
    because re-decoding the object that just failed is what this issue
    removes. Else the stashed CPU-forced local rebuild of the SAME engine's
    model: cache-only, inside the offline guard that already applied before
    run_session, so it can never download. One-shot on success — a failed
    rebuild is not stashed, so the next failure retries it (a cache-miss
    failure is a fast lookup, not a load). If it keeps failing closed
    (uncached weights / missing extra) the session degrades to today's
    honest non-delivery report — never a download, never a crash. Logging
    stays type-name-only per the house privacy contract."""
    from . import resident

    if runtime.CFG.get("resident_engine") and resident.supported():
        proxy = resident.try_connect(runtime.ENGINE)
        if proxy is not None:
            stale = stream.local_fallback
            stream.local_fallback = proxy
            if getattr(stale, "resident", False):
                stale.close()  # idempotent; a dead socket just closes
            session_log.log(f"{reason} — reconnected holder")
            return proxy

    cached = stream.local_fallback
    if getattr(cached, "resident", False):
        # The cached holder died again and nothing respawned: drop it and
        # fall through to the local leg.
        cached.close()
        stream.local_fallback = None
    elif cached is not None:
        return cached

    _model, _vad, provider, _type = prepared
    prev_device = runtime.CFG.get("device")
    try:
        runtime.CFG["device"] = "cpu"
        built = provider.build()
    except Exception as e:
        session_log.log(
            f"{reason} — local fallback unavailable ({engines.crash_fingerprint(e)})"
        )
        return None
    finally:
        if prev_device is None:
            runtime.CFG.pop("device", None)
        else:
            runtime.CFG["device"] = prev_device
    stream.local_fallback = built
    runtime.RUNTIME.update(device="cpu")
    state_files.write_live_state()
    session_log.log(f"{reason} — cpu local model for the rest of this session")
    return built


def _transcribe_whisper(stream, model, audio_data, prompt, source="main"):
    """GPU model first; if it OOMs mid-session (or was engaged as the
    fallback after unstable decodes), use the CPU model instead. Word
    timestamps let us commit at word granularity (only words older than
    the commit lag are finalised). no_repeat_ngram_size +
    condition_on_previous_text keep the decode from looping/re-emitting
    under GPU contention (config `no_repeat_ngram_size`,
    `condition_on_previous_text`). `source` tags the decode in the live
    log ("main" vs "tail-recovery") so each decoded text can be
    attributed to the path that produced it (#470 attribution, opt-in
    via config `log_decoded_text`)."""
    kwargs = dict(
        language=runtime.LANG,
        vad_filter=False,
        word_timestamps=True,
        no_repeat_ngram_size=runtime.NO_REPEAT_NGRAM_SIZE,
        condition_on_previous_text=runtime.CONDITION_ON_PREVIOUS_TEXT,
    )
    if runtime.HOTWORDS:
        kwargs["hotwords"] = runtime.HOTWORDS
    if prompt:
        kwargs["initial_prompt"] = prompt

    def _decode(m):
        segments, info = m.transcribe(audio_data, **kwargs)
        # Inference runs when the segment generator is consumed.
        segs = list(segments)
        if runtime.LOG_DECODED_TEXT:
            # The actual decoded text, raw — before echo-strip and
            # hallucination cleaning — so the log shows exactly what
            # the model produced, per path. Opt-in only (#470): the
            # privacy promise is that normal diagnostics carry char
            # counts, never dictated text.
            decoded = " ".join(s.text.strip() for s in segs)
            session_log.log(
                f"[decode:{source}] {decoded!r} "
                f"(dur={len(audio_data) / runtime.SR:.2f}s, "
                f"prompt={'yes' if prompt else 'no'})"
            )
        return segs, info

    if stream.cpu_fallback is not None:
        return _decode(stream.cpu_fallback)
    try:
        return _decode(model)
    except Exception as e:
        # Log the exception class only — never its message, which could
        # carry user data (strict-offline policy).
        _engage_cpu_fallback(stream, f"GPU transcribe failed ({type(e).__name__})")
        return _decode(stream.cpu_fallback)


def _hold_or_drop(stream, now):
    """The first-round hold, shared by every round function (#800): when the
    buffer holds < 0.5 s of speech it may be a word in progress — the first
    round fires on the first VAD chunk, when the buffer is pre-roll silence
    plus a ~0.3 s onset (#116), and that onset is almost always under the
    guard; dropping it is what lost the first word (#124). Keep the buffer
    while speech is recent; the next chunk re-evaluates. Stale silence keeps
    the old drop so a dead buffer is not re-scanned forever. A drop discards
    the pending audio, so every baseline tied to that audio goes with it:
    both gate baselines (#120 words, #448 blob) and the boundary-re-
    transcription state — a retained span that outlives its audio would
    misindex the next round's pure-echo slice (#806). Keeping never decodes
    silence: callers return before transcribe either way."""
    if (
        stream.last_speech is not None
        and now - stream.last_speech < runtime.FIRST_SPEECH_WINDOW_S
    ):
        return
    stream.pending, stream.pending_dur = [], 0.0
    stream.prev_reading = []
    stream.prev_blob_reading = None
    stream.overlap_span = 0
    stream.overlap_ext = []


def _round_whisper(stream, prepared, commit_lag, now, force_commit=False):
    """Transcribe the pending audio; commit only the part older than
    `commit_lag`. The tail stays pending and is re-transcribed next round
    with more context, so words finalise with the sentence, not with our
    cut — that is what keeps punctuation and word choice accurate.
    `force_commit` (max-pending guard, final round) takes the current
    best reading whole — progress over purity."""
    model, vad, provider, type_text = prepared
    if not stream.pending:
        return
    audio = np.concatenate(stream.pending)
    b = _silence_bounds(vad, audio)
    if b is None:
        # < 0.5s of speech in the buffer — hold or drop (#124/#800).
        _hold_or_drop(stream, now)
        return
    start, end = b
    if (end - start) / runtime.SR < runtime.MIN_PENDING_S:
        return
    # Apply faster-whisper's 400 ms context after eligibility checks: silence must not satisfy the minimum decode duration, but tight crops can destabilise recognition.
    pad = int(runtime.DECODER_PAD_S * runtime.SR)
    start, end = max(0, start - pad), min(len(audio), end + pad)
    segment = audio[start:end]
    dur = (end - start) / runtime.SR
    # Decode prompt: prime whisper with what is already committed so it
    # continues the sentence instead of re-emitting it.
    prompt = None
    if stream.committed:
        tail = stream.committed.split()[-runtime.PROMPT_TAIL_WORDS :]
        if tail:
            prompt = " ".join(tail)
    # Echo-strip anchor: the committed text — the decode was primed with it,
    # so the model may re-emit a committed word at the head; don't repeat it.
    commit_prompt = None
    if stream.committed:
        tail = stream.committed.split()[-runtime.PROMPT_TAIL_WORDS :]
        if tail:
            commit_prompt = " ".join(tail)
    session_log.log(
        f"round: lag={commit_lag:.1f}s region={start / runtime.SR:.2f}-{end / runtime.SR:.2f}s "
        f"dur={dur:.2f}s prompt={bool(prompt)}"
    )
    try:
        segs, _ = _transcribe_whisper(stream, model, segment, prompt)
        segs = list(segs)
    except Exception as e:
        # #957: the cause identifier rides every mid-session failure line —
        # engines.crash_fingerprint: the exception type plus the code
        # positions of its frames, identifiers only, never the message or
        # any content (the privacy contract).
        _note_round_failure(stream, e)
        stream.last_round_at = now
        return
    stream.consecutive_failures = 0  # #961: decode worked — the streak ends
    # Hotword prompt leak: whisper can re-emit the hotword prompt itself
    # as "transcription" (observed: 'for the Linux, glue, productised,
    # per-disk, for all the' over 0.06 s of silence). A segment naming
    # 3+ distinct hotwords is a leak — drop just that segment; the real
    # words around it survive. Only engines that inject the hotwords into
    # the decode can exhibit this (prompt re-emission is an injection
    # failure mode): an engine without a prompt API transcribes them
    # faithfully, so there a hotword-rich reading is genuine dictation.
    if provider.injects_hotwords:
        leaked = [s for s in segs if text.hotword_leak(s.text)]
        if leaked:
            for s in leaked:
                session_log.log(f"hotword leak dropped: {len(s.text.strip())} chars")
            segs = [s for s in segs if not text.hotword_leak(s.text)]
    stream.last_round_at = now
    for s in segs:
        session_log.log(
            f"segment [{s.start:5.2f} -> {s.end:5.2f}]: {len(s.text.strip())} chars"
        )
    words = [w for s in segs for w in (s.words or [])]
    if not words:
        stream.prev_reading = []
        session_log.log("no word timestamps — skipping round")
        return
    # Word-level stability: a word is finalised once it ended more than
    # `commit_lag` ago — exactly the Mac behaviour (words land a beat
    # after you say them, and the pending tail re-transcribes next round
    # with more context). This also works for one long unbroken phrase,
    # where segment-end filtering could never finalise anything.
    limit = dur - commit_lag
    # Commit gate (#120) + word join: shared with the adapter engines'
    # word round (see _gated_words/_word_parts).
    all_words = text.guard_trailing(words, segment, vad)
    if not all_words:
        stream.prev_reading = []
        return  # hallucination-only round — re-try next
    stable_words = _gated_words(
        all_words, limit, stream.prev_reading, commit_lag, force_commit
    )
    stream.prev_reading = [w.word for w in all_words]
    parts = _word_parts(stable_words)
    # Degenerate-decode tripwire: the GPU is looping the same word (this
    # happens under VRAM/compute contention). The loop itself is stripped
    # by clean_hallucinations below; this switches the *session* to the CPU
    # model so the next rounds decode cleanly.
    if text.has_repetition_loop(parts):
        try:
            _engage_cpu_fallback(stream, "GPU decode produced a repetition loop")
        except Exception as e:
            # #870: the CPU fallback is a best-effort upgrade, not a
            # precondition. Under strict offline small.en is cached only if
            # the user downloaded it, so the load can miss — and this call
            # site used to let that propagate, crashing the session
            # mid-dictation and discarding the pending audio. A refusal
            # must not kill the session: this round's loop is stripped by
            # clean_hallucinations below, so delivery is safe, and later
            # rounds simply stay on the session model. The type name is a
            # safe identifier — never the raw message (#378).
            session_log.log(
                f"cpu fallback refused: {type(e).__name__} — staying on the session model"
            )
    stable_text = text.norm(" ".join(parts))
    covered = stable_words[-1].end if stable_words else 0.0
    if commit_prompt:
        stable_text = text.norm(_strip_echo(commit_prompt, stable_text))
        if stable_words and not stable_text and len(stable_words) < len(all_words):
            # Only the prompt was confirmed. Its timestamps cannot locate the next word.
            # Keep this reading and its audio together until more words settle or the pending limit forces a flush.
            return
    # --- tail recovery (final commits only) ------------------------------
    # GPU decodes can silently stop before the audio does (observed with
    # medium.en under VRAM pressure — words vanish, or the whole segment
    # comes back empty). Re-transcribe the untranscribed tail primed with
    # what we already have — but ONLY if the VAD shows speech in it:
    # re-decoding a silent tail is exactly how whisper hallucinates a
    # closing word over your pause ("Hi." after "So be it." — observed
    # in the log). A silent tail is VAD-certified, so it is consumed.
    if commit_lag == 0.0 and dur - covered > 0.7:
        tail = segment[max(0, int(covered * runtime.SR)) :]
        # Log the measured speech fraction either way: it is the
        # near-silence evidence for the stray-word investigation (#118)
        # — a fraction just over the 0.10 gate means we re-decoded a
        # mostly-silent tail.
        fraction = text.speech_fraction(vad, tail)
        if fraction >= runtime.TAIL_SPEECH_FRACTION:
            base = text.norm(stream.committed + " " + stable_text)
            tail_prompt = " ".join(base.split()[-runtime.PROMPT_TAIL_WORDS :])
            session_log.log(
                f"tail recovery: {dur - covered:.2f}s untranscribed "
                f"(speech {fraction:.2f})"
            )
            try:
                segs2 = list(
                    _transcribe_whisper(
                        stream, model, tail, tail_prompt, source="tail-recovery"
                    )[0]
                )
            except Exception as e:
                segs2 = []
                session_log.log(
                    f"tail transcribe error: {engines.crash_fingerprint(e)}"
                )
            tw = text.guard_trailing(
                [w for s in segs2 for w in (s.words or [])], tail, vad
            )
            t2 = text.norm(
                _strip_echo(tail_prompt, " ".join(w.word.strip() for w in tw))
            )
            if t2:
                # A primed decode can re-emit a middle chunk of the
                # priming text over the near-silent tail; _strip_echo
                # only catches echoes aligned at the prompt tail, so a
                # mid-phrase re-echo would type a duplicate of words
                # already on screen (#474). Drop the leading run that is
                # already there — a pure echo consumes the tail like the
                # silent branch does.
                echo, t2 = text.split_on_screen_prefix(base, t2)
                if echo:
                    session_log.log(
                        f"tail re-echo dropped ({len(echo)} chars already on screen)"
                    )
                    covered = dur
            if t2:
                stable_text = text.norm((stable_text + " " + t2).strip())
                covered = dur
                session_log.log(f"tail recovered: {len(t2)} chars")
                if runtime.LOG_DECODED_TEXT:
                    # The recovered text itself, opt-in (#470) — the
                    # tail-recovery path is one of the two places a
                    # stray word can enter, so its reading is tagged.
                    session_log.log(f"tail recovered text: {t2!r}")
        else:
            skipped = dur - covered
            covered = dur
            session_log.log(
                f"tail silent ({skipped:.2f}s, VAD {fraction:.2f}) — not re-decoded"
            )

    # Echo-strip: the decode was primed with the committed tail, so the
    # model may re-emit a committed word at the head — don't repeat it.
    if commit_prompt and stable_text:
        stable_text = text.norm(_strip_echo(commit_prompt, stable_text))

    # Strip Whisper end-of-speech hallucinations before typing (a stock
    # closing line and/or a trailing "X X" repeat). If the region turned
    # out to be hallucination-only (whisper filling silence), drop the
    # covered audio so we don't re-transcribe the same silence and
    # re-hallucinate on every round.
    stable_text = text.clean_hallucinations(stable_text)
    if not stable_text and stable_words:
        # The "finalised" words stripped away. Two very different
        # reasons: (a) a full re-echo of words already committed (the
        # decode was primed with them) — they are already on screen, so
        # just advance the audio; (b) a genuine hallucination over
        # silence — drop the region, or we re-transcribe the same
        # silence every round.
        drop = start + int(min(dur, covered) * runtime.SR) + runtime.DROP_SLACK_SAMPLES
        _advance_words(stream, audio, drop, len(stable_words))
        if stream.committed and all(
            w.word.strip() in stream.committed for w in stable_words
        ):
            session_log.log("committed re-echo dropped (audio advanced)")
        else:
            session_log.log("hallucination-only region dropped (nothing typed)")
        return
    if stream.committed and stable_text:
        # Continuation fixes: whisper treats every transcription as the
        # start of a new sentence, so it capitalises the first word and
        # sometimes prepends a stray period. Both are wrong mid-sentence.
        head = stable_text[:1]
        if head in ".!?":
            stable_text = text.norm(stable_text.lstrip(".!?"))
            if not stable_text:
                return
        last_char = stream.committed.rstrip()[-1]
        if last_char not in ".!?'\"" and head.isupper():
            stable_text = stable_text[0].lower() + stable_text[1:]
    if not _commit_delivery(stream, stable_text, type_text):
        return
    if len(stable_words) < len(all_words):
        # The next word can start before Whisper’s estimated boundary. Keep a short acoustic lead-in only while words remain uncommitted.
        drop = start + max(
            0, int(covered * runtime.SR) - int(_WHISPER_OVERLAP_S * runtime.SR)
        )
    else:
        drop = start + int(min(dur, covered) * runtime.SR) + runtime.DROP_SLACK_SAMPLES
    _advance_words(stream, audio, drop, len(stable_words))


def _round_words(stream, prepared, commit_lag, now, force_commit=False):
    """Word-timestamp round for adapter engines (#288): the provider's
    adapter yields word-timestamped words; the #120 gate, word timing,
    continuation fixes and retention are the whisper path's, shared
    through _gated_words/_word_parts. The differences are each engine's
    capability: no decode priming (the engines with adapters document no
    prompt API — the committed tail is not sent), and no hotword-leak guard
    (only engines that inject hotwords can re-emit them). The recovery
    ladder is #812's own, not whisper's CPU fallback: a mid-session failure
    reconnects to a respawned holder or builds a CPU-forced local model
    once, then re-decodes the retained segment."""
    model, vad, provider, type_text = prepared
    if stream.local_fallback is not None:
        model = stream.local_fallback
    if not stream.pending:
        return
    audio = np.concatenate(stream.pending)
    b = _silence_bounds(vad, audio)
    if b is None:
        # Same first-round hold as the whisper path (#124/#800).
        _hold_or_drop(stream, now)
        return
    start, end = b
    if (end - start) / runtime.SR < runtime.MIN_PENDING_S:
        return
    # Decoder context padding, same as the other rounds.
    pad = int(runtime.DECODER_PAD_S * runtime.SR)
    start, end = max(0, start - pad), min(len(audio), end + pad)
    segment = audio[start:end]
    dur = (end - start) / runtime.SR
    session_log.log(
        f"round[{runtime.ENGINE}]: lag={commit_lag:.1f}s region={start / runtime.SR:.2f}-{end / runtime.SR:.2f}s "
        f"dur={dur:.2f}s"
    )
    try:
        if getattr(model, "resident", False):
            # A resident model answers over the holder seam (#427): the
            # provider adapter never runs.
            words = model.transcribe_words(segment)
        else:
            words = provider.transcribe_words(model, segment, None)
    except Exception as e:
        # #812: recover in-session — reconnect to a respawned holder or build
        # a CPU-forced local model, then re-decode the same segment. If the
        # ladder hands back the very model that just failed (a cached
        # fallback), do not re-decode it: log and retry next round, as
        # before.
        stream.last_round_at = now
        fb = _engage_adapter_fallback(
            stream, prepared, f"transcribe error ({engines.crash_fingerprint(e)})"
        )
        if fb is None or fb is model:
            _note_round_failure(stream, e)
            return
        try:
            if getattr(fb, "resident", False):
                words = fb.transcribe_words(segment)
            else:
                words = provider.transcribe_words(fb, segment, None)
        except Exception as e2:
            _note_round_failure(stream, e2)
            return
    stream.consecutive_failures = 0  # #961: decode worked — the streak ends
    stream.last_round_at = now
    if not words:
        stream.prev_reading = []
        session_log.log("no word timestamps — skipping round")
        return
    session_log.log(f"reading: {len(words)} words")
    # The #120 gate, shared with the whisper path.
    limit = dur - commit_lag
    all_words = text.guard_trailing(words, segment, vad)
    if not all_words:
        stream.prev_reading = []
        return  # hallucination-only round — re-try next
    stable_words = _gated_words(
        all_words, limit, stream.prev_reading, commit_lag, force_commit
    )
    stream.prev_reading = [w.word for w in all_words]
    stable_text = text.norm(" ".join(_word_parts(stable_words)))
    covered = stable_words[-1].end if stable_words else 0.0
    # Strip end-of-speech hallucinations before typing (the same stock
    # closing-line cleaner the whisper path uses).
    stable_text = text.clean_hallucinations(stable_text)
    if not stable_text and stable_words:
        # The "finalised" words stripped away. With no priming there is
        # no re-echo case: a hallucination over the region — drop the
        # covered audio so it is not re-transcribed every round.
        drop = start + int(min(dur, covered) * runtime.SR) + runtime.DROP_SLACK_SAMPLES
        _advance_words(stream, audio, drop, len(stable_words))
        session_log.log("hallucination-only region dropped (nothing typed)")
        return
    if stream.committed and stable_text:
        # Continuation fixes, the whisper path's stance: the model
        # capitalises the first word and may prepend a stray period —
        # both are wrong mid-sentence.
        head = stable_text[:1]
        if head in ".!?":
            stable_text = text.norm(stable_text.lstrip(".!?"))
            if not stable_text:
                return
        last_char = stream.committed.rstrip()[-1]
        if last_char not in ".!?'\"" and head.isupper():
            stable_text = stable_text[0].lower() + stable_text[1:]
    if not _commit_delivery(stream, stable_text, type_text):
        return
    drop = start + int(min(dur, covered) * runtime.SR) + runtime.DROP_SLACK_SAMPLES
    _advance_words(stream, audio, drop, len(stable_words))


def _round_blob(stream, prepared, commit_lag, now, force_commit=False):
    """Wordless commit round — the #120 gate generalised to engines that
    return one text blob per call (no word timestamps). A reading commits
    once it has SURVIVED A RE-DECODE: the previous round's reading is a
    (normalised) prefix of this one. The fresh growth rides along — words
    land per round (~transcribe_every_s) instead of per word.
    commit_lag==0 (pause/final) or force_commit takes the current best
    reading whole — progress over purity, as in whisper.

    Audio bookkeeping (no timestamps to cover by): a whole-reading
    commit drops everything up to the region's end but its overlap_s
    tail, which the next round re-hears for boundary recovery (#448) —
    the rest is the only audio whose text is not on screen. A gated
    commit keeps the recent tail on a wall-time window — the
    uncommitted growth was spoken since the last advance, so the
    window (at least since then) covers it, plus re-transcribe
    context. Holds drop nothing, and the max-pending guard
    force-commits, as in whisper.
    """
    model, vad, provider, type_text = prepared
    if stream.local_fallback is not None:
        model = stream.local_fallback
    if not stream.pending:
        return
    audio = np.concatenate(stream.pending)
    b = _silence_bounds(vad, audio)
    if b is None:
        # Same first-round hold as the whisper path — and the drop clears
        # the gate + boundary baselines with the audio (#806/#800).
        _hold_or_drop(stream, now)
        return
    start, end = b
    if (end - start) / runtime.SR < runtime.MIN_PENDING_S:
        return
    # Decoder context padding, same as the whisper path (blob engines
    # tolerate the silence — gate-verified on silence-tail probes).
    pad = int(runtime.DECODER_PAD_S * runtime.SR)
    start, end = max(0, start - pad), min(len(audio), end + pad)
    segment = audio[start:end]
    prompt = None
    if stream.committed:
        tail = stream.committed.split()[-runtime.PROMPT_TAIL_WORDS :]
        if tail:
            prompt = " ".join(tail)
    session_log.log(
        f"round[{runtime.ENGINE}]: lag={commit_lag:.1f}s "
        f"region={start / runtime.SR:.2f}-{end / runtime.SR:.2f}s prompt={bool(prompt)}"
    )
    try:
        if getattr(model, "resident", False):
            # A resident model answers over the holder seam (#427): the
            # provider transcribe never runs.
            raw = model.transcribe_blob(segment, prompt)
        else:
            raw = provider.transcribe(model, segment, prompt)
    except Exception as e:
        # #812: recover in-session — reconnect to a respawned holder or build
        # a CPU-forced local model, then re-decode the same segment. If the
        # ladder hands back the very model that just failed (a cached
        # fallback), do not re-decode it: log and retry next round, as
        # before.
        stream.last_round_at = now
        fb = _engage_adapter_fallback(
            stream, prepared, f"transcribe error ({engines.crash_fingerprint(e)})"
        )
        if fb is None or fb is model:
            _note_round_failure(stream, e)
            return
        try:
            if getattr(fb, "resident", False):
                raw = fb.transcribe_blob(segment, prompt)
            else:
                raw = provider.transcribe(fb, segment, prompt)
        except Exception as e2:
            _note_round_failure(stream, e2)
            return
    stream.consecutive_failures = 0  # #961: decode worked — the streak ends
    stream.last_round_at = now
    # Leak guard for engines that inject hotwords only — an engine without
    # a prompt API names your hotwords as genuine dictation (see
    # _round_whisper); dropping such a reading would be data loss.
    if provider.injects_hotwords and text.hotword_leak(raw):
        session_log.log(f"hotword leak dropped: {len(raw.strip())} chars")
        return
    reading = text.norm(raw)
    session_log.log(f"reading: {len(reading)} chars")
    if not reading:
        # Empty answer over a speech-certified region: hold and re-try
        # next round with more audio. Deliberately does NOT become the
        # gate baseline: with an empty baseline every later reading would
        # "survive" an empty re-decode and commit as empty.
        return
    prev = stream.prev_blob_reading
    if commit_lag == 0.0 or force_commit:
        stable = reading  # settle on the current best reading
    elif stream.overlap_span:
        # Boundary re-transcription (#448): the last whole commit kept the
        # region tail (overlap_span samples), so this reading covers
        # already-committed audio plus fresh speech. Align it against the
        # committed tail (_strip_echo) and gate the extension exactly like
        # the mid-utterance gate: it commits once it survives a re-decode.
        # A drifted re-hearing of the committed span churns and is held —
        # never typed (the walk's triple sentence, 2026-12-15, stays
        # fixed; retention is bounded by overlap_s, unlike the wall-time
        # window that caused it).
        body = reading
        if prompt:
            body = text.norm(_strip_echo(prompt, body))
        if stream.committed and body:
            # Continuation fix, same as the stable chain below.
            head = body[:1]
            if head in ".!?":
                body = text.norm(body.lstrip(".!?"))
            if body:
                last_char = stream.committed.rstrip()[-1]
                if last_char not in ".!?'\"" and body[0].isupper():
                    body = body[0].lower() + body[1:]
        body = text.clean_hallucinations(body)
        if body and _already_on_screen(stream.committed, body):
            body = ""
        stream.prev_blob_reading = reading
        if not body:
            # Pure echo: the retained span added nothing — consume it
            # (advance, don't loop on the same audio).
            keep = audio[stream.overlap_span :]
            if keep.size >= 1600:
                stream.pending, stream.pending_dur = [keep], keep.size / runtime.SR
            else:
                stream.pending, stream.pending_dur = [], 0.0
            stream.overlap_span = 0
            stream.overlap_ext = []
            stream.blob_advance_at = now
            return
        base = " ".join(stream.overlap_ext) if stream.overlap_ext else ""
        if not base or not body.startswith(base):
            # First extension or churn: hold — the extension must
            # survive a re-decode before it commits.
            stream.overlap_ext = body.split()
            return
        stable = base  # only the extension that survived a re-decode;
        # growth past it waits for its own re-decode, same rule as the
        # mid-utterance gate
        if not _commit_delivery(stream, stable, type_text):
            return  # typing failed — keep the audio and the state, retry
        stream.overlap_span = 0
        stream.overlap_ext = []
        # Wall-time window advance, as a gated commit: the survived
        # extension is committed; the held growth is not and its audio
        # position is unknown.
        keep_s = max(runtime.COMMIT_LAG_S, now - (stream.blob_advance_at or now))
        keep_from = max(start, len(audio) - int(keep_s * runtime.SR))
        keep = (
            audio[keep_from:]
            if keep_from < len(audio)
            else np.zeros(0, dtype=np.float32)
        )
        if keep.size >= 1600:
            stream.pending, stream.pending_dur = [keep], keep.size / runtime.SR
        else:
            stream.pending, stream.pending_dur = [], 0.0
        stream.blob_advance_at = now
        return
    elif prev is None or not reading.startswith(prev):
        # First reading, or the reading churned (boundary words revised
        # between rounds): nothing has survived a re-decode yet — hold.
        stream.prev_blob_reading = reading
        return
    else:
        stable = reading[: len(prev)]  # the part that survived the re-decode
    stream.prev_blob_reading = reading
    # Settle the text — the whisper path's chain, word-free:
    stable = text.norm(stable)
    if prompt and stable:
        stable = text.norm(_strip_echo(prompt, stable))
    if stream.committed and stable:
        # #726: the region can still cover committed audio from the
        # utterance head; strip that re-emission before the guards below —
        # the prompt-tail strip cannot align it once the commitment
        # outgrows the prompt window, and _already_on_screen needs the
        # candidate fully on screen. split_on_screen_prefix is the #474
        # tool for exactly this shape: the longest leading run already on
        # screen, two-word minimum (a single-word coincidence is likelier
        # genuine speech than echo).
        _, stable = text.split_on_screen_prefix(stream.committed, stable)
        # Continuation fix: the model treats each transcription as the
        # start of a new sentence, so it may prepend a stray period or
        # capitalise mid-sentence. Both are wrong mid-sentence.
        if stable:
            head = stable[:1]
            if head in ".!?":
                stable = text.norm(stable.lstrip(".!?"))
            if stable:
                last_char = stream.committed.rstrip()[-1]
                if last_char not in ".!?'\"" and stable[0].isupper():
                    stable = stable[0].lower() + stable[1:]
    stable = text.clean_hallucinations(stable)
    if force_commit and stable:
        # The guard fires while the utterance is still flowing (a real
        # pause takes the commit_lag==0 path, where a sentence-ender is
        # genuine), so one at the reading's end is the model punctuating
        # truncated audio — typing it would split the sentence at an
        # arbitrary timing boundary (the walk's "were. Lined"). Drop it;
        # the continuation fix lowercases the chunk that follows. Cost:
        # a sentence finished exactly inside the force window loses its
        # final period — cosmetic, rarer than the artifact.
        while stable and stable[-1] in ".!?":
            stable = stable[:-1]
    if stable and _already_on_screen(stream.committed, stable):
        stable = ""  # pure echo of on-screen text — advance, don't retype
    if stable and not _commit_delivery(stream, stable, type_text):
        return  # typing failed — keep the audio, retry
    # Advance the buffer. A whole-reading commit (pause/final or the
    # max-pending guard) put the whole region on screen: keep only the
    # audio spoken after the region — plus its tail (overlap_s), which
    # the next round re-hears for boundary recovery (#448): a word
    # truncated at the region edge is re-decoded in full there, gated by
    # survival like every other reading. A wall-time window would keep
    # the committed span without that gate — the next round
    # re-transcribes it, and a re-transcription that drifted (a
    # hallucinated tail makes the reading LONGER than the committed
    # text) slips past both echo guards and gets typed whole: the walk's
    # triple sentence, 2026-12-15. The retained tail is bounded
    # (overlap_s) and survival-gated, which is the bounded form of the
    # same idea. A gated commit covers only the survived prefix; the
    # fresh growth is uncommitted and its audio position is unknown, so
    # the wall-time window (recent tail + re-transcribe context) stands
    # there. Advances whether or not new words were typed, so a pure
    # echo can't loop on the same audio.
    if commit_lag == 0.0 or force_commit:
        region_end = min(len(audio), end)
        overlap_samples = int(runtime.OVERLAP_S * runtime.SR)
        keep_from = (
            max(start, region_end - overlap_samples) if overlap_samples else region_end
        )
        stream.overlap_span = region_end - keep_from
        stream.overlap_ext = []  # the boundary moved: any baseline is stale
    else:
        keep_s = max(runtime.COMMIT_LAG_S, now - (stream.blob_advance_at or now))
        keep_from = max(start, len(audio) - int(keep_s * runtime.SR))
    keep = (
        audio[keep_from:] if keep_from < len(audio) else np.zeros(0, dtype=np.float32)
    )
    if keep.size >= 1600:
        stream.pending, stream.pending_dur = [keep], keep.size / runtime.SR
    else:
        stream.pending, stream.pending_dur = [], 0.0
    stream.blob_advance_at = now


def _stream_loop(reader, stream, vad, round_fn, session_start):
    """The main loop (#700): read chunks, gate on VAD, fire rounds on
    the cadence, stop on silence/max-time/EOF. `round_fn` is the
    session's phase-publishing wrapper — the teardown's final commit
    shares it, so it stays with the caller. The preroll ring is
    loop-local: it only feeds the first-speech seeding (#116)."""
    preroll = audio.Preroll(
        int(runtime.PREROLL_S * runtime.SR)
    )  # pre-speech onset margin (#116)
    while not runtime.stop_requested():
        elapsed = time.time() - session_start
        if elapsed > runtime.MAX_SESSION_S:
            session_log.log("max session time reached")
            break
        chunk = reader.read_chunk(timeout_s=1.0)
        if chunk is None:
            # The facts leave through the reader's interface (#804): a
            # rename inside audio.py cannot degrade this line.
            stream.source_ended = reader.describe()
            session_log.log(f"audio source ended: {stream.source_ended}")
            break
        # Level meter (applet visualizer) is published in real time from the
        # AudioReader drainer thread (audio.AudioReader._publish_level), ~30 Hz,
        # so it tracks speech live rather than once per 300 ms chunk. Amplitude
        # only — never audio content.
        now = time.time()
        # File playback paced like a live mic (the reader's own test-mode
        # hook, #804), so the round/commit logic behaves realistically.
        if reader.is_realtime:
            time.sleep(runtime.CHUNK_S)

        prob = _speech_prob(vad, chunk)
        if prob >= runtime.VAD_THRESHOLD:
            # "Listening" means speech is actually arriving (#579): flip
            # only on the first VAD-positive chunk, so silence or noise
            # never publishes it. The transition is silent (#774): the
            # go-ahead notification already fired at preparation end, and
            # the "first speech after …" line below carries the timing.
            if not runtime.stop_requested() and runtime.RUNTIME["state"] != "listening":
                runtime.RUNTIME["state"] = "listening"
                state_files.write_live_state()
            if stream.last_speech is None:
                # First speech of the session: seed pending with the retained
                # pre-roll so a soft sentence onset isn't lost (#116), and log
                # the window so any residual clip is measurable.
                kept, kept_dur = preroll.pop()
                session_log.log(
                    f"first speech after {now - session_start:.2f}s "
                    f"(pre-roll kept {len(kept)} chunks / {kept_dur:.2f}s "
                    f"of a {runtime.PREROLL_S:.1f}s ring, chunk VAD {prob:.2f})"
                )
                stream.pending.extend(kept)
                stream.pending_dur = kept_dur
            stream.last_speech = now

        # Auto-stop on sustained silence (silence_timeout_s, 0 = off). Measured
        # from the last speech chunk, or from session start if there was none —
        # a pressed-and-forgotten session ends too. Breaking here takes the
        # same teardown as a key-press stop: final commit below, then the
        # parent restores the ducked volume and clears state.
        since_speech = (
            stream.last_speech if stream.last_speech is not None else session_start
        )
        if (
            runtime.SILENCE_TIMEOUT_S > 0
            and now - since_speech >= runtime.SILENCE_TIMEOUT_S
        ):
            session_log.log(f"auto-stop: {now - since_speech:.0f}s of silence")
            break

        if stream.last_speech is None:
            # No word yet — retain the last preroll_s (not the whole pre-roll)
            # so a soft sentence onset isn't dropped before the first
            # VAD-positive chunk (#116).
            preroll.feed(chunk)
            continue

        stream.pending.append(chunk)
        # The chunk's own duration, not a fixed CHUNK_S: the EOF-tail buffer
        # can be partial (#795 — a source that ends mid-chunk), and a fixed
        # credit over-counted it by up to a whole chunk. Full chunks are
        # unaffected (CHUNK_BYTES // 4 samples at runtime.SR is CHUNK_S).
        stream.pending_dur += chunk.size / runtime.SR

        silent_for = now - stream.last_speech
        # One transcription round per TRANSCRIBE_EVERY_S wall time (GPU is
        # busy; this also avoids hammering when a round couldn't commit).
        if (
            now - stream.last_round_at
        ) >= runtime.TRANSCRIBE_EVERY_S and stream.pending_dur >= 0.2:
            if silent_for >= runtime.SILENCE_COMMIT_S:
                # You paused: commit the whole tail — end-of-sentence
                # punctuation lands here, with full context.
                round_fn(0.0, now)
            elif stream.pending_dur > runtime.MAX_PENDING_S:
                # Safety: something isn't finalising (e.g. the reading keeps
                # churning under the commit gate); force the current best
                # reading to commit so the session still makes progress.
                round_fn(0.3, now, force_commit=True)
            elif silent_for < 1.0 and stream.pending_dur >= runtime.MIN_PENDING_S:
                round_fn(runtime.COMMIT_LAG_S, now)


def run_session(reader, prepared=None):
    model, vad, provider, type_text = _prepare_session(prepared)
    engine = _Prepared(model, vad, provider, type_text)

    # ---- streaming state ----------------------------------------------------
    # The mutable state the loop and the round phases share lives in _Stream
    # (#700); the preroll ring is loop-local inside _stream_loop, and the
    # session clock serves both the loop and the teardown log.
    stream = _Stream()
    session_start = time.time()
    stream.blob_advance_at = (
        session_start  # the retention window starts at the clock's zero
    )

    # The loop calls the wrapper either way; only the engine differs.
    if provider.transcribe_words is not None:
        _round = _round_words  # adapter engines with word timestamps (#288)
    elif provider.has_word_timestamps:
        _round = _round_whisper  # whisper's faster-whisper path
    else:
        _round = _round_blob  # wordless engines

    def do_round(*args, **kwargs):
        # "Processing" is a published phase (#452): a decode round is
        # recognising/committing, not listening. State returns to
        # listening once speech has arrived, else ready — the model is
        # up by the first round (#649), so never back to "preparing".
        if not runtime.stop_requested():
            runtime.RUNTIME["state"] = "processing"
            state_files.write_live_state()
        try:
            return _round(stream, engine, *args, **kwargs)
        finally:
            if not runtime.stop_requested():
                runtime.RUNTIME["state"] = (
                    "listening" if stream.last_speech is not None else "ready"
                )
                state_files.write_live_state()

    _stream_loop(reader, stream, vad, do_round, session_start)

    # Freeze the buffer before deciding whether it is safe to finalise. Stop can arrive while a slow decode is still running.
    reader.close()

    # #1159: flush the in-flight tail after freezing the reader, not before.
    # The loop exits on the stop flag while the drainer has already buffered
    # the trailing utterance, and close() does not drain — so without this
    # the final commit decodes only what the loop read and the tail is
    # silently lost. The order matters: close() sets the closed flag under
    # the same lock the drainer extends the buffer with, so once it has run
    # the drainer can never add another chunk — a drain before close() would
    # leave a one-read window where a late chunk is buffered after the pop
    # and still lost. Readers that model no buffer (the test doubles) have
    # nothing to flush, hence the guarded call.
    drain = getattr(reader, "drain_buffer", None)
    if drain is not None:
        tail = drain()
        if tail is not None and tail.size:
            stream.pending.append(tail)
            stream.pending_dur += tail.size / runtime.SR

    def _cancel_discard():
        # Cancel (#458): discard everything held for this session — the pending
        # audio (the final commit below is skipped) and the uncommitted words —
        # and deliver nothing. The parent (``tays cancel``) removes the pid and
        # clears the live/level state under the lock; engine.main's finally
        # clears live.json. Fact-only log (char counts, never content); exit 3
        # = session ended, nothing delivered. The discard is the user's
        # explicit intent.
        session_log.log(f"cancel: discarding pending audio ({stream.pending_dur:.1f}s)")

    if runtime.cancel_requested():
        _cancel_discard()
        return 3

    # final commit of anything pending
    do_round(0.0, time.time())
    # Cancel can land while the final decode runs — stop asked to finalise and
    # cancel arrived mid-flight. The commit guard above already refused the
    # injection, so re-check and discard with the same semantics.
    if runtime.cancel_requested():
        _cancel_discard()
        return 3
    stream.committed = _finalise_whole_transcript(stream.committed)
    stream.committed = _cleanup_model_pass(stream.committed)
    _record_transcript_history(stream.committed)
    # Copy-on-end (#920): before the swap decision, so a failed swap can
    # name the clipboard instead of the capture panel — and so a
    # successful copy cancels the #429 restore below.
    copied_for_end = _copy_on_end(stream.committed)
    # Replace-at-end (#468): swap the finalised span before the done signal —
    # the swap is part of delivery, and a failed swap must notify (D4).
    _replace_at_end(
        stream.typed_span,
        stream.committed,
        stream.typed_any,
        stream.copied_any,
        copied_for_end,
    )
    if not runtime.stop_requested():
        if stream.typed_any or stream.copied_any:
            typing.notify_done()
        elif stream.last_speech is not None:
            # #796: speech was heard but nothing reached the field (the
            # holder died on an engine without an in-process fallback, an
            # injection failed, a reading was dropped). Never claim
            # success — report the outcome; the reason is in the log.
            typing.notify_undelivered()
        elif stream.source_ended is not None:
            # #869: the source died before any speech arrived — the user
            # was told "start speaking now", so permanent silence after
            # that promise is the #858 class. The reason rides the surface:
            # the reader's type-only facts (#804), never audio content. The
            # quiet exit (#796) belongs to intentional non-use — a user
            # stop never reaches this gate (the stop flag above), and a
            # session that simply heard nothing and ended stays quiet.
            typing.notify_session_failed(
                f"The audio source stopped before any speech was heard "
                f"({stream.source_ended}). Details are in the session log."
            )
    if stream.copied_any and not copied_for_end:
        # #429: hand the snapshot to the detached restore helper — it fires
        # after this process exits, so the session never lingers on its
        # lock. The notify_done() above reads the fallback state first.
        # #920: a successful copy-on-end copy cancels the handoff — the
        # clipboard is meant to hold the dictation text now, and the
        # helper's unchanged-guard could otherwise restore over it.
        typing.schedule_clipboard_restore()
    session_log.log(
        f"done in {time.time() - session_start:.1f}s "
        f"typed_any={stream.typed_any} copied_any={stream.copied_any}"
    )
    # 3 = session ended, nothing delivered (neither typed nor copied).
    return 0 if (stream.typed_any or stream.copied_any) else 3
