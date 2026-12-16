"""The consolidated package build summary: one table with a row per OS
(build ID, Dockerfile, status, cache utilisation, duration), a fallback row
for an OS that failed before it could report, the PR-scope marker for DEB
profiles pull requests do not build, and the job summary append contract
(vs plain stdout outside CI)."""

import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def summary():
    spec = importlib.util.spec_from_file_location(
        "package_summary", ROOT / "scripts/package-summary.py"
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _report(os_name, entry="package", **overrides):
    base = {
        "os": os_name,
        "entry": entry,
        "id": "ABC123",
        "dockerfile": "packaging/containers/debian.Dockerfile",
        "status": "completed",
        "cached_pct": 16,
        "duration": "4m24s",
        "duration_s": 264,
    }
    base.update(overrides)
    return base


def _upload(directory, distro, report):
    artifact = directory / f"build-report-{distro}"
    artifact.mkdir(parents=True)
    (artifact / "build-report.json").write_text(json.dumps(report), encoding="utf-8")


def test_collect_reports_reads_one_report_per_artifact(tmp_path):
    mod = summary()
    _upload(tmp_path, "ubuntu24.04", _report("Ubuntu 24.04"))
    _upload(
        tmp_path,
        "arch",
        _report("Arch Linux", dockerfile="packaging/containers/arch.Dockerfile"),
    )
    reports = mod.collect_reports(tmp_path)
    assert reports[("Ubuntu 24.04", "package")]["cached_pct"] == 16
    assert reports[("Arch Linux", "package")]["id"] == "ABC123"


def test_collect_reports_ignores_corrupt_artifacts(tmp_path):
    mod = summary()
    bad = tmp_path / "build-report-bad"
    bad.mkdir()
    (bad / "build-report.json").write_text("not json", encoding="utf-8")
    assert mod.collect_reports(tmp_path) == {}


def test_render_lists_every_os_including_a_failed_one():
    mod = summary()
    md = mod.render(
        [("deb", "success"), ("rpm", "failure"), ("arch", "success")],
        {
            ("Ubuntu 24.04", "package"): _report("Ubuntu 24.04"),
            ("Arch Linux", "package"): _report(
                "Arch Linux", dockerfile="packaging/containers/arch.Dockerfile"
            ),
        },
    )
    # Every OS gets a row, whether it reported or not.
    assert "| Ubuntu 24.04 | package | ABC123" in md
    assert "✅ success" in md  # the family results stay visible
    # The OSes that never reported are marked with their family's result.
    assert "| Debian 12 | — | — |" in md
    assert "| Fedora 45 | — | — |" in md and "❌ failure" in md
    assert "| Arch Linux | package | ABC123" in md


def test_render_pr_scope_marks_the_profiles_pull_requests_skip():
    mod = summary()
    dockerfile = "`packaging/containers/debian.Dockerfile`"
    md = mod.render(
        [("deb", "success"), ("rpm", "success"), ("arch", "success")],
        {("Ubuntu 26.04", "package"): _report("Ubuntu 26.04")},
        pr_scope=True,
    )
    # The profile PRs build keeps its report row.
    assert "| Ubuntu 26.04 | package | ABC123" in md
    # The others are marked out of scope, not dressed up as family results.
    for os_name in ("Ubuntu 24.04", "Debian 12", "Debian 13"):
        assert (
            f"| {os_name} | — | — | {dockerfile} | ⏭ skipped (PR scope) | — | — |" in md
        )
    # A PR-scope run where the built profile never reported still shows the
    # family result — it was due to build and did not deliver one.
    failed = mod.render([("deb", "failure")], {}, pr_scope=True)
    assert f"| Ubuntu 26.04 | — | — | {dockerfile} | ❌ failure | — | — |" in failed
    # Without the flag, the same missing reports keep the family-result rows.
    plain = mod.render([("deb", "failure")], {})
    assert f"| Ubuntu 24.04 | — | — | {dockerfile} | ❌ failure | — | — |" in plain


def test_render_shows_both_entries_for_an_os_when_it_reported_them():
    mod = summary()
    md = mod.render(
        [("deb", "success")],
        {
            ("Debian 13", "toolchain"): _report("Debian 13", entry="toolchain"),
            ("Debian 13", "package"): _report("Debian 13", entry="package"),
        },
    )
    assert md.count("| Debian 13 |") == 2
    assert "| Debian 13 | toolchain |" in md
    assert "| Debian 13 | package |" in md


@pytest.mark.skipif(
    (ROOT / "PKG-INFO").is_file() and not (ROOT / ".github/workflows").is_dir(),
    reason="Source distributions intentionally omit GitHub workflow metadata",
)
def test_the_os_list_matches_the_workflow_matrix():
    """The consolidated table covers exactly the distros the workflow builds."""
    import yaml

    mod = summary()
    jobs = yaml.load(
        (ROOT / ".github/workflows/packages.yml").read_text(encoding="utf-8"),
        Loader=yaml.BaseLoader,
    )["jobs"]

    def os_names(job):
        if job == "deb":
            profiles = json.loads(
                (ROOT / "packaging/containers/deb-profiles.json").read_text()
            )
            return {entry["os"] for entry in profiles.values()}
        matrix = jobs[job].get("strategy", {}).get("matrix", {})
        return {entry["os"] for entry in matrix.get("include", [])} if matrix else set()

    assert os_names("deb") == {name for name, _, _ in mod.FAMILY_OS["deb"]}
    assert os_names("rpm") == {name for name, _, _ in mod.FAMILY_OS["rpm"]}
    assert {os_name for os_name, _, _ in mod.FAMILY_OS["arch"]} == {"Arch Linux"}
    # The workflow builds no OS outside the consolidated table.
    covered = {name for entries in mod.FAMILY_OS.values() for name, _, _ in entries}
    assert os_names("deb") | os_names("rpm") | {"Arch Linux"} == covered


def test_main_appends_the_consolidated_table_in_ci(monkeypatch, tmp_path):
    mod = summary()
    _upload(tmp_path, "ubuntu24.04", _report("Ubuntu 24.04"))
    target = tmp_path / "summary.md"
    target.write_text("# existing summary\n", encoding="utf-8")
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(target))
    rc = mod.main(
        [
            "--family",
            "deb=success",
            "--family",
            "rpm=failure",
            "--family",
            "arch=success",
            "--dir",
            str(tmp_path),
        ]
    )
    assert rc == 0
    text = target.read_text(encoding="utf-8")
    assert text.startswith("# existing summary")  # appended, not replaced
    assert "## Package builds" in text
    assert "| OS | Entry | ID | Dockerfile | Status | Cached | Duration |" in text
    assert "| Ubuntu 24.04 | package | ABC123" in text


def test_main_marks_pr_scope_rows_with_the_flag(monkeypatch, tmp_path, capsys):
    mod = summary()
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    rc = mod.main(["--family", "deb=success", "--dir", str(tmp_path), "--pr-scope"])
    assert rc == 0
    assert "⏭ skipped (PR scope)" in capsys.readouterr().out


def test_main_prints_outside_ci_and_tolerates_no_reports(monkeypatch, tmp_path, capsys):
    mod = summary()
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    rc = mod.main(
        [
            "--family",
            "deb=skipped",
            "--family",
            "rpm=skipped",
            "--family",
            "arch=skipped",
            "--dir",
            str(tmp_path),
        ]
    )
    assert rc == 0
    out = capsys.readouterr().out
    assert "## Package builds" in out
    # Every OS still gets a (fallback) row.
    for os_name in (
        "Ubuntu 24.04",
        "Ubuntu 26.04",
        "Debian 12",
        "Debian 13",
        "Fedora 45",
        "Arch Linux",
    ):
        assert f"| {os_name} | — | — |" in out


def test_breakdown_distinguishes_explicit_hits_from_stage_times():
    metrics = {
        "hits": 6,
        "steps": 7,
        "mode": "warm",
        "manifest_s": 0.0,
        "unpack_s": 8.1,
        "upgrade_s": 33.2,
        "smoke_s": 4.2,
        "recognition_s": 12.3,
        "job_s": 94,
        "output_bytes": 1572864,
    }
    md = summary().render(
        [("rpm", "success")],
        {("Fedora 45", "package"): _report("Fedora 45", metrics=metrics)},
    )
    assert "warm" in md and "6/7" in md
    assert "94s" in md and "1.5 MiB" in md
    assert "0.0s" in md and "8.1s" in md and "33.2s" in md and "12.3s" in md


def test_refresh_summary_includes_elapsed_and_save_time(tmp_path, monkeypatch):
    target = tmp_path / "summary"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(target))
    path = tmp_path / "build-report.json"
    path.write_text(
        json.dumps(
            _report(
                "Fedora 45",
                "toolchain",
                metrics={
                    "mode": "forced",
                    "hits": 0,
                    "steps": 7,
                    "job_s": 103,
                    "export_s": 38.1,
                },
            )
        )
    )
    assert summary().main(["--toolchain-report", str(path)]) == 0
    text = target.read_text()
    assert "forced" in text and "0/7" in text and "38.1s" in text
    assert "103s" in text and "Package timings" not in text
