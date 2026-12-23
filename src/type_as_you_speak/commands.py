"""Always-on voice commands for editing and formatting (#430).

A small table maps spoken command phrases to key events; the session sends
them through the same injection backend as dictated text. Matching is
whole-utterance: a segment fires a command only when the ENTIRE utterance
equals a command phrase after normalisation (case and punctuation ignored,
whitespace collapsed) — an embedded phrase ("I said delete that file")
never triggers. The table is purely local: no speech, no dictated text and
no command content leaves the process (strict_offline-safe), and the
session log carries counts only, never the matched phrase.

The built-in table covers the everyday editing commands; user entries
(hotwords-file style, ``phrase => key combo`` lines) add to or override the
built-ins. Key specs are ``+``-joined key names — modifiers first is not
required (the combo is emitted in a canonical order), and several combos
separated by ``,`` are sent in order.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

# Kernel keycodes, verified against include/linux/input-event-codes.h (the
# Linux UAPI header ydotool documents). Letters and digits follow the
# physical QWERTY layout, NOT alphabetical order — enumerate, never derive.
_KEYCODES: dict[str, int] = {
    "esc": 1,
    "escape": 1,
    "1": 2,
    "2": 3,
    "3": 4,
    "4": 5,
    "5": 6,
    "6": 7,
    "7": 8,
    "8": 9,
    "9": 10,
    "0": 11,
    "backspace": 14,
    "tab": 15,
    "q": 16,
    "w": 17,
    "e": 18,
    "r": 19,
    "t": 20,
    "y": 21,
    "u": 22,
    "i": 23,
    "o": 24,
    "p": 25,
    "enter": 28,
    "return": 28,
    "a": 30,
    "s": 31,
    "d": 32,
    "f": 33,
    "g": 34,
    "h": 35,
    "j": 36,
    "k": 37,
    "l": 38,
    "z": 44,
    "x": 45,
    "c": 46,
    "v": 47,
    "b": 48,
    "n": 49,
    "m": 50,
    "ctrl": 29,
    "control": 29,
    "shift": 42,
    "alt": 56,
    "meta": 125,
    "super": 125,
    "win": 125,
    "space": 57,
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
    "f1": 59,
    "f2": 60,
    "f3": 61,
    "f4": 62,
    "f5": 63,
    "f6": 64,
    "f7": 65,
    "f8": 66,
    "f9": 67,
    "f10": 68,
    "f11": 87,
    "f12": 88,
}

# Modifier names a key spec accepts, and the canonical order a combo is
# emitted in: modifiers pressed first (canonical order), then the key
# pressed and released, then the modifiers released in reverse.
_MODIFIERS = ("ctrl", "shift", "alt", "meta")
_MODIFIER_ALIASES = {
    "ctrl": "ctrl",
    "control": "ctrl",
    "shift": "shift",
    "alt": "alt",
    "meta": "meta",
    "super": "meta",
    "win": "meta",
}

# The built-in vocabulary (#430): at least ten commands, mapped to keystrokes
# through the existing injection backend. "phrase => key spec" lines in the
# user table override an entry by normalised phrase; built-ins cannot be
# removed in this slice (the voice_commands toggle turns the whole feature
# off).
DEFAULT_COMMANDS: tuple[tuple[str, str], ...] = (
    ("new paragraph", "enter"),
    ("new line", "shift+enter"),
    ("select all", "ctrl+a"),
    ("copy that", "ctrl+c"),
    ("cut that", "ctrl+x"),
    ("paste", "ctrl+v"),
    ("undo that", "ctrl+z"),
    ("redo that", "ctrl+shift+z"),
    ("delete that", "backspace"),
    ("delete word", "ctrl+backspace"),
    ("bold that", "ctrl+b"),
    ("italic that", "ctrl+i"),
    ("go to start", "home"),
    ("go to end", "end"),
)


def phrase_key(phrase: str) -> tuple[str, ...]:
    """The normalised matching key of a command phrase: lowercase, every run
    of non-alphanumeric characters collapsed to a word break, whitespace
    collapsed. "New Paragraph!", "new-paragraph" and "  new   paragraph "
    all key to the same thing; whole-utterance matching then compares the
    ENTIRE normalised utterance against these keys."""
    return tuple(re.sub(r"[^a-z0-9]+", " ", phrase.lower()).split())


def parse_key_spec(spec: str) -> list[tuple[int, ...]]:
    """Parse a key spec into its combos (one tuple of keycodes each).

    Grammar: combos are ``,``-separated; each combo is `+`-joined key names
    (any order — modifiers are emitted canonically first); the last name is
    the key, the rest must be modifier names. Raises ValueError on anything
    malformed — the message never carries the spec's content (the loaders'
    contract: malformed lines are counted, never logged)."""
    combos: list[tuple[int, ...]] = []
    for part in spec.split(","):
        names = [tok.strip().lower() for tok in part.split("+") if tok.strip()]
        if not names:
            raise ValueError("malformed key specification")
        mods: set[str] = set()
        key = ""
        for tok in names:
            if tok in _MODIFIER_ALIASES:
                mods.add(_MODIFIER_ALIASES[tok])
            elif tok in _KEYCODES:
                if key:
                    # Two plain keys in one combo: not a key spec.
                    raise ValueError("malformed key specification")
                key = tok
            else:
                raise ValueError("malformed key specification")
        if not key:
            # A lone modifier is not a command: there is no key to press.
            raise ValueError("malformed key specification")
        ordered = [_KEYCODES[mod] for mod in _MODIFIERS if mod in mods] + [
            _KEYCODES[key]
        ]
        combos.append(tuple(ordered))
    return combos


def parse_entries(inline: object, text: str) -> tuple[list[tuple[str, str]], int]:
    """Parse voice-command lines into ``(entries, malformed_count)``.

    Each line is ``phrase => key spec``: the first "=>" splits the spoken
    phrase from its key spec, both sides stripped. A blank line or a line
    starting with '#' is ignored. Inline entries come first, then file
    lines. Malformed lines (no separator, an empty phrase, or an invalid
    key spec) are only counted — their content is never logged (the
    loaders' contract). A phrase may contain ',' (lines split on lines
    only, like the rules/replacements editors). The first entry wins for a
    repeated normalised phrase."""
    if isinstance(inline, str):
        inline_lines = inline.splitlines()
    elif isinstance(inline, list):
        inline_lines = [str(value) for value in inline]
    else:
        inline_lines = []
    entries: list[tuple[str, str]] = []
    bad = 0
    for line in inline_lines + text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        phrase, sep, spec = line.partition("=>")
        phrase = phrase.strip()
        spec = spec.strip()
        if not sep or not phrase or not spec:
            bad += 1
            continue
        try:
            parse_key_spec(spec)
        except ValueError:
            bad += 1
            continue
        entries.append((phrase, spec))
    unique: dict[tuple[str, ...], tuple[str, str]] = {}
    for entry in entries:
        unique.setdefault(phrase_key(entry[0]), entry)
    return list(unique.values()), bad


def build_table(
    entries: Iterable[tuple[str, str]] = (),
) -> dict[tuple[str, ...], list[tuple[int, ...]]]:
    """The command table the session matches against: normalised phrase key
    -> parsed combos. Built-ins first; user entries override them by
    normalised phrase (the user's wording wins). Specs are expected
    pre-validated by parse_entries; built-ins are trusted (a test pins
    them)."""
    table: dict[tuple[str, ...], list[tuple[int, ...]]] = {}
    for phrase, spec in DEFAULT_COMMANDS:
        table[phrase_key(phrase)] = parse_key_spec(spec)
    for phrase, spec in entries:
        table[phrase_key(phrase)] = parse_key_spec(spec)
    return table


def match_command(
    utterance: str, table: dict[tuple[str, ...], list[tuple[int, ...]]]
) -> list[tuple[int, ...]] | None:
    """Match a whole (already normalised) utterance against the command
    table. Whole-utterance by design: the ENTIRE utterance must equal a
    command phrase — an embedded phrase never fires ("I said delete that
    file" is dictation, not a command). Returns the combos to send, or
    None when the utterance is not a command."""
    key = phrase_key(utterance)
    if not key:
        return None
    return table.get(key)
