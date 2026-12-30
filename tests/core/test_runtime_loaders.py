"""The corrections loaders' surfacing wording, pinned per surface (#872).

The loaders collapsed onto one read-and-warn helper and one malformed count
line — this pin keeps each surface's wording (the label, the fallback that
survives an unreadable file, the count line) from drifting when the helper
changes. What the log must NEVER carry (entry content) is pinned in
tests/privacy/test_privacy.py; these checks pin what it does say.
"""

from type_as_you_speak import runtime


def test_unreadable_file_warns_with_label_and_fallback_per_surface(tmp_path, capsys):
    # A directory where the file should be: read_corrections raises OSError.
    blocker = tmp_path / "block"
    blocker.mkdir()
    path = str(blocker)

    runtime.load_hotwords("", path)
    runtime.load_tail_lines([], path)
    runtime._load_corrections([], path, "cleanup-fillers")
    runtime.load_cleanup_rules([], path)
    runtime.load_replacements([], path)
    runtime.load_voice_commands([], path)

    err = capsys.readouterr().err
    for line in (
        "hotwords file unreadable (OSError) — inline list only",
        "hallucination-tails file unreadable (OSError) — inline list only",
        "cleanup-fillers file unreadable (OSError) — inline list only",
        "cleanup rules file unreadable (OSError) — inline rules only",
        "replacements file unreadable (OSError) — inline list only",
        "voice-commands file unreadable (OSError) — built-ins only",
    ):
        assert line in err, line


def test_malformed_line_count_wording_per_parser(tmp_path, capsys):
    rules = tmp_path / "rules.txt"
    rules.write_text("bogus sentinel-line\n", encoding="utf-8")
    replacements = tmp_path / "replacements.txt"
    replacements.write_text("no arrow here\n", encoding="utf-8")
    commands = tmp_path / "commands.txt"
    commands.write_text("phrase => not.a.key\n", encoding="utf-8")

    runtime.load_cleanup_rules([], str(rules))
    runtime.load_replacements([], str(replacements))
    runtime.load_voice_commands([], str(commands))

    err = capsys.readouterr().err
    for line in (
        "cleanup rules: 1 malformed line(s) skipped",
        "replacements: 1 malformed line(s) skipped",
        "voice commands: 1 malformed line(s) skipped",
    ):
        assert line in err, line


def test_missing_file_is_worded_missing_not_unreadable(tmp_path, capsys):
    # #958: a configured-but-missing corrections file is a valid state
    # (setup seeds it, Settings creates it on Save) — the warning says
    # "missing" and names the fallback that survives; "unreadable" stays
    # reserved for a file that exists but cannot be read. The signal is
    # kept: a typo'd path is still reported, just honestly.
    path = str(tmp_path / "not-created.txt")

    runtime.load_hotwords("", path)
    runtime.load_tail_lines([], path)
    runtime._load_corrections([], path, "cleanup-fillers")
    runtime.load_cleanup_rules([], path)
    runtime.load_replacements([], path)
    runtime.load_voice_commands([], path)

    err = capsys.readouterr().err
    for line in (
        "hotwords file missing — inline list only",
        "hallucination-tails file missing — inline list only",
        "cleanup-fillers file missing — inline list only",
        "cleanup rules file missing — inline rules only",
        "replacements file missing — inline list only",
        "voice-commands file missing — built-ins only",
    ):
        assert line in err, line
    assert "unreadable" not in err
