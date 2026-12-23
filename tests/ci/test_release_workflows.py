"""Keep the release workflow bound to the event commit, including manual reruns."""

import os
from pathlib import Path
import subprocess

import pytest
import yaml


WORKFLOWS = Path(__file__).resolve().parents[2] / ".github/workflows"


def jobs(name):
    return yaml.safe_load((WORKFLOWS / f"{name}.yml").read_text())["jobs"]


@pytest.mark.parametrize("name", ["publish", "checks", "packages"])
def test_every_checkout_uses_the_triggering_commit(name):
    checkouts = [
        step["with"]
        for job in jobs(name).values()
        for step in job.get("steps", [])
        if step.get("uses", "").startswith("actions/checkout@")
    ]
    assert checkouts
    for checkout in checkouts:
        assert checkout["ref"] == "${{ github.sha }}"
        assert checkout["persist-credentials"] is False


@pytest.mark.parametrize(
    "ref,allowed",
    [
        ("refs/tags/v9.9.9", True),
        ("refs/heads/master", False),
        ("refs/heads/v9.9.9", False),
        ("refs/tags/v9.9.8", False),
    ],
)
def test_source_rejects_a_different_ref_before_checkout(ref, allowed):
    source = jobs("publish")["source"]
    first = source["steps"][0]
    assert first["env"]["RELEASE_TAG"] == "${{ inputs.tag || github.ref_name }}"
    assert "uses" not in first
    result = subprocess.run(
        ["bash", "-e", "-c", first["run"]],
        env={**os.environ, "GITHUB_REF": ref, "RELEASE_TAG": "v9.9.9"},
        capture_output=True,
    )
    assert (result.returncode == 0) == allowed


def test_only_verified_source_reaches_publication():
    stages = jobs("publish")
    gate = stages["source"]
    assert "verify-release-tag.sh" in str(gate["steps"])
    assert "check-release.py" in str(gate["steps"])
    for name in ("checks", "packages", "build", "publish", "verify"):
        needs = stages[name]["needs"]
        assert needs == "source" or (isinstance(needs, list) and "source" in needs)
    for name in ("source", "build", "publish", "verify"):
        tags = [
            step["env"]["RELEASE_TAG"]
            for step in stages[name]["steps"]
            if "RELEASE_TAG" in step.get("env", {})
        ]
        assert tags[-1] == "${{ github.ref_name }}"
    for name in ("publish", "verify"):
        assert stages[name]["steps"][-1]["env"]["RELEASE_SHA"] == "${{ github.sha }}"


def _needs_of(job):
    needs = job.get("needs", [])
    return [needs] if isinstance(needs, str) else list(needs)


def _ancestors(stages, name):
    """The transitive set of jobs `name` waits on."""
    seen = set()
    stack = _needs_of(stages[name])
    while stack:
        dep = stack.pop()
        if dep not in seen:
            seen.add(dep)
            stack.extend(_needs_of(stages[dep]))
    return seen


def test_copr_qualification_hard_gates_the_release():
    """#536: the ship-time Copr SRPM qualification blocks a tagged release."""
    stages = jobs("publish")
    rebuild = jobs("copr")["rebuild"]

    qualifiers = [
        name
        for name, job in stages.items()
        if any("check-copr.sh" in step.get("run", "") for step in job.get("steps", []))
    ]
    assert len(qualifiers) == 1, (
        "exactly one publish job must run the Copr qualification"
    )
    gate = stages[qualifiers[0]]

    # Mirror the rebuild job's runner setup from copr.yml.
    assert gate["runs-on"] == rebuild["runs-on"]
    assert gate["timeout-minutes"] == rebuild["timeout-minutes"]

    def pinned(job):
        return [step["uses"] for step in job.get("steps", []) if "uses" in step]

    assert pinned(gate) == pinned(rebuild)

    def setup_uv(job):
        return next(
            step["with"]
            for step in job.get("steps", [])
            if step.get("uses", "").startswith("astral-sh/setup-uv@")
        )

    assert setup_uv(gate) == setup_uv(rebuild)
    assert [step["run"] for step in gate["steps"] if "run" in step] == [
        step["run"] for step in rebuild["steps"] if "run" in step
    ]

    # build must need the qualification (directly or transitively), so a red
    # result blocks build, publish and verify.
    assert qualifiers[0] in _ancestors(stages, "build")
    assert qualifiers[0] in _ancestors(stages, "publish")

    # The gate runs in parallel with the existing checks/packages jobs: no
    # qualification lane may wait on another lane. It carries no condition,
    # so both publish triggers (tag push and workflow_dispatch) fire it.
    lanes = {"checks", "packages", qualifiers[0]}
    for lane in lanes:
        assert not (lanes - {lane}) & set(_needs_of(stages[lane]))
    assert "if" not in gate
