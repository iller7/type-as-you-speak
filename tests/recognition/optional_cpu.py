# SPDX-License-Identifier: AGPL-3.0-only
"""Explicit Granite, Parakeet and Cohere probes. Kept outside normal pytest discovery and the Whisper matrix."""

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
def engine_name(pytestconfig):
    return pytestconfig.getoption("--cpu-probe")


@pytest.fixture(scope="module")
def cpu_model(pytestconfig, engine_name):
    from type_as_you_speak import engines, runtime

    directory = Path(pytestconfig.getoption("--recognition-model")).resolve()
    model = assets[engine_name]
    tools.verify_files(directory, model["files"])
    # Manifest paths may nest (cohere's alignment_tokenizer/); the
    # directory listing compares top-level names.
    expected = {name.split("/", 1)[0] for name in model["files"]}
    assert {file.name for file in directory.iterdir() if file.name != ".cache"} == (
        expected
    )
    assert pytestconfig.getoption("--recognition-device") == "cpu"
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(
            runtime,
            "CFG",
            {
                # Full defaults under the probe's overrides: the session
                # reads keys like commit_lag_s unconditionally (#708).
                **runtime.CFG,
                "strict_offline": True,
                "device": "cpu",
                f"{engine_name}_model": str(directory),
            },
        )
        patch.setattr(runtime, "RUNTIME", {})
        start = time.perf_counter()
        bundle = engines.get(engine_name).build()
        # The runtime guarantee the probe needs: the model runs on CPU.
        # The torch *build* may carry CUDA (the documented extras install
        # CUDA-bundled wheels); a CUDA-build torch executing device="cpu"
        # is a supported configuration (#708).
        assert bundle.model.device.type == "cpu"
        assert bundle.model.dtype == bundle.torch.float32
        versions = ", ".join(
            f"{name} {importlib.metadata.version(name)}"
            for name in ("torch", "torchaudio", "transformers")
        )
        report(
            f"## {model['repo_id']} · CPU float32\n\nPython {platform.python_version()}, {versions}\n\nRevision {model['revision']} loaded in {time.perf_counter() - start:.2f} s.\n"
        )
        report(
            "| Public recording | WER | CER | Seconds |\n| --- | ---: | ---: | ---: |"
        )
        return bundle


@pytest.fixture
def replay(cpu_model, engine_name, monkeypatch, tmp_path, pytestconfig):
    return _build_recognizer(
        cpu_model, monkeypatch, tmp_path, pytestconfig, engine_name=engine_name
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


def test_missing_snapshot_has_an_actionable_offline_error(monkeypatch, engine_name):
    from type_as_you_speak import (
        cohere_asr,
        engines,
        granite_asr,
        parakeet_asr,
        runtime,
    )

    monkeypatch.setattr(
        runtime,
        "CFG",
        {
            "strict_offline": True,
            "device": "cpu",
            f"{engine_name}_model": f"tays-regression/missing-{engine_name}-snapshot",
        },
    )
    error = {
        "granite": granite_asr.GraniteNotCachedError,
        "parakeet": parakeet_asr.ParakeetNotCachedError,
        "cohere": cohere_asr.CohereNotCachedError,
    }[engine_name]
    with pytest.raises(error, match="tays download"):
        engines.get(engine_name).build()
