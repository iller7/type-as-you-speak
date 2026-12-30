"""The product tagline is declared once and every public surface embeds it.

TAGLINE in ``type_as_you_speak/__init__.py`` is the single declaration: the
CLI help reads the constant, so ``tays --help`` cannot drift from it. The
packaging, metadata and README surfaces are file formats that cannot share a
runtime constant; they are hand maintained and pinned here as substring
checks, so changing the tagline without aligning a surface fails the suite.

Deliberate exclusions: the docs hero (``docs/index.md`` and
``docs/fr/index.md``) is a styled ``<br>``/``<span>`` pair translated en/fr,
checked only on its leading clause; desktop entries and in-app help describe
behaviour rather than carry the positioning tagline; CHANGELOG and AppStream
release notes are historical record.
"""

import ast
import re
import tomllib
from pathlib import Path

import type_as_you_speak
from type_as_you_speak import TAGLINE, cli

ROOT = Path(__file__).resolve().parents[2]
PACKAGE = ROOT / "src" / "type_as_you_speak"


def _read(relative_path):
    return (ROOT / relative_path).read_text(encoding="utf-8")


def _line_starting_with(relative_path, prefix):
    """The first line of a file that begins with *prefix*."""
    for line in _read(relative_path).splitlines():
        if line.startswith(prefix):
            return line
    raise AssertionError(f"{relative_path} has no line starting with {prefix!r}")


def test_tagline_has_a_single_declaration():
    """Exactly one TAGLINE assignment in the package - surfaces reference the
    constant, they do not re-state it."""
    declarations = []
    for module in sorted(PACKAGE.glob("*.py")):
        tree = ast.parse(module.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Assign):
                continue
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == "TAGLINE":
                    declarations.append((module.name, ast.literal_eval(node.value)))
    assert declarations == [("__init__.py", TAGLINE)], declarations


def test_cli_description_is_the_tagline():
    """The help headline is the constant itself - no drift possible."""
    assert cli.build_parser().description == TAGLINE


def test_package_docstring_carries_the_tagline():
    assert TAGLINE in type_as_you_speak.__doc__


def test_static_surfaces_embed_the_tagline():
    surfaces = {
        "pyproject.toml": tomllib.loads(_read("pyproject.toml"))["project"][
            "description"
        ],
        "README.md": _line_starting_with("README.md", "**"),
        "man/tays.1": _line_starting_with("man/tays.1", "tays \\-"),
        "packaging/aur/PKGBUILD.in": _line_starting_with(
            "packaging/aur/PKGBUILD.in", "pkgdesc="
        ),
        "packaging/deb/control": _line_starting_with(
            "packaging/deb/control", "Description:"
        ),
        "packaging/fedora/copr.spec": _line_starting_with(
            "packaging/fedora/copr.spec", "Summary:"
        ),
        "packaging/fedora/type-as-you-speak.spec": _line_starting_with(
            "packaging/fedora/type-as-you-speak.spec", "Summary:"
        ),
        "data/type-as-you-speak.metainfo.xml": re.search(
            r"<summary>(.*?)</summary>", _read("data/type-as-you-speak.metainfo.xml")
        ).group(1),
    }
    for surface, text in surfaces.items():
        assert TAGLINE in text, f"{surface} does not embed the tagline: {text!r}"


def test_docs_hero_leads_with_the_new_positioning():
    """The hero is a styled, translated pair - excluded from the verbatim
    check and pinned only on its leading clause, so gross drift is caught
    without breaking the en/fr translation symmetry."""
    for page, leading in (
        ("docs/index.md", "AI voice dictation"),
        ("docs/fr/index.md", "Dictée vocale IA"),
    ):
        hero = re.search(r'id="hero-title">([^<]*)', _read(page))
        assert hero and hero.group(1).startswith(leading), (page, hero)
