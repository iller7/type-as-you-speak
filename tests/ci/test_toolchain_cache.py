"""Exercise cache trust and refresh policy from the workflows used by CI."""

from fnmatch import fnmatchcase
import importlib.util
from pathlib import Path
import re
import sys
from types import SimpleNamespace

import pytest
import yaml


ROOT = Path(__file__).resolve().parents[2]
pytestmark = pytest.mark.skipif(
    (ROOT / "PKG-INFO").is_file() and not (ROOT / ".github/workflows").is_dir(),
    reason="Source distributions intentionally omit GitHub workflow metadata",
)


def workflow(name):
    path = ROOT / ".github/workflows" / name
    assert path.is_file(), f"Missing workflow: {name}"
    return yaml.load(path.read_text(), Loader=yaml.BaseLoader)


def enabled(
    expression,
    *,
    event="pull_request",
    ref="refs/pull/171/merge",
    matrix=None,
    **inputs,
):
    """Evaluate the boolean/comparison subset used by our workflow guards."""
    if expression is None:
        return True
    expression = expression.strip().removeprefix("${{").removesuffix("}}").strip()
    expression = expression.replace("&&", " and ").replace("||", " or ")
    expression = re.sub(r"!(?!=)", "not ", expression).strip()
    return eval(
        expression,
        {"__builtins__": {}},
        {
            "github": SimpleNamespace(event_name=event, ref=ref),
            "inputs": SimpleNamespace(
                **{"toolchain_only": False, "refresh_toolchain": False, **inputs}
            ),
            "matrix": SimpleNamespace(**(matrix or {})),
            "true": True,
            "false": False,
            "always": lambda: True,
            "startsWith": lambda value, prefix: value.startswith(prefix),
        },
    )


@pytest.mark.parametrize("job", ["deb", "rpm"])
@pytest.mark.parametrize(
    "event,ref,can_write",
    [
        ("pull_request", "refs/pull/171/merge", False),
        ("pull_request_target", "refs/heads/master", False),
        ("workflow_run", "refs/heads/master", False),
        ("push", "refs/heads/feature", False),
        ("push", "refs/tags/v0.6.2", False),
        ("workflow_dispatch", "refs/heads/feature", False),
        ("push", "refs/heads/master", True),
        ("schedule", "refs/heads/master", True),
        ("workflow_dispatch", "refs/heads/master", True),
    ],
)
def test_only_trusted_master_events_can_export_cache(job, event, ref, can_write):
    steps = workflow("packages.yml")["jobs"][job]["steps"]
    exporters = [s for s in steps if "--cache-to" in s.get("run", "")]
    assert exporters
    assert all(
        bool(enabled(s.get("if"), event=event, ref=ref)) == can_write for s in exporters
    )


def test_pull_requests_build_only_the_newest_deb_profile():
    job = workflow("packages.yml")["jobs"]["deb"]
    entries = job["strategy"]["matrix"]["include"]
    assert {entry["distro"] for entry in entries} == {
        "ubuntu24.04",
        "ubuntu26.04",
        "debian12",
        "debian13",
    }
    # The job-level condition cannot see the matrix context, so the subset is
    # enforced on the steps that do the work.
    build = next(
        s
        for s in job["steps"]
        if s.get("name") == "Build, audit and install native package"
    )
    predecessor = next(
        s
        for s in job["steps"]
        if s.get("name") == "Prepare a verified predecessor for upgrade checks"
    )
    upload = next(s for s in job["steps"] if s.get("name") == "Upload the build report")
    for entry in entries:
        matrix = {"distro": entry["distro"]}
        newest = entry["distro"] == "ubuntu26.04"
        # PRs: only the newest profile builds.
        assert enabled(build["if"], matrix=matrix) is newest
        assert enabled(predecessor["if"], matrix=matrix) is newest
        assert enabled(upload["if"], matrix=matrix) is newest
        # Trusted events: every profile builds.
        for event, ref in (
            ("push", "refs/heads/master"),
            ("schedule", "refs/heads/master"),
            ("push", "refs/tags/v0.9.0"),
        ):
            assert enabled(build["if"], event=event, ref=ref, matrix=matrix)
            assert enabled(predecessor["if"], event=event, ref=ref, matrix=matrix)
        # Toolchain-only refreshes never build packages, on any event.
        assert not enabled(build["if"], toolchain_only=True, matrix=matrix)
        assert not enabled(predecessor["if"], toolchain_only=True, matrix=matrix)


def test_the_summary_pr_scope_matches_the_deb_subset():
    # scripts/package-summary.py marks the DEB profiles pull requests skip;
    # its built set must be exactly the distros the deb job's step conditions
    # allow on pull_request events.
    job = workflow("packages.yml")["jobs"]["deb"]
    entries = job["strategy"]["matrix"]["include"]
    build = next(
        s
        for s in job["steps"]
        if s.get("name") == "Build, audit and install native package"
    )
    pr_built = {
        entry["distro"]
        for entry in entries
        if enabled(build["if"], matrix={"distro": entry["distro"]})
    }
    spec = importlib.util.spec_from_file_location(
        "package_summary_drift", ROOT / "scripts/package-summary.py"
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    assert pr_built == module.PR_SCOPE_BUILT


def test_toolchain_exports_the_full_cache_chain():
    # mode=min can leave unchanged middle layers (the uv install) out of the
    # exported chain, so PR restores miss them and rebuild; max exports all.
    for job_name in ("deb", "rpm"):
        steps = workflow("packages.yml")["jobs"][job_name]["steps"]
        exporter = next(s for s in steps if "--cache-to" in s.get("run", ""))
        assert "mode=max" in exporter["run"]


@pytest.mark.parametrize("job", ["deb", "rpm"])
def test_normal_package_build_restores_cache_without_exporting_results(job):
    steps = workflow("packages.yml")["jobs"][job]["steps"]
    builds = [s for s in steps if "type=local," in s.get("run", "")]
    assert builds
    for step in builds:
        # The deb build step carries the PR subset condition, which reads the
        # matrix context; ubuntu26.04 is the profile PRs build.
        assert enabled(step.get("if"), matrix={"distro": "ubuntu26.04"})
        assert "--cache-from" in step["run"] and "type=gha," in step["run"]
        assert "--cache-to" not in step["run"]
        assert "--no-cache" not in step["run"]


@pytest.mark.parametrize("job", ["deb", "rpm"])
def test_inline_buildx_exposes_the_github_runtime_for_the_gha_cache(job):
    steps = workflow("packages.yml")["jobs"][job]["steps"]
    # Inline buildx silently drops the gha cache import unless the runtime
    # token and URL are in its environment, so the exposure step must run
    # before the first gha build in each job.
    expose = next(
        (s for s in steps if "ghaction-github-runtime@" in s.get("uses", "")), None
    )
    assert expose is not None
    assert "if" not in expose
    first_gha = next(i for i, s in enumerate(steps) if "type=gha" in s.get("run", ""))
    assert steps.index(expose) < first_gha


@pytest.mark.parametrize("job", ["deb", "rpm"])
def test_toolchain_only_mode_skips_predecessor_build_and_package_upload(job):
    steps = workflow("packages.yml")["jobs"][job]["steps"]
    # Predecessor, package build, build-report upload and package upload are
    # all gated on the toolchain_only input.
    skipped = [
        s
        for s in steps
        if s.get("name", "").startswith(
            ("Prepare a verified predecessor", "Build, audit")
        )
        or "actions/upload-artifact@" in s.get("uses", "")
    ]
    assert len(skipped) == 4
    for step in skipped:
        assert not enabled(
            step.get("if"),
            event="workflow_dispatch",
            ref="refs/heads/master",
            toolchain_only=True,
        )


def test_toolchain_only_mode_does_not_build_arch():
    assert not enabled(
        workflow("packages.yml")["jobs"]["arch"].get("if"), toolchain_only=True
    )


def test_weekly_ci_refreshes_toolchain_but_prs_do_not_force_rebuilds():
    expression = (
        workflow("ci.yml")["jobs"]["packages"].get("with", {}).get("refresh_toolchain")
    )
    assert expression is not None
    assert enabled(expression, event="schedule", ref="refs/heads/master")
    assert not enabled(expression)


def test_cache_refresh_builds_only_toolchains_and_covers_all_toolchain_sources():
    refresh = workflow("toolchain-cache.yml")
    triggers = refresh["on"]
    assert set(triggers) == {"push", "workflow_dispatch"}
    assert triggers["push"]["branches"] == ["master"]
    job = refresh["jobs"]["refresh"]
    assert job["with"]["toolchain_only"] == "true"
    assert job["with"]["refresh_toolchain"] == "true"
    assert not enabled(
        job.get("if"), event="workflow_dispatch", ref="refs/heads/feature"
    )
    assert enabled(job.get("if"), event="push", ref="refs/heads/master")
    paths = triggers["push"]["paths"]
    sources = {
        ".github/workflows/packages.yml",
        ".github/workflows/toolchain-cache.yml",
    }
    for job_name in ("deb", "rpm"):
        steps = workflow("packages.yml")["jobs"][job_name]["steps"]
        toolchain = next(
            s for s in steps if s.get("name") == "Refresh shared package toolchain"
        )
        source = re.search(r"-f ([^\s]+\.Dockerfile)", toolchain["run"]).group(1)
        sources.add(source)
        prefix = (ROOT / source).read_text().split("FROM toolchain AS build")[0]
        sources.update(re.findall(r"^COPY ([^\s]+) ", prefix, re.MULTILINE))
        # The no-cache-filter is applied when (and only when) the caller asks
        # for a toolchain refresh.
        assert (
            enabled(toolchain["env"]["NO_CACHE_FILTER"], refresh_toolchain=True)
            == "toolchain"
        )
        assert not enabled(toolchain["env"]["NO_CACHE_FILTER"])
    assert all(
        any(fnmatchcase(source, pattern) for pattern in paths) for source in sources
    )
