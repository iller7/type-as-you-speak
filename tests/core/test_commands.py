"""Voice commands (#430): the local phrase->keystroke table.

Pure unit tests, synthetic phrases only — the module is pure text
transformation (no Qt, no devices, no network), so the whole feature's
matching contract is testable without a desktop.
"""

import pytest

from type_as_you_speak import commands


# ---- the built-in vocabulary ----------------------------------------------------


def test_default_vocabulary_has_at_least_ten_commands():
    # The acceptance criterion: at least ten built-in commands, so the
    # feature is useful before the user writes a single line.
    assert len(commands.DEFAULT_COMMANDS) >= 10


def test_default_phrases_are_unique_after_normalisation():
    keys = [commands.phrase_key(phrase) for phrase, _ in commands.DEFAULT_COMMANDS]
    assert len(keys) == len(set(keys))


def test_default_specs_parse_and_use_kernel_keycodes():
    # Every built-in spec must parse (a typo would only surface at runtime),
    # and the combos must carry the exact kernel keycodes — spot-checked
    # against include/linux/input-event-codes.h.
    table = commands.build_table()
    assert table[commands.phrase_key("paste")] == [(29, 47)]  # ctrl+v
    assert table[commands.phrase_key("undo that")] == [(29, 44)]  # ctrl+z
    assert table[commands.phrase_key("redo that")] == [(29, 42, 44)]  # ctrl+shift+z
    assert table[commands.phrase_key("new paragraph")] == [(28,)]  # enter
    assert table[commands.phrase_key("delete that")] == [(14,)]  # backspace
    assert table[commands.phrase_key("select all")] == [(29, 30)]  # ctrl+a


def test_keycode_table_matches_the_kernel_uapi():
    # The keycode table is the one piece of hard external knowledge in the
    # module: it must agree with include/linux/input-event-codes.h (the
    # header ydotool documents). A drift here would send wrong keys.
    expected = {
        "esc": 1,
        "backspace": 14,
        "tab": 15,
        "q": 16,
        "p": 25,
        "enter": 28,
        "ctrl": 29,
        "a": 30,
        "l": 38,
        "shift": 42,
        "z": 44,
        "x": 45,
        "c": 46,
        "v": 47,
        "b": 48,
        "m": 50,
        "alt": 56,
        "space": 57,
        "f1": 59,
        "home": 102,
        "up": 103,
        "pageup": 104,
        "left": 105,
        "right": 106,
        "end": 107,
        "down": 108,
        "pagedown": 109,
        "insert": 110,
        "delete": 111,
        "meta": 125,
        "1": 2,
        "0": 11,
    }
    for name, code in expected.items():
        assert commands._KEYCODES[name] == code, name


# ---- key-spec parsing -----------------------------------------------------------


def test_parse_key_spec_single_and_modified():
    assert commands.parse_key_spec("enter") == [(28,)]
    assert commands.parse_key_spec("ctrl+a") == [(29, 30)]
    assert commands.parse_key_spec("ctrl+shift+z") == [(29, 42, 44)]
    assert commands.parse_key_spec("ctrl+backspace") == [(29, 14)]


def test_parse_key_spec_modifier_order_is_canonical():
    # The user may write the names in any order; the emitted combo is
    # canonical (ctrl, shift, alt, meta, then the key).
    assert commands.parse_key_spec("shift+ctrl+a") == commands.parse_key_spec(
        "ctrl+shift+a"
    )
    assert commands.parse_key_spec("meta+alt+x") == [(56, 125, 45)]
    assert commands.parse_key_spec("alt+meta+x") == commands.parse_key_spec(
        "meta+alt+x"
    )


def test_parse_key_spec_aliases():
    assert commands.parse_key_spec("control+a") == commands.parse_key_spec("ctrl+a")
    assert commands.parse_key_spec("super+l") == commands.parse_key_spec("meta+l")


def test_parse_key_spec_multiple_combos():
    # ","-separated combos are sent in order (each a full press/release).
    assert commands.parse_key_spec("ctrl+a, ctrl+c") == [(29, 30), (29, 46)]


def test_parse_key_spec_case_and_spaces_tolerated():
    assert commands.parse_key_spec(" CTRL + A ") == [(29, 30)]


@pytest.mark.parametrize(
    "spec",
    [
        "",
        "   ",
        "ctrl",
        "shift",
        "banana",
        "ctrl+banana",
        "a+b",
        "ctrl+a+b",
        "ctrl+",
        "+ctrl",
        "ctrl+a,,ctrl+c",
        "enter,,",
    ],
)
def test_parse_key_spec_rejects_malformed_without_content(spec):
    # Malformed specs raise — and the message never carries the spec's
    # content (the loaders count malformed lines; they never log them).
    with pytest.raises(ValueError) as excinfo:
        commands.parse_key_spec(spec)
    assert "malformed" in str(excinfo.value)
    if spec.strip():
        # The message never echoes the spec's content.
        assert spec.strip() not in str(excinfo.value)


# ---- whole-utterance matching ----------------------------------------------------


def test_phrase_key_normalises_case_punctuation_and_spacing():
    assert commands.phrase_key("New Paragraph!") == commands.phrase_key("new paragraph")
    assert commands.phrase_key("new-paragraph") == commands.phrase_key("new paragraph")
    assert commands.phrase_key("  new   PARAGRAPH  ") == commands.phrase_key(
        "new paragraph"
    )
    assert commands.phrase_key("go-to-end") == commands.phrase_key("go to end")


def test_match_command_fires_only_on_the_whole_utterance():
    table = commands.build_table()
    # The whole utterance, any casing/punctuation: fires.
    assert commands.match_command("Paste", table) == [(29, 47)]
    assert commands.match_command("  paste!  ", table) == [(29, 47)]
    # An embedded phrase never fires — it is dictation, not a command.
    assert commands.match_command("I said delete that file", table) is None
    assert commands.match_command("please paste this into the doc", table) is None
    assert commands.match_command("do not select all of this", table) is None
    # A near-miss does not fire either.
    assert commands.match_command("pastes", table) is None
    # Empty input never fires.
    assert commands.match_command("", table) is None
    assert commands.match_command("   ", table) is None


def test_match_command_on_an_empty_table():
    assert commands.match_command("paste", {}) is None


# ---- the user table (hotwords-file style) ---------------------------------------


def test_parse_entries_splits_phrase_from_spec():
    entries, bad = commands.parse_entries(
        ["paste => ctrl+shift+v", "  undo it => ctrl+z "], ""
    )
    assert bad == 0
    assert entries == [("paste", "ctrl+shift+v"), ("undo it", "ctrl+z")]


def test_parse_entries_ignores_comments_and_blank_lines():
    entries, bad = commands.parse_entries(
        [], "# a comment\n\n   \nselect all => ctrl+shift+a\n"
    )
    assert bad == 0
    assert entries == [("select all", "ctrl+shift+a")]


@pytest.mark.parametrize(
    "line",
    [
        "no separator here",
        "=> ctrl+a",  # empty phrase
        "paste =>",  # empty spec
        "paste => banana+a",  # invalid key name
        "paste => ctrl",  # lone modifier
    ],
)
def test_parse_entries_counts_malformed_without_content(line):
    entries, bad = commands.parse_entries([line], "")
    assert entries == []
    assert bad == 1


def test_parse_entries_first_entry_wins_per_phrase():
    entries, bad = commands.parse_entries(["paste => ctrl+a", "PASTE => ctrl+c"], "")
    assert bad == 0
    assert entries == [("paste", "ctrl+a")]


def test_parse_entries_inline_comes_before_file():
    entries, bad = commands.parse_entries(["paste => ctrl+a"], "paste => ctrl+c\n")
    assert bad == 0
    assert entries == [("paste", "ctrl+a")]


def test_parse_entries_a_comma_in_a_phrase_is_content():
    # Lines split on lines only (like the rules/replacements editors): the
    # comma belongs to the phrase, not to a combo separator.
    entries, bad = commands.parse_entries(["redo, really => ctrl+y"], "")
    assert bad == 0
    assert entries == [("redo, really", "ctrl+y")]


def test_build_table_user_entries_override_built_ins():
    table = commands.build_table([("paste", "ctrl+shift+v")])
    assert table[commands.phrase_key("paste")] == [(29, 42, 47)]
    # The rest of the built-ins survive.
    assert table[commands.phrase_key("undo that")] == [(29, 44)]


def test_build_table_user_entry_adds_a_new_phrase():
    table = commands.build_table([("save the document", "ctrl+s")])
    assert table[commands.phrase_key("save the document")] == [(29, 31)]
    assert len(table) == len(commands.DEFAULT_COMMANDS) + 1


def test_build_table_user_entry_normalises_like_the_built_ins():
    # "New-Paragraph" and "new paragraph" are the same utterance: the user
    # entry must override the built-in, not sit beside it.
    table = commands.build_table([("New-Paragraph", "shift+enter")])
    assert len(table[commands.phrase_key("new paragraph")]) == 1
    assert table[commands.phrase_key("new paragraph")] == [(42, 28)]
