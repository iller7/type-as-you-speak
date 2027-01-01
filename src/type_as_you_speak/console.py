# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""One visual language for the text CLI surface (`tays setup`, the input-stack
fixer, `tays doctor`): section headers, coloured marks and dim hints on a
terminal; the historical plain-ASCII markers everywhere else (#551).

The colour policy is the industry-standard one, in precedence order:

1. ``NO_COLOR`` set and non-empty (https://no-color.org) — never colour.
2. ``FORCE_COLOR`` set and non-empty — always colour (CI, logs, pipes).
3. ``TERM=dumb`` — never colour.
4. otherwise — colour only when the stream is a TTY.

Plain mode is not a degraded stub: it keeps the exact ``[ok  ]`` / ``[MISS]``
/ ``[--  ]`` / ``[warn]`` markers this CLI has always printed, so logs,
scripts, the installer's delegation and the test suite keep reading the same
text. Only a terminal gains the glyphs, colour and hint placement. Styling
never changes content: reports carry the same facts as before, and the JSON
surfaces do not go through here at all.

The visual-language convention for the text CLI surfaces (#1134): a report
or fixer surface (``setup``, ``uninstall``, ``doctor``, the fixers) speaks
through this module — marks, sections, ``check_lines``, the fact lines
(``ok_line``, ``miss_line``, ``warn_line``, ``info_line``), ``note``,
``fail_note``, ``kv``, the plan dialect (``plan_line``, ``plan_detail``,
``command_echo``) and the stderr failure line (``fail``) — so one kind of
fact wears one chrome everywhere.
Raw ``print`` stays for what this module deliberately does not own:
structural spacing between sections, verbatim machine-readable output,
and verbatim text that is not a composed fact — usage lines, the
download-error tables and toolchain help, the remedy line paired with
a failure.
Which stream a command's line rides is a command-output rule, stated in
CONTRIBUTING's "CLI output" section.
"""

from __future__ import annotations

import os
import sys

_STYLES = {
    "bold": "\033[1m",
    "dim": "\033[2m",
    "red": "\033[31m",
    "green": "\033[32m",
    "yellow": "\033[33m",
    "cyan": "\033[36m",
}
_RESET = "\033[0m"

# The plain-mode markers: byte-identical to the pre-colour CLI output.
_OK = "[ok  ]"
_MISS = "[MISS]"
_INFO = "[--  ]"
_WARN = "[warn]"


def color_enabled(stream=None) -> bool:
    """The policy above, evaluated per call (cheap, and a test or a caller
    can flip the environment between lines). ``stream`` defaults to stdout —
    the surface the report is written to."""
    if os.environ.get("NO_COLOR"):
        return False
    if os.environ.get("FORCE_COLOR"):
        return True
    if os.environ.get("TERM") == "dumb":
        return False
    try:
        return bool((sys.stdout if stream is None else stream).isatty())
    except (AttributeError, ValueError):
        return False


def paint(text: str, *styles: str) -> str:
    """Wrap ``text`` in the named styles' ANSI codes; unchanged plain text
    when colour is off (or the text is empty)."""
    if not text or not color_enabled():
        return text
    return "".join(_STYLES[name] for name in styles) + text + _RESET


def section(text: str) -> str:
    """A section header (also used for the app header line)."""
    return paint(text, "bold")


def ok_mark() -> str:
    return paint("✓", "green") if color_enabled() else _OK


def miss_mark() -> str:
    return paint("✗", "red") if color_enabled() else _MISS


def info_mark() -> str:
    return paint("·", "dim") if color_enabled() else _INFO


def warn_mark() -> str:
    return paint("!", "yellow") if color_enabled() else _WARN


def ok_line(text: str) -> str:
    """One ok fact: the ✓ mark on a terminal, ``[ok  ]`` in plain mode,
    with the text beside it."""
    return f"  {ok_mark()} {text}"


def miss_line(text: str) -> str:
    """One missed fact: ✗ / ``[MISS]`` with the text beside it."""
    return f"  {miss_mark()} {text}"


def warn_line(text: str) -> str:
    """One warning fact: ! / ``[warn]`` with the text beside it."""
    return f"  {warn_mark()} {text}"


def info_line(text: str) -> str:
    """One informational fact: · / ``[--  ]`` with the text beside it."""
    return f"  {info_mark()} {text}"


def check_lines(ok: bool, label: str, hint: str = "") -> list[str]:
    """One check in the shared format. A terminal gets the mark on its own
    line and a failing check's hint on a second dim line, aligned under the
    label — a long remedy never wraps the check. Plain mode keeps the
    historical single inline line (``[MISS] label  -  hint``). A hint never
    rides an ok line: the fact states itself, the fix belongs to a miss."""
    headline = ok_line(label) if ok else miss_line(label)
    if color_enabled():
        if hint and not ok:
            return [headline, f"    {paint(hint, 'dim')}"]
        return [headline]
    if hint and not ok:
        headline += f"  -  {hint}"
    return [headline]


def note(text: str) -> str:
    """A continuation line under a check or file line (a pointer or aside),
    aligned under the text it belongs to (column 4): dim on a terminal,
    plain-indented otherwise."""
    if color_enabled():
        return f"    {paint(text, 'dim')}"
    return f"         {text}"


def fail_note(text: str) -> str:
    """A failure line: the red ✗ on a terminal, the historical ``!!``
    prefix otherwise."""
    if color_enabled():
        return f"  {miss_mark()} {text}"
    return f"  !! {text}"


def fail(message: str) -> None:
    """The command's failure line: ``tays: <message>`` on stderr — the one
    shape every failure path rides (#1134's stream rule: a command's result
    on stdout, its failure here), so logs, scripts and the Monitor's reader
    see a single prefix. This helper prints directly rather than returning
    a string: the stream is the fact, and there is nothing to compose."""
    print(f"tays: {message}", file=sys.stderr)


def kv(key: str, value: str) -> str:
    """``  key: value`` — the key dimmed on a terminal, plain otherwise."""
    return f"  {paint(key, 'dim')}: {value}"


def plan_line(what: str, *, runs: bool) -> str:
    """One planned step's headline — the fixers' shared plan dialect
    (#1134): ``→`` on a terminal and ``[$]`` in plain mode when the step
    runs a command or writes a file, ``·`` / ``[i]`` when it is guidance
    the user carries out. The consent plan and the apply loop head a step
    with the same line, so a step never changes marks between the two."""
    if color_enabled():
        glyph = paint("→", "cyan") if runs else paint("·", "dim")
        return f"  {glyph} {what}"
    return f"  {'[$]' if runs else '[i]'} {what}"


def plan_detail(text: str) -> str:
    """The exact command, file write or path a planned step carries, on
    its own line under the headline: dim on a terminal, indented to the
    headline's text column otherwise."""
    if color_enabled():
        return f"    {paint(text, 'dim')}"
    return f"      {text}"


def command_echo(command: str) -> str:
    """The ``$ command`` line printed immediately before a step runs —
    every command is visible before it executes."""
    if color_enabled():
        return f"      {paint('$ ' + command, 'dim')}"
    return f"  $ {command}"
