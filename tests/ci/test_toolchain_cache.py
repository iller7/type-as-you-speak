"""Exercise cache trust and refresh policy from the workflows used by CI."""

from fnmatch import fnmatchcase
import importlib.util
import json
import os
import subprocess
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
    workflow_name="ci",
    head_ref="",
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
            "github": SimpleNamespace(
                event_name=event, ref=ref, workflow=workflow_name, head_ref=head_ref
            ),
            "runner": SimpleNamespace(os="Linux"),
            "inputs": SimpleNamespace(
                **{"toolchain_only": False, "refresh_toolchain": False, **inputs}
            ),
            "matrix": SimpleNamespace(**(matrix or {})),
            "true": True,
            "false": False,
            "always": lambda: True,
            "fromJSON": json.loads,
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


def deb_targets(event):
    matrix = workflow("packages.yml")["jobs"]["deb"]["strategy"]["matrix"]
    return enabled(matrix["distro"], event=event)


def test_pull_requests_schedule_only_the_newest_deb_profile():
    assert deb_targets("pull_request") == ["ubuntu26.04"]
    for event in ("push", "schedule", "workflow_dispatch"):
        assert sorted(deb_targets(event)) == [
            "debian12",
            "debian13",
            "ubuntu24.04",
            "ubuntu26.04",
        ]


def test_deb_profile_lookup_requires_a_pinned_image(tmp_path):
    steps = workflow("packages.yml")["jobs"]["deb"]["steps"]
    lookup = next(s for s in steps if s.get("id") == "profile")
    assert lookup["shell"] == "python"
    profiles = json.loads((ROOT / "packaging/containers/deb-profiles.json").read_text())
    assert set(profiles) == set(deb_targets("push"))
    for distro in [*profiles, "unknown"]:
        output = tmp_path / distro
        result = subprocess.run(
            [sys.executable, "-c", lookup["run"]],
            cwd=ROOT,
            env={**os.environ, "GITHUB_OUTPUT": str(output), "DISTRO": distro},
            timeout=10,
        )
        if distro not in profiles:
            assert result.returncode != 0
            continue
        assert result.returncode == 0
        fields = dict(line.split("=", 1) for line in output.read_text().splitlines())
        assert fields == profiles[distro]
        assert re.fullmatch(
            r"(ubuntu|debian):[0-9.-]+(?:slim)?@sha256:[a-f0-9]{64}", fields["image"]
        )


def test_the_summary_pr_scope_matches_the_deb_subset():
    pr_built = set(deb_targets("pull_request"))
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
        assert enabled(step.get("if"))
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
        "packaging/containers/deb-profiles.json",
        ".github/workflows/packages.yml",
        ".github/workflows/toolchain-cache.yml",
    }
    for job_name in ("deb", "rpm"):
        steps = workflow("packages.yml")["jobs"][job_name]["steps"]
        toolchain = next(
            s for s in steps if s.get("name") == "Refresh shared package toolchain"
        )
        source = re.search(
            r"(packaging/containers/\S+\.Dockerfile)\b", toolchain["run"]
        ).group(1)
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


@pytest.mark.parametrize("event", ["pull_request", "schedule", "workflow_dispatch"])
@pytest.mark.parametrize("validation", ["standard", "granite", "parakeet"])
def test_only_manual_probes_replace_normal_ci(event, validation):
    ci = workflow("ci.yml")
    choice = ci["on"]["workflow_dispatch"]["inputs"]["validation"]
    assert choice["default"] == "standard"
    assert choice["options"] == ["standard", "granite", "parakeet"]
    jobs = ci["jobs"]
    manual = event == "workflow_dispatch" and validation != "standard"
    for name, expected in (
        ("recognition-probe", manual),
        ("changes", not manual),
        ("passed", not manual),
    ):
        assert enabled(jobs[name]["if"], event=event, validation=validation) == expected
    assert enabled(jobs["passed"]["name"], event=event, validation=validation) == (
        "standard CI omitted" if manual else "passed"
    )
    probe = jobs["recognition-probe"]
    assert probe["env"]["ENGINE"] == "${{ inputs.validation }}"
    steps = probe["steps"]
    commands = "\n".join(step.get("run", "") for step in steps)
    for script in ("prepare-test-model", "check-inference-network"):
        assert f'{script}.py --engine "$ENGINE"' in commands
    assert all("upload-artifact" not in step.get("uses", "") for step in steps)
    assert (
        next(s for s in steps if "setup-uv@" in s.get("uses", ""))["with"][
            "enable-cache"
        ]
        == "false"
    )


def test_fedora_upgrade_and_clean_install_gate_export_independently():
    dockerfile = (ROOT / "packaging/containers/fedora.Dockerfile").read_text()
    stages = {}
    for line in dockerfile.splitlines():
        if line.startswith("FROM "):
            stage = line.split()[-1]
            stages[stage] = set()
        elif line.startswith("COPY --from="):
            stages[stage].add(line.split()[1].removeprefix("--from="))

    assert stages["upgrade"] == {"previous", "build"}
    assert stages["smoke"] == {"build"}
    assert stages["verify"] == {"smoke", "upgrade", "recognition"}
    recognition = dockerfile.split("FROM smoke AS recognition", 1)[1].split("FROM ", 1)[
        0
    ]
    assert "COPY --from=build" not in recognition
    assert "scripts/prepare-test-model.py" in recognition
    assert (
        "RUN --network=none python3 scripts/check-inference-network.py" in recognition
    )
    assert "--installed-path /opt/type-as-you-speak/pydeps" in recognition
    assert "COPY --from=recognition /recognition-verified" in dockerfile
    assert stages["artifacts"] == {"verify"}


@pytest.mark.parametrize(
    "event,caller,branch,python,expected",
    [
        ("pull_request", "ci", "fix/reader", "3.14", False),
        ("pull_request", "ci", "test/benchmark-latency", "3.14", True),
        ("schedule", "ci", "", "3.14", True),
        ("schedule", "ci", "", "3.13", False),
        ("workflow_dispatch", "ci", "", "3.14", True),
        ("workflow_dispatch", "publish", "", "3.14", False),
        ("push", "publish", "", "3.14", False),
    ],
)
def test_benchmark_selection(event, caller, branch, python, expected):
    steps = workflow("checks.yml")["jobs"]["tests"]["steps"]
    probe = next(s for s in steps if "recognition/benchmark.py" in s.get("run", ""))
    assert (
        enabled(
            probe["if"],
            event=event,
            workflow_name=caller,
            head_ref=branch,
            matrix={"python": python},
        )
        == expected
    )


@pytest.mark.parametrize(
    ("mode", "branch"),
    [
        ("COMPARE_WHISPER", "test/benchmark-whisper-defaults"),
        ("COMPARE_REUSE", "test/benchmark-reuse-whisper"),
    ],
)
def test_comparison_requires_a_specific_benchmark_pr(mode, branch):
    steps = workflow("checks.yml")["jobs"]["tests"]["steps"]
    probe = next(s for s in steps if "recognition/benchmark.py" in s.get("run", ""))
    assert enabled(probe["if"], head_ref=branch, matrix={"python": "3.14"})
    expression = probe["env"][mode]
    assert [
        name for name, guard in probe["env"].items() if enabled(guard, head_ref=branch)
    ] == [mode]
    assert not enabled(expression, head_ref="test/benchmark-latency")
    for event in ("schedule", "workflow_dispatch", "push"):
        assert not enabled(expression, event=event, head_ref=branch)
