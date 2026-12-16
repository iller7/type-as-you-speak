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
    from type_as_you_speak import audio

    tools = support()
    samples = _load_fixture(tools, tools.manifest()["recording"])
    reader = audio.AudioReader.__new__(audio.AudioReader)
    reader._np = np
    reader._level_output = lambda level: audio.runtime._write_level(level)
    reader._lvl_acc = bytearray()
    reader._lvl_pub_bytes = 480 * 4
    levels = []
    monkeypatch.setattr(audio.runtime, "_write_level", levels.append)
    reader._publish_level(samples.tobytes())
    windows = samples[: len(samples) // 480 * 480].reshape(-1, 480)
    assert levels == pytest.approx([scalar_level(w) for w in windows], abs=1e-12)
