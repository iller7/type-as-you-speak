"""The manual page must cover the command line it documents (issues #248, #506).

The parser is the source of truth: every subcommand `build_parser()` accepts
and every flag it declares has to appear in man/tays.1 as a documented
entry, so adding a command or a flag without updating the page fails the
suite. The page ships from the deb, RPM and AUR builds and the source
install; this test pins its content, the staging lines pin its
distribution.
"""

import argparse
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MAN_PAGE = ROOT / "man" / "tays.1"


def _subcommand_names():
    """Every subcommand the CLI actually parses - the authoritative list."""
    from type_as_you_speak import cli

    parser = cli.build_parser()
    actions = [a for a in parser._actions if hasattr(a, "choices") and a.dest == "cmd"]
    assert len(actions) == 1, "expected exactly one subparser group"
    return set(actions[0].choices)


def _walk_parsers(parser, path=()):
    """Yield ``(path, parser)`` for the top-level parser and for every
    subparser at any depth - the full command surface the page covers."""
    yield path, parser
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            for name, child in action.choices.items():
                yield from _walk_parsers(child, path + (name,))


def _declared_flags():
    """(command line, flag) pairs for every option flag the parser declares,
    at any subparser depth - the authoritative list."""
    from type_as_you_speak import cli

    pairs = []
    for path, parser in _walk_parsers(cli.build_parser()):
        command = " ".join(("tays",) + tuple(path))
        for action in parser._actions:
            pairs += [
                (command, flag)
                for flag in action.option_strings
                if flag.startswith("-")
            ]
    return pairs


def _groff_pattern(flag):
    """Regex matching a flag as the page documents it: groff escapes
    hyphens with a backslash, and the page escapes them inconsistently
    (``--download-model`` vs ``--push-to-talk``), so every hyphen may
    carry its backslash."""
    return "".join(r"(?:\\)?-" if ch == "-" else re.escape(ch) for ch in flag)


def test_man_page_documents_every_subcommand():
    names = _subcommand_names()
    assert names, "the parser must define subcommands for this test to mean anything"
    text = MAN_PAGE.read_text(encoding="utf-8")
    missing = [name for name in sorted(names) if f"\\fB{name}\\fR" not in text]
    assert not missing, f"subcommands missing from the man page: {missing}"


def test_man_page_documents_every_declared_flag():
    """Every flag the parser declares appears in the page groff-escaped
    (issue #506): flags ship undocumented before this pinned them."""
    pairs = _declared_flags()
    assert pairs, "the parser must declare flags for this test to mean anything"
    text = MAN_PAGE.read_text(encoding="utf-8")
    missing = []
    for command, flag in pairs:
        # The boundary keeps a prefix flag (--de) from passing on a longer
        # documented one (--detach).
        if not re.search(_groff_pattern(flag) + r"(?![\w-])", text):
            missing.append(f"{command}: {flag}")
    assert not missing, f"flags missing from the man page: {missing}"


def test_man_page_enumerates_every_engine():
    """#586: the --engine choices are prose, not flags — pin that every
    engine the parser accepts is named in the page."""
    from type_as_you_speak import engines

    text = MAN_PAGE.read_text(encoding="utf-8")
    missing = [name for name in engines.names() if f"\\fI{name}\\fR" not in text]
    assert not missing, f"engines missing from the man page: {missing}"


def test_man_page_status_documents_the_exit_code_contract():
    """#877: the human-mode exit code for `status` was undocumented on
    every surface, and scripts polling it under set -e read the normal
    stopped state as failure. The page states the decided contract: both
    modes exit 0 in both states — the state is the report, not a failure."""
    text = MAN_PAGE.read_text(encoding="utf-8")
    assert "Exit 0 whether the session runs or is stopped" in text, (
        "the status entry must state the exit-code contract (#877)"
    )
    assert "never the exit code" in text, (
        "the --json entry must state that consumers read the state, "
        "not the exit code (#877)"
    )


def test_man_page_documents_the_exit_status_contract():
    """clig.dev: document exit codes. The page carries an EXIT STATUS section
    stating the one contract every command shares, so scripts, the docs and
    the terminal agree on what the codes mean — including the Ctrl-C code and
    download's finer-grained fetch codes, which live nowhere else."""
    text = MAN_PAGE.read_text(encoding="utf-8")
    assert ".SH EXIT STATUS" in text, "the page must document exit codes"
    # 130 (Ctrl-C) is documented on no other surface — pin the contract covers it.
    assert "130" in text
    # download's finer fetch codes are part of the same documented contract.
    assert "validation failed" in text


def test_man_page_names_the_real_package():
    """#875: the man page's GUI-extra install line named a package that
    does not exist (`type-as-you-speak[gui]`) — the distribution is `tays`
    (pyproject.toml; renamed in #756), and every other surface says
    `tays[gui]`. A stranger following the page installed a wrong or
    unowned package."""
    text = MAN_PAGE.read_text(encoding="utf-8")
    assert "pip install 'tays[gui]'" in text
    assert "type-as-you-speak[gui]" not in text


def test_man_page_cleanup_flag_states_the_disabled_pass():
    """#875: the --cleanup entry promised "enable it with cleanup_model in
    the configuration", but the session ignores the key while the pass is
    disabled (#490 descope — session.py logs it). The entry must state the
    disabled state, not the promise."""
    text = MAN_PAGE.read_text(encoding="utf-8")
    assert "enable it with" not in text, (
        "no entry may promise a key the session ignores (#875)"
    )
    assert "currently disabled" in text


def test_man_page_has_a_valid_header():
    text = MAN_PAGE.read_text(encoding="utf-8")
    first = text.splitlines()[0]
    # .TH name section date source manual - name upper-cased, section 1
    parts = first.split()
    assert parts[0] == ".TH" and parts[1] == "TAYS" and parts[2] == "1", first


def test_every_packaging_path_stages_the_page():
    """The page is only useful if each install path actually ships it."""
    staging = {
        "packaging/deb/build-deb.sh": 'man/tays.1 "$STAGE/usr/share/man/man1/tays.1"',
        "packaging/fedora/type-as-you-speak.spec": "man/tays.1",
        "packaging/aur/PKGBUILD.in": 'man/tays.1 "$pkgdir/usr/share/man/man1/tays.1"',
        "scripts/install-source.py": 'man" / "tays.1',
    }
    for rel, marker in staging.items():
        content = (ROOT / rel).read_text(encoding="utf-8")
        assert marker in content, f"{rel} does not stage man/tays.1"
