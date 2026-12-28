# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""Text and decoded-word helpers: normalisation, Whisper hallucination
stripping and word-level sanity guards. Pure functions over text / word
lists / VAD audio — no session state."""

import re
from collections.abc import Callable, Iterable
from typing import Protocol

import numpy as np

from . import runtime, session_log


class _DecodedWord(Protocol):
    """A decoded word stamped with audio-relative timestamps — the shape a
    whisper segment word has. Structural on purpose: callers and tests may
    pass any object carrying ``.start``/``.end``."""

    start: float
    end: float


# One VAD pass over float32 audio: per-frame probabilities out. The code
# re-wraps whatever comes back with np.asarray, so the element type is not
# pinned down here.
_Vad = Callable[[np.ndarray], object]


def norm(s: str) -> str:
    """Collapse any whitespace runs to single spaces."""
    return " ".join(s.split())


def _wordkey(x: str) -> str:
    """Normalise a word for comparison: lowercase, keep [a-z0-9] and apostrophes."""
    return re.sub(r"[^a-z0-9']", "", x.lower())


def word_keys(s: str) -> frozenset[str]:
    """The comparison word-keys of a text, as a set (#678): the house
    normalisation (``_wordkey``) applied to every whitespace-separated
    word, punctuation-only words dropped. Surfaces that compare texts
    share one normalisation — echo stripping compares word runs
    (``split_on_screen_prefix``), the history map compares word sets."""
    return frozenset(k for k in (_wordkey(w) for w in s.split()) if k)


def split_on_screen_prefix(source: str, candidate: str) -> tuple[str, str]:
    """Split `candidate` into (echo, remainder) at its longest leading run of
    words that already appears as one contiguous run in `source`.

    A context-primed decode can re-emit a middle chunk of its priming text
    instead of the audio it was given; strip_echo only catches echoes
    aligned at the prompt tail, so a mid-phrase echo slips through and
    would type a duplicate of words already on screen (#474). The blob
    commit path uses it for the same shape: its wall-time window re-decodes
    committed audio from the utterance head, and the re-emission is not
    prompt-tail-aligned either (#726). Runs shorter than two words are
    never treated as echo: a single-word coincidence with earlier text is
    far more likely genuine speech, and dropping a real word is the worse
    failure."""
    cw = [_wordkey(w) for w in source.split()]
    words = candidate.split()
    sw = [_wordkey(w) for w in words]
    for k in range(min(len(sw), len(cw)), 1, -1):
        run = sw[:k]
        if not all(run):  # punctuation-only token: no reliable match
            continue
        if any(cw[i : i + k] == run for i in range(len(cw) - k + 1)):
            return " ".join(words[:k]), " ".join(words[k:])
    return "", candidate


def clean_hallucinations(text: str) -> str:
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
        if not k:  # punctuation-only token: keep, no loop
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
    tails = [
        [_wordkey(w) for w in p.split()] for p in runtime.WHISPER_HALLUCINATION_TAILS
    ]
    tails.sort(key=len, reverse=True)
    changed = True
    while changed and words:
        changed = False
        keys = [_wordkey(w) for w in words]
        for t in tails:
            if not t or len(t) > len(keys):
                continue
            for i in range(len(keys) - len(t) + 1):
                if keys[i : i + len(t)] == t:
                    words = words[:i] + words[i + len(t) :]
                    changed = True
                    break
            if changed:
                break

    # (2) dedup a trailing exact repeat: "X X" -> "X" (K words, K >= 2)
    n = len(words)
    if n:
        keys = [_wordkey(w) for w in words]
        for size in range(n // 2, 1, -1):
            if keys[-size:] == keys[-2 * size : -size]:
                words = words[:-size]
                break
    if not any(_wordkey(w) for w in words):
        return ""  # nothing but punctuation survived the stripping
    return " ".join(words)


def finalise_transcript(text_: str) -> str:
    """Whole-dictation finalisation (#468): the full-text pass that per-segment
    cleaning cannot do.

    Per-segment cleaning runs clean_hallucinations on each committed chunk in
    isolation, so it is blind to artifacts that span a commit boundary: a
    repetition loop whose halves landed in two commits, a stock closing phrase
    split mid-phrase, a trailing repeat broken across the boundary. This runs
    the same trusted cleaner over the whole committed transcript, so those are
    caught too, and replace-at-end swaps the result into the field.

    Returns the finalised text — identical to the input when there is nothing
    to clean (the common case), so replace-at-end correctly does nothing.
    Deliberately narrow: it only removes what clean_hallucinations already
    trusts. It does not guess at invented words — that evidence-based class
    (#470) needs speech-presence evidence, not a text pass.
    """
    return clean_hallucinations(text_)


def has_repetition_loop(words: list[str], min_run: int = 3) -> bool:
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


def trim_fast_tail(
    words: list[_DecodedWord], min_span_s: float = 0.10
) -> list[_DecodedWord]:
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


def pad_to_vad_frames(arr: np.ndarray) -> np.ndarray:
    """Zero-pad to a whole number of VAD frames (#800 — the one idiom):
    Silero scores in ``runtime.VAD_FRAME``-sample frames and asserts a
    frame-multiple input; 16000 % 512 = 128, so a ragged tail is padded
    (#645). Every VAD caller pads through this."""
    rem = arr.size % runtime.VAD_FRAME
    if not rem:
        return arr
    return np.concatenate([arr, np.zeros(runtime.VAD_FRAME - rem, dtype=np.float32)])


def _span_peak(
    vad: _Vad, audio: np.ndarray, start_s: float, end_s: float
) -> float | None:
    """Peak VAD probability over a word's audio-relative span, or None when
    the span is too short to judge (< one VAD frame).

    Peak (not mean): a word timestamp extending into trailing silence must
    not have its genuine speech diluted below the threshold. Padding to a
    whole frame keeps the frame grid aligned for spans that start or end
    mid-frame."""
    s = max(0, int(start_s * runtime.SR))
    e = min(len(audio), int(end_s * runtime.SR))
    span = np.ascontiguousarray(audio[s:e], dtype=np.float32)
    if span.size < runtime.VAD_FRAME:
        return None
    return float(np.max(np.asarray(vad(pad_to_vad_frames(span)))))


def span_has_speech(
    vad: _Vad, audio: np.ndarray, start_s: float, end_s: float, min_prob: float = 0.5
) -> bool:
    """Check whether a word's audio-relative span contains a speech frame; keep spans too short to judge.

    Peak VAD preserves speech whose word timestamp extends into trailing silence, where a mean would dilute its score. Pure-silence hallucinations remain below threshold.
    """
    peak = _span_peak(vad, audio, start_s, end_s)
    return True if peak is None else peak >= min_prob


def _speech_frames(vad: _Vad, audio: np.ndarray) -> np.ndarray:
    """One continuous VAD pass over `audio`, padded to whole 512-sample frames.

    Words must be judged from a single continuous pass, not from isolated
    per-word slices: the VAD is stateful, and a slice that starts mid-speech
    under-reads genuine soft words. Measured on the 121-127105-0023
    recognition fixture: one spoken word read 0.39 from an isolated slice
    where the continuous grid — the reading the rest of the session uses
    (silence_bounds, speech_fraction) — heard 0.98 over the same samples."""
    arr = np.ascontiguousarray(audio, dtype=np.float32)
    return np.asarray(vad(pad_to_vad_frames(arr)), dtype=np.float32)


def guard_trailing(
    words: list[_DecodedWord], audio: np.ndarray, vad: _Vad
) -> list[_DecodedWord]:
    """Drop every decoded word the VAD cannot hear, wherever it appears
    (timestamps relative to `audio`), shared by the main commit path and the
    tail recovery path:
    1) trim_fast_tail — stamped faster than speech can go;
    2) every word whose audio span carries no VAD speech energy (#470):
       Whisper fills pauses/breath/low-level noise inside a decoded region
       with stock closing phrases ("thank you", "we'll see you in the last
       few slides"), mid-stream as well as trailing, and in runs longer than
       the old two-word tail check could drop. The evidence is per word: a
       word survives iff its span contains a speech frame (peak VAD, read
       from one continuous pass — see _speech_frames) or is too short to
       judge — soft real speech is kept, invented words over silence are
       not. This is speech presence, not a phrase list: common words the
       speaker actually said survive wherever they occur.

    Each drop leaves a numeric trace in the live log (timing + VAD score —
    never the word itself) so one evidence dictation attributes what the
    gate removed. Returns the surviving words — possibly empty for a
    hallucination-only decode (the caller decides what to do with an empty
    result)."""
    words = trim_fast_tail(words)
    if not words:
        return []
    grid = _speech_frames(vad, audio)
    kept = []
    for w in words:
        s = max(0, int(w.start * runtime.SR))
        e = min(len(audio), int(w.end * runtime.SR))
        if e - s < runtime.VAD_FRAME:  # too short to judge — keep the word
            kept.append(w)
            continue
        peak = float(np.max(grid[s // runtime.VAD_FRAME : -(-e // runtime.VAD_FRAME)]))
        if peak >= 0.5:
            kept.append(w)
            continue
        session_log.log(f"word gate: dropped {w.start:.2f}-{w.end:.2f}s vad={peak:.2f}")
    return kept


def speech_fraction(vad: _Vad, audio: np.ndarray) -> float:
    """Fraction of `audio` the VAD scores as speech (block prob >= 0.5).
    More robust than a mean when a region mixes real speech with silence:
    a silent tail scores ~0, a tail containing any real speech scores well
    above the recovery gate."""
    arr = np.ascontiguousarray(audio, dtype=np.float32)
    if arr.size < runtime.VAD_FRAME:
        return 0.0
    probs = np.asarray(vad(pad_to_vad_frames(arr)), dtype=np.float64)
    return float(np.count_nonzero(probs >= 0.5) / probs.size)


def hotword_leak(text: str, min_distinct: int = 3) -> bool:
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


# ---- dictation cleanup (tier 1: local rules — no model, no network) ----------
# Applied to committed text before typing when cleanup_text is on (#454).
# Everything here is pure and local, and the rules are deliberately
# conservative: a kept filler is better than a removed word the user meant.
# The built-in phrases are English; the filler list is user-editable for any
# language. This pass is per committed segment, and deliberately stays that
# way: the whole-dictation finalisation (#468, ``finalise_transcript``) is
# narrow on purpose — it re-runs the hallucination cleaner over the full
# transcript (every removal there is local and safe whole-text), but NOT
# these rules: "never mind" and the drop-after rule cut everything after the
# match, which is only safe within one segment.


def _phrase_pattern(phrase: str) -> re.Pattern[str] | None:
    """Word-boundary pattern for a filler/rule phrase, or None if unusable.

    Boundaries exclude letters, digits and apostrophes (so "dumb" never
    matches "um"), and a following hyphen+letter (so "uh-oh" never matches
    "uh"). Whitespace inside the phrase matches any run of spaces/tabs.
    """
    words = phrase.split()
    if not words:
        return None
    body = r"\s+".join(re.escape(word) for word in words)
    return re.compile(
        r"(?<![A-Za-z0-9'])" + body + r"(?![A-Za-z0-9']|-(?=[A-Za-z]))",
        re.IGNORECASE,
    )


def _tidy_gaps(s: str) -> str:
    """Repair punctuation artefacts a removal can leave behind.

    "go, um, to" -> "go, to"; "Hello um." -> "Hello."; a dangling leading
    mark ("Um. Hello" -> ". Hello") loses it. Whitespace is normalised; no
    other re-punctuation is attempted.
    """
    s = re.sub(r"([.,;:])\s+\1", r"\1", s)  # ", ," -> ","
    s = re.sub(r"\s+([.,;:!?])", r"\1", s)  # " ." -> "."
    s = norm(s)
    return re.sub(r"^[.,;:!?—–\s]+", "", s)  # dangling leading mark


def clean_fillers(text_: str, fillers: Iterable[str] | None) -> str:
    """Drop filler words/phrases that stand alone, then tidy the gaps.

    Returns the cleaned text — possibly empty (a filler-only segment), in
    which case there is nothing to type.
    """
    s = text_
    for entry in fillers or ():
        entry = str(entry).strip()
        if not entry:
            continue
        pattern = _phrase_pattern(entry)
        if pattern is None:
            continue
        s = pattern.sub(" ", s)
    return _tidy_gaps(s)


# Built-in self-corrections (always on when cleanup is enabled). Both are
# deliberately narrow: the discourse marker "I mean," (comma after) is NOT a
# correction and is left alone, a comma-only "X, I mean Y" is left alone (the
# dash is what marks a correction), and "never mind, ..." with a restart is
# kept — when in doubt, keep both halves.
_MEAN_RE = re.compile(r"^(.+?)\s+(?:[—–]|-(?=\s))\s+[Ii]\s+[Mm]ean\s+(?!,)(.+)$")


def _apply_mean_correction(s: str) -> str:
    """Resolve "X — I mean Y" to Y (dash-delimited only). Chained
    corrections ("A — I mean B — I mean C") resolve innermost-first."""
    for _ in range(3):
        new = _MEAN_RE.sub(lambda m: m.group(2), s, count=1)
        if new == s:
            break
        s = new
    return s


_NEVERMIND_RE = re.compile(r"^(.*?)(?:[Aa]ctually,?\s+)?[Nn]ever mind\b(?!-)(.*)$")


def _apply_nevermind(s: str) -> str:
    """Drop a "never mind" retraction and everything after it in the segment.

    The cluster ("actually,") goes too. A restart — "never mind, let's ..."
    — is kept whole: the comma marks a change of course, not a retraction.
    "never mind-blowing" never matches (the hyphen guard).
    """
    m = _NEVERMIND_RE.match(s)
    if not m:
        return s
    prefix, rest = m.group(1), m.group(2)
    if rest.lstrip().startswith(","):
        return s
    prefix = re.sub(r"\s+[Aa]ctually$", "", prefix)
    return re.sub(r"[,;:\s]+$", "", prefix)


def apply_user_rules(s: str, rules: Iterable[tuple[str, str]] | None) -> str:
    """Apply the user's ``drop-after:`` / ``keep-after:`` rules, in order.

    First match per rule; ``keep-after`` needs something before the phrase
    (nothing to correct otherwise). A phrase never matches inside a word —
    the same boundaries as fillers.
    """
    for directive, phrase in rules or ():
        pattern = _phrase_pattern(phrase)
        if pattern is None:
            continue
        m = pattern.search(s)
        if not m:
            continue
        if directive == "drop-after":
            s = s[: m.start()]
            s = re.sub(r"[,;:\s]+$", "", s)  # the cut clause's joiner dangles
        else:
            if not s[: m.start()].strip():
                continue
            s = s[m.end() :]
        s = _tidy_gaps(s)
        if not s:
            break
    return s


def cleanup_dictation(
    text_: str,
    fillers: Iterable[str] | None = (),
    rules: Iterable[tuple[str, str]] | None = (),
) -> str:
    """The tier-1 cleanup pass over one committed segment (#454).

    Order: fillers -> built-in self-corrections -> user rules -> tidy.
    Returns the cleaned text; "" means the segment carries nothing worth
    typing (the caller still advances the audio — see session.commit).
    """
    s = clean_fillers(text_, fillers)
    if not s:
        return ""
    s = _apply_nevermind(_apply_mean_correction(s))
    s = apply_user_rules(s, rules)
    s = norm(s)
    if not any(ch.isalnum() for ch in s):
        return ""
    return s


def apply_replacements(s: str, replacements: Iterable[tuple[str, str]] | None) -> str:
    """Apply the user's substitution table to one committed segment (#457).

    Each entry is a (source, target) pair: every occurrence of the source
    in the segment is written as the target, exactly as written. Matching
    is case-insensitive and word-boundary based (the same pattern as the
    fillers — dictated text has unreliable casing, and 'doc' must never
    match 'doctor').

    Conservative semantics: matches are found on the text entering this
    pass only, so a substitution's output is never re-substituted (a target
    containing another rule's source — "Node.js" holding "js" — stays
    intact). Overlapping matches resolve earliest start first, then longest
    source (the table is length-sorted, so input order breaks ties). An
    empty target removes the phrase, and the gaps a removal leaves behind
    are tidied the same way the cleanup pass tidies them.
    """
    ordered = sorted(replacements or (), key=lambda pair: -len(str(pair[0])))
    matches = []
    for index, (source, target) in enumerate(ordered):
        source = str(source).strip()
        target = str(target)
        if not source:
            continue
        pattern = _phrase_pattern(source)
        if pattern is None:
            continue
        for m in pattern.finditer(s):
            matches.append((m.start(), m.end(), index, target))
    if not matches:
        return s
    # Non-overlapping picks: earliest start first; at the same start the
    # longer source wins (ordered is length-sorted, so the index is it).
    matches.sort(key=lambda hit: (hit[0], hit[2]))
    pieces = []
    cursor = 0
    removed = False
    for start, end, _index, target in matches:
        if start < cursor:
            continue  # overlaps an earlier pick
        pieces.append(s[cursor:start])
        pieces.append(target if target else " ")
        cursor = end
        removed = removed or not target
    pieces.append(s[cursor:])
    s = "".join(pieces)
    if removed:
        s = _tidy_gaps(s)
    return s
