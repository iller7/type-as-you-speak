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
