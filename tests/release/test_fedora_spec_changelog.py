"""Both Fedora specs need a %changelog entry for the date to come from
(issue #532).

Fedora's rpm configuration enables ``%source_date_epoch_from_changelog``:
reproducible builds derive SOURCE_DATE_EPOCH from the newest %changelog
entry. A spec with no entries builds with a warning and the epoch falls
back to build time. The bundled release spec already carries dated
entries; these pins keep the Copr template's entry present and make it
survive the ``@VERSION@`` substitution ``scripts/check-copr.sh`` performs
for any version.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

SPECS = (
    "packaging/fedora/copr.spec",
    "packaging/fedora/type-as-you-speak.spec",
)


def _changelog_entries(text):
    """The ``* ...`` entry header lines of the %changelog section."""
    if "%changelog" not in text:
        return []
    return [
        line
        for line in text.split("%changelog", 1)[1].splitlines()
        if line.startswith("* ")
    ]


def test_both_fedora_specs_carry_a_changelog_entry():
    for rel in SPECS:
        entries = _changelog_entries((ROOT / rel).read_text(encoding="utf-8"))
        assert entries, f"{rel} has no %changelog entry to take a date from"


def test_copr_changelog_entry_tracks_the_template_version():
    """``scripts/check-copr.sh`` renders the template with
    ``sed "s/@VERSION@/$version/"`` - the first occurrence per line, with
    $version from ``uv version --short``. The changelog entry must carry
    the placeholder so the rendered entry matches the rendered Version:
    tag for any version."""
    content = (ROOT / "packaging/fedora/copr.spec").read_text(encoding="utf-8")
    version = "9.9.9"
    rendered = "\n".join(
        line.replace("@VERSION@", version, 1) for line in content.splitlines()
    )
    declared = re.search(r"^Version:\s+(\S+)", rendered, re.M)
    assert declared is not None and declared.group(1) == version
    entries = _changelog_entries(rendered)
    assert entries, "copr.spec has no %changelog entry to take a date from"
    assert f"- {version}-" in entries[0], (
        "the changelog entry does not track the substituted version: " + entries[0]
    )
