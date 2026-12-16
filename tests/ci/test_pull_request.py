"""Exercise the read-only pull-request metadata checks in pull-request.yml."""

import re
import subprocess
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


def workflow():
    path = ROOT / ".github/workflows" / "pull-request.yml"
    assert path.is_file(), "Missing workflow: pull-request.yml"
    return yaml.load(path.read_text(), Loader=yaml.BaseLoader)


def step_run(job):
    return workflow()["jobs"][job]["steps"][0]["run"]


def test_workflow_uses_the_safe_pull_request_trigger():
    on = workflow()["on"]
    assert "pull_request_target" not in on, (
        "Metadata checks never need the target trigger"
    )
    types = on["pull_request"]["types"]
    assert {"opened", "synchronize", "reopened", "edited"} <= set(types)


def test_workflow_never_checks_out_pull_request_code():
    for job in workflow()["jobs"].values():
        for step in job["steps"]:
            assert "checkout" not in str(step.get("uses", ""))


def test_title_check_pins_the_standard_semantic_action():
    raw = (ROOT / ".github/workflows" / "pull-request.yml").read_text()
    match = re.search(
        r"uses: amannn/action-semantic-pull-request@([0-9a-f]{40}) # v\d+\.\d+\.\d+",
        raw,
    )
    assert match, (
        "The title check must use the standard semantic action pinned to a full SHA with a version comment"
    )
    assert workflow()["jobs"]["title"]["steps"][0]["uses"] == (
        f"amannn/action-semantic-pull-request@{match.group(1)}"
    )


def test_title_check_accepts_every_contribution_type():
    types = workflow()["jobs"]["title"]["steps"][0]["with"]["types"]
    declared = tuple(line.strip() for line in types.splitlines() if line.strip())
    assert declared == ALLOWED_TYPES


def test_title_check_exempts_release_please_pull_requests():
    ignore = workflow()["jobs"]["title"]["steps"][0]["with"]["ignoreLabels"]
    labels = [line.strip() for line in ignore.splitlines() if line.strip()]
    assert "release-please" in labels


def body_sections():
    match = re.search(r"for section in (.+); do", step_run("body"))
    assert match, "Body check must iterate the required template sections"
    return re.findall(r'"([^"]+)"', match.group(1))


def test_body_check_requires_exactly_the_template_sections():
    template = (ROOT / ".github" / "pull_request_template.md").read_text().splitlines()
    headings = [line for line in template if line.startswith("## ")]
    assert body_sections() == headings, (
        "Body check drifted from the pull request template"
    )


def test_body_and_branch_checks_exempt_bot_and_release_please_pull_requests():
    for job in ("body", "branch"):
        script = step_run(job)
        # Quoted: an unquoted "[bot]" glob is a one-character class and never
        # matches a real bot login such as "release-please[bot]".
        assert '*"[bot]")' in script
        # The release-please app has no "[bot]" login; its branches are the
        # stable identifier (release-please--branches--master--...).
        assert "release-please--*) exit 0" in script


def branch_regex():
    match = re.search(r"^\s*re='(.*)'\s*$", step_run("branch"), re.MULTILINE)
    assert match, "Branch check no longer defines its regex in a shell variable"
    return re.compile(match.group(1))


@pytest.mark.parametrize(
    "branch",
    [
        "feat/scratch-gate-test",
        "ci/pr-title-check",
        "fix/abc-123",
        "security/gha-pin-checkout",
    ],
)
def test_valid_branch_names_pass(branch):
    assert branch_regex().match(branch)


@pytest.mark.parametrize(
    "branch",
    [
        "scratch/gate-test",
        "feat/scratch_gate_test",
        "feat/scratch gate",
        "main",
        "feat/",
        "FEAT/thing",
        "feat/Thing",
        "",
    ],
)
def test_invalid_branch_names_fail(branch):
    assert not branch_regex().match(branch)


@pytest.mark.parametrize(
    ("links", "valid"),
    [
        ("Part of #10", True),
        ("Closes #42", True),
        ("Part of #10\r\nCloses #42", True),
        ("Fixes #42\nResolves #43", True),
        ("Refs #10", False),
        ("Refs: #10\nCloses #42", False),
        ("See #10\nCloses #42", False),
        ("Closes #42\nPart of #10", False),
        ("Part of #10\nIssue2 #11", False),
        ("Part of #10\nCloses #42\nMore prose", False),
        ("Closes #42  ", False),
        ("Closes #42\n## Linked issue\nCloses #43", False),
        ("Part of #", False),
        ("", False),
    ],
)
def test_issue_links_in_actual_body_check(links, valid):
    template = (ROOT / ".github/pull_request_template.md").read_text()
    body = template.split("## Linked issue")[0] + "## Linked issue\n\n" + links
    result = subprocess.run(
        ["bash", "-e", "-c", step_run("body")],
        env={"BODY": body, "AUTHOR": "contributor", "BRANCH": "fix/example"},
        capture_output=True,
        text=True,
        timeout=5,
    )
    assert (result.returncode == 0) == valid, result.stdout + result.stderr


def test_release_updates_cannot_cancel_each_others_required_checks():
    checks = workflow()
    assert checks["concurrency"]["cancel-in-progress"] == "true"
    # A fork with a release-looking branch still uses ordinary per-PR cancellation.
    assert checks["concurrency"]["group"] == (
        "pull-request-${{ github.event.pull_request.number }}-"
        "${{ github.event.pull_request.head.repo.full_name == github.repository && "
        "startsWith(github.head_ref, 'release-please--') && github.run_id || 'latest' }}"
    )
    for name in ("title", "body", "branch"):
        assert "if" not in checks["jobs"][name]
