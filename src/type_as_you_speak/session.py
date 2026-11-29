# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""The live dictation session: the streaming loop that retranscribes recent
audio and commits stable words while retaining sentence context.

`run_session` keeps its nested closures and shared streaming state intact —
only its *home* changes. Every tunable and helper it uses is read through the
owning module (runtime / text / models / audio / typing) so tests can patch
the owner.
"""
import os
import time

import numpy as np

from . import runtime, text, models, audio, typing


def _on_signal(signum, frame):
    runtime._stop["flag"] = True


def run_session(reader, t0, prepared=None):
    runtime.RUNTIME["state"] = "preparing"
    runtime._write_live_state()

    if prepared is None:
        models._preload_nvidia()
        model, vad = models.build_model(), models.get_vad()
    else:
        model, vad = prepared
    runtime._write_live_state()   # status/GUI/applet can now report the exact device
    runtime._log(f"engine pid={os.getpid()}")

    def warmup():
        try:
            model.transcribe(np.zeros(runtime.SR * 2, dtype=np.float32), language=runtime.LANG)
            # Warm the VAD model too: a cold first scoring on the first real
            # chunk is part of the onset-clip mechanism (#116).
            for _ in range(3):
                vad(np.zeros(runtime.SR, dtype=np.float32))
        except Exception:
            pass

    warmup()
    type_text, type_space, rewrite = typing.make_type()

    # ---- streaming state ----------------------------------------------------
    # pending: audio heard but not yet committed; re-transcribed each round.
    # committed: everything typed so far; seeds the next transcription as
    # context so Whisper continues your sentence instead of restarting it.
    # typed_total: the exact text currently on screen (committed + the live
    # preview tail) — provisional typing rewrites this in place, so we must
    # know precisely what is already there to compute each delta (#113).
    pending = []
    pending_dur = 0.0
    preroll = audio.Preroll(int(runtime.PREROLL_S * runtime.SR))   # pre-speech onset margin (#116)
    committed = ""
    typed_total = ""
    last_speech = None
    last_round_at = 0.0
    session_start = time.time()
    typed_any = False
    _cpu_fallback = [None]
    provisional_ok = [True]   # flips False if backspaces become unavailable
    prev_reading = [None]     # last round's word list — the commit gate's baseline

    def engage_cpu_fallback(reason):
        """Build the CPU fallback model once; every round after this uses it.
        Triggers: a GPU transcribe exception (OOM), or the GPU decode produced
        a repetition loop (it degenerates under VRAM/compute contention — e.g.
        Ollama serving on the same GPU). small.en int8: good quality, and the
        CPU isn't the scarce resource here."""
        if _cpu_fallback[0] is None:
            _cpu_fallback[0] = models._load_model("small.en", device="cpu",
                                                   compute_type="int8")
            runtime.RUNTIME.update(model="small.en", device="cpu")
            runtime._write_live_state()
            runtime._log(f"{reason} — cpu small.en for the rest of this session")

    def transcribe(audio_data, prompt):
        """GPU model first; if it OOMs mid-session (or was engaged as the
        fallback after unstable decodes), use the CPU model instead. Word
        timestamps let us commit at word granularity (only words older than
        the commit lag are finalised). no_repeat_ngram_size +
        condition_on_previous_text keep the decode from looping/re-emitting
        under GPU contention (config `no_repeat_ngram_size`,
        `condition_on_previous_text`)."""
        kwargs = dict(language=runtime.LANG, vad_filter=False, word_timestamps=True,
                      no_repeat_ngram_size=runtime.NO_REPEAT_NGRAM_SIZE,
                      condition_on_previous_text=runtime.CONDITION_ON_PREVIOUS_TEXT)
        if runtime.HOTWORDS:
            kwargs["hotwords"] = runtime.HOTWORDS
        if prompt:
            kwargs["initial_prompt"] = prompt

        def _decode(m):
            segments, info = m.transcribe(audio_data, **kwargs)
            # Inference runs when the segment generator is consumed.
            return list(segments), info

        if _cpu_fallback[0] is not None:
            return _decode(_cpu_fallback[0])
        try:
            return _decode(model)
        except Exception:
            engage_cpu_fallback("GPU transcribe failed")
            return _decode(_cpu_fallback[0])

    def speech_prob(chunk):
        arr = chunk
        rem = len(arr) % 512
        if rem:
            arr = np.concatenate([arr, np.zeros(512 - rem, dtype=np.float32)])
        probs = vad(arr)
        return float(np.mean(probs))

    def strip_echo(prompt_text, echo_text):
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

    def silence_bounds(segment, min_speech_s=0.5):
        """Sample range of the speech region (with small margins), or None if
        there is none (whisper hallucinates on pure silence)."""
        rem = len(segment) % 512
        arr = segment if not rem else np.concatenate(
            [segment, np.zeros(512 - rem, dtype=np.float32)])
        speech = np.where(np.asarray(vad(arr)) >= 0.5)[0]
        if len(speech) == 0:
            return None
        start = max(0, int(speech[0]) * 512 - 256)
        end = min(len(segment), int(speech[-1]) * 512 + 768)
        if end - start < runtime.SR * min_speech_s:
            return None
        return start, end

    def commit(new_text):
        """Type brand-new words after everything committed so far."""
        nonlocal committed, typed_any
        new_text = text.norm(new_text)
        if not new_text:
            return False
        lead = " " if committed else ""
        if type_text(lead + new_text):
            committed = text.norm(committed + lead + new_text)
            typed_any = True
            runtime._log(f"typed (+{len(new_text)} chars)")
            return True
        return False

    def do_round(commit_lag, now, force_commit=False):
        """Transcribe the pending audio; commit only the part older than
        `commit_lag`. The tail stays pending and is re-transcribed next round
        with more context, so words finalise with the sentence, not with our
        cut — that is what keeps punctuation and word choice accurate.
        `force_commit` (max-pending guard, final round) takes the current
        best reading whole — progress over purity."""
        nonlocal pending, pending_dur, last_round_at, committed, typed_total, typed_any, prev_reading
        if not pending:
            return
        audio = np.concatenate(pending)
        b = silence_bounds(audio)
        if b is None:
            pending, pending_dur = [], 0.0
            return
        start, end = b
        segment = audio[start:end]
        dur = (end - start) / runtime.SR
        if dur < runtime.MIN_PENDING_S:
            return
        # Decode prompt: prime whisper with what is already ON SCREEN (the
        # committed part plus any live preview) so it continues the sentence
        # instead of re-emitting it.
        prompt = None
        if typed_total or committed:
            base = typed_total or committed
            tail = base.split()[-runtime.PROMPT_TAIL_WORDS:]
            if tail:
                prompt = " ".join(tail)
        # Echo-strip anchor: the COMMITTED text only — the live preview tail
        # may still be revised, so stripping against the screen would drop
        # words that are on screen and about to be confirmed.
        commit_prompt = None
        if committed:
            tail = committed.split()[-runtime.PROMPT_TAIL_WORDS:]
            if tail:
                commit_prompt = " ".join(tail)
        runtime._log(f"round: lag={commit_lag:.1f}s region={start/runtime.SR:.2f}-{end/runtime.SR:.2f}s "
              f"dur={dur:.2f}s prompt={bool(prompt)}")
        try:
            segs, _ = transcribe(segment, prompt)
            segs = list(segs)
        except Exception as e:
            runtime._log(f"transcribe error: {type(e).__name__}")
            last_round_at = now
            return
        # Hotword prompt leak: whisper can re-emit the hotword prompt itself
        # as "transcription" (observed: 'for the Linux, glue, productised,
        # per-disk, for all the' over 0.06 s of silence). A segment naming
        # 3+ distinct hotwords is a leak — drop just that segment; the real
        # words around it survive.
        leaked = [s for s in segs if text.hotword_leak(s.text)]
        if leaked:
            for s in leaked:
                runtime._log(f"hotword leak dropped: {len(s.text.strip())} chars")
            segs = [s for s in segs if not text.hotword_leak(s.text)]
        last_round_at = now
        for s in segs:
            runtime._log(f"segment [{s.start:5.2f} -> {s.end:5.2f}]: {len(s.text.strip())} chars")
        words = [w for s in segs for w in (s.words or [])]
        if not words:
            runtime._log("no word timestamps — skipping round")
            return
        # Word-level stability: a word is finalised once it ended more than
        # `commit_lag` ago — exactly the Mac behaviour (words land a beat
        # after you say them, and the live tail re-transcribes next round
        # with more context). This also works for one long unbroken phrase,
        # where segment-end filtering could never finalise anything.
        limit = dur - commit_lag
        # Commit gate (#113, and now the append-only path too — #120): a word
        # may be COMMITTED (locked in + its audio consumed) only once it has
        # survived a re-decode — it appears in the previous round's reading
        # too — AND has crossed the commit lag. Whisper's reading of the same
        # audio can flip a boundary word between rounds ("Newcastle match" ->
        # "Newcastle mesh"), so a word seen in only one round is provisional:
        # in live-preview mode it is displayed (and quietly corrected), in
        # append-only mode it simply waits one round — either way, a word and
        # its contradictory revision can never both be committed.
        # force_commit (max-pending guard / final round) bypasses the gate
        # and takes the current best reading whole.
        all_words = text.guard_trailing(words, segment, vad)
        if not all_words:
            return                    # hallucination-only round — re-try next
        if commit_lag == 0.0 or force_commit:
            stable_words = all_words  # settle on the current best reading
        elif prev_reading[0] is None:
            stable_words = []         # first reading: display/hold, confirm next round
        else:
            # Contiguous confirmed prefix: scan from the first word while
            # each word survived the re-decode (it was in the previous
            # reading too). A single revised word in the middle stops the
            # scan — commits are always a prefix, because the audio is
            # consumed up to the last committed word.
            past_lag = [w for w in all_words if w.end <= limit]
            prev = {p.strip() for p in prev_reading[0]}
            i = 0
            while i < len(past_lag) and past_lag[i].word.strip() in prev:
                i += 1
            stable_words = past_lag[:i]
        prev_reading[0] = [w.word for w in all_words]
        parts = []
        for w in stable_words:
            p = w.word.strip()
            if not p:
                continue
            if p.startswith("-") and parts:
                parts[-1] += p          # "open" + "-source" -> "open-source"
            else:
                parts.append(p)
        # Degenerate-decode tripwire: the GPU is looping the same word (this
        # happens under VRAM/compute contention). The loop itself is stripped
        # by clean_hallucinations below; this switches the *session* to the CPU
        # model so the next rounds decode cleanly.
        if text.has_repetition_loop(parts):
            engage_cpu_fallback("GPU decode produced a repetition loop")
        stable_text = text.norm(" ".join(parts))
        covered = stable_words[-1].end if stable_words else 0.0
        if commit_prompt:
            stable_text = text.norm(strip_echo(commit_prompt, stable_text))
        # Provisional typing (#113): the model's current reading of the words
        # that are still tentative (newer than the commit lag). Showing it
        # live — and letting the next round revise it in place — is what makes
        # the sentence appear while it finalises. Off (provisional_typed =
        # false) it stays empty and behaviour is exactly the old append-only.
        tail_text = ""
        if runtime.PROVISIONAL_TYPED:
            stable_ids = {id(w) for w in stable_words}
            tail_parts = []
            for w in all_words:
                if id(w) in stable_ids:
                    continue
                p = w.word.strip()
                if not p:
                    continue
                if p.startswith("-") and tail_parts:
                    tail_parts[-1] += p
                else:
                    tail_parts.append(p)
            tail_text = text.norm(" ".join(tail_parts))

        # --- tail recovery (final commits only) ------------------------------
        # GPU decodes can silently stop before the audio does (observed with
        # medium.en under VRAM pressure — words vanish, or the whole segment
        # comes back empty). Re-transcribe the untranscribed tail primed with
        # what we already have — but ONLY if the VAD shows speech in it:
        # re-decoding a silent tail is exactly how whisper hallucinates a
        # closing word over your pause ("Hi." after "So be it." — observed
        # in the log). A silent tail is VAD-certified, so it is consumed.
        if commit_lag == 0.0 and dur - covered > 0.7:
            tail = segment[max(0, int(covered * runtime.SR)):]
            # Log the measured speech fraction either way: it is the
            # near-silence evidence for the stray-word investigation (#118)
            # — a fraction just over the 0.10 gate means we re-decoded a
            # mostly-silent tail.
            fraction = text.speech_fraction(vad, tail)
            if fraction >= runtime.TAIL_SPEECH_FRACTION:
                base = text.norm(committed + " " + stable_text)
                tail_prompt = " ".join(base.split()[-runtime.PROMPT_TAIL_WORDS:])
                runtime._log(f"tail recovery: {dur - covered:.2f}s untranscribed "
                      f"(speech {fraction:.2f})")
                try:
                    segs2 = list(transcribe(tail, tail_prompt)[0])
                except Exception as e:
                    segs2 = []
                    runtime._log(f"tail transcribe error: {type(e).__name__}")
                tw = text.guard_trailing([w for s in segs2 for w in (s.words or [])],
                                       tail, vad)
                t2 = text.norm(strip_echo(tail_prompt,
                                      " ".join(w.word.strip() for w in tw)))
                if t2:
                    stable_text = text.norm((stable_text + " " + t2).strip())
                    covered = dur
                    runtime._log(f"tail recovered: {len(t2)} chars")
            else:
                skipped = dur - covered
                covered = dur
                runtime._log(f"tail silent ({skipped:.2f}s, VAD {fraction:.2f}) — "
                      f"not re-decoded")

        # The full sentence as the model currently reads it: the finalised
        # part plus the tentative tail (empty in append-only mode).
        full_text = (text.norm((stable_text + " " + tail_text).strip())
                      if tail_text else stable_text)
        # Echo-strip the screen path too: the decode was primed with the
        # committed tail, so the model may re-emit a committed word at the
        # head of the reading — the screen must not repeat it.
        if commit_prompt and full_text:
            full_text = text.norm(strip_echo(commit_prompt, full_text))

        # Strip Whisper end-of-speech hallucinations before typing (a stock
        # closing line and/or a trailing "X X" repeat). If the region turned
        # out to be hallucination-only (whisper filling silence), drop the
        # covered audio so we don't re-transcribe the same silence and
        # re-hallucinate on every round.
        stable_text = text.clean_hallucinations(stable_text)
        full_text = text.clean_hallucinations(full_text)
        if not stable_text and stable_words:
            # The "finalised" words stripped away. Two very different
            # reasons: (a) a full re-echo of words already committed (the
            # decode was primed with them) — they are already on screen, so
            # advance the audio and let the tail render; (b) a genuine
            # hallucination over silence — drop the region and render
            # nothing, or we re-transcribe the same silence every round.
            drop = start + int(min(dur, covered) * runtime.SR) + 80
            keep = audio[drop:] if drop < len(audio) else np.zeros(0, dtype=np.float32)
            already_on_screen = bool(committed) and all(
                w.word.strip() in committed for w in stable_words)
            if not already_on_screen:
                pending, pending_dur = ([keep], keep.size / runtime.SR) if keep.size >= 1600 \
                    else ([], 0.0)
                runtime._log("hallucination-only region dropped (nothing typed)")
                return
            pending, pending_dur = ([keep], keep.size / runtime.SR) if keep.size >= 1600 \
                else ([], 0.0)
            runtime._log("committed re-echo dropped; tail still renders")
        if committed and (stable_text or full_text):
            # Continuation fixes: whisper treats every transcription as the
            # start of a new sentence, so it capitalises the first word and
            # sometimes prepends a stray period. Both are wrong mid-sentence.
            # (stable_text heads full_text, so the fixes apply to both.)
            head = (stable_text or full_text)[:1]
            if head in ".!?":
                if stable_text:
                    stable_text = text.norm(stable_text.lstrip(".!?"))
                full_text = text.norm(full_text.lstrip(".!?"))
                if not full_text:
                    return
            last_char = committed.rstrip()[-1]
            if last_char not in ".!?'\"" and head.isupper():
                if stable_text:
                    stable_text = stable_text[0].lower() + stable_text[1:]
                full_text = full_text[0].lower() + full_text[1:]
        if runtime.PROVISIONAL_TYPED and provisional_ok[0]:
            # Live preview (#113, v4): while you speak, the screen only GROWS
            # — new words are appended as the model reads them, at your
            # typing speed. When a later reading revises what is on screen we
            # touch nothing: the target app drops keys around erase+retype
            # bursts (2026-11-29 live tests, at both 20ms and 5ms), so there
            # are no mid-sentence corrections — the correction waits for the
            # settle.
            #
            # Settle (the one allowed correction): a round that commits words
            # (gate-confirmed: survived a re-decode + past the lag) or ends
            # the sentence (silence/final/force round) rewrites the screen to
            # the model's current best reading in one burst at typing speed,
            # while you have paused and the app is idle. That is when the
            # sentence settles. If the burst can't be delivered (ydotool
            # down) the on-screen text becomes the baseline and the session
            # goes append-only: the next round's echo-strip anchors on it, so
            # nothing on screen is typed twice and nothing is half-erased.
            if not full_text:
                return                        # nothing to show this round
            target = (full_text if not committed
                      else text.norm(committed + " " + full_text))
            if target != typed_total:
                if target.startswith(typed_total):
                    # Pure growth: append the new words at typing speed.
                    if not type_text(target[len(typed_total):]):
                        runtime._log(f"preview render failed "
                              f"(suffix={len(target) - len(typed_total)}c) — "
                              f"retrying next round")
                        return
                    typed_total = target
                elif stable_text or commit_lag == 0.0 or force_commit:
                    # Settle: this round commits words (or ends the sentence),
                    # so the final reading must be on screen — one rewrite
                    # burst (erase to the first difference + retype) at
                    # typing speed.
                    backspaces, suffix = text.render_delta(typed_total, target)
                    ok = rewrite(backspaces, suffix)
                    if not ok:
                        if backspaces:
                            provisional_ok[0] = False
                            # The erase may have landed; the retype did not.
                            # Resync our screen model to the erased state and
                            # continue append-only from there.
                            committed = text.norm(typed_total[:max(0, len(typed_total) - backspaces)])
                            runtime._log("rewrite unavailable — append-only for the "
                                  "rest of this session")
                            # Deliver this round's words through the
                            # append-only path so the sentence still
                            # completes (degraded mode: never a half-erased
                            # sentence, never a stuck one).
                            if not commit(stable_text):
                                return
                            drop = start + int(min(dur, covered) * runtime.SR) + 80
                            keep = audio[drop:] if drop < len(audio) else np.zeros(0, dtype=np.float32)
                            pending, pending_dur = ([keep], keep.size / runtime.SR) if keep.size >= 1600 else ([], 0.0)
                        else:
                            runtime._log(f"settle render failed (suffix={len(suffix)}c) "
                                  "— retrying next round")
                        return
                    typed_total = target
                    runtime._log(f"settle: screen settled to {len(target)}c "
                          f"({backspaces} erased, {len(suffix)} typed)")
                else:
                    # The preview reading churned and nothing commits this
                    # round: hold the screen. The correction settles on the
                    # next committing/silence round.
                    runtime._log(f"preview churned — screen holds "
                          f"({len(typed_total)}c on screen, {len(target)}c read)")
            if stable_text:
                committed = (text.norm(committed + " " + stable_text)
                              if committed else text.norm(stable_text))
                typed_any = True
                runtime._log(f"preview: finalised +{len(stable_text)}c, "
                      f"tentative {len(tail_text)}c")
                # Drop the covered audio; keep the rest (a little overlap so
                # the boundary word can't be lost) for the next round.
                drop = start + int(min(dur, covered) * runtime.SR) + 80
                keep = audio[drop:] if drop < len(audio) else np.zeros(0, dtype=np.float32)
                if keep.size >= 1600:
                    pending, pending_dur = [keep], keep.size / runtime.SR
                else:
                    pending, pending_dur = [], 0.0
            else:
                runtime._log(f"preview: {len(full_text)}c on screen, "
                      f"nothing finalised yet")
            return
        if not commit(stable_text):
            return
        # Drop the covered audio; keep the rest (a little overlap so the
        # boundary word can't be lost) for the next round.
        drop = start + int(min(dur, covered) * runtime.SR) + 80
        keep = audio[drop:] if drop < len(audio) else np.zeros(0, dtype=np.float32)
        if keep.size >= 1600:
            pending, pending_dur = [keep], keep.size / runtime.SR
        else:
            pending, pending_dur = [], 0.0

    while not runtime._stop["flag"]:
        elapsed = time.time() - session_start
        if elapsed > runtime.MAX_SESSION_S:
            runtime._log("max session time reached")
            break
        chunk = reader.read_chunk(timeout_s=1.0)
        if chunk is None:
            runtime._log(f"audio source ended: drain={getattr(reader, '_drain_exit', '?')}, "
                  f"buf={len(reader._buf)}b, thread_alive={reader._thread.is_alive()}")
            break
        if chunk.size == 0:
            continue
        if not runtime._stop["flag"] and runtime.RUNTIME["state"] != "listening":
            runtime.RUNTIME["state"] = "listening"
            runtime._write_live_state()
            runtime._log(f"ready in {time.time() - t0:.2f}s — speak now")
            typing.notify_ready()
        now = time.time()
        # Test mode: DICTATE_WAV + DICTATE_REALTIME=1 paces file playback
        # like a live mic, so the round/commit logic behaves realistically.
        if reader._src and os.environ.get("DICTATE_REALTIME"):
            time.sleep(runtime.CHUNK_S)

        prob = speech_prob(chunk)
        if prob >= runtime.VAD_THRESHOLD:
            if last_speech is None:
                # First speech of the session: seed pending with the retained
                # pre-roll so a soft sentence onset isn't lost (#116), and log
                # the window so any residual clip is measurable.
                kept, kept_dur = preroll.pop()
                runtime._log(f"first speech after {now - session_start:.2f}s "
                      f"(pre-roll kept {len(kept)} chunks / {kept_dur:.2f}s "
                      f"of a {runtime.PREROLL_S:.1f}s ring, chunk VAD {prob:.2f})")
                pending.extend(kept)
                pending_dur = kept_dur
            last_speech = now

        # Auto-stop on sustained silence (silence_timeout_s, 0 = off). Measured
        # from the last speech chunk, or from session start if there was none —
        # a pressed-and-forgotten session ends too. Breaking here takes the
        # same teardown as a key-press stop: final commit below, then the
        # parent restores the ducked volume and clears state.
        since_speech = last_speech if last_speech is not None else session_start
        if runtime.SILENCE_TIMEOUT_S > 0 and now - since_speech >= runtime.SILENCE_TIMEOUT_S:
            runtime._log(f"auto-stop: {now - since_speech:.0f}s of silence")
            break

        if last_speech is None:
            # No word yet — retain the last preroll_s (not the whole pre-roll)
            # so a soft sentence onset isn't dropped before the first
            # VAD-positive chunk (#116).
            preroll.feed(chunk)
            continue

        pending.append(chunk)
        pending_dur += runtime.CHUNK_S

        silent_for = now - last_speech
        # One transcription round per TRANSCRIBE_EVERY_S wall time (GPU is
        # busy; this also avoids hammering when a round couldn't commit).
        if (now - last_round_at) >= runtime.TRANSCRIBE_EVERY_S and pending_dur >= 0.2:
            if silent_for >= runtime.SILENCE_COMMIT_S:
                # You paused: commit the whole tail — end-of-sentence
                # punctuation lands here, with full context.
                do_round(0.0, now)
            elif pending_dur > runtime.MAX_PENDING_S:
                # Safety: something isn't finalising (e.g. the reading keeps
                # churning under the commit gate); force the current best
                # reading to commit so the session still makes progress.
                do_round(0.3, now, force_commit=True)
            elif silent_for < 1.0 and pending_dur >= runtime.MIN_PENDING_S:
                do_round(runtime.COMMIT_LAG_S, now)

    # final commit of anything pending
    do_round(0.0, time.time())
    if not runtime._stop["flag"]:
        typing.notify_done()
    reader.close()
    runtime._log(f"done in {time.time() - session_start:.1f}s typed_any={typed_any}")
    return 0 if typed_any else 3  # 3 = session ended, nothing typed
