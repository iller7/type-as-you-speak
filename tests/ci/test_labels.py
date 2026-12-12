"""Exercise the metadata-only pull-request checks that never run PR code."""

import re
from pathlib import Path

import pytest
import yaml


ROOT = Path(__file__).resolve().parents[2]
pytestmark = pytest.mark.skipif(
    (ROOT / "PKG-INFO").is_file() and not (ROOT / ".github/workflows").is_dir(),
    reason="Source distributions intentionally omit GitHub workflow metadata",
)

ALLOWED_TYPES = (
    "feat",
    "fix",
    "ci",
    "docs",
    "refactor",
    "test",
    "chore",
    "build",
    "security",
)


def workflow(name):
    path = ROOT / ".github/workflows" / name
    assert path.is_file(), f"Missing workflow: {name}"
    return yaml.load(path.read_text(), Loader=yaml.BaseLoader)


def title_regex():
    script = workflow("labels.yml")["jobs"]["title"]["steps"][0]["run"]
    raw = re.search(r"^\s*re='(.*)'\s*$", script, re.MULTILINE)
    assert raw, "Title check no longer defines its regex in a shell variable"
    return re.compile(raw.group(1))


def test_title_check_rechecks_edited_pull_requests():
    on = workflow("labels.yml")["on"]
    types = on["pull_request_target"]["types"]
    assert {"opened", "synchronize", "reopened", "edited"} <= set(types)


def test_title_check_stays_metadata_only():
    job = workflow("labels.yml")["jobs"]["title"]
    assert job["if"] == "github.event_name == 'pull_request_target'"
    for step in job["steps"]:
        # A uses step would execute action code; the check must not.
        assert "uses" not in step


@pytest.mark.parametrize(
    "title",
    [
        "feat: add a feature",
        "feat(tray): add the system tray icon",
        "fix!: drop a broken option",
        "ci: enforce the Conventional Commit title rule",
        "security(gha): pin the checkout action",
    ],
)
def test_conventional_titles_pass(title):
    assert title_regex().match(title)


@pytest.mark.parametrize(
    "title",
    [
        "Add a feature",
        "feat add a feature",
        "feat:",
        "feat(): add a feature",
        "banana: add a feature",
        "",
    ],
)
def test_non_conventional_titles_fail(title):
    assert not title_regex().match(title)


def test_title_check_accepts_every_contribution_type():
    for type_ in ALLOWED_TYPES:
        assert title_regex().match(f"{type_}: do a thing")
