"""The opt-in completion scripts must list the command line they complete (#515).

Same convention as the man-page test: the parser is the source of truth, so
every subcommand ``build_parser()`` accepts and every flag it declares at a
given level has to appear in that level's completion lists - adding a command
or a flag without updating the scripts fails the suite, in both directions (no
missing entries, no stale ones). The functional checks run the scripts in real
bash and zsh to prove they populate the shell's completion reply, not just
that the words are present. The staging lines pin the distribution (issue
#531): the scripts ship from the source archive, the source install, the deb,
both RPM specs and the AUR build, each into its distro's conventional
completion location.
"""

import argparse
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
BASH_COMPLETION = ROOT / "completions" / "tays.bash"
ZSH_COMPLETION = ROOT / "completions" / "_tays"


def _command_surface():
    """(subcommand names, {command path: declared option strings}) straight
    from ``build_parser()`` - the authoritative lists. The path is a tuple of
    subcommand names: ``()`` for the top level, ``("start",)`` for
    ``tays start``."""
    from type_as_you_speak import cli

    def walk(p, path=()):
        yield (
            path,
            {
                flag
                for action in p._actions
                for flag in action.option_strings
                if flag.startswith("-")
            },
        )
        for action in p._actions:
            if isinstance(action, argparse._SubParsersAction):
                for name, child in action.choices.items():
                    yield from walk(child, path + (name,))

    levels = dict(walk(cli.build_parser()))
    # The scripts are flat tables - one branch per command. A nested
    # subparser level would need nested branches the surface does not have.
    assert all(len(path) <= 1 for path in levels), (
        "nested subcommands are not representable in the flat completion tables"
    )
    return {path[0] for path in levels if path}, levels


def _bash_completion_table():
    """(commands, default flags, {command: flags}) as the bash script declares
    them. The script's format is deliberately mechanical so this parse is
    unambiguous: one ``commands=(...)`` line, one default ``flags=(...)``
    assignment and one ``name) flags=(...) ;;`` branch per subcommand."""
    text = BASH_COMPLETION.read_text(encoding="utf-8")
    commands = re.search(r"^\s*commands=\(([^)]*)\)", text, re.M)
    assert commands, "no commands list found in the bash script"
    default = re.search(r"^\s*flags=\(([^)]*)\)", text, re.M)
    assert default, "no default flags found in the bash script"
    branches = dict(
        (name, flags.split())
        for name, flags in re.findall(
            r"^\s+([\w-]+)\)\s+flags=\(([^)]*)\)\s*;;$", text, re.M
        )
    )
    return commands.group(1).split(), default.group(1).split(), branches


def _zsh_completion_table():
    """(commands, default flags, {command: flags}) as the zsh script declares
    them. Commands carry their summary after a colon, as ``_describe`` shows
    it; the flag branches use the same mechanical shape as the bash script."""
    text = ZSH_COMPLETION.read_text(encoding="utf-8")
    block = re.search(r"^\s*commands=\(\n(.*?)^\s*\)$", text, re.M | re.S)
    assert block, "no commands list found in the zsh script"
    # Single-quoted, except summaries containing a quote ('gui' extra).
    entries = [
        pair[0] or pair[1]
        for pair in re.findall(r"'([^']*)'|\"([^\"]*)\"", block.group(1))
    ]
    assert entries, "the zsh commands list is empty"
    assert all(":" in entry for entry in entries), (
        "every zsh command entry needs a 'name:summary' form for _describe"
    )
    commands = [entry.split(":", 1)[0] for entry in entries]
    default = re.search(r"^\s*flags=\(([^)]*)\)", text, re.M)
    assert default, "no default flags found in the zsh script"
    branches = dict(
        (name, flags.split())
        for name, flags in re.findall(
            r"^\s+([\w-]+)\)\s+flags=\(([^)]*)\)\s*;;$", text, re.M
        )
    )
    return commands, default.group(1).split(), branches


def _zsh_summaries():
    """{name: summary} as the zsh script's ``name:summary`` entries declare
    them — the only hand-written copy of a command's summary anywhere."""
    text = ZSH_COMPLETION.read_text(encoding="utf-8")
    block = re.search(r"^\s*commands=\(\n(.*?)^\s*\)$", text, re.M | re.S)
    assert block, "no commands list found in the zsh script"
    # Entries are single-quoted, except those whose summary itself contains
    # a quote (the optional 'gui' extra) — split the matched pair by which
    # alternative fired.
    entries = [
        pair[0] or pair[1]
        for pair in re.findall(r"'([^']*)'|\"([^\"]*)\"", block.group(1))
    ]
    return dict(entry.split(":", 1) for entry in entries)


def _assert_table_matches_parser(table, names, levels, script):
    commands, default, branches = table
    assert set(commands) == names, (
        f"{script}: command list drifts from the parser: "
        f"missing {sorted(names - set(commands))}, "
        f"stale {sorted(set(commands) - names)}"
    )
    assert set(default) == levels[()], (
        f"{script}: top-level flag list drifts from the parser"
    )
    for name in names:
        assert name in branches, f"{script}: no completion branch for '{name}'"
        assert set(branches[name]) == levels[(name,)], (
            f"{script}: flags for '{name}' drift from the parser: "
            f"missing {sorted(levels[(name,)] - set(branches[name]))}, "
            f"stale {sorted(set(branches[name]) - levels[(name,)])}"
        )


def test_bash_completion_table_matches_the_parser():
    names, levels = _command_surface()
    assert names, "the parser must define subcommands for this test to mean anything"
    _assert_table_matches_parser(
        _bash_completion_table(), names, levels, BASH_COMPLETION.name
    )


def test_zsh_completion_table_matches_the_parser():
    names, levels = _command_surface()
    assert names, "the parser must define subcommands for this test to mean anything"
    _assert_table_matches_parser(
        _zsh_completion_table(), names, levels, ZSH_COMPLETION.name
    )


def test_zsh_completion_summaries_match_the_parser():
    """The completion's descriptions are the same one-liners the About
    page shows: they must be the parser's verbatim, not a paraphrase that
    goes stale when a command's behaviour changes (the setup summary in
    #636 was the proof). A behaviour change that alters a summary must
    update this script in the same change."""
    from type_as_you_speak import cli

    parser_summaries = {
        name: summary for name, summary, _command in cli.iter_subcommands()
    }
    assert parser_summaries, "the parser must define subcommands for this test"
    assert _zsh_summaries() == parser_summaries, (
        "zsh completion summaries drift from the parser: "
        + ", ".join(
            f"{name}: parser={parser_summaries.get(name)!r} "
            f"_tays={_zsh_summaries().get(name)!r}"
            for name in sorted(set(parser_summaries) | set(_zsh_summaries()))
            if parser_summaries.get(name) != _zsh_summaries().get(name)
        )
    )


def _bash_completions(*words):
    """Run the bash script's completion function in real bash over a simulated
    command line and return the candidates it offers - the same machinery a
    user's shell runs."""
    script = (
        'source "$1"; '
        'COMP_WORDS=("${@:2}"); '
        "COMP_CWORD=$(( ${#COMP_WORDS[@]} - 1 )); "
        "_tays_complete; "
        'printf "%s\\n" "${COMPREPLY[@]}"'
    )
    result = subprocess.run(
        ["bash", "-c", script, "bash", str(BASH_COMPLETION), *words],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    return result.stdout.split()


def test_bash_completion_function_completes_commands_and_flags():
    names, levels = _command_surface()
    # First word: every subcommand, and prefix filtering through compgen.
    assert set(_bash_completions("tays", "")) == names
    assert _bash_completions("tays", "key") == ["keybind"]
    # Top-level flags, then each command's own flags. A single "-" prefix
    # matches every declared flag; "--" narrows to the long ones, proving
    # the filter runs through the real compgen path.
    assert set(_bash_completions("tays", "-")) == set(levels[()])
    assert set(_bash_completions("tays", "start", "-")) == set(levels[("start",)])
    assert set(_bash_completions("tays", "keybind", "-")) == set(levels[("keybind",)])
    assert set(_bash_completions("tays", "start", "--")) == {
        flag for flag in levels[("start",)] if flag.startswith("--")
    }
    # After a subcommand a non-flag word offers nothing: the remaining
    # positionals (model, device names) are not statically completable.
    assert _bash_completions("tays", "download", "small") == []


def _zsh_completions(*words):
    """Run the zsh script's function under zsh itself over a simulated
    command line, with the completion machinery stubbed: compadd records the
    flags array it was offered, _describe the command list (names only, as
    the widget matches them). Returns what the function would offer."""
    harness = """
compadd() {
    if [[ "$1" == "-a" ]]; then
        local ref="$2"
        reply=("${(@P)ref}")
    else
        reply=("$@")
    fi
}
_describe() {
    shift 2
    local array="$2"
    reply=("${(@P)array}")
    reply=("${(@)reply%%:*}")
}
source "$1"
shift
words=("$@")
CURRENT=${#words[@]}
_tays
print -r -- "${(@)reply}"
"""
    result = subprocess.run(
        ["zsh", "-f", "-c", harness, "zsh", str(ZSH_COMPLETION), *words],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    return result.stdout.split()


@pytest.mark.skipif(shutil.which("zsh") is None, reason="zsh is not installed")
def test_zsh_completion_function_completes_commands_and_flags():
    names, levels = _command_surface()
    assert set(_zsh_completions("tays", "")) == names
    # The stubbed compadd records the whole array; the widget narrows it by
    # the typed prefix, so a single "-" matches every declared flag.
    assert set(_zsh_completions("tays", "-")) == set(levels[()])
    assert set(_zsh_completions("tays", "start", "-")) == set(levels[("start",)])
    assert set(_zsh_completions("tays", "devices", "-")) == set(levels[("devices",)])
    # After a subcommand a non-flag word offers nothing, as in bash.
    assert _zsh_completions("tays", "download", "small") == []


def test_every_packaging_path_stages_the_completions():
    """The scripts are only useful if each install path actually ships them
    (issue #531): same convention as the man-page pin - the staging lines pin
    the distribution, each into its distro's conventional completion location.
    The source archive is first: the RPM and AUR builds consume the sdist."""
    staging = {
        "MANIFEST.in": ("include completions/tays.bash completions/_tays",),
        "packaging/deb/build-deb.sh": (
            'completions/tays.bash "$STAGE/usr/share/bash-completion/completions/tays"',
            'completions/_tays "$STAGE/usr/share/zsh/vendor-completions/_tays"',
        ),
        "packaging/fedora/copr.spec": (
            "completions/tays.bash %{buildroot}%{_datadir}/bash-completion/completions/tays",
            "completions/_tays %{buildroot}%{_datadir}/zsh/site-functions/_tays",
        ),
        "packaging/fedora/type-as-you-speak.spec": (
            "completions/tays.bash %{buildroot}/usr/share/bash-completion/completions/tays",
            "completions/_tays %{buildroot}/usr/share/zsh/site-functions/_tays",
        ),
        "packaging/aur/PKGBUILD.in": (
            'completions/tays.bash "$pkgdir/usr/share/bash-completion/completions/tays"',
            'completions/_tays "$pkgdir/usr/share/zsh/site-functions/_tays"',
        ),
        "scripts/install-source.py": ('bash-completion" / "completions" / "tays',),
    }
    for rel, markers in staging.items():
        content = (ROOT / rel).read_text(encoding="utf-8")
        for marker in markers:
            assert marker in content, f"{rel} does not stage the completions: {marker}"


def test_both_rpm_specs_list_the_completions_in_files():
    """Staging alone ships nothing: %files must claim the staged completions
    (issue #531), or the build fails on installed-but-unpackaged files."""
    for rel, listed in {
        "packaging/fedora/copr.spec": (
            "%{_datadir}/bash-completion/completions/tays",
            "%{_datadir}/zsh/site-functions/_tays",
        ),
        "packaging/fedora/type-as-you-speak.spec": (
            "/usr/share/bash-completion/completions/tays",
            "/usr/share/zsh/site-functions/_tays",
        ),
    }.items():
        content = (ROOT / rel).read_text(encoding="utf-8")
        # Only the %files section counts: the same paths also appear in
        # %install (prefixed with %{buildroot}), which this must not satisfy.
        files_section = content.split("%files", 1)[1]
        for entry in listed:
            assert entry in files_section, f"{rel} %files does not list {entry}"
