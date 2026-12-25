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
    make_page(docs / "other.md", "en")
    git(repo, "add", "-A")
    git(repo, "commit", "-m", "unrelated", date="2026-01-03T00:00:00+00:00")
    assert run_script(repo, "--strict").returncode == 1
    make_page(
        docs / "fr" / "guide.md", "fr", body="Updated.", translated_from="guide.md"
    )
    git(repo, "add", "-A")
    git(repo, "commit", "-m", "refresh", date="2026-01-04T00:00:00+00:00")
    assert run_script(repo, "--strict").returncode == 0


def test_shallow_clone_reports_unknown_freshness(tmp_path):
    repo, docs = scratch_repo(tmp_path)
    make_page(docs / "guide.md", "en")
    make_page(docs / "fr" / "guide.md", "fr", translated_from="guide.md")
    git(repo, "add", "-A")
    git(repo, "commit", "-m", "initial", date="2026-01-01T00:00:00+00:00")
    make_page(docs / "guide.md", "en", body="Changed.")
    git(repo, "commit", "-am", "source revision", date="2026-01-02T00:00:00+00:00")
    shallow = tmp_path / "shallow"
    git(tmp_path, "clone", "--depth=1", repo.as_uri(), str(shallow))
    result = run_script(shallow)
    assert result.returncode == 0
    assert "UNKNOWN" in result.stdout
    assert run_script(shallow, "--strict").returncode == 1
    git(shallow, "fetch", "--unshallow")
    restored = run_script(shallow)
    assert "UNKNOWN" not in restored.stdout
    assert "STALE" in restored.stdout


def test_excluded_files_do_not_count_as_site_pages(tmp_path):
    repo, docs = scratch_repo(tmp_path)
    (docs / "_config.yml").write_text("exclude:\n  - local.md\n  - fr/notes.md\n")
    (docs / "local.md").write_bytes(b"\xff")
    make_page(docs / "guide.md", "en")
    make_page(docs / "fr" / "notes.md", "wrong")
    result = run_script(repo)
    assert result.returncode == 0
    assert "en: 1" in result.stdout and "fr: 0" in result.stdout
    (docs / "broken.md").write_text("missing metadata")
    assert run_script(repo).returncode == 1


def test_exclude_shape_drift_fails_loud_instead_of_being_ignored(tmp_path):
    repo, docs = scratch_repo(tmp_path)
    make_page(docs / "guide.md", "en")
    for config_text in (
        "exclude: [local.md]\n",
        "exclude: local.md\n",
        "exclude:\n  - - local.md\n",
        "exclude:\n  local: guide.md\n",
        "exclude:\n  - key: value\n",
    ):
        (docs / "_config.yml").write_text(config_text)
        result = run_script(repo)
        assert result.returncode == 1, config_text
        assert "exclude" in result.stderr, config_text
    # The supported flat shape keeps working.
    (docs / "_config.yml").write_text("exclude:\n  - local.md\n")
    assert run_script(repo).returncode == 0


def test_an_english_page_without_a_translation_fails_the_check(tmp_path):
    repo, docs = scratch_repo(tmp_path)
    make_page(docs / "index.md", "en")
    make_page(docs / "fr" / "index.md", "fr", translated_from="index.md")
    make_page(docs / "guide.md", "en")
    make_page(docs / "fr" / "guide.md", "fr", translated_from="guide.md")
    git(repo, "add", "-A")
    git(repo, "commit", "-m", "initial", date="2026-01-01T00:00:00+00:00")
    # An English page with no French twin fails the check by default —
    # coverage is enforced, not just reported (#507).
    make_page(docs / "extra.md", "en")
    git(repo, "add", "-A")
    git(repo, "commit", "-m", "english moves on", date="2026-01-02T00:00:00+00:00")
    result = run_script(repo)
    assert result.returncode == 1
    assert "extra.md" in result.stderr
    assert "translation-exclusions.yml" in result.stderr
    # Release checks fail on it too: enforcement is not --strict-only.
    assert run_script(repo, "--strict").returncode == 1
    # Landing the twin page clears the error.
    make_page(docs / "fr" / "extra.md", "fr", translated_from="extra.md")
    git(repo, "add", "-A")
    git(repo, "commit", "-m", "translate", date="2026-01-03T00:00:00+00:00")
    assert run_script(repo).returncode == 0


def test_a_declared_exemption_keeps_an_untranslated_page_passing(tmp_path):
    repo, docs = scratch_repo(tmp_path)
    make_page(docs / "index.md", "en")
    make_page(docs / "fr" / "index.md", "fr", translated_from="index.md")
    make_page(docs / "guide.md", "en")
    make_page(docs / "fr" / "guide.md", "fr", translated_from="guide.md")
    make_page(docs / "extra.md", "en")
    git(repo, "add", "-A")
    git(repo, "commit", "-m", "initial", date="2026-01-01T00:00:00+00:00")
    # Without the declaration the uncovered page fails the check.
    assert run_script(repo).returncode == 1
    # Declaring it in the reviewed exclusion list makes it pass instead.
    exemptions = docs / "_data" / "translation-exclusions.yml"
    exemptions.parent.mkdir(parents=True, exist_ok=True)
    exemptions.write_text("# Intentionally English-only.\nexclusions:\n  - extra.md\n")
    result = run_script(repo)
    assert result.returncode == 0, result.stderr
    assert "en: 3" in result.stdout and "fr: 2" in result.stdout
    # Removing the declaration brings the error back.
    exemptions.unlink()
    assert run_script(repo).returncode == 1


def test_exemption_shape_drift_fails_loud_instead_of_being_ignored(tmp_path):
    repo, docs = scratch_repo(tmp_path)
    make_page(docs / "guide.md", "en")
    make_page(docs / "fr" / "guide.md", "fr", translated_from="guide.md")
    git(repo, "add", "-A")
    git(repo, "commit", "-m", "initial", date="2026-01-01T00:00:00+00:00")
    exemptions = docs / "_data" / "translation-exclusions.yml"
    exemptions.parent.mkdir(parents=True, exist_ok=True)
    for text in (
        "exclusions: [guide.md]\n",
        "exclusions: guide.md\n",
        "exclusions:\n  - - guide.md\n",
        "exclusions:\n  key: value\n",
        "exclusions:\n  - guide.md # reason inline\n",
    ):
        exemptions.write_text(text)
        result = run_script(repo)
        assert result.returncode == 1, text
        assert "translation-exclusions.yml" in result.stderr, text
    # The supported flat shape keeps working.
    exemptions.write_text("exclusions:\n  - extra.md\n")
    assert run_script(repo).returncode == 0


def test_a_locale_without_an_index_page_is_not_enforced(tmp_path):
    repo, docs = scratch_repo(tmp_path)
    registry = docs / "_data" / "i18n.yml"
    registry.write_text(registry.read_text() + "  - code: de\n    name: Deutsch\n")
    make_page(docs / "index.md", "en")
    make_page(docs / "guide.md", "en")
    make_page(docs / "notes.md", "en")
    make_page(docs / "fr" / "index.md", "fr", translated_from="index.md")
    make_page(docs / "fr" / "guide.md", "fr", translated_from="guide.md")
    make_page(docs / "fr" / "notes.md", "fr", translated_from="notes.md")
    git(repo, "add", "-A")
    git(repo, "commit", "-m", "initial", date="2026-01-01T00:00:00+00:00")
    # A locale the site never offers (no index page) does not trigger
    # coverage enforcement — availability is derived from the pages.
    make_page(docs / "de" / "notes.md", "de", translated_from="notes.md")
    git(repo, "add", "-A")
    git(repo, "commit", "-m", "german starts", date="2026-01-02T00:00:00+00:00")
    assert run_script(repo).returncode == 0
    # Landing the German index activates the locale and enforces coverage.
    make_page(docs / "de" / "index.md", "de", translated_from="index.md")
    git(repo, "add", "-A")
    git(repo, "commit", "-m", "german index", date="2026-01-03T00:00:00+00:00")
    result = run_script(repo)
    assert result.returncode == 1
    assert "de" in result.stderr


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


def test_content_drift_flags_structure_and_code_changes(tmp_path):
    # #591: heading-structure and code-block drift are stale even when
    # commit timestamps say the translation is fresh.
    repo, docs = scratch_repo(tmp_path)
    make_page(docs / "guide.md", "en", body="## Section\n\n```sh\ntays start\n```")
    make_page(docs / "fr" / "guide.md", "fr", translated_from="guide.md")
    git(repo, "add", "-A")
    git(repo, "commit", "-m", "initial", date="2026-01-01T00:00:00+00:00")
    result = run_script(repo)
    assert result.returncode == 0, result.stderr
    assert "heading structure differs" in result.stdout
    assert "code blocks differ" in result.stdout
    # Translated comments and mermaid labels are fine; only the
    # command skeleton must match.
    make_page(
        docs / "fr" / "guide.md",
        "fr",
        body="## Section\n\n```sh\ntays start  # démarrer\n```",
        translated_from="guide.md",
    )
    git(repo, "add", "-A")
    git(repo, "commit", "-m", "translate", date="2026-01-02T00:00:00+00:00")
    result = run_script(repo)
    assert "STALE" not in result.stdout, result.stdout


def test_recommitting_a_translation_does_not_hide_content_drift(tmp_path):
    repo, docs = scratch_repo(tmp_path)
    make_page(docs / "guide.md", "en", body="```sh\ntays start\n```")
    make_page(
        docs / "fr" / "guide.md",
        "fr",
        body="```sh\ntays start\n```",
        translated_from="guide.md",
    )
    git(repo, "add", "-A")
    git(repo, "commit", "-m", "initial", date="2026-01-01T00:00:00+00:00")
    make_page(docs / "guide.md", "en", body="```sh\ntays start --foreground\n```")
    git(repo, "add", "-A")
    git(repo, "commit", "-m", "english moves on", date="2026-01-02T00:00:00+00:00")
    # Re-commit the translation with only a prose touch: timestamps now
    # say "fresh", but the code block still does not match the source.
    make_page(
        docs / "fr" / "guide.md",
        "fr",
        body="Mise à jour.\n\n```sh\ntays start\n```",
        translated_from="guide.md",
    )
    git(repo, "add", "-A")
    git(repo, "commit", "-m", "refresh prose", date="2026-01-03T00:00:00+00:00")
    result = run_script(repo)
    assert "code blocks differ" in result.stdout
    assert run_script(repo, "--strict").returncode == 1


def test_translated_from_must_name_the_same_page(tmp_path):
    repo, docs = scratch_repo(tmp_path)
    make_page(docs / "guide.md", "en")
    make_page(docs / "other.md", "en")
    make_page(docs / "fr" / "guide.md", "fr", translated_from="other.md")
    git(repo, "add", "-A")
    git(repo, "commit", "-m", "initial", date="2026-01-01T00:00:00+00:00")
    result = run_script(repo)
    assert result.returncode == 1
    assert "must name the same page" in result.stderr


def test_the_real_site_passes_integrity():
    result = run_script(ROOT)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "fr:" in result.stdout
