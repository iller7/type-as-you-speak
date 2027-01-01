"""The language table must stay valid: every entry is a real Whisper model
language code, the order is fixed (auto, English, then the rest
alphabetical by code), and the display/parse helpers must round-trip every
entry — including the three-letter codes (haw) and the non-ISO ones (iw
for Hebrew)."""

import re

from type_as_you_speak.gui_data import (
    TIPS,
    LANGUAGES,
    stopped_device_tail,
    _lang_code,
    _lang_display,
    _model_name_at,
    _model_note,
    _model_size,
    _rank_of,
)


def test_the_order_is_auto_english_then_alphabetical():
    codes = [code for code, _native, _flag in LANGUAGES]
    assert codes[0] == "auto"
    assert codes[1] == "en"
    assert codes[2:] == sorted(codes[2:]), "rest must be alphabetical by code"


def test_every_entry_has_code_name_and_flag():
    for code, native, flag in LANGUAGES:
        # "auto" is the sentinel first entry, not a Whisper language code.
        if code != "auto":
            assert re.fullmatch(r"[a-z]{2,3}", code), code
        assert native.strip(), f"{code}: empty native name"
        assert flag, f"{code}: empty flag"


def test_codes_are_unique():
    codes = [code for code, _native, _flag in LANGUAGES]
    assert len(codes) == len(set(codes)), "duplicate language codes"


def test_display_and_parse_round_trip_every_entry():
    for code, _native, _flag in LANGUAGES:
        assert _lang_code(_lang_display(code)) == code, code


def test_lang_display_and_parse_of_unknown_codes():
    assert _lang_display("zz") is None
    assert _lang_code("blah (fr)") == "fr"  # regex fallback for a renamed entry
    assert _lang_code("") == "auto"  # empty falls back to auto


def test_the_model_language_codes_are_present():
    codes = {code for code, _native, _flag in LANGUAGES}
    # Spot-check across the alphabet, the non-ISO Hebrew code, and the
    # three-letter codes that break naive two-letter assumptions.
    for expected in (
        "en",
        "de",
        "iw",
        "ur",
        "az",
        "kn",
        "hy",
        "mn",
        "oc",
        "yi",
        "bo",
        "haw",
        "ln",
        "ba",
        "jw",
        "su",
    ):
        assert expected in codes, f"missing language code: {expected}"


# ---- the model slider helpers --------------------------------------------------


def test_rank_of_accepts_both_language_variants_and_rejects_unknowns():
    assert _rank_of("tiny.en") == 0
    assert _rank_of("tiny") == 0  # the multilingual twin
    assert _rank_of("  small.en ") == 2  # whitespace-tolerant
    assert _rank_of("no-such-model") is None


def test_model_name_at_picks_the_twin_except_for_explicit_english():
    """#1081's settled decision: "Auto-detect" must pick a model that can
    actually detect — the .en variants cannot detect anything but English
    — so auto (and unset) pick the multilingual twin, and only an explicit
    English picks the English-only variant."""
    assert _model_name_at(0, "auto") == "tiny"  # the detecting twin
    assert _model_name_at(0, "") == "tiny"  # unset follows auto
    assert _model_name_at(0, "en") == "tiny.en"
    assert _model_name_at(0, "de") == "tiny"
    assert _model_name_at(4, "de") == "large-v3-turbo"  # no .en twin


def test_model_size_finds_direct_and_twin_names():
    assert _model_size("tiny.en") != ""  # direct table hit
    assert _model_size("tiny").startswith("≈")  # the twin gets the sibling size
    assert _model_size("no-such-model") == ""


def test_model_note_reads_the_models_own_note():
    """#1083 QA walk: the journey row's pitch clause reads the model's own
    note (setup.MODELS' third column) instead of a hardcoded one — large-v3
    was pitched with small.en's "everyday balance". The multilingual twin
    shares the .en note (the family's quality story); an unknown name has
    none, so the row never invents a pitch."""
    assert "everyday balance" in _model_note("small.en")  # direct table hit
    assert _model_note("small") == _model_note("small.en")  # the twin's note
    assert "highest accuracy" in _model_note("large-v3")
    assert _model_note("smalla.en") == ""  # an off-slider name has no note


def test_hotwords_tip_states_the_separator_contract():
    """#895: "commas work too" read as an invitation to put a comma inside
    an entry; commas and semicolons separate entries and cannot appear
    inside one. The tip must say so."""
    assert "cannot appear inside one" in TIPS["hotwords"]


def test_the_stopped_device_tail_rides_only_an_explicit_cpu():
    """#1149: the stopped line's CPU tail rides only an explicit cpu
    device. Under auto the resolved device is not known until the session
    runs, so a tail there would pair the CPU model with a device that may
    resolve to the GPU — the walk saw "device: auto - Ryzen 9" while the
    sessions ran on cuda."""
    assert stopped_device_tail("cpu", "Ryzen 9") == " - Ryzen 9"
    assert stopped_device_tail("auto", "Ryzen 9") == ""  # auto resolves; no tail
    assert stopped_device_tail("cuda", "Ryzen 9") == ""
    assert stopped_device_tail("cpu", None) == ""  # no model, no tail
    assert stopped_device_tail("auto", None) == ""
