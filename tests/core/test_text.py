"""Text-level decode guards (text.py): hallucination stripping, repetition
loop detection, the fast-tail and silent-tail guards, the hotword-leak
check, and the tier-1 dictation cleanup (#454). Pure functions — no session,
no audio hardware, no network."""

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


# ---- whole-dictation finalisation (#468) ---------------------------------------


def test_finalise_transcript_is_identity_on_clean_text():
    # The common case: an ordinary transcript passes through unchanged, so
    # replace-at-end correctly finds nothing to swap.
    clean = "The quick brown fox jumps over the lazy dog. Hello world!"
    assert text.finalise_transcript(clean) == clean
    assert text.finalise_transcript("") == ""


def test_finalise_catches_a_stock_phrase_split_across_commits(monkeypatch):
    # Per-segment cleaning cannot see it: "thanks for" is clean on its own,
    # "watching" is clean on its own. Joined at session end, the whole stock
    # phrase is visible — and removed.
    monkeypatch.setattr(runtime, "WHISPER_HALLUCINATION_TAILS", ["thanks for watching"])
    assert (
        text.clean_hallucinations("that is all thanks for") == "that is all thanks for"
    )
    assert text.clean_hallucinations("watching") == "watching"
    assert text.finalise_transcript("that is all thanks for watching") == "that is all"


def test_finalise_catches_a_trailing_repeat_split_across_commits():
    # "a b" committed twice: each half is clean alone, the join is the repeat.
    assert text.finalise_transcript("a b a b") == "a b"


def test_finalise_catches_a_repetition_loop_split_across_commits():
    # "cl" committed twice: a lone "cl" is clean, the join is the loop.
    assert text.finalise_transcript("cl cl") == ""


def test_finalise_transcript_is_idempotent(monkeypatch):
    monkeypatch.setattr(runtime, "WHISPER_HALLUCINATION_TAILS", ["thanks for watching"])
    once = text.finalise_transcript("that is all thanks for watching everyone")
    assert once == "that is all everyone"
    assert text.finalise_transcript(once) == once


def test_finalise_transcript_keeps_words_it_cannot_prove_are_artifacts():
    # Narrow by design: no repetition, no stock phrase, no trailing repeat —
    # nothing to remove. Invented stray words (#470) are an evidence-based
    # class, not a text-pass class, and stay out of scope here.
    s = "She said maybe tomorrow works better for the review"
    assert text.finalise_transcript(s) == s


def test_has_repetition_loop_needs_three_back_to_back():
    assert text.has_repetition_loop(["cl", "cl", "cl"]) is True
    assert text.has_repetition_loop(["cl", "cl"]) is False
    # punctuation between occurrences resets the run
    assert text.has_repetition_loop(["cl", ",", "cl", "cl"]) is False


# ---- the comparison word-keys (#678) -----------------------------------------


def test_word_keys_applies_the_house_normalisation_as_a_set():
    # One normalisation for every surface that compares texts: lowercase,
    # [a-z0-9'] kept, accented letters dropped (not transliterated),
    # punctuation-only words gone, duplicates collapsed.
    assert text.word_keys("Hello, HELLO! world's — 42") == frozenset(
        {"hello", "world's", "42"}
    )
    assert text.word_keys("   ") == frozenset()
    assert text.word_keys("— … ，") == frozenset()


# ---- the on-screen echo prefix (#474) ----------------------------------------


def test_split_on_screen_prefix_drops_a_mid_phrase_echo():
    # A primed decode re-echoed a middle chunk of its prompt (not aligned at
    # the prompt tail, so strip_echo cannot catch it): the whole recovery is
    # already on screen.
    assert text.split_on_screen_prefix("alpha beta gamma delta", "beta gamma") == (
        "beta gamma",
        "",
    )


def test_split_on_screen_prefix_keeps_words_after_the_echo():
    # Mixed recovery: echo prefix plus a genuinely new word — only the new
    # word survives to be typed.
    assert text.split_on_screen_prefix(
        "alpha beta gamma delta", "beta gamma omega"
    ) == ("beta gamma", "omega")


def test_split_on_screen_prefix_leaves_unrelated_text_alone():
    assert text.split_on_screen_prefix("alpha beta", "gamma delta") == (
        "",
        "gamma delta",
    )


def test_split_on_screen_prefix_never_strips_a_single_word():
    # A one-word coincidence with earlier text is more likely genuine
    # speech than echo — dropping a real word is the worse failure.
    assert text.split_on_screen_prefix("alpha beta gamma", "beta omega") == (
        "",
        "beta omega",
    )
    assert text.split_on_screen_prefix("alpha beta gamma", "beta") == (
        "",
        "beta",
    )


def test_split_on_screen_prefix_is_case_and_punctuation_insensitive():
    # Word keys normalise case and punctuation, so the echo is found even
    # when the re-emit is not character-identical to the committed text.
    assert text.split_on_screen_prefix("Hello, world! Again", "hello world") == (
        "hello world",
        "",
    )


def test_split_on_screen_prefix_strips_the_longest_run():
    # k descends from the longest prefix: the whole three-word run wins
    # over its two-word prefix.
    assert text.split_on_screen_prefix(
        "alpha beta gamma delta", "beta gamma delta"
    ) == ("beta gamma delta", "")
    # An echo longer than needed still leaves genuinely new words.
    assert text.split_on_screen_prefix("alpha beta", "alpha beta gamma") == (
        "alpha beta",
        "gamma",
    )


def test_split_on_screen_prefix_skips_punctuation_only_runs():
    # A punctuation-only token has no reliable word key: never match it.
    assert text.split_on_screen_prefix("alpha beta", "... beta") == (
        "",
        "... beta",
    )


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


def _vad_silent(a: np.ndarray) -> np.ndarray:
    return np.zeros(len(a) // 512, dtype=np.float32)


def _vad_loud(a: np.ndarray) -> np.ndarray:
    return np.ones(len(a) // 512, dtype=np.float32)


def test_span_has_speech_keeps_spans_too_short_to_judge():
    # never called for a short span
    assert text.span_has_speech(_vad_silent, _audio(2.0, 0.0), 0.0, 0.01) is True


def test_span_has_speech_sees_a_loud_span_as_speech():
    audio = _audio(1.0, 0.5)
    assert text.span_has_speech(_vad_loud, audio, 0.0, 0.5, min_prob=0.5) is True


def test_span_has_speech_rejects_a_span_the_vad_silences():
    audio = _audio(1.0, 0.0)
    assert text.span_has_speech(_vad_silent, audio, 0.0, 0.5, min_prob=0.5) is False


def test_guard_trailing_keeps_words_the_vad_hears():
    audio = _audio(2.0, 0.5)
    words = [_word(0.0, 0.5), _word(0.5, 0.9), _word(0.9, 1.3)]
    assert text.guard_trailing(words, audio, _vad_loud) == words


def _frame_audio(blocks):
    """Audio assembled from (frames, amplitude) blocks: every block is whole
    512-sample VAD frames, so word spans land exactly on the frame grid."""
    return np.concatenate(
        [np.full(n * 512, amp, dtype=np.float32) for n, amp in blocks]
    )


def _presence_vad(a):
    """Deterministic VAD: a 512-sample frame is speech if it holds a non-zero sample."""
    blocks = np.asarray(a).reshape(-1, 512)
    return (np.max(np.abs(blocks), axis=1) > 0).astype(np.float32)


def test_guard_trailing_drops_silent_words_wherever_they_appear():
    # #470: the speech-evidence gate covers EVERY decoded word, not just the
    # last two — a phrase invented mid-stream over a pause is dropped like
    # any other unspoken word; the real words around it survive.
    f = 512 / 16000
    audio = _frame_audio([(10, 0.5), (8, 0.0), (10, 0.5), (8, 0.0), (10, 0.5)])
    words = [
        _word(0.0, 10 * f, "alpha"),
        _word(10 * f, 18 * f, "bravo"),  # invented over the pause
        _word(18 * f, 28 * f, "charlie"),
        _word(28 * f, 36 * f, "delta"),  # invented over the pause
        _word(36 * f, 46 * f, "echo"),
    ]
    kept = text.guard_trailing(words, audio, _presence_vad)
    assert [w.text for w in kept] == ["alpha", "charlie", "echo"]


def test_guard_trailing_drops_a_long_trailing_hallucination_run():
    # #470: "we'll see you in the last few slides" — a trailing run longer
    # than two, stamped with plausible timing (0.19 s/word) over silence.
    # The old two-word cap could never drop it.
    f = 512 / 16000
    audio = _frame_audio([(10, 0.5)] + [(6, 0.0)] * 7)
    words = [_word(0.0, 10 * f, "so")]
    for i, w in enumerate(["we'll", "see", "you", "in", "the", "last", "slides"]):
        words.append(_word((10 + 6 * i) * f, (16 + 6 * i) * f, w))
    kept = text.guard_trailing(words, audio, _presence_vad)
    assert [w.text for w in kept] == ["so"]


def test_guard_trailing_drops_a_lone_word_invented_over_silence():
    # #470: a single stock word over a pause ("Hi.") is the reported class —
    # the old tail-only check kept it because there was no run to trim.
    f = 512 / 16000
    audio = _frame_audio([(20, 0.0)])
    words = [_word(0.0, 10 * f, "Hi.")]
    assert text.guard_trailing(words, audio, _presence_vad) == []


def test_guard_trailing_keeps_a_soft_word_with_a_single_speech_frame():
    # Acceptance criterion 2 (synthetic): soft real speech — most frames in
    # the word's span below the threshold, one frame at it — survives on
    # peak VAD. Word covers frames 2-7 of a 10-frame region.
    f = 512 / 16000
    audio = _frame_audio([(10, 0.0)])
    words = [_word(2 * f, 8 * f, "soft")]

    def soft_vad(a):
        probs = np.zeros(len(np.asarray(a).reshape(-1, 512)), dtype=np.float32)
        probs[4] = 0.6  # one frame inside the span, at the threshold
        return probs

    assert text.guard_trailing(words, audio, soft_vad) == words


def test_guard_trailing_judges_words_on_one_continuous_vad_pass():
    # Acceptance criterion 2 (synthetic): the VAD is stateful — an isolated
    # slice starting mid-speech under-reads genuine soft words (measured:
    # fixture 121-127105-0023, one spoken word read 0.39 from a slice where
    # the continuous grid heard 0.98). The gate must therefore judge every
    # word from ONE continuous pass over the region, never from per-word
    # slices: this stub reads a pass as speech only when it carries the full
    # region's context, so slice-based judging drops the mid-stream word.
    f = 512 / 16000
    audio = _frame_audio([(12, 0.5)])  # 12 frames of continuous speech
    words = [_word(4 * f, 8 * f, "mid")]  # span = frames 4-7, mid-region

    def continuous_only_vad(a):
        frames = np.asarray(a).reshape(-1, 512)
        if len(frames) < 12:  # an isolated slice: cold state under-reads
            return np.zeros(len(frames), dtype=np.float32)
        return (np.max(np.abs(frames), axis=1) > 0).astype(np.float32)

    assert text.guard_trailing(words, audio, continuous_only_vad) == words


def test_guard_trailing_logs_drop_evidence_without_the_word_text(capsys):
    # Attribution (#470): a dropped word leaves a numeric trace — timing and
    # VAD score, never the word itself. The gate is text-blind by design, so
    # it structurally cannot leak the word into the log.
    audio = _audio(1.0, 0.0)
    words = [
        _word(0.0, 0.3, "alpha"),
        _word(0.3, 0.6, "bravo"),
        _word(0.6, 1.0, "charlie"),
    ]
    assert text.guard_trailing(words, audio, _vad_silent) == []
    output = capsys.readouterr().err
    for secret in ("alpha", "bravo", "charlie"):
        assert secret not in output
    assert output.count("word gate: dropped") == 3
    assert "vad" in output


def test_speech_fraction_measures_the_speech_share():
    loud = _audio(1.0, 0.5)
    assert text.speech_fraction(_vad_loud, loud) == 1.0
    assert text.speech_fraction(_vad_silent, loud) == 0.0
    assert text.speech_fraction(_vad_loud, np.zeros(100, dtype=np.float32)) == 0.0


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


# ---- tier-1 dictation cleanup (#454) ------------------------------------------
# All strings are synthetic; the point is the rule boundaries, not real speech.

_FILLERS = ["um", "uh", "erm"]


# ---- filler removal -----------------------------------------------------------


def test_clean_fillers_drops_standalone_fillers():
    assert (
        text.clean_fillers("I want to go um to the store", _FILLERS)
        == "I want to go to the store"
    )
    # The dangling sentence period of a removed filler-only utterance goes too.
    assert text.clean_fillers("Um. Hello", _FILLERS) == "Hello"


def test_clean_fillers_tidies_the_gaps():
    assert text.clean_fillers("go, um, to the store", _FILLERS) == "go, to the store"
    assert text.clean_fillers("Hello um.", _FILLERS) == "Hello."
    assert text.clean_fillers("Um.", _FILLERS) == ""


def test_clean_fillers_is_case_insensitive():
    assert text.clean_fillers("UM, the answer", _FILLERS) == "the answer"


def test_clean_fillers_leaves_words_containing_fillers_alone():
    # Word-boundary matching: the fillers never break real words ...
    assert (
        text.clean_fillers("uh-oh and dumb and album and them", _FILLERS)
        == "uh-oh and dumb and album and them"
    )
    # ... nor hyphenated compounds built on a filler.
    assert text.clean_fillers("uh-oh, uh-huh", _FILLERS) == "uh-oh, uh-huh"


def test_clean_fillers_with_no_list_changes_nothing():
    assert text.clean_fillers("um hello", []) == "um hello"


def test_clean_fillers_multi_word_phrase():
    fillers = _FILLERS + ["you know"]
    assert (
        text.clean_fillers("we can go, you know, tomorrow", fillers)
        == "we can go, tomorrow"
    )


# ---- built-in: "X — I mean Y" --------------------------------------------------


def test_mean_correction_keeps_the_replacement():
    assert (
        text.cleanup_dictation("the red one — I mean the blue one", _FILLERS)
        == "the blue one"
    )
    assert (
        text.cleanup_dictation("the red one - I mean the blue one", _FILLERS)
        == "the blue one"
    )


def test_mean_correction_chains_resolve_innermost_first():
    assert text.cleanup_dictation("A — I mean B — I mean C", _FILLERS) == "C"


def test_mean_discourse_marker_is_kept():
    # "I mean," with a comma is a discourse marker, not a correction.
    assert text.cleanup_dictation("I mean, it's fine", _FILLERS) == "I mean, it's fine"
    # A comma-only separator is not the dash that marks a correction.
    assert (
        text.cleanup_dictation("He left, I mean suddenly", _FILLERS)
        == "He left, I mean suddenly"
    )
    # A hyphen glued to the preceding word (no space) is not a separator.
    assert (
        text.cleanup_dictation("it was well-I mean fine", _FILLERS)
        == "it was well-I mean fine"
    )


def test_mean_correction_without_replacement_is_kept():
    assert (
        text.cleanup_dictation("the red one — I mean", _FILLERS)
        == "the red one — I mean"
    )


# ---- built-in: "never mind" ----------------------------------------------------


def test_nevermind_drops_the_retraction():
    assert (
        text.cleanup_dictation("let's meet at 5 never mind the restaurant", _FILLERS)
        == "let's meet at 5"
    )
    assert (
        text.cleanup_dictation(
            "let's meet at 5 actually never mind the restaurant", _FILLERS
        )
        == "let's meet at 5"
    )


def test_nevermind_alone_empties_the_segment():
    assert text.cleanup_dictation("Never mind that", _FILLERS) == ""
    assert text.cleanup_dictation("never mind", _FILLERS) == ""


def test_nevermind_restart_is_kept():
    # A comma after "mind" marks a change of course, not a retraction:
    # when in doubt, keep both halves.
    src = "let's meet at 5, actually never mind, let's do Y"
    assert text.cleanup_dictation(src, _FILLERS) == src


def test_nevermind_hyphen_guard():
    assert (
        text.cleanup_dictation("that's never mind-blowing", _FILLERS)
        == "that's never mind-blowing"
    )


# ---- user rules ----------------------------------------------------------------


def test_user_drop_after_rule():
    rules = [("drop-after", "the bold")]
    assert (
        text.cleanup_dictation("let's go the bold part", _FILLERS, rules) == "let's go"
    )
    # The cut clause's joiner does not dangle.
    assert (
        text.cleanup_dictation("let's go, the bold part", _FILLERS, rules) == "let's go"
    )
    # Sentence punctuation before the cut survives.
    assert (
        text.cleanup_dictation("let's go. the bold part", _FILLERS, rules)
        == "let's go."
    )


def test_user_keep_after_rule():
    rules = [("keep-after", "I mean")]
    assert (
        text.cleanup_dictation("the red one, I mean the blue", _FILLERS, rules)
        == "the blue"
    )
    # Nothing before the phrase: nothing to correct, keep the segment.
    assert (
        text.cleanup_dictation("I mean at the start", _FILLERS, rules)
        == "I mean at the start"
    )


def test_user_rules_respect_word_boundaries():
    rules = [("drop-after", "cat")]
    assert (
        text.cleanup_dictation("concatenate the list", _FILLERS, rules)
        == "concatenate the list"
    )


def test_user_rules_apply_in_order():
    rules = [("drop-after", "one"), ("drop-after", "two")]
    assert text.cleanup_dictation("one two three", _FILLERS, rules) == ""


# ---- the DSL parser (config.cleanup_rule_entries) ------------------------------


def test_rule_dsl_parses_inline_and_file(tmp_path):
    from type_as_you_speak import config

    rules, bad = config.cleanup_rule_entries(
        ["drop-after: foo"],
        "# a comment\n\nkeep-after: bar, baz\nbogus line\ndrop-after:\n",
    )
    assert rules == [("drop-after", "foo"), ("keep-after", "bar, baz")]
    assert bad == 2
    # The malformed content is never returned.
    assert "bogus" not in repr(rules)


def test_rule_dsl_is_case_insensitive_and_keeps_inner_colons():
    from type_as_you_speak import config

    rules, bad = config.cleanup_rule_entries([], "DROP-AFTER: note: the real phrase\n")
    assert rules == [("drop-after", "note: the real phrase")]
    assert bad == 0


def test_rule_dsl_accepts_a_string_inline_blob():
    from type_as_you_speak import config

    rules, bad = config.cleanup_rule_entries("drop-after: one\nkeep-after: two\n", "")
    assert rules == [("drop-after", "one"), ("keep-after", "two")]
    assert bad == 0


def test_correction_entries_full_lines_mode_matches_the_dsl_contract():
    # #463: the settings editors show the rules/replacements lines through
    # correction_entries with full_lines — it must follow the parsers' comment
    # rule, or a phrase containing '#' is displayed truncated and a
    # reopen-then-save round trip corrupts the file.
    from type_as_you_speak import config

    # Only a leading '#' (after stripping) starts a comment; the rest is
    # verbatim — the very lines the two parsers above accept.
    assert config.correction_entries(
        [], "# a comment\n  # indented\nC# => C Sharp\n", full_lines=True
    ) == ["C# => C Sharp"]
    # A string inline splits on lines, not commas (the parsers' contract).
    assert config.correction_entries(
        "drop-after: a, b\nkeep-after: c#d\n", "", full_lines=True
    ) == ["drop-after: a, b", "keep-after: c#d"]
    # An inline entry starting with '#' is a comment too, and the first
    # spelling of a repeated entry wins, as always.
    assert config.correction_entries(
        ["# gone", "JS => JavaScript", "js => JavaScript"], "", full_lines=True
    ) == ["JS => JavaScript"]
    # The default mode is unchanged: file lines are cut at the first '#'
    # anywhere, while inline values are stripped only (no cut) — exactly as
    # before the full_lines mode existed.
    assert config.correction_entries([], "C# => C Sharp\n") == ["C"]
    assert config.correction_entries(["foo#bar"], "") == ["foo#bar"]


# ---- the orchestrator ----------------------------------------------------------


def test_cleanup_order_fillers_then_corrections_then_rules():
    # A segment exercising all three stages at once.
    out = text.cleanup_dictation(
        "um the red one - I mean the blue, and the green too",
        _FILLERS,
        [("drop-after", "and the green")],
    )
    assert out == "the blue"


def test_cleanup_punctuation_only_result_is_empty():
    assert text.cleanup_dictation("Um. Uh.", _FILLERS) == ""
    assert text.cleanup_dictation("... - —", _FILLERS) == ""


def test_cleanup_never_modifies_text_when_nothing_matches():
    src = "The quick brown fox jumps over the lazy dog."
    assert text.cleanup_dictation(src, _FILLERS) == src
    assert text.cleanup_dictation(src, _FILLERS, [("drop-after", "zebra")]) == src


# ---- substitutions (#457) ------------------------------------------------------


def test_replacement_dsl_parses_inline_and_file(tmp_path):
    from type_as_you_speak import config

    pairs, bad = config.replacement_entries(
        ["js => JavaScript"],
        "# a comment\n\nnode js => Node.js\nbogus line\n=> orphan target\n",
    )
    assert pairs == [("js", "JavaScript"), ("node js", "Node.js")]
    assert bad == 2
    # The malformed content is never returned.
    assert "bogus" not in repr(pairs)


def test_replacement_dsl_keeps_commas_and_first_separator_only():
    from type_as_you_speak import config

    # A comma inside a phrase is content; only the FIRST "=>" splits, so the
    # target may itself contain "=>" (kept verbatim).
    pairs, bad = config.replacement_entries([], "a, b => c, d => e\n")
    assert pairs == [("a, b", "c, d => e")]
    assert bad == 0


def test_replacement_dsl_allows_empty_target():
    from type_as_you_speak import config

    pairs, bad = config.replacement_entries([], "um =>\n")
    assert pairs == [("um", "")]
    assert bad == 0


def test_replacement_dsl_dedupes_repeated_source_first_wins():
    from type_as_you_speak import config

    pairs, bad = config.replacement_entries(["JS => JavaScript"], "js => javscript\n")
    assert pairs == [("JS", "JavaScript")]
    assert bad == 0


def test_replacements_apply_case_insensitively():
    # Dictated text has unreliable casing: 'js' must catch 'JS'/'Js'/'jS'.
    out = text.apply_replacements("Use JS, Js and jS", [("js", "JavaScript")])
    assert out == "Use JavaScript, JavaScript and JavaScript"


def test_replacements_respect_word_boundaries():
    # The filler pattern's boundaries: 'doc' never matches inside 'doctor',
    # and the hyphen guard keeps 'uh-oh' safe from 'uh'.
    out = text.apply_replacements("the doctor said uh-oh", [("doc", "DOC")])
    assert out == "the doctor said uh-oh"
    out = text.apply_replacements("the doctor said uh-oh", [("uh", "uh-hum")])
    assert out == "the doctor said uh-oh"


def test_replacements_longest_source_wins_at_the_same_start():
    # Both sources genuinely match at the same start here ('node js' and
    # 'node js app'), so the length sort decides: the longer one applies and
    # the shorter overlap is skipped. (A doc/doctor pair would NOT test this —
    # the word-boundary lookahead already keeps 'doc' out of 'doctor'.)
    out = text.apply_replacements(
        "node js app", [("node js", "A"), ("node js app", "B")]
    )
    assert out == "B"  # without the length sort this yields "A app"


def test_replacements_output_is_never_re_substituted():
    # A target containing another rule's source stays intact: 'Node.js'
    # holds 'js', but the substitution pass never rewrites it.
    out = text.apply_replacements(
        "run node js", [("node js", "Node.js"), ("js", "JavaScript")]
    )
    assert out == "run Node.js"


def test_replacements_empty_target_removes_and_tidies():
    # A removal-only rule drops the phrase and tidies the gap, exactly like
    # the cleanup pass does.
    assert (
        text.apply_replacements("go um to the store", [("um", "")]) == "go to the store"
    )
    assert text.apply_replacements("Hello um.", [("um", "")]) == "Hello."


def test_replacements_empty_table_and_no_match_leave_text_untouched():
    src = "The quick brown fox jumps over the lazy dog."
    assert text.apply_replacements(src, []) == src
    assert text.apply_replacements(src, [("zebra", "horse")]) == src


def test_replacements_every_occurrence_is_replaced():
    out = text.apply_replacements("js now and js later", [("js", "JavaScript")])
    assert out == "JavaScript now and JavaScript later"


def test_pad_to_vad_frames_pads_to_whole_frames():
    # #800: the one pad-to-frame idiom — Silero scores in 512-sample frames
    # and asserts a frame-multiple input; 16000 % 512 = 128, so a ragged
    # tail is zero-padded (#645).
    assert text.pad_to_vad_frames(np.zeros(100)).size == 512
    assert text.pad_to_vad_frames(np.zeros(600)).size == 1024
    assert text.pad_to_vad_frames(np.zeros(512)).size == 512
