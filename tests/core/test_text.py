"""Text-level decode guards (text.py): hallucination stripping, repetition
loop detection, the fast-tail and silent-tail guards, and the hotword-leak
check. Pure functions — no session, no audio hardware, no network."""

import numpy as np
from types import SimpleNamespace

from type_as_you_speak import runtime, text


def _word(start: float, end: float, text_: str = "w"):
    return SimpleNamespace(start=start, end=end, text=text_)


# ---- repetition loops ---------------------------------------------------------


def test_clean_hallucinations_drops_repetition_runs():
    assert text.clean_hallucinations("cl cl cl") == ""
    assert text.clean_hallucinations("option a still cl cl") == "option a still"


def test_clean_hallucinations_drops_a_trailing_exact_repeat():
    assert text.clean_hallucinations("a b a b") == "a b"


def test_clean_hallucinations_of_punctuation_only_is_empty():
    assert text.clean_hallucinations("... !!!") == ""


def test_has_repetition_loop_needs_three_back_to_back():
    assert text.has_repetition_loop(["cl", "cl", "cl"]) is True
    assert text.has_repetition_loop(["cl", "cl"]) is False
    # punctuation between occurrences resets the run
    assert text.has_repetition_loop(["cl", ",", "cl", "cl"]) is False


# ---- the fast tail ------------------------------------------------------------


def test_trim_fast_tail_drops_words_stamped_faster_than_speech():
    # 0.12 s/word is fast but possible; 0.07 s/word is not — only the
    # implausible trailing run is dropped, and it stops at the first normal word.
    words = [_word(0.0, 0.5), _word(0.5, 0.62), _word(0.62, 0.69)]
    kept = text.trim_fast_tail(words)
    assert len(kept) == 2
    assert kept[-1].end == 0.62


def test_trim_fast_tail_keeps_a_normal_sentence():
    words = [_word(0.0, 0.4), _word(0.4, 0.8), _word(0.8, 1.2)]
    assert text.trim_fast_tail(words) == words


# ---- silent spans and the VAD-based guards ------------------------------------


def _audio(seconds: float, amplitude: float) -> np.ndarray:
    return np.full(int(seconds * runtime.SR), amplitude, dtype=np.float32)


def test_span_has_speech_keeps_spans_too_short_to_judge():
    vad = lambda a: np.zeros(1)  # never called for a short span
    assert text.span_has_speech(vad, _audio(2.0, 0.0), 0.0, 0.01) is True


def test_span_has_speech_sees_a_loud_span_as_speech():
    vad = lambda a: np.ones(len(a) // 512, dtype=np.float32)
    audio = _audio(1.0, 0.5)
    assert text.span_has_speech(vad, audio, 0.0, 0.5, min_prob=0.5) is True


def test_span_has_speech_rejects_a_span_the_vad_silences():
    vad = lambda a: np.zeros(len(a) // 512, dtype=np.float32)
    audio = _audio(1.0, 0.0)
    assert text.span_has_speech(vad, audio, 0.0, 0.5, min_prob=0.5) is False


def test_guard_trailing_drops_up_to_two_silent_words_only():
    vad = lambda a: np.zeros(len(a) // 512, dtype=np.float32)  # all silence
    audio = _audio(2.0, 0.0)
    words = [_word(0.0, 0.5), _word(0.5, 0.9), _word(0.9, 1.1), _word(1.1, 1.3)]
    kept = text.guard_trailing(words, audio, vad)
    assert len(kept) == 2, "at most the last two words may be dropped"


def test_guard_trailing_keeps_words_the_vad_hears():
    vad = lambda a: np.ones(len(a) // 512, dtype=np.float32)
    audio = _audio(2.0, 0.5)
    words = [_word(0.0, 0.5), _word(0.5, 0.9), _word(0.9, 1.3)]
    assert text.guard_trailing(words, audio, vad) == words


def test_speech_fraction_measures_the_speech_share():
    loud = _audio(1.0, 0.5)
    vad_loud = lambda a: np.ones(len(a) // 512, dtype=np.float32)
    vad_silent = lambda a: np.zeros(len(a) // 512, dtype=np.float32)
    assert text.speech_fraction(vad_loud, loud) == 1.0
    assert text.speech_fraction(vad_silent, loud) == 0.0
    assert text.speech_fraction(vad_loud, np.zeros(100, dtype=np.float32)) == 0.0


# ---- hotword prompt leak ------------------------------------------------------


def test_hotword_leak_requires_enough_distinct_hotwords(monkeypatch):
    monkeypatch.setattr(runtime, "HOTWORD_ENTRIES", ["alpha", "bravo", "charlie"])
    assert text.hotword_leak("for alpha, bravo and charlie") is True
    assert text.hotword_leak("for alpha and bravo") is False
    assert text.hotword_leak("nothing relevant here") is False


def test_hotword_leak_is_case_insensitive(monkeypatch):
    monkeypatch.setattr(runtime, "HOTWORD_ENTRIES", ["Alpha", "Bravo", "Charlie"])
    assert text.hotword_leak("ALPHA BRAVO CHARLIE") is True


def test_hotword_leak_false_when_too_few_hotwords_configured(monkeypatch):
    monkeypatch.setattr(runtime, "HOTWORD_ENTRIES", ["alpha"])
    assert text.hotword_leak("alpha alpha alpha") is False
