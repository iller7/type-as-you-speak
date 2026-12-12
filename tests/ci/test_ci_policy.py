import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest
import yaml


ROOT = Path(__file__).resolve().parents[2]


def policy():
    spec = importlib.util.spec_from_file_location(
        "ci_policy", ROOT / "scripts/ci-policy.py"
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize(
    "path",
    [
        "README.md",
        "AGENTS.md",
        "CONTRIBUTING.md",
        "docs/install.md",
        "docs/assets/site.css",
        "docs/assets/site.js",
        "docs/_sass/custom/custom.scss",
        "docs/Gemfile",
        "docs/Gemfile.lock",
        "docs/_data/navigation.yml",
    ],
)
def test_static_documentation_is_eligible(path):
    assert policy().documentation_only([("100644", "100644", path)])


@pytest.mark.parametrize(
    "path",
    [
        "src/app.py",
        "tests/test_app.py",
        "scripts/check.py",
        "packaging/containers/fedora.Dockerfile",
        "pyproject.toml",
        "uv.lock",
        "LICENSE",
        "NOTICE",
        "COMMERCIAL.md",
        ".github/workflows/ci.yml",
        "docs/tool.py",
        "docs/setup.sh",
        "docs/default.toml",
        "Gemfile",
        "Gemfile.lock",
        "docs/example/Gemfile",
        "src/site.js",
        "src/site.scss",
        "other/README.md",
        "../docs/index.md",
        "/docs/index.md",
        "docs/../src/readme.md",
        "docs/\nindex.md",
    ],
)
def test_runtime_unknown_and_ambiguous_paths_require_full_validation(path):
    assert not policy().documentation_only([("100644", "100644", path)])


@pytest.mark.parametrize(
    "modes",
    [
        ("120000", "100644"),
        ("000000", "120000"),
        ("100755", "100644"),
        ("100644", "100755"),
    ],
)
def test_symlinks_and_executable_files_require_full_validation(modes):
    assert not policy().documentation_only([(*modes, "docs/install.md")])


def test_empty_or_mixed_changes_require_full_validation():
    module = policy()
    assert not module.documentation_only([])
    assert not module.documentation_only(
        [("100644", "100644", "README.md"), ("100644", "100644", "src/app.py")]
    )
    assert module.documentation_only(
        [("100644", "000000", "docs/old.md"), ("000000", "100644", "docs/new.md")]
    )


@pytest.mark.parametrize(
    "path",
    [
        "docs/index.md",
        "docs/install.md",
        "docs/assets/site.css",
        "docs/Gemfile",
        "docs/Gemfile.lock",
        "docs/_data/navigation.yml",
        "docs/tool.py",
    ],
)
def test_docs_folder_changes_require_the_docs_build(path):
    assert policy().documentation_relevant([("100644", "100644", path)])


@pytest.mark.parametrize(
    "path",
    [
        "README.md",
        "AGENTS.md",
        "CHANGELOG.md",
        "src/app.py",
        "scripts/check.py",
        "other/docs.md",
        "Gemfile",
    ],
)
def test_changes_outside_site_inputs_skip_the_docs_build(path):
    assert not policy().documentation_relevant([("100644", "100644", path)])


def test_docs_build_runs_when_any_file_is_in_the_docs_folder():
    module = policy()
    assert module.documentation_relevant(
        [("100644", "100644", "src/app.py"), ("100644", "100644", "docs/index.md")]
    )
    assert not module.documentation_relevant(
        [("100644", "100644", "src/app.py"), ("100644", "100644", "README.md")]
    )
    assert not module.documentation_relevant([])


@pytest.mark.parametrize(
    "event", ["push", "schedule", "workflow_dispatch", "merge_group", "unknown"]
)
def test_non_pr_events_always_require_full_validation(event):
    assert policy().full_validation(event, None)


@pytest.mark.parametrize(
    "payload",
    [
        None,
        {},
        [],
        {"pull_request": {}},
        {"pull_request": {"base": {"sha": "invalid"}, "head": {"sha": "also-invalid"}}},
    ],
)
def test_missing_or_invalid_event_data_falls_back_to_full_validation(payload):
    assert policy().full_validation("pull_request", payload)


@pytest.mark.parametrize(
    "full,required,conditional,expected",
    [
        ("true", ["success"], "success", True),
        ("true", ["success", "success"], "success", True),
        ("false", ["success"], "skipped", True),
        ("false", ["success", "success"], "skipped", True),
        ("true", ["success"], "skipped", False),
        ("true", ["success"], "failure", False),
        ("true", ["success"], "cancelled", False),
        ("false", ["success"], "failure", False),
        ("false", ["success"], "cancelled", False),
        ("false", ["success"], "success", False),
        ("true", ["failure"], "success", False),
        ("false", ["skipped"], "skipped", False),
        ("true", ["success", "cancelled"], "success", False),
        ("false", ["success", "failure"], "skipped", False),
        ("true", [], "success", False),
        ("", ["success"], "skipped", False),
        ("garbage", ["success"], "success", False),
        ("false", ["success"], "", False),
    ],
)
def test_required_gate_rejects_failures_cancellations_and_unexpected_skips(
    full, required, conditional, expected
):
    assert policy().gate_passes(full, required, [conditional]) is expected


@pytest.mark.parametrize(
    "full,conditionals,expected",
    [
        ("true", ["success", "success"], True),
        ("true", ["success", "failure"], False),
        ("true", ["failure", "success"], False),
        ("true", ["success", "cancelled"], False),
        ("false", ["skipped", "skipped"], True),
        ("false", ["skipped", "success"], False),
        ("false", ["success", "skipped"], False),
    ],
)
def test_gate_supports_multiple_conditional_jobs(full, conditionals, expected):
    # e.g. the test matrix AND its consolidated coverage report are both
    # gated by the full_tests flag
    assert policy().gate_passes(full, ["success"], conditionals) is expected


@pytest.mark.parametrize(
    "docs,docs_conditional,expected",
    [
        ("true", "success", True),
        ("false", "skipped", True),
        ("true", "skipped", False),
        ("true", "failure", False),
        ("false", "success", False),
        ("false", "failure", False),
        ("", "success", False),
        ("garbage", "success", False),
    ],
)
def test_docs_gate_checks_the_docs_pair(docs, docs_conditional, expected):
    # full=true with a successful packages job is a valid base; only the docs pair varies
    assert (
        policy().gate_passes("true", ["success"], ["success"], docs, docs_conditional)
        is expected
    )


def test_docs_pair_is_optional_and_omitted_keeps_old_behavior():
    module = policy()
    assert module.gate_passes("true", ["success"], ["success"]) is True
    assert module.gate_passes("false", ["success"], ["skipped"]) is True


@pytest.mark.parametrize(
    "raw",
    [
        b"not-raw",
        b":100644 100644 a b R100\0docs/a.md\0",
        b":100644 100644 a b M\0docs/\xff.md\0",
    ],
)
def test_malformed_git_output_is_rejected(raw):
    with pytest.raises((ValueError, UnicodeError)):
        policy().parse_changes(raw)


@pytest.mark.skipif(
    shutil.which("git") is None, reason="Git is required to reproduce a PR merge"
)
@pytest.mark.parametrize(
    "changed_path,rename_from,expected_full",
    [
        ("docs/guide.md", None, False),
        ("src/app.py", None, True),
        ("docs/app.md", "src/app.py", True),
        ("docs/readme.md", "README.md", False),
    ],
)
def test_actual_merge_diff_and_checkout_identity(
    tmp_path, changed_path, rename_from, expected_full
):
    env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}

    def git(*args):
        return subprocess.check_output(
            ["git", "-c", "commit.gpgsign=false", *args],
            cwd=tmp_path,
            env=env,
            stderr=subprocess.DEVNULL,
            text=True,
        ).strip()

    git("init", "-b", "main")
    git("config", "user.name", "CI test")
    git("config", "user.email", "ci@example.invalid")
    (tmp_path / "README.md").write_text("base\n")
    (tmp_path / "src").mkdir()
    (tmp_path / "src/app.py").write_text("base code\n")
    git("add", ".")
    git("commit", "-m", "base")
    base = git("rev-parse", "HEAD")
    git("checkout", "-b", "feature")
    target = tmp_path / changed_path
    target.parent.mkdir(parents=True, exist_ok=True)
    if rename_from:
        shutil.move(tmp_path / rename_from, target)
    else:
        target.write_text("change\n")
    git("add", ".")
    git("commit", "-m", "change")
    head = git("rev-parse", "HEAD")
    payload = {"pull_request": {"base": {"sha": base}, "head": {"sha": head}}}
    assert policy().full_validation("pull_request", payload, tmp_path)
    git("checkout", "main")
    git("merge", "--no-ff", "feature", "-m", "PR merge")
    assert policy().full_validation("pull_request", payload, tmp_path) is expected_full
    payload["pull_request"]["head"]["sha"] = base
    assert policy().full_validation("pull_request", payload, tmp_path)


def test_selection_cli_publishes_only_a_known_boolean(tmp_path):
    output = tmp_path / "output"
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts/ci-policy.py"), "select"],
        env={
            **os.environ,
            "GITHUB_EVENT_NAME": "schedule",
            "GITHUB_OUTPUT": str(output),
        },
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0
    assert output.read_text() == "full=true\ndocs=true\n"


@pytest.mark.parametrize(
    "full,conditional,expected",
    [
        ("true", "success", 0),
        ("true", "skipped", 1),
        ("false", "skipped", 0),
        ("false", "failure", 1),
    ],
)
def test_gate_cli_exit_status(full, conditional, expected):
    result = subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts/ci-policy.py"),
            "gate",
            "--full",
            full,
            "--required",
            "success",
            "--conditional",
            conditional,
        ],
        capture_output=True,
        text=True,
    )
    assert result.returncode == expected


@pytest.mark.parametrize(
    "docs,docs_conditional,expected",
    [
        ("true", "success", 0),
        ("false", "skipped", 0),
        ("true", "skipped", 1),
        ("false", "success", 1),
    ],
)
def test_gate_cli_with_docs_pair(docs, docs_conditional, expected):
    result = subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts/ci-policy.py"),
            "gate",
            "--full",
            "true",
            "--required",
            "success",
            "--conditional",
            "success",
            "--docs",
            docs,
            "--docs-conditional",
            docs_conditional,
        ],
        capture_output=True,
        text=True,
    )
    assert result.returncode == expected


def test_gate_cli_rejects_a_partial_docs_pair():
    result = subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts/ci-policy.py"),
            "gate",
            "--full",
            "true",
            "--required",
            "success",
            "--conditional",
            "success",
            "--docs",
            "true",
        ],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 2


@pytest.mark.parametrize(
    "error",
    [
        OSError("git unavailable"),
        subprocess.CalledProcessError(1, "git"),
        subprocess.TimeoutExpired("git", 20),
    ],
)
def test_git_failure_or_timeout_requires_full_validation(monkeypatch, error):
    def fail(*args, **kwargs):
        raise error

    monkeypatch.setattr(subprocess, "check_output", fail)
    payload = {"pull_request": {"base": {"sha": "a" * 40}, "head": {"sha": "b" * 40}}}
    assert policy().full_validation("pull_request", payload)


@pytest.mark.skipif(
    (ROOT / "PKG-INFO").is_file() and not (ROOT / ".github/workflows").is_dir(),
    reason="Source distributions intentionally omit GitHub workflow metadata",
)
def test_all_pages_build_inputs_are_validated_before_merge():
    pages = yaml.load(
        (ROOT / ".github/workflows/pages.yml").read_text(), Loader=yaml.BaseLoader
    )
    module = policy()
    for pattern in pages["on"]["push"]["paths"]:
        source = pattern.replace("/**", "/example.md")
        assert module.documentation_relevant([("100644", "100644", source)]), source


@pytest.mark.parametrize("mode", ["100755", "120000", "000000"])
@pytest.mark.parametrize("source", ["docs/index.md", "scripts/prepare-docs.py"])
def test_site_inputs_remain_relevant_for_mode_changes(mode, source):
    assert policy().documentation_relevant([("100644", mode, source)])


@pytest.mark.parametrize(
    "source",
    [
        "../docs/index.md",
        "/docs/index.md",
        "docs/../src/readme.md",
        "docs/\nindex.md",
        ".",
    ],
)
def test_ambiguous_site_paths_conservatively_require_docs(source):
    assert policy().documentation_relevant([("100644", "100644", source)])
