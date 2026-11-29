# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""Text and decoded-word helpers: normalisation, screen deltas, Whisper
hallucination stripping and word-level sanity guards. Pure functions over
text / word lists / VAD audio — no session state."""
import re

import numpy as np

from . import runtime


def norm(s):
    """Collapse any whitespace runs to single spaces."""
    return " ".join(s.split())


def render_delta(displayed, desired):
    """Keystrokes to rewrite what is on screen (`displayed`) into `desired`:
    (backspaces, suffix). The shared prefix is kept in place; everything
    after it is deleted and retyped — so a one-word fix costs a handful of
    keys, not a full re-type (issue #113)."""
    i, n = 0, min(len(displayed), len(desired))
    while i < n and displayed[i] == desired[i]:
        i += 1
    return len(displayed) - i, desired[i:]


def _wordkey(x):
    """Normalise a word for comparison: lowercase, keep [a-z0-9] and apostrophes."""
    return re.sub(r"[^a-z0-9']", "", x.lower())


def clean_hallucinations(text):
    """Strip Whisper hallucinations before typing:

    (0) repetition loops — under GPU contention the decode can lock onto a
        single token and emit it over and over ("Cl- Cl- Cl- Cl-", "you you
        you"). A run of the same word 2+ times (anywhere in the text) is
        dropped entirely: real dictation speech almost never says one word
        back-to-back twice.
    (1) stock "closing" phrases — Whisper inserts these *anywhere* it wants (it
        splices them mid-stream, not only at the end), so every contiguous
        occurrence is removed. Longest-first, so "i'll see you in the next
        video" wins over its suffix "see you in the next video" (no dangling
        word left behind).
    (2) a trailing exact "X X" repeat (the last K words duplicate the K before).

    Called at the single commit point, so it catches both the main transcribe
    pass and the tail-recovery re-transcribe.
    """
    words = norm(text).split()
    if not words:
        return ""

    # (0) drop repetition-loop runs: "cl cl cl" -> "", "option a still cl cl"
    #     -> "option a still". Whole run (incl. first copy) is dropped.
    kept, prev = [], None
    for w in words:
        k = _wordkey(w)
        if not k:                       # punctuation-only token: keep, no loop
            kept.append(w)
            continue
        if k == prev:
            if kept and _wordkey(kept[-1]) == k:
                del kept[-1]
            continue
        kept.append(w)
        prev = k
    words = kept

    # (1) remove stock hallucination phrases wherever they occur.
    tails = [[_wordkey(w) for w in p.split()] for p in runtime.WHISPER_HALLUCINATION_TAILS]
    tails.sort(key=len, reverse=True)
    changed = True
    while changed and words:
        changed = False
        keys = [_wordkey(w) for w in words]
        for t in tails:
            if not t or len(t) > len(keys):
                continue
            for i in range(len(keys) - len(t) + 1):
                if keys[i:i + len(t)] == t:
                    words = words[:i] + words[i + len(t):]
                    changed = True
                    break
            if changed:
                break

    # (2) dedup a trailing exact repeat: "X X" -> "X" (K words, K >= 2)
    n = len(words)
    if n:
        keys = [_wordkey(w) for w in words]
        for k in range(n // 2, 1, -1):
            if keys[-k:] == keys[-2 * k:-k]:
                words = words[:-k]
                break
    if not any(_wordkey(w) for w in words):
        return ""      # nothing but punctuation survived the stripping
    return " ".join(words)


def has_repetition_loop(words, min_run=3):
    """True if the same word occurs back-to-back `min_run` or more times —
    the signature of a degenerate beam-search decode ("Cl- Cl- Cl-").

    Two back-to-back is NOT enough to trip the CPU fallback: now that
    no_repeat_ngram_size blocks most loops at the source, a double occurrence
    is more often a Whisper segmentation stutter on a legit word (or a
    speaker stutter) than degeneration."""
    prev, run = None, 0
    for w in words:
        k = _wordkey(w)
        if not k:
            prev, run = None, 0
            continue
        run = run + 1 if k == prev else 1
        prev = k
        if run >= min_run:
            return True
    return False


def trim_fast_tail(words, min_span_s=0.10):
    """Drop a trailing run of words stamped faster than speech can go.

    Over trailing silence Whisper hallucinates a short closing word/phrase and
    stamps it implausibly fast — observed "All right." on 0.14 s (0.07 s/word)
    and a lone "you" on 0.08 s. Real speech can't sustain < ~0.1 s per word
    (even fast), so a trailing run that fast is a hallucination. Position-
    scoped to the tail: real words mid-sentence are never touched.
    """
    i = len(words)
    while i > 0 and (words[i - 1].end - words[i - 1].start) < min_span_s:
        i -= 1
    return words[:i]


def span_has_speech(vad, audio, start_s, end_s, min_prob=0.5):
    """VAD probability over one word's span of `audio` (word timestamps are
    relative to `audio`). Whisper can stamp a hallucinated word with plausible
    speed ("ships." on 0.18 s); if there is no speech energy in its span, it
    was invented over silence. A span too short to judge is kept."""
    s = max(0, int(start_s * runtime.SR))
    e = min(len(audio), int(end_s * runtime.SR))
    span = np.ascontiguousarray(audio[s:e], dtype=np.float32)
    if span.size < 512:          # too short to judge — keep the word
        return True
    rem = span.size % 512
    if rem:
        span = np.concatenate([span, np.zeros(512 - rem, dtype=np.float32)])
    return float(np.mean(vad(span))) >= min_prob


def guard_trailing(words, audio, vad):
    """Drop a trailing hallucination run from a decoded word list (timestamps
    relative to `audio`), shared by the main commit path and the tail
    recovery path:
    1) trim_fast_tail — stamped faster than speech can go;
    2) up to two words whose audio span has no VAD speech energy
       (invented over silence, e.g. "Hi." after a long pause).
    Returns the surviving words — possibly empty for a hallucination-only
    decode (the caller decides what to do with an empty result)."""
    words = trim_fast_tail(words)
    if len(words) > 1:
        dropped = 0
        while dropped < 2:
            w = words[-1]
            if span_has_speech(vad, audio, w.start, w.end):
                break
            words = words[:-1]
            dropped += 1
    return words


def speech_fraction(vad, audio):
    """Fraction of `audio` the VAD scores as speech (block prob >= 0.5).
    More robust than a mean when a region mixes real speech with silence:
    a silent tail scores ~0, a tail containing any real speech scores well
    above the recovery gate."""
    arr = np.ascontiguousarray(audio, dtype=np.float32)
    if arr.size < 512:
        return 0.0
    rem = arr.size % 512
    if rem:
        arr = np.concatenate([arr, np.zeros(512 - rem, dtype=np.float32)])
    probs = np.asarray(vad(arr), dtype=np.float64)
    return float(np.count_nonzero(probs >= 0.5) / probs.size)


def hotword_leak(text, min_distinct=3):
    """True if `text` contains at least `min_distinct` distinct hotwords —
    the signature of whisper re-emitting the hotword *prompt* as
    "transcription" (observed in the log: 'for the Linux, glue, productised,
    per-disk, for all the' stamped over 0.06 s of silence). Real dictation
    naming three-plus of your own hotwords in one breath is vanishingly
    unlikely, so a segment like that is dropped as a whole."""
    if len(runtime.HOTWORD_ENTRIES) < min_distinct:
        return False
    t = text.casefold()
    return sum(1 for h in runtime.HOTWORD_ENTRIES if h.casefold() in t) >= min_distinct
