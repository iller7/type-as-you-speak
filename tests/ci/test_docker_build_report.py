"""The per-OS Docker build report: BuildKit log parsing (cache utilisation),
the build ID/duration rendering, the JSON report the package summary
consolidates, and the row it prints to the job log."""

import importlib.util
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def report():
    spec = importlib.util.spec_from_file_location(
        "docker_build_report", ROOT / "scripts/docker-build-report.py"
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _log(*lines):
    return "\n".join(lines) + "\n"


def test_parse_steps_keeps_the_final_state_per_step():
    mod = report()
    log = _log(
        "#1 [internal] load build definition",
        "#1 DONE 0.2s",
        "#2 [1/4] FROM ubuntu:24.04",
        "#2 DONE 1.0s",
        "#2 CACHED",
        "#3 [2/4] RUN apt-get update",
        "#3 DONE 42.5s",
        "#4 [3/4] RUN dpkg-buildpackage",
        "#4 ERROR: build failed",
    )
    assert mod.parse_steps(log) == {
        "1": "DONE",
        "2": "CACHED",
        "3": "DONE",
        "4": "ERROR",
    }


def test_parse_steps_ignores_lines_that_are_not_step_states():
    mod = report()
    log = _log(
        "  run dpkg-buildpackage -b -uc",
        "#5 [2/4] RUN something",
        "    CACHED: not a step state line",
        "#6 12 DONE 0.1s",
    )
    assert mod.parse_steps(log) == {}


def test_cached_pct_is_the_share_of_finished_steps_that_hit_the_cache():
    mod = report()
    assert mod.cached_pct({"1": "DONE", "2": "CACHED", "3": "CACHED"}) == 67
    assert mod.cached_pct({"1": "CACHED", "2": "CACHED"}) == 100
    assert mod.cached_pct({"1": "DONE", "2": "ERROR"}) == 0
    assert mod.cached_pct({}) is None
    # A step that has not finished yet does not count.
    assert mod.cached_pct({"1": "DONE"}) == 0


def test_build_id_uses_the_unambiguous_six_character_alphabet():
    mod = report()
    alphabet = set("ABCDEFGHJKLMNPQRSTUVWXYZ23456789")
    for _ in range(20):
        build_id = mod.make_build_id()
        assert re.fullmatch(r".{6}", build_id)
        assert set(build_id) <= alphabet


def test_format_duration():
    mod = report()
    assert mod.format_duration(25) == "25s"
    assert mod.format_duration(264) == "4m24s"
    assert mod.format_duration(3725) == "1h02m"
    assert mod.format_duration(-10) == "0s"


def test_render_row_shows_every_column():
    mod = report()
    row = mod.render_row(
        {
            "os": "Debian 12",
            "entry": "package",
            "id": "ABC123",
            "dockerfile": "packaging/containers/debian.Dockerfile",
            "status": "completed",
            "cached_pct": 16,
            "duration": "4m24s",
        }
    )
    assert row == (
        "| Debian 12 | package | ABC123 "
        "| `packaging/containers/debian.Dockerfile` "
        "| ✅ completed | 16% | 4m24s |"
    )
    failed = mod.render_row(
        {
            "os": "Fedora 45",
            "id": "XYZ987",
            "dockerfile": "x.Dockerfile",
            "status": "failed",
            "cached_pct": None,
            "duration": "3s",
        }
    )
    assert "❌ failed" in failed
    assert "| — | 3s |" in failed  # no cache data, still a row


def test_main_writes_the_report_and_prints_its_row(tmp_path, capsys, monkeypatch):
    mod = report()
    log = tmp_path / "build.log"
    log.write_text(_log("#1 DONE 0.2s", "#2 CACHED", "#3 DONE 5s"), encoding="utf-8")
    out = tmp_path / "build-report.json"
    rc = mod.main(
        [
            "--log",
            str(log),
            "--os",
            "Ubuntu 24.04",
            "--entry",
            "package",
            "--dockerfile",
            "packaging/containers/debian.Dockerfile",
            "--status",
            "completed",
            "--duration",
            "264",
            "--json-out",
            str(out),
        ]
    )
    assert rc == 0
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["os"] == "Ubuntu 24.04"
    assert data["entry"] == "package"
    assert data["status"] == "completed"
    assert data["cached_pct"] == 33
    assert data["duration"] == "4m24s"
    assert data["duration_s"] == 264
    assert re.fullmatch(r"[A-Z2-9]{6}", data["id"])
    row = capsys.readouterr().out.strip()
    assert row.startswith("| Ubuntu 24.04 | package |")
    assert "4m24s |" in row


def test_main_survives_a_missing_log_file(tmp_path, capsys):
    mod = report()
    out = tmp_path / "build-report.json"
    rc = mod.main(
        [
            "--log",
            str(tmp_path / "no-such.log"),
            "--os",
            "Arch Linux",
            "--dockerfile",
            "packaging/containers/arch.Dockerfile",
            "--status",
            "failed",
            "--json-out",
            str(out),
        ]
    )
    assert rc == 0
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["cached_pct"] is None
    assert "❌ failed" in capsys.readouterr().out


def test_warm_toolchain_is_separate_from_fresh_work():
    log = _log(
        "#1 importing cache manifest from gha:example",
        "#1 DONE 0.2s",
        "#2 [toolchain 1/3] FROM example",
        "#2 DONE 3.1s",
        "#3 [toolchain 2/3] RUN install",
        "#3 CACHED",
        "#4 [toolchain 3/3] RUN install",
        "#4 extracting sha256:abc",
        "#4 DONE 0.4s",
        "#4 [toolchain 3/3] RUN install",
        "#4 DONE 7.2s",
        "#5 [upgrade 4/4] RUN install",
        "#5 DONE 28.3s",
        "#6 [smoke 9/9] RUN install",
        "#6 DONE 5.2s",
        "#7 [recognition 4/6] RUN python3 scripts/prepare-test-model.py --output /tmp/model",
        "#7 DONE 9.8s",
        "#12 [recognition 5/6] RUN --network=none python3 scripts/check-inference-network.py",
        "#12 DONE 19.2s",
        "#8 [build 6/6] RUN compile",
        "#8 DONE 1.7s",
        "#9 0.22 #3 DONE 999s",
    )
    metrics = report().build_metrics(log)
    assert metrics["mode"] == "warm"
    assert (metrics["hits"], metrics["steps"]) == (1, 2)
    assert metrics["manifest_s"] == 0.2
    assert metrics["unpack_s"] == 7.2
    assert metrics["upgrade_s"] == 28.3
    assert metrics["smoke_s"] == 5.2
    assert metrics["recognition_s"] == 29.0
    assert metrics["build_s"] == 1.7
    assert "export_s" not in metrics


def test_cold_partial_forced_and_incomplete_reports():
    mod = report()
    log = _log(
        "#1 [toolchain 1/2] RUN install",
        "#1 DONE 1.5s",
        "#2 [toolchain 2/2] RUN setup",
        "#2 DONE 0.3s",
        "#3 exporting to GitHub Actions Cache",
        "#3 DONE 14.2s",
    )
    assert mod.build_metrics(log)["mode"] == "cold"
    assert (
        mod.build_metrics(log.replace("#1 DONE 1.5s", "#1 CACHED"))["mode"] == "partial"
    )
    refresh = mod.build_metrics(log, forced=True)
    assert refresh["mode"] == "forced"
    assert refresh["export_s"] == 14.2
    assert "mode" not in mod.build_metrics("#1 [toolchain 1/3] RUN incomplete")
    assert "mode" not in mod.build_metrics("#1 [internal] booting buildkit")
    assert "mode" not in mod.build_metrics(
        _log("#2 [toolchain 2/8] RUN incomplete", "#2 CACHED")
    )
    assert "mode" not in mod.build_metrics(
        log.replace("#2 DONE 0.3s", "#2 ERROR: stopped")
    )


def test_output_bytes_excludes_logs_links_and_other_profiles(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    base = Path("dist/packages")
    for profile in ("target", "other"):
        dest = base / profile
        dest.mkdir(parents=True)
        for suffix in [".rpm", ".cdx.json", ".log"]:
            (dest / ("app" + suffix)).write_bytes(b"abc")
        (dest / "link.rpm").symlink_to("app.log")
    assert report().output_bytes("target") == 6
    assert report().output_bytes("absent") is None


def test_arch_single_stage_has_no_name_or_shared_toolchain():
    log = _log(
        "#7 [2/7] RUN pacman -Syu",
        "#7 DONE 9.9s",
        "#9 [4/7] COPY . .",
        "#9 DONE 0.1s",
        "#12 [7/7] RUN makepkg --nodeps",
        "#12 DONE 2.6s",
    )
    assert report().build_metrics(log) == {"build_s": 12.5}
