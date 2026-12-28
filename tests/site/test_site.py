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
