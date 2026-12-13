"""The manual page must cover the command line it documents (issue #248).

The parser is the source of truth: every subcommand `build_parser()` accepts
has to appear in man/tays.1 as a documented entry, so adding a command
without updating the page fails the suite. The page ships from the deb,
RPM and AUR builds and the source install; this test pins its content, the
staging lines pin its distribution.
"""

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


def test_man_page_documents_every_subcommand():
    names = _subcommand_names()
    assert names, "the parser must define subcommands for this test to mean anything"
    text = MAN_PAGE.read_text(encoding="utf-8")
    missing = [name for name in sorted(names) if f"\\fB{name}\\fR" not in text]
    assert not missing, f"subcommands missing from the man page: {missing}"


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
