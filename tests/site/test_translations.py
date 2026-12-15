"""Locale integrity and staleness regressions for the docs site (#182).

The checks run against the repository itself for integrity (every locale
page declares its lang and an existing translated_from source), and
against a scratch git repo for the staleness contract — committed
timestamps make the fresh/stale distinction deterministic.
"""

import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "check-translations.py"


def run_script(root, *args):
    return subprocess.run(
        [sys.executable, str(SCRIPT), "--root", str(root), *args],
        capture_output=True,
        text=True,
        timeout=30,
    )


def make_page(path, lang, body="Content.", **extra):
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ["---", f"lang: {lang}"]
    lines += [f"{key}: {value}" for key, value in extra.items()]
    lines += ["---", "", f"# {path.stem}", "", body, ""]
    path.write_text("\n".join(lines))


def git(repo, *args, date=None):
    env = dict(os.environ)
    if date:
        env["GIT_AUTHOR_DATE"] = date
        env["GIT_COMMITTER_DATE"] = date
    subprocess.run(
        ["git", "-c", "user.name=T", "-c", "user.email=t@example.com", *args],
        cwd=repo,
        env=env,
        check=True,
        capture_output=True,
        text=True,
        timeout=30,
    )


def scratch_repo(tmp_path):
    repo = tmp_path / "repo"
    docs = repo / "docs"
    (docs / "_data").mkdir(parents=True)
    (docs / "_data" / "i18n.yml").write_text(
        "locales:\n  - code: en\n    name: English\n  - code: fr\n    name: Français\n"
    )
    git(repo, "init")
    return repo, docs


def test_a_fresh_translation_passes_and_coverage_is_reported(tmp_path):
    repo, docs = scratch_repo(tmp_path)
    make_page(docs / "guide.md", "en")
    make_page(docs / "fr" / "guide.md", "fr", translated_from="guide.md")
    git(repo, "add", "-A")
    git(repo, "commit", "-m", "initial", date="2026-01-01T00:00:00+00:00")
    result = run_script(repo)
    assert result.returncode == 0, result.stderr
    assert "en: 1" in result.stdout and "fr: 1" in result.stdout
    assert "STALE" not in result.stdout


def test_an_english_change_after_the_translation_is_stale(tmp_path):
    repo, docs = scratch_repo(tmp_path)
    make_page(docs / "guide.md", "en")
    make_page(docs / "fr" / "guide.md", "fr", translated_from="guide.md")
    git(repo, "add", "-A")
    git(repo, "commit", "-m", "initial", date="2026-01-01T00:00:00+00:00")
    make_page(docs / "guide.md", "en", body="Changed after the translation.")
    git(repo, "add", "-A")
    git(repo, "commit", "-m", "english moves on", date="2026-01-02T00:00:00+00:00")
    # Stale is a warning: the English fix is not blocked.
    result = run_script(repo)
    assert result.returncode == 0, result.stderr
    assert "STALE" in result.stdout and "guide.md" in result.stdout
    # Release checks turn it into an error.
    result = run_script(repo, "--strict")
    assert result.returncode == 1
    assert "STALE" in result.stdout


def test_broken_locale_pages_are_errors(tmp_path):
    repo, docs = scratch_repo(tmp_path)
    make_page(docs / "guide.md", "en")
    make_page(docs / "fr" / "guide.md", "fr")  # no translated_from
    make_page(docs / "fr" / "bad.md", "en", translated_from="guide.md")  # wrong lang
    make_page(docs / "fr" / "ghost.md", "fr", translated_from="nowhere.md")
    git(repo, "add", "-A")
    git(repo, "commit", "-m", "initial", date="2026-01-01T00:00:00+00:00")
    result = run_script(repo)
    assert result.returncode == 1
    assert "missing translated_from" in result.stderr
    assert "must declare lang: fr" in result.stderr
    assert "does not exist" in result.stderr


def test_the_real_site_passes_integrity():
    result = run_script(ROOT)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "fr:" in result.stdout
