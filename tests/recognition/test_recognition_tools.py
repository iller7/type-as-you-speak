import importlib.util
from pathlib import Path

import pytest


SCRIPT = Path(__file__).resolve().parents[2] / "scripts/recognition.py"


@pytest.mark.parametrize(
    "cadence,rounds",
    [
        (1.0, [14400, 33600, 52800, 72000]),
        (0.9, [14400, 28800, 43200, 57600, 72000]),
    ],
)
@pytest.mark.parametrize("decode_delay", [0.0, 0.4])
@pytest.mark.parametrize(
    "audio_samples", [72000, 72800], ids=["full-chunk", "partial-chunk"]
)
def test_streaming_replay_windows_follow_audio_not_decoder_speed(
    tmp_path, decode_delay, audio_samples, cadence, rounds
):
    import time
    from types import SimpleNamespace

    import numpy as np

    from type_as_you_speak import engine

    path = Path(__file__).with_name("test_recognition.py")
    spec = importlib.util.spec_from_file_location("recognition_harness", path)
    harness = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(harness)
    host = SimpleNamespace(now=1000.0)
    windows = []

    def advance(seconds):
        host.now += seconds

    def transcribe(audio, **kwargs):
        if np.any(audio):
            windows.append(len(audio))
            advance(decode_delay)
        return iter(()), None

    model = SimpleNamespace(
        transcribe=transcribe,
        model=SimpleNamespace(device="cpu", compute_type="int8_float32"),
    )
    config = SimpleNamespace(
        getoption=lambda name: "cpu" if name == "--recognition-device" else None
    )
    host_time = SimpleNamespace(
        time=lambda: host.now, sleep=advance, perf_counter=time.perf_counter
    )
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(harness, "time", host_time)
        patch.setattr(engine.session, "time", host_time)
        patch.setattr(
            engine.models,
            "get_vad",
            lambda: lambda audio: np.ones(len(audio) // 512, dtype=np.float32),
        )
        patch.setattr(engine.session_log, "log", lambda *args: None)
        patch.setattr(engine.state_files, "write_live_state", lambda: None)
        run = harness._build_recognizer(
            model,
            patch,
            tmp_path,
            config,
            knobs=dict(
                TRANSCRIBE_EVERY_S=cadence,
                COMMIT_LAG_S=2.0,
                SILENCE_COMMIT_S=2.0,
                MAX_PENDING_S=300,
            ),
            streaming=True,
        )
        run(np.ones(audio_samples, dtype=np.float32))

    # Include the final flush, even if the last complete chunk was just decoded.
    assert windows == [*rounds, audio_samples]


def tools():
    assert SCRIPT.exists(), (
        "Recognition checks need shared normalization and error metrics"
    )
    spec = importlib.util.spec_from_file_location("recognition", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize(
    "reference,hypothesis,wer",
    [
        ("Hello world", "hello, WORLD!", 0),
        ("one two three four", "one three four", 0.25),
        ("one two", "one blue two", 0.5),
        ("one two", "one three", 0.5),
        ("one two", "", 1),
        ("one", "two three four", 3),
    ],
)
def test_word_error_rates_measure_edits_not_formatting(reference, hypothesis, wer):
    assert tools().error_rates(reference, hypothesis)[0] == wer


def test_character_error_rate_detects_the_known_homophone_spelling():
    assert tools().error_rates("cat", "cats")[1] == pytest.approx(1 / 3)


def test_empty_reference_requires_a_separate_silence_assertion():
    with pytest.raises(ValueError, match="reference"):
        tools().error_rates("", "hallucination")


def test_model_integrity_rejects_a_corrupted_download(tmp_path):
    (tmp_path / "model.bin").write_bytes(b"corrupt")
    with pytest.raises(ValueError, match="model.bin"):
        tools().verify_files(tmp_path, {"model.bin": "0" * 64})


def test_model_integrity_rejects_an_incomplete_download(tmp_path):
    with pytest.raises(ValueError, match="missing"):
        tools().verify_files(tmp_path, {"model.bin": "0" * 64})


def test_public_wav_fixture_has_verified_bytes_and_expected_pcm_format():
    import wave

    module = tools()
    recording = module.manifest()["recording"]
    module.verify_files(module.FIXTURES, {recording["path"]: recording["sha256"]})
    with wave.open(str(module.FIXTURES / recording["path"]), "rb") as source:
        assert (
            source.getnchannels(),
            source.getsampwidth(),
            source.getframerate(),
        ) == (1, 2, 16000)
        assert source.getnframes() > 16000


@pytest.mark.parametrize(
    "requested,actual,compute",
    [
        ("cuda", "cpu", "int8_float32"),
        ("cpu", "cuda", "float16"),
        ("cuda", "cuda", "float32"),
        ("cpu", "cpu", "float32"),
    ],
)
def test_explicit_hardware_validation_rejects_fallback(requested, actual, compute):
    from types import SimpleNamespace

    model = SimpleNamespace(model=SimpleNamespace(device=actual, compute_type=compute))
    with pytest.raises(ValueError, match="Requested"):
        tools().verified_backend(model, requested)


@pytest.mark.parametrize(
    "device,compute", [("cpu", "int8_float32"), ("cuda", "float16")]
)
def test_explicit_hardware_validation_reports_loaded_backend(device, compute):
    from types import SimpleNamespace

    model = SimpleNamespace(model=SimpleNamespace(device=device, compute_type=compute))
    assert tools().verified_backend(model, device) == {
        "device": device,
        "compute_type": compute,
    }


@pytest.mark.parametrize("engine", ["granite", "parakeet"])
def test_pinned_model_is_complete_and_streamed(tmp_path, monkeypatch, engine):
    import hashlib
    import re

    spec = importlib.util.spec_from_file_location("recognition", SCRIPT)
    tools = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tools)
    model = tools.manifest()[engine]
    assert re.fullmatch("[a-f0-9]{40}", model["revision"])
    assert set(model["files"]) == {
        "config.json",
        "generation_config.json",
        "model.safetensors",
        "processor_config.json",
        "tokenizer.json",
        "tokenizer_config.json",
    }
    assert all(re.fullmatch("[a-f0-9]{64}", value) for value in model["files"].values())
    name = "model.safetensors"
    (tmp_path / name).write_bytes(b"weights")
    monkeypatch.setattr(Path, "read_bytes", lambda _: pytest.fail("unbounded read"))
    tools.verify_files(tmp_path, {name: hashlib.sha256(b"weights").hexdigest()})
    with pytest.raises(ValueError, match="checksum"):
        tools.verify_files(tmp_path, {name: model["files"][name]})


@pytest.mark.parametrize(
    "engine,foreign",
    [
        ("granite", "parakeet"),
        ("parakeet", "granite"),
        ("granite", "model.bin"),
        ("parakeet", "model.bin"),
        ("whisper", "model.safetensors"),
    ],
)
def test_prepare_rejects_mixed_models_before_overwriting_anything(
    tmp_path, monkeypatch, engine, foreign
):
    import sys
    import huggingface_hub

    monkeypatch.syspath_prepend(str(SCRIPT.parent))
    path = SCRIPT.with_name("prepare-test-model.py")
    spec = importlib.util.spec_from_file_location("prepare", path)
    prepare = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(prepare)
    if foreign in ("granite", "parakeet"):
        import hashlib

        assets = prepare.manifest()
        name = "tokenizer.json"
        (tmp_path / name).write_bytes(b"foreign")
        assets[foreign]["files"][name] = hashlib.sha256(b"foreign").hexdigest()
        monkeypatch.setattr(prepare, "manifest", lambda: assets)
    else:
        (tmp_path / foreign).touch()
    config = tmp_path / "config.json"
    config.write_bytes(b"original")
    monkeypatch.setattr(
        sys, "argv", [str(path), "--output", str(tmp_path), "--engine", engine]
    )
    monkeypatch.setattr(
        huggingface_hub,
        "hf_hub_download",
        lambda *a, **kw: pytest.fail("unexpected download"),
    )
    with pytest.raises(SystemExit) as exc:
        prepare.main()
    assert exc.value.code == 2
    assert config.read_bytes() == b"original"
