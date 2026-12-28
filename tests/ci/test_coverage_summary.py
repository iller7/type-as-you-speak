"""The coverage report renderer: the overall figure and the no-regress floor
verdict only — the per-module breakdown belongs to the HTML artifact, not the
log or the job summary tab (#775) — the multi-report consolidated summary
(one overall figure per cell, the floor judged on the canonical cell), and
the GitHub job summary append contract (vs plain stdout outside CI)."""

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


def test_render_reports_the_total_and_the_verdict_without_module_rows():
    # #775: the overall figure and the floor verdict; the per-module rows
    # are the artifact's job, not the summary's.
    mod = summary()
    md = mod.render(_coverage([("src/a.py", 90.0), ("src/b.py", 50.0)], 70.0), 85)
    assert "**70%**" in md
    assert "BELOW FLOOR" in md  # 70 < 85
    assert "src/a.py" not in md and "src/b.py" not in md


def test_render_reports_pass_when_above_the_floor():
    mod = summary()
    md = mod.render(_coverage([("src/a.py", 90.0)], 88.0), 85)
    assert "PASS" in md
    assert "85%" in md  # the floor is stated
    assert "src/a.py" not in md


def test_render_without_a_configured_floor():
    mod = summary()
    md = mod.render(_coverage([("src/a.py", 90.0)], 90.0), None)
    assert "no floor configured" in md
    assert "**90%**" in md
    assert "src/a.py" not in md


def test_render_multi_judges_the_canonical_cell_and_lists_the_cell_totals():
    mod = summary()
    low = _coverage([("src/a.py", 90.0)], 70.0)
    high = _coverage([("src/a.py", 90.0)], 88.0)
    md = mod.render_multi(
        [("Python 3.11", low), ("Python 3.14", high)], 85, "Python 3.14"
    )
    # One compact row of overall figures per cell; the verdict is the
    # canonical cell's. No per-module table (#775).
    assert "Cells: Python 3.11 **70%** · Python 3.14 **88%**" in md
    assert "canonical cell **Python 3.14**" in md
    assert "PASS" in md
    assert "src/a.py" not in md


def test_render_multi_flags_a_canonical_cell_below_the_floor():
    mod = summary()
    low = _coverage([("src/a.py", 90.0)], 70.0)
    high = _coverage([("src/a.py", 90.0)], 88.0)
    md = mod.render_multi(
        [("Python 3.14", low), ("Python 3.11", high)], 85, "Python 3.14"
    )
    assert "BELOW FLOOR" in md


def test_render_multi_marks_an_unreported_cell():
    mod = summary()
    high = _coverage([("src/a.py", 90.0)], 88.0)
    md = mod.render_multi(
        [("Python 3.11", None), ("Python 3.14", high)], 85, "Python 3.14"
    )
    # The missing cell is a dash in the overall-figures row.
    assert "Python 3.11 —" in md
    assert "Python 3.14 **88%**" in md
    assert "PASS" in md


def test_render_multi_without_the_canonical_report():
    mod = summary()
    high = _coverage([("src/a.py", 90.0)], 88.0)
    md = mod.render_multi([("Python 3.11", high)], 85, "Python 3.14")
    assert "no verdict" in md


def test_render_multi_without_a_floor():
    mod = summary()
    a = _coverage([("src/a.py", 90.0)], 88.0)
    b = _coverage([("src/b.py", 50.0)], 80.0)
    md = mod.render_multi([("cell a", a), ("cell b", b)], None)
    assert "No floor configured." in md
    assert "Cells: cell a **88%** · cell b **80%**" in md
    assert "src/a.py" not in md


def _sample_project(tmp_path):
    # Synthetic reports must have a stable threshold as the real floor rises.
    project = tmp_path / "pyproject.toml"
    project.write_text("[tool.coverage.report]\nfail_under = 90\n", encoding="utf-8")
    return str(project)


def test_main_multi_prints_the_consolidated_summary_outside_ci(
    monkeypatch, tmp_path, capsys
):
    mod = summary()
    cell_a = tmp_path / "coverage-3.11.json"
    cell_a.write_text(json.dumps(_coverage([("src/a.py", 90.0)], 91.0)))
    cell_b = tmp_path / "coverage-3.14.json"
    cell_b.write_text(json.dumps(_coverage([("src/a.py", 90.0)], 92.0)))
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    rc = mod.main(
        [
            f"Python 3.11={cell_a}",
            f"Python 3.14={cell_b}",
            "--canonical",
            "Python 3.14",
            "--pyproject",
            _sample_project(tmp_path),
        ]
    )
    assert rc == 0
    out = capsys.readouterr().out
    assert "Cells: Python 3.11 **91%** · Python 3.14 **92%**" in out
    assert "canonical cell **Python 3.14**" in out
    assert "PASS" in out
    assert "src/a.py" not in out


def test_main_multi_appends_and_tolerates_a_missing_report(monkeypatch, tmp_path):
    mod = summary()
    cell_b = tmp_path / "coverage-3.14.json"
    cell_b.write_text(json.dumps(_coverage([("src/a.py", 90.0)], 92.0)))
    target = tmp_path / "summary.md"
    target.write_text("# existing summary\n")
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(target))
    missing = str(tmp_path / "nope.json")
    rc = mod.main(
        [
            f"Python 3.11={missing}",
            f"Python 3.14={cell_b}",
            "--canonical",
            "Python 3.14",
            "--pyproject",
            _sample_project(tmp_path),
        ]
    )
    assert rc == 0
    text = target.read_text()
    assert text.startswith("# existing summary")  # appended, not replaced
    assert "Python 3.11 —" in text  # the missing cell is a dash
    assert "PASS" in text


def test_floor_is_read_from_pyproject():
    mod = summary()
    assert mod.floor_from_pyproject(ROOT / "pyproject.toml") >= 91
    assert mod.floor_from_pyproject(ROOT / "no-such.toml") is None


def test_main_prints_the_report_outside_ci(monkeypatch, tmp_path, capsys):
    mod = summary()
    report = tmp_path / "coverage.json"
    report.write_text(json.dumps(_coverage([("src/a.py", 90.0)], 90.0)))
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    assert mod.main([str(report), "--pyproject", _sample_project(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "## Coverage" in out and "**90%**" in out
    assert "src/a.py" not in out


def test_main_appends_to_the_job_summary_in_ci(monkeypatch, tmp_path):
    mod = summary()
    report = tmp_path / "coverage.json"
    report.write_text(json.dumps(_coverage([("src/a.py", 90.0)], 90.0)))
    target = tmp_path / "summary.md"
    target.write_text("# existing summary\n")
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(target))
    mod.main([str(report), "--pyproject", _sample_project(tmp_path)])
    text = target.read_text()
    assert text.startswith("# existing summary")  # appended, not replaced
    assert "## Coverage" in text and "**90%**" in text
    assert "src/a.py" not in text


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
