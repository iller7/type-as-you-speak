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
