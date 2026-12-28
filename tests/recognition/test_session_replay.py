"""Session-path fixture replay pins (#726).

The real `run_session` + `AudioReader` lifecycle over the public
fixtures, paced real time, with commits captured instead of typed —
the pinning vehicle the issue's scope names (the offline recognition
harness does not exercise the session commit paths).

Opt-in like the rest of the recognition suite (`-m recognition` plus a
cached engine model): the blob commit path these pins exercise is
granite-only today, and a real-time replay is too slow for the default
suite. The long clip is pinned to the manifest's per-fixture
`max_wer`/`max_cer`; the pause composite carries its own session-path
budget (`PAUSE_SESSION_BUDGET`) because the boundary drift #726 accepted
and bounded sits above the recognition CER limit.

Measured 2026-12-28 (granite, CUDA bf16, real-time paced replay): the
long clip types WER/CER 0.000 on every run — the pre-#727 duplication
(WER 0.448, the utterance head typed twice) is gone. The pause
composite's worst run is WER 0.250 / CER 0.179 (a degraded "Amst the
tents," fragment at the sentence boundary, deterministic across runs;
pre-#727 it typed a 0.400 degraded repetition). The drift is bounded,
not eliminated — documented as a known limitation in
tests/fixtures/audio/README.md and the #726 evidence comment.
"""

import importlib.util
import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.recognition

ROOT = Path(__file__).resolve().parents[2]


def support():
    path = ROOT / "scripts" / "session_replay.py"
    spec = importlib.util.spec_from_file_location("session_replay", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def granite_prepared():
    """One cached granite model + VAD for the whole module.

    Build once, reuse via ``run_session``'s ``prepared`` injection point —
    a real-time replay per test would otherwise pay the load twice. The
    build is cache-only (strict offline): an uncached model or missing
    engine extra skips the pins instead of failing them, matching the
    suite's never-download contract.
    """
    from type_as_you_speak import engines, models

    provider = engines.get("granite")
    try:
        model = provider.build()
        vad = models.get_vad()
    except engines.ModelSetupError as error:
        pytest.skip(f"granite model/toolchain not cached: {error}")
    return model, vad


def tokens(text):
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).split()


def count_run(sequence, run):
    return sum(
        1
        for i in range(len(sequence) - len(run) + 1)
        if sequence[i : i + len(run)] == run
    )


# Session-path budgets (#726), measured 2026-12-28 on granite (CUDA
# bf16, real-time paced replay): the long clip types WER/CER 0.000 on
# every run — the manifest's recognition limits (0.10/0.05) double as
# its session budget with large headroom. The pause composite's worst
# observed run is WER 0.250 / CER 0.179: a degraded "Amst the tents,"
# fragment at the sentence boundary, identical across runs 1-3 (run 0:
# 0.100/0.038). The budget bounds that known limitation with ~20%
# headroom and still fails the pre-#727 shapes (pause 0.400, long-clip
# duplication 0.448) — see the issue's evidence comment for the trail.
PAUSE_SESSION_BUDGET = (0.30, 0.25)


def test_granite_long_clip_replay_stays_within_budget(granite_prepared):
    tools = support()
    fixture = "121-127105-0023.wav"
    entry = tools.fixture_entry(fixture)
    result = tools.replay(fixture, "granite", prepared=granite_prepared)[0]
    assert result["wer"] <= entry["max_wer"], (result["typed"], result["wer"])
    assert result["cer"] <= entry["max_cer"], (result["typed"], result["cer"])
    # The #726 duplication shape: the force commit re-typed the whole
    # re-decoded reading, head included — the utterance head landed on
    # screen twice. It lands once now.
    head = tokens(entry["reference"])[:6]
    assert count_run(tokens(result["typed"]), head) == 1, result["typed"]


def test_granite_pause_composite_replay_stays_within_budget(granite_prepared):
    tools = support()
    fixture = "pause-composite.wav"
    entry = tools.fixture_entry(fixture)
    result = tools.replay(fixture, "granite", prepared=granite_prepared)[0]
    wer_budget, cer_budget = PAUSE_SESSION_BUDGET
    assert result["wer"] <= wer_budget, (result["typed"], result["wer"])
    assert result["cer"] <= cer_budget, (result["typed"], result["cer"])
    # The #726 pause-degradation shape: the boundary typed a degraded
    # repetition of the first sentence. The sentence head must not be
    # re-typed; bounded drift at the boundary stays inside the budget.
    head = tokens(entry["reference"])[:6]
    assert count_run(tokens(result["typed"]), head) <= 1, result["typed"]
