# SPDX-License-Identifier: AGPL-3.0-only
"""Explicit Granite-only probe. Kept outside normal pytest discovery and the Whisper matrix."""

import importlib.metadata
import os
from pathlib import Path
import platform
import time

import numpy as np
import pytest

from test_recognition import (
    _assert_within_latency_budget,
    _build_recognizer,
    _load_fixture,
    support,
)

pytestmark = pytest.mark.recognition
tools = support()
assets = tools.manifest()


def report(line):
    """Only reviewed fixture IDs, versions and numeric measurements belong in this report."""
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(summary, "a", encoding="utf-8") as output:
            print(line, file=output)
    else:
        print(line)


@pytest.fixture(scope="module")
def granite(pytestconfig):
    from type_as_you_speak import engines, runtime

    directory = Path(pytestconfig.getoption("--recognition-model")).resolve()
    model = assets["granite"]
    tools.verify_files(directory, model["files"])
    assert {file.name for file in directory.iterdir() if file.name != ".cache"} == set(
        model["files"]
    )
    assert pytestconfig.getoption("--recognition-device") == "cpu"
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(
            runtime,
            "CFG",
            dict(strict_offline=True, device="cpu", granite_model=str(directory)),
        )
        patch.setattr(runtime, "RUNTIME", {})
        start = time.perf_counter()
        bundle = engines.get("granite").build()
        assert bundle.model.device.type == "cpu"
        assert bundle.model.dtype == bundle.torch.float32
        if platform.system() == "Linux":
            assert bundle.torch.version.cuda is None
        versions = ", ".join(
            f"{name} {importlib.metadata.version(name)}"
            for name in ("torch", "torchaudio", "transformers")
        )
        report(
            f"## Granite 470m · CPU float32\n\nPython {platform.python_version()}, {versions}\n\nRevision {model['revision']} loaded in {time.perf_counter() - start:.2f} s.\n"
        )
        report(
            "| Public recording | WER | CER | Seconds |\n| --- | ---: | ---: | ---: |"
        )
        return bundle


@pytest.fixture
def replay(granite, monkeypatch, tmp_path, pytestconfig):
    return _build_recognizer(
        granite, monkeypatch, tmp_path, pytestconfig, engine_name="granite"
    )


@pytest.mark.parametrize("recording", assets["recordings"], ids=lambda item: item["id"])
def test_recording(replay, recording):
    audio = _load_fixture(tools, recording)
    status, text, elapsed = replay(audio)
    wer, cer = tools.error_rates(recording["reference"], text)
    report(f"| {recording['id']} | {wer:.3f} | {cer:.3f} | {elapsed:.2f} |")
    assert status == 0
    assert wer <= recording["max_wer"]
    assert cer <= recording["max_cer"]
    _assert_within_latency_budget(tools, audio, elapsed)


def test_silence(replay):
    status, text, _ = replay(np.zeros(32000, dtype=np.float32))
    assert status == 3
    assert not text


def test_missing_snapshot_has_an_actionable_offline_error(monkeypatch):
    from type_as_you_speak import engines, granite_asr, runtime

    monkeypatch.setattr(
        runtime,
        "CFG",
        dict(
            strict_offline=True,
            device="cpu",
            granite_model="tays-regression/missing-granite-snapshot",
        ),
    )
    with pytest.raises(granite_asr.GraniteNotCachedError, match="tays download"):
        engines.get("granite").build()
