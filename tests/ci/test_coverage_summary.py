"""The coverage report renderer: every module listed, the total and the
no-regress floor judged against the measured total, and the GitHub job
summary append contract (vs plain stdout outside CI)."""

import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def summary():
    spec = importlib.util.spec_from_file_location(
        "coverage_summary", ROOT / "scripts/coverage-summary.py"
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _coverage(files, total_pct):
    def _s(pct):
        return {
            "covered_lines": 10,
            "num_statements": 12,
            "percent_covered": pct,
            "percent_covered_display": str(round(pct)),
            "missing_lines": 2,
            "num_methods": 1,
            "num_partials": 0,
        }

    return {
        "files": {
            name: {"index": i, "summary": _s(pct)}
            for i, (name, pct) in enumerate(files)
        },
        "totals": _s(total_pct),
    }


def test_render_lists_every_module_and_the_total():
    mod = summary()
    md = mod.render(_coverage([("src/a.py", 90.0), ("src/b.py", 50.0)], 70.0), 85)
    assert "`src/a.py`" in md and "`src/b.py`" in md
    assert "**70%**" in md
    assert "BELOW FLOOR" in md  # 70 < 85


def test_render_reports_pass_when_above_the_floor():
    mod = summary()
    md = mod.render(_coverage([("src/a.py", 90.0)], 88.0), 85)
    assert "PASS" in md
    assert "85%" in md  # the floor is stated


def test_render_without_a_configured_floor():
    mod = summary()
    md = mod.render(_coverage([("src/a.py", 90.0)], 90.0), None)
    assert "no floor configured" in md
    assert "TOTAL" in md


def test_floor_is_read_from_pyproject():
    mod = summary()
    assert mod.floor_from_pyproject(ROOT / "pyproject.toml") == 85
    assert mod.floor_from_pyproject(ROOT / "no-such.toml") is None


def test_main_prints_the_report_outside_ci(monkeypatch, tmp_path, capsys):
    mod = summary()
    report = tmp_path / "coverage.json"
    report.write_text(json.dumps(_coverage([("src/a.py", 90.0)], 90.0)))
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    assert mod.main([str(report), "--pyproject", str(ROOT / "pyproject.toml")]) == 0
    out = capsys.readouterr().out
    assert "## Coverage" in out and "TOTAL" in out


def test_main_appends_to_the_job_summary_in_ci(monkeypatch, tmp_path):
    mod = summary()
    report = tmp_path / "coverage.json"
    report.write_text(json.dumps(_coverage([("src/a.py", 90.0)], 90.0)))
    target = tmp_path / "summary.md"
    target.write_text("# existing summary\n")
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(target))
    mod.main([str(report), "--pyproject", str(ROOT / "pyproject.toml")])
    text = target.read_text()
    assert text.startswith("# existing summary")  # appended, not replaced
    assert "## Coverage" in text and "TOTAL" in text


def test_main_reports_gracefully_when_the_report_is_missing(
    tmp_path, capsys, monkeypatch
):
    mod = summary()
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    assert mod.main([str(tmp_path / "nope.json")]) == 0
    assert "unavailable" in capsys.readouterr().out


def test_main_survives_a_corrupt_report(tmp_path, capsys, monkeypatch):
    mod = summary()
    report = tmp_path / "coverage.json"
    report.write_text("not json")
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    assert mod.main([str(report)]) == 0
    assert "unavailable" in capsys.readouterr().out
