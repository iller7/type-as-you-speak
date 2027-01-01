# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""The shared console module (#551): one visual language for `tays setup`,
the input-stack fixer and `tays doctor`. Two contracts are under test: the
colour policy (NO_COLOR > FORCE_COLOR > TERM=dumb > TTY) and the plain-mode
markers — the byte-identical historical output that logs, scripts and the
installer's delegation keep reading. Styling never changes content."""

from types import SimpleNamespace

from type_as_you_speak import console


def _tty():
    return SimpleNamespace(isatty=lambda: True)


def _notty():
    return SimpleNamespace(isatty=lambda: False)


def test_plain_mode_keeps_the_historical_markers(monkeypatch):
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.delenv("FORCE_COLOR", raising=False)
    monkeypatch.setenv("TERM", "dumb")
    assert console.color_enabled(_tty()) is False
    assert console.ok_mark() == "[ok  ]"
    assert console.miss_mark() == "[MISS]"
    assert console.info_mark() == "[--  ]"
    assert console.warn_mark() == "[warn]"
    # The check lines are the exact historical bytes, hints inline.
    assert console.check_lines(True, "thing") == ["  [ok  ] thing"]
    assert console.check_lines(False, "thing", "a hint") == [
        "  [MISS] thing  -  a hint"
    ]
    # An ok line never carries a hint: the fact states itself.
    assert console.check_lines(True, "thing", "a hint") == ["  [ok  ] thing"]


def test_no_color_wins_over_force_color_and_a_terminal(monkeypatch):
    monkeypatch.setenv("NO_COLOR", "1")
    monkeypatch.setenv("FORCE_COLOR", "1")
    monkeypatch.setenv("TERM", "xterm-256color")
    assert console.color_enabled(_tty()) is False
    assert console.paint("x", "red") == "x"


def test_force_color_wins_over_dumb_term(monkeypatch):
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.setenv("FORCE_COLOR", "1")
    monkeypatch.setenv("TERM", "dumb")
    assert console.color_enabled(_tty()) is True


def test_empty_color_vars_are_not_a_decision(monkeypatch):
    # The policy is "set and non-empty": an empty var leaves the decision
    # to the next rule.
    monkeypatch.setenv("NO_COLOR", "")
    monkeypatch.setenv("FORCE_COLOR", "")
    monkeypatch.setenv("TERM", "dumb")
    assert console.color_enabled(_tty()) is False  # TERM=dumb decides
    monkeypatch.delenv("TERM", raising=False)
    assert console.color_enabled(_tty()) is True  # the TTY decides


def test_dumb_term_means_no_colour_even_on_a_terminal(monkeypatch):
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.delenv("FORCE_COLOR", raising=False)
    monkeypatch.setenv("TERM", "dumb")
    assert console.color_enabled(_tty()) is False


def test_colour_follows_the_terminal(monkeypatch):
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.delenv("FORCE_COLOR", raising=False)
    monkeypatch.setenv("TERM", "xterm-256color")
    assert console.color_enabled(_tty()) is True
    assert console.color_enabled(_notty()) is False


def test_colour_mode_glyphs_and_hint_placement(monkeypatch):
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.setenv("FORCE_COLOR", "1")
    assert console.ok_mark() == "\033[32m✓\033[0m"
    assert console.miss_mark() == "\033[31m✗\033[0m"
    lines = console.check_lines(False, "thing", "a hint")
    assert len(lines) == 2, "a terminal gets the hint on its own line"
    assert lines[0].endswith("thing")
    assert "a hint" in lines[1]
    assert "\033[" in lines[1], "the hint is dimmed"
    # An ok check with a hint stays one line — hints belong to misses.
    assert len(console.check_lines(True, "thing", "a hint")) == 1


def test_paint_is_a_no_op_when_colour_is_off(monkeypatch):
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.delenv("FORCE_COLOR", raising=False)
    monkeypatch.setenv("TERM", "dumb")
    assert console.paint("x", "red", "bold") == "x"
    assert console.paint("", "red") == ""
    assert console.section("Requirements") == "Requirements"


def test_the_plan_dialect_has_one_home(monkeypatch):
    # The fixers' plan lines: → / · with a dim detail and a $-prefixed run
    # echo on a terminal, [$] / [i] in plain mode (#1134).
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.setenv("FORCE_COLOR", "1")
    assert console.plan_line("install it", runs=True) == "  \033[36m→\033[0m install it"
    assert console.plan_line("do it yourself", runs=False) == (
        "  \033[2m·\033[0m do it yourself"
    )
    assert (
        console.plan_detail("uv pip install x") == "    \033[2muv pip install x\033[0m"
    )
    assert console.command_echo("uv pip install x") == (
        "      \033[2m$ uv pip install x\033[0m"
    )
    monkeypatch.delenv("FORCE_COLOR")
    monkeypatch.setenv("TERM", "dumb")
    assert console.plan_line("install it", runs=True) == "  [$] install it"
    assert console.plan_line("do it yourself", runs=False) == "  [i] do it yourself"
    assert console.plan_detail("uv pip install x") == "      uv pip install x"
    assert console.command_echo("uv pip install x") == "  $ uv pip install x"


def test_the_failure_line_is_the_one_stderr_shape(capsys):
    # A command's failure rides stderr as `tays: <message>` — the one
    # shape every failure path uses (#1134). It prints directly: the
    # stream is the fact, and stdout stays clean for the result.
    console.fail("cannot open log: OSError")
    captured = capsys.readouterr()
    assert captured.err == "tays: cannot open log: OSError\n"
    assert captured.out == ""


def test_the_fact_lines_have_one_home(monkeypatch):
    # One fact, one chrome: the four fact lines wear the marks' glyphs on a
    # terminal and the historical plain markers otherwise (#1134).
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.setenv("FORCE_COLOR", "1")
    assert console.ok_line("thing") == "  \033[32m✓\033[0m thing"
    assert console.miss_line("thing") == "  \033[31m✗\033[0m thing"
    assert console.warn_line("thing") == "  \033[33m!\033[0m thing"
    assert console.info_line("thing") == "  \033[2m·\033[0m thing"
    monkeypatch.delenv("FORCE_COLOR")
    monkeypatch.setenv("TERM", "dumb")
    assert console.ok_line("thing") == "  [ok  ] thing"
    assert console.miss_line("thing") == "  [MISS] thing"
    assert console.warn_line("thing") == "  [warn] thing"
    assert console.info_line("thing") == "  [--  ] thing"
