"""The language table must stay valid: every entry is a real Whisper model
language code, the order is fixed (auto, English, then the rest
alphabetical by code), and the display/parse helpers must round-trip every
entry — including the three-letter codes (haw) and the non-ISO ones (iw
for Hebrew)."""

import re

from type_as_you_speak.gui_data import LANGUAGES, _lang_code, _lang_display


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
