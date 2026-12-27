# SPDX-License-Identifier: AGPL-3.0-only
"""The ordinary test suite checks benchmark accounting without loading weights."""

from types import SimpleNamespace

import pytest

import benchmark


def test_pacing_counts_only_actual_wait_and_first_commit(monkeypatch):
    now = 12.0

    def wait(seconds):
        nonlocal now
        now += seconds + 0.01

    monkeypatch.setattr(
        benchmark, "time", SimpleNamespace(perf_counter=lambda: now, sleep=wait)
    )
    replay = benchmark.Replay()
    replay.pace(0.30)
    now += 0.4
    replay.commit()
    replay.pace(0.60)  # The decoder has fallen behind. Do not sleep again.
    replay.commit()
    now += 0.1
    replay.commit()
    stats = replay.metrics(0.6)
    assert stats["first_s"] == pytest.approx(0.71)
    assert stats["speed"] == pytest.approx(1.2)


def test_incomplete_replay_cannot_look_fast():
    replay = benchmark.Replay()
    replay.pace(0)
    with pytest.raises(ValueError, match="commit"):
        replay.metrics(1)


def test_report_uses_medians_and_ranges_without_arbitrary_worker_output():
    samples = [dict(first_s=x, transcript="do not print") for x in (5, 1, 3)]
    table = benchmark.table(samples, {"first_s": "First commit (s)"})
    assert "| First commit (s) | 3.000 | 1.000 | 5.000 |" in table
    assert "do not print" not in table
    assert "transcript" not in table


def test_worker_failure_keeps_output_private(monkeypatch):
    def failure(*args, **kwargs):
        assert kwargs["capture_output"] and kwargs["timeout"] > 0
        return SimpleNamespace(
            returncode=1, stderr="private details", stdout="private text"
        )

    monkeypatch.setattr(benchmark.subprocess, "run", failure)
    with pytest.raises(RuntimeError, match="recognition") as error:
        benchmark.sample("recognition", ["--model", "test"])
    assert "private" not in str(error.value)


@pytest.mark.parametrize(
    "status",
    [
        None,
        {},
        {"state": "stopped"},
        {"state": "stopped", "running": True},
        {"state": "listening", "running": False},
    ],
)
def test_invalid_status_cannot_pass_as_idle(status):
    assert not benchmark.stopped(status)
    assert benchmark.stopped({"state": "stopped", "running": False})


def test_fixed_and_effective_profiles_are_independent(monkeypatch):
    from type_as_you_speak import runtime
    from test_recognition import STREAMING_SETTINGS

    monkeypatch.setattr(runtime, "MAX_PENDING_S", 6.5)
    effective = benchmark.timings("shipped", runtime, STREAMING_SETTINGS)
    assert effective == {
        "TRANSCRIBE_EVERY_S": 0.9,
        "COMMIT_LAG_S": 2.5,
        "SILENCE_COMMIT_S": 1.0,
        "MAX_PENDING_S": 6.5,
        "MIN_PENDING_S": 0.7,
    }
    assert benchmark.timings("fixed", runtime, STREAMING_SETTINGS) == {
        "TRANSCRIBE_EVERY_S": 1.0,
        "COMMIT_LAG_S": 2.0,
        "SILENCE_COMMIT_S": 2.0,
        "MAX_PENDING_S": 300,
        "MIN_PENDING_S": 0.7,
    }


def test_soft_onset_leaves_original_and_later_samples_untouched():
    import numpy as np

    audio = np.ones(16000, dtype=np.float32)
    soft = benchmark.soft_onset(audio)
    assert soft.dtype == audio.dtype
    assert soft[0] == pytest.approx(0.1)
    assert soft[4800] == pytest.approx(0.55, abs=0.001)
    assert np.all(soft[9600:] == 1)
    assert np.all(audio == 1)


@pytest.mark.parametrize(
    "reference,actual,counts",
    [
        ("go now", "go now", (0, 0, 0)),
        ("go now", "now", (1, 0, 0)),
        ("go now", "go now now", (0, 1, 1)),
        ("go now", "go go go now", (0, 2, 2)),
        ("go now", "go now go now", (0, 2, 2)),
        ("go now", "go there now", (0, 1, 0)),
        ("go now", "go soon", (0, 0, 0)),
        ("go go now", "go go now", (0, 0, 0)),
        ("go go now", "go now", (1, 0, 0)),
    ],
)
def test_word_edits_distinguish_substitutions_and_repeats(reference, actual, counts):
    from test_recognition import support

    assert support().word_edits(reference, actual) == counts


def test_comparison_pairs_every_fixture_and_only_reports_numeric_results(monkeypatch):
    from test_recognition import STREAMING_SETTINGS

    order = []

    def measure(kind, options):
        assert kind == "recognition"
        case = options[options.index("--fixture") + 1]
        profile = options[options.index("--profile") + 1]
        order.append((case, profile))
        return dict(
            timings=STREAMING_SETTINGS,
            first_s=1.25,
            flush_only=True,
            speed=2,
            wer=0.2,
            cer=0.1,
            dropped=1,
            inserted=2,
            repeated=0,
            transcript="should never appear",
        )

    monkeypatch.setattr(benchmark, "sample", measure)
    report = benchmark.compare({"recordings": [{"id": "public"}]}, [])
    assert order[:4] == [
        ("public", "fixed"),
        ("public", "shipped"),
        ("public", "shipped"),
        ("public", "fixed"),
    ]
    for case in ("public", "soft-onset"):
        for profile in ("fixed", "shipped"):
            assert order.count((case, profile)) == 3
            assert (
                f"| {case} | {profile} | 1.250 | 3/3 | 2.00 | 20.0% | 10.0% | 1 | 2 | 0 |"
                in report
            )
    assert "should never appear" not in report


@pytest.mark.parametrize("live", [True, False])
def test_first_commit_at_eof_is_distinct_from_live_text(live):
    replay = benchmark.Replay()
    replay.pace(0)
    if live:
        replay.commit()
    replay.end_of_audio()
    replay.commit()
    assert replay.flush_only is not live


def test_meter_matches_reference_on_reviewed_audio(monkeypatch):
    import numpy as np
    from benchmark_capture import scalar_level
    from test_recognition import _load_fixture, support
    from type_as_you_speak import audio, state_files

    tools = support()
    samples = _load_fixture(tools, tools.manifest()["recording"])
    reader = audio.AudioReader.__new__(audio.AudioReader)
    reader._np = np
    reader._level_output = lambda level: state_files.write_level(level)
    reader._lvl_acc = bytearray()
    reader._lvl_pub_bytes = 480 * 4
    levels = []
    monkeypatch.setattr(state_files, "write_level", levels.append)
    reader._publish_level(samples.tobytes())
    windows = samples[: len(samples) // 480 * 480].reshape(-1, 480)
    assert levels == pytest.approx([scalar_level(w) for w in windows], abs=1e-12)


def test_reuse_measures_first_text_including_startup_with_fresh_state(
    monkeypatch, tmp_path
):
    starts = []

    def session(directory, started):
        assert not list(directory.iterdir())
        assert not list(tmp_path.glob("*/synthetic"))
        (directory / "synthetic").touch()
        starts.append(started)
        return dict(
            startup_s=1.5 if len(starts) == 1 else 0.25, first_s=3.0, peak_mib=500
        )

    monkeypatch.setattr(
        benchmark,
        "time",
        SimpleNamespace(perf_counter=lambda: 100, sleep=lambda _: None),
    )
    monkeypatch.setattr(benchmark, "resident_mib", lambda: 320)
    monkeypatch.setattr(benchmark, "cuda_mib", lambda: pytest.fail("GPU probe on CPU"))
    result = benchmark.reuse_pair(session, 10, tmp_path, "cpu", 80)
    assert starts == [10, 100]
    assert result == {
        "cold_start_s": 1.5,
        "warm_start_s": 0.25,
        "cold_first_s": 4.5,
        "warm_first_s": 3.25,
        "saved_s": 1.25,
        "idle_mib": 320,
        "growth_mib": 240,
    }
    assert not list(tmp_path.iterdir())


def test_resident_memory_uses_current_rss_in_mib(monkeypatch):
    monkeypatch.setattr(
        benchmark.Path, "read_text", lambda _: "Rss: 1536 kB\nPss: 8 kB\n"
    )
    assert benchmark.resident_mib() == 1.5
    monkeypatch.setattr(benchmark.Path, "read_text", lambda _: "Pss: 8 kB\n")
    with pytest.raises(ValueError, match="RSS"):
        benchmark.resident_mib()


def test_cuda_memory_uses_only_the_worker_and_requires_a_measurement(monkeypatch):
    pid = benchmark.os.getpid()
    result = SimpleNamespace(stdout=f"{pid + 1}, 4096\n{pid}, 125\n{pid}, 75\n")
    monkeypatch.setattr(benchmark.subprocess, "run", lambda *a, **kw: result)
    assert benchmark.cuda_mib() == 200
    for missing in (f"{pid + 1}, 128", f"{pid}, [N/A]"):
        result.stdout = missing
        with pytest.raises(ValueError):
            benchmark.cuda_mib()


def test_reuse_reports_median_of_paired_savings_and_no_worker_output(monkeypatch):
    savings = iter([0.5, -0.1, 0.3])

    def measure(kind, args):
        assert kind == "reuse" and args[-2:] == ["--profile", "shipped"]
        return dict(
            cold_start_s=1,
            warm_start_s=0.5,
            cold_first_s=4,
            warm_first_s=3.5,
            saved_s=next(savings),
            idle_mib=320,
            growth_mib=200,
            idle_vram_mib=180,
            transcript="private",
        )

    monkeypatch.setattr(benchmark, "sample", measure)
    report = benchmark.compare_reuse([], "cuda")
    assert "| First text saving per pair (s) | 0.300 | -0.100 | 0.500 |" in report
    assert "| Idle worker VRAM (MiB) | 180.000 |" in report
    assert "private" not in report
