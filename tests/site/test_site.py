"""Static documentation generation and publication-boundary regressions."""

import json
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]


def run_script(name, *args):
    return subprocess.run(
        [sys.executable, str(ROOT / "scripts" / name), *map(str, args)],
        capture_output=True,
        text=True,
        timeout=30,
    )


def test_reference_generation_uses_public_defaults_and_current_cli(tmp_path):
    metadata = tmp_path / "release.json"
    metadata.write_text(
        json.dumps(
            {
                "tag_name": "v9.9.9",
                "html_url": "https://github.com/iller7/type-as-you-speak/releases/tag/v9.9.9",
            }
        )
    )
    output = tmp_path / "docs"
    result = run_script(
        "prepare-docs.py", "--output-dir", output, "--release-json", metadata
    )
    assert result.returncode == 0, result.stderr
    reference = (output / "_includes/generated/reference.md").read_text()
    assert "tays" in reference and "--model" in reference
    assert "strict_offline" in reference and "true" in reference
    assert "small.en" in reference
    data = json.loads((output / "_data/build.json").read_text())
    assert data["release_tag"] == "v9.9.9"
    assert (output / "assets/generated/app-icon.svg").is_file()
    for name in (
        "vendor-cohere.svg",
        "vendor-ibm.svg",
        "vendor-nvidia.svg",
        "vendor-openai.svg",
    ):
        assert (output / "assets/generated" / name).is_file(), name


def test_generated_reference_covers_every_dictate_override(tmp_path):
    """#589: every user-facing DICTATE_* override in config._ENV_MAP must
    appear in the generated reference with its config option, and the
    diagnostic-only vars must be named in both configuration guides."""
    from type_as_you_speak.config import _ENV_MAP

    output = tmp_path / "docs"
    result = run_script("prepare-docs.py", "--output-dir", output)
    assert result.returncode == 0, result.stderr
    reference = (output / "_includes/generated/reference.md").read_text()
    for env, (key, _convert) in _ENV_MAP.items():
        assert f"| `{env}` | `{key}` |" in reference, env
    for guide in ("docs/configuration.md", "docs/fr/configuration.md"):
        text = (ROOT / guide).read_text(encoding="utf-8")
        for diagnostic in ("DICTATE_DRY_RUN", "DICTATE_WAV", "DICTATE_REALTIME"):
            assert diagnostic in text, f"{diagnostic} missing from {guide}"
            assert diagnostic not in _ENV_MAP, diagnostic


def test_troubleshooting_commit_lag_floors_match_the_code():
    """#875: the troubleshooting pages named the wrong Cohere floor (2.5 s
    where COMMIT_LAG_FLOORS_S says 1.5 s) — the #753 floor work updated
    configuration.md and architecture.md but missed troubleshooting.md in
    both languages. The pin reads the values from the code, so a floor
    change without the docs fails here."""
    from type_as_you_speak.config import COMMIT_LAG_FLOORS_S

    en = (ROOT / "docs" / "troubleshooting.md").read_text(encoding="utf-8")
    fr = (ROOT / "docs" / "fr" / "troubleshooting.md").read_text(encoding="utf-8")
    cohere = COMMIT_LAG_FLOORS_S["cohere"]
    assert f"Cohere {cohere} s" in en
    assert f"Cohere {str(cohere).replace('.', ',')} s" in fr
    whisper = COMMIT_LAG_FLOORS_S["whisper"]
    assert f"Whisper and Parakeet hold a {whisper} s minimum" in en
    assert (
        f"Whisper et Parakeet maintiennent un minimum de "
        f"{str(whisper).replace('.', ',')} s" in fr
    )


def test_cleanup_section_points_nowhere_hidden():
    """#875: the cleanup section directed users to the Download button on
    the Settings window's Corrections tab — the very row the section says
    is hidden while the pass is disabled (#490 descope). The pointer is
    gone in both languages; the fetch path that remains is the command."""
    for guide in ("docs/text-processing.md", "docs/fr/text-processing.md"):
        text = (ROOT / guide).read_text(encoding="utf-8")
        assert "the cleanup model's **Download**" not in text, guide
        assert "bouton **Download** du modèle de nettoyage" not in text, guide


def test_pill_placement_caveat_lives_in_both_languages():
    """#875: the French pill paragraph dropped the X11/Wayland placement
    caveat the English carries (#847) — on Wayland the compositor places
    the window and no placement is stored. Both languages must carry it."""
    en = (ROOT / "docs" / "desktop-integration.md").read_text(encoding="utf-8")
    fr = (ROOT / "docs" / "fr" / "desktop-integration.md").read_text(encoding="utf-8")
    en_line = next(line for line in en.splitlines() if "snaps the pill" in line)
    fr_line = next(line for line in fr.splitlines() if "s'accroche au bord" in line)
    for line in (en_line, fr_line):
        assert "X11" in line and "Wayland" in line


def test_diagnostics_section_lives_in_both_languages():
    """#965: the diagnostics master switch is documented in both
    languages — the fr mirror carries the same key, the same per-run
    override and the same trade (diagnosability for zero output, never
    sold as a privacy feature)."""
    en = (ROOT / "docs" / "configuration.md").read_text(encoding="utf-8")
    fr = (ROOT / "docs" / "fr" / "configuration.md").read_text(encoding="utf-8")
    assert "## Diagnostic logs" in en
    assert "## Journaux de diagnostic" in fr
    for doc in (en, fr):
        assert "`diagnostics`" in doc
        assert "DICTATE_DIAGNOSTICS" in doc


def test_local_docs_build_needs_no_release_credentials(tmp_path):
    result = run_script("prepare-docs.py", "--output-dir", tmp_path)
    assert result.returncode == 0, result.stderr
    data = json.loads((tmp_path / "_data/build.json").read_text())
    assert (
        data["release_url"]
        == "https://github.com/iller7/type-as-you-speak/releases/latest"
    )


def test_site_checker_accepts_baseurl_links_and_encoded_fragments(tmp_path):
    (tmp_path / "index.html").write_text(
        '<html><h1>Home</h1><a href="/type-as-you-speak/guide.html#hello%2Dworld">Guide</a></html>'
    )
    (tmp_path / "guide.html").write_text(
        '<html><h1 id="hello-world">Guide</h1><a href="./">Home</a></html>'
    )
    result = run_script("check-site.py", tmp_path)
    assert result.returncode == 0, result.stderr


def test_site_checker_reports_every_error_in_one_run(tmp_path):
    # Collect-all: a build with several broken links reports them all,
    # not just the first.
    (tmp_path / "index.html").write_text(
        "<html><h1>Home</h1>"
        '<a href="/type-as-you-speak/missing-one.html">One</a>'
        '<a href="/type-as-you-speak/missing-two.html">Two</a>'
        '<a href="#absent">Anchor</a></html>'
    )
    result = run_script("check-site.py", tmp_path)
    assert result.returncode != 0
    assert "missing-one.html" in result.stderr
    assert "missing-two.html" in result.stderr
    assert "Broken anchor" in result.stderr


@pytest.mark.parametrize(
    "link,expected",
    [
        ("/type-as-you-speak/missing.html", "Broken link"),
        ("#absent", "Broken anchor"),
        ("https://example.invalid/track.js", "External resource"),
    ],
)
def test_site_checker_rejects_broken_links_and_remote_resources(
    tmp_path, link, expected
):
    element = (
        f'<script src="{link}"></script>'
        if link.startswith("https:")
        else f'<a href="{link}">Link</a>'
    )
    (tmp_path / "index.html").write_text("<html><h1>Home</h1>" + element + "</html>")
    result = run_script("check-site.py", tmp_path)
    assert result.returncode != 0
    assert expected in result.stderr


def test_voice_commands_doc_states_the_leading_hash_contract():
    """#871: the voice-commands paragraph called the file "hotwords-file
    style", but the two parsers disagree — the hotwords file cuts an entry
    at the first `#` anywhere in the line, while the commands parser skips
    only lines starting with `#` and keeps a mid-line `#` as phrase
    content. The docs must state the leading-`#` contract, the convention
    the corrections lists already document."""
    en = (ROOT / "docs" / "text-processing.md").read_text(encoding="utf-8")
    fr = (ROOT / "docs" / "fr" / "text-processing.md").read_text(encoding="utf-8")
    en_para = next(
        line
        for line in en.splitlines()
        if "voice_commands_file" in line and "phrase =>" in line
    )
    fr_para = next(line for line in fr.splitlines() if "voice_commands_file" in line)
    assert "hotwords" not in en_para.lower()
    assert "hotwords" not in fr_para.lower()
    assert "Lines starting with `#`" in en_para
    assert "commençant par `#`" in fr_para


def test_hotwords_doc_states_the_separator_contract():
    """#895: the wording implied a comma could sit inside a hotword entry
    ("commas work too" in the GUI tip), but commas and semicolons are
    separators at every surface — the editor splits the box on them, the
    runtime inline value splits on them, and the engine prompt joins
    entries with commas, so a comma inside an entry fragments it
    everywhere. The docs must state the contract."""
    en = (ROOT / "docs" / "configuration.md").read_text(encoding="utf-8")
    fr = (ROOT / "docs" / "fr" / "configuration.md").read_text(encoding="utf-8")
    en_para = next(
        line for line in en.splitlines() if "hotwords, tails and fillers" in line
    )
    fr_para = next(
        line
        for line in fr.splitlines()
        if "hotwords, de tails et de remplissages" in line
    )
    assert "Commas and semicolons separate entries" in en_para
    assert "Les virgules et les points-virgules séparent les entrées" in fr_para
