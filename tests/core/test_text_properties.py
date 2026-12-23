"""Property-based tests for the text.py cleaning pipeline (#438).

The four stages the issue names — hallucination stripping, repetition-loop
detection, whitespace collapsing and the hotword-leak check — decide what
text the user sees, so example-based tests alone can miss a regression in a
combination nobody wrote down. The properties below run over generated
synthetic inputs only (never real dictation, per the privacy rule), with
deterministic seeds so CI and local runs explore the same examples, and no
failure output can carry private content: every string here is invented.
"""

import re
from unittest import mock

from hypothesis import given, settings, strategies as st

from type_as_you_speak import runtime, text

# Deterministic seeds (#438): derandomize derives each test's example stream
# from the test itself, so CI and local runs explore the same examples. The
# example database is off because a deterministic stream makes replay
# redundant — and keeps the checkout free of .hypothesis state. The deadline
# is off because these are microseconds of pure string work but shared CI
# runners vary in load; a timing flake would be noise, not signal.
settings.register_profile(
    "tays",
    derandomize=True,
    database=None,
    deadline=None,
)
settings.load_profile("tays")

# Synthetic vocabulary. The small pool makes repeated words, loop signatures
# and phrase collisions arise naturally; every token is invented for these
# tests — never dictation content, real hotwords or anything a user said.
_VOCAB = [
    "alpha",
    "beta",
    "gamma",
    "delta",
    "cl",
    "you",
    "the",
    "a",
    "b",
    "...",
    ",",
    "!!",
    "'s",
    "x-y",
    "123",
]

# Invented stock phrases for the hallucination-tail path (including a
# punctuation-only tail, which the cleaner must skip).
_FAKE_TAILS = ["alpha beta", "cl you delta", "..."]


@st.composite
def _dictation_like(draw):
    """Decode-like text: a short run of vocabulary tokens separated by
    arbitrary whitespace, with optional leading/trailing whitespace."""
    parts = []
    for _ in range(draw(st.integers(0, 14))):
        parts.append(draw(st.sampled_from([" ", "  ", "\t", "\n", " \t "])))
        parts.append(draw(st.sampled_from(_VOCAB)))
    parts.append(draw(st.sampled_from(["", " ", "\n", "  "])))
    return "".join(parts)


def _is_subsequence(sub: list[str], full: list[str]) -> bool:
    it = iter(full)
    return all(any(item == tok for tok in it) for item in sub)


# ---- hallucination stripping: deletion only -----------------------------------


@given(_dictation_like())
def test_clean_hallucinations_never_introduces_a_word(source):
    # The cleaner may only delete: every word it keeps was already there,
    # verbatim (#438).
    with mock.patch.object(runtime, "WHISPER_HALLUCINATION_TAILS", _FAKE_TAILS):
        cleaned = text.clean_hallucinations(source)
    assert set(cleaned.split()) <= set(source.split())


@given(_dictation_like())
def test_clean_hallucinations_only_deletes_in_order(source):
    # Deletion keeps order too: the surviving words are a subsequence of the
    # input's words, so no stage can reorder what the user sees.
    with mock.patch.object(runtime, "WHISPER_HALLUCINATION_TAILS", _FAKE_TAILS):
        cleaned = text.clean_hallucinations(source)
    assert _is_subsequence(cleaned.split(), source.split())


# ---- repetition-loop detection: agreement with a brute-force scan --------------


def _wordkey_mirror(word: str) -> str:
    """The detector's normalisation, spelled out here so the brute-force
    scan stays an independent reading of the contract rather than a call
    into the implementation."""
    return re.sub(r"[^a-z0-9']", "", word.lower())


def _brute_force_loop(words: list[str], min_run: int) -> bool:
    """Window scan: True iff any window of `min_run` consecutive words
    shares one non-empty word key."""
    keys = [_wordkey_mirror(w) for w in words]
    return any(
        keys[i] and keys[i : i + min_run] == [keys[i]] * min_run
        for i in range(len(keys) - min_run + 1)
    )


@given(
    st.lists(
        st.sampled_from(_VOCAB + ["Cl", "CL", "cl!", "Alpha", "123!", "x-y!", "'S"]),
        max_size=16,
    ),
    st.integers(min_value=1, max_value=5),
)
def test_has_repetition_loop_agrees_with_brute_force(words, min_run):
    # Case and punctuation variants of one word are one run for both the
    # detector and the scan; punctuation-only tokens break the run.
    assert text.has_repetition_loop(words, min_run) == _brute_force_loop(words, min_run)


# ---- whitespace collapsing ------------------------------------------------------


@st.composite
def _whitespace_heavy(draw):
    """Words separated by arbitrary whitespace runs — including the Unicode
    spaces str.split() also treats as whitespace."""
    parts = []
    for _ in range(draw(st.integers(0, 10))):
        parts.append(
            draw(
                st.sampled_from(
                    [" ", "\t", "\n", "\r\n", "  ", "\u00a0", "\u2003", " \t\n"]
                )
            )
        )
        parts.append(draw(st.sampled_from(["a", "bb", "ccc", "dddd", "eeeee"])))
    parts.append(draw(st.sampled_from(["", " ", "\n", "\t "])))
    return "".join(parts)


@given(_whitespace_heavy())
def test_whitespace_collapsing_is_idempotent(source):
    once = text.norm(source)
    assert text.norm(once) == once


@given(st.text())
def test_whitespace_collapsing_preserves_words_on_any_text(source):
    # norm() may change the whitespace between words but never the words
    # themselves: the token list is preserved exactly, the output carries
    # single spaces only, and collapsing twice changes nothing.
    once = text.norm(source)
    assert once.split() == source.split()
    assert once == " ".join(once.split())
    assert text.norm(once) == once


# ---- hotword-leak detection: the distinct threshold -----------------------------

_HOTWORDS = ["alpha", "bravo", "charlie", "delta", "echo"]
_OTHER_WORDS = ["the", "quick", "brown", "fox", "opens", "session", "..."]


def _casing(word: str):
    return st.sampled_from([word, word.upper(), word.capitalize()])


@st.composite
def _hotword_list(draw):
    """A unique set of configured hotwords in random casing: the check is
    case-insensitive on both sides, and a real config lists distinct terms."""
    chosen = draw(st.lists(st.sampled_from(_HOTWORDS), unique=True))
    return [draw(_casing(h)) for h in chosen]


@st.composite
def _hotword_text(draw):
    """Synthetic segment text: filler words with hotword instances sprinkled
    in random casing."""
    tokens = []
    for _ in range(draw(st.integers(0, 8))):
        if draw(st.booleans()):
            tokens.append(draw(_casing(draw(st.sampled_from(_HOTWORDS)))))
        else:
            tokens.append(draw(st.sampled_from(_OTHER_WORDS)))
    return " ".join(tokens)


@given(_hotword_list(), _hotword_text(), st.integers(min_value=1, max_value=5))
def test_hotword_leak_only_fires_at_the_distinct_threshold(
    entries, segment, min_distinct
):
    with mock.patch.object(runtime, "HOTWORD_ENTRIES", entries):
        leak = text.hotword_leak(segment, min_distinct)
    present = {h.casefold() for h in entries if h.casefold() in segment.casefold()}
    # "Only fires when the distinct-hotword threshold is met": never below.
    assert not leak or len(present) >= min_distinct
    # With a unique entry list the converse holds exactly: the check fires
    # iff at least min_distinct distinct hotwords are present.
    assert leak == (len(present) >= min_distinct)


@given(
    _hotword_list(),
    _hotword_text(),
    _hotword_text(),
    st.integers(min_value=1, max_value=5),
)
def test_hotword_leak_is_monotone_in_the_text(entries, segment, extra, min_distinct):
    # Adding text can only add hotword occurrences: a leak verdict on the
    # shorter text is never undone by a longer one.
    with mock.patch.object(runtime, "HOTWORD_ENTRIES", entries):
        if text.hotword_leak(segment, min_distinct):
            assert text.hotword_leak(segment + " " + extra, min_distinct)
