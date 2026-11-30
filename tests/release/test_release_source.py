"""Verify source identity without network calls, real tags or releases."""

import os
from pathlib import Path
import subprocess

import pytest


SCRIPT = Path(__file__).resolve().parents[2] / "scripts/verify-release-tag.sh"
SHA = "a" * 40


def verify(ref="refs/tags/v9.9.9", tag="v9.9.9", sha=SHA):
    return subprocess.run(
        ["bash", str(SCRIPT), tag, sha, ref],
        capture_output=True,
        text=True,
        env=os.environ,
    )


@pytest.mark.parametrize("annotated", [False, True])
def test_accepts_only_the_selected_tag_commit(release_git, monkeypatch, annotated):
    monkeypatch.setenv("TAYS_GIT_ANNOTATED", str(int(annotated)))
    result = verify()
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == SHA


@pytest.mark.parametrize(
    "ref", ["refs/heads/master", "refs/heads/v9.9.9", "refs/tags/v9.9.8"]
)
def test_master_or_other_ref_dispatch_fails_before_git_access(release_git, ref):
    assert verify(ref=ref).returncode != 0
    assert not release_git.exists()


@pytest.mark.parametrize("variable", ["TAYS_GIT_HEAD", "TAYS_GIT_TARGET"])
def test_checkout_or_remote_tag_mismatch_is_rejected(
    release_git, monkeypatch, variable
):
    monkeypatch.setenv(variable, "c" * 40)
    assert verify().returncode != 0


def test_missing_remote_tag_fails(release_git, monkeypatch):
    monkeypatch.setenv("TAYS_GIT_MISSING", "1")
    assert verify().returncode != 0


@pytest.mark.parametrize(
    "tag,sha", [("master", SHA), ("v9.9.9", "short"), ("v9.9.9\nextra", SHA)]
)
def test_invalid_identity_is_rejected_before_git(release_git, tag, sha):
    assert verify(tag=tag, sha=sha).returncode != 0
    assert not release_git.exists()
