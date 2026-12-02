"""Opt-in real CPU/GPU recognition; never download models or inject desktop input."""

import importlib.metadata
import importlib.util
import json
import os
from pathlib import Path
import platform
import socket
import time
from types import SimpleNamespace
import wave

import numpy as np
import pytest


pytestmark = pytest.mark.recognition


def support():
    path = Path(__file__).resolve().parents[2] / "scripts/recognition.py"
    spec = importlib.util.spec_from_file_location("recognition", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def recognition_model(pytestconfig):
    tools = support()
    device = pytestconfig.getoption("--recognition-device")
    directory = pytestconfig.getoption("--recognition-model") or os.environ.get(
        "TAYS_TEST_MODEL_DIR"
    )
    assert directory, (
        "Run prepare-test-model.py and pass --recognition-model or set TAYS_TEST_MODEL_DIR"
    )
    tools.verify_files(directory, tools.manifest()["model"]["files"])

    def no_network(*args, **kwargs):
        pytest.fail("Model loading and recognition must remain offline")

    with pytest.MonkeyPatch.context() as offline:
        offline.setattr(socket.socket, "connect", no_network)
        offline.setattr(socket, "create_connection", no_network)
        from type_as_you_speak import engine

        offline.setattr(
            engine.runtime, "CFG", {**engine.runtime.CFG, "strict_offline": True}
        )
        if device == "cuda":
            engine._preload_nvidia()
        model = engine._load_model(
            directory,
            device=device,
            compute_type="int8" if device == "cpu" else "float16",
            cpu_threads=2,
        )
        backend = tools.verified_backend(model, device)
        print(
            json.dumps(
                {
                    "recognition_backend": backend,
                    "requested_device": device,
                    "platform": platform.system(),
                    "architecture": platform.machine(),
                    "python": platform.python_version(),
                    "ctranslate2": importlib.metadata.version("ctranslate2"),
                    "faster_whisper": importlib.metadata.version("faster-whisper"),
                    "model_revision": tools.manifest()["model"]["revision"],
                }
            )
        )
        yield model


def _build_recognizer(
    recognition_model, monkeypatch, tmp_path, pytestconfig, knobs=None, paced=False
):
    """Real-model session harness. `knobs` overrides the session tunables;
    `paced=True` delivers one 0.3 s chunk per wall-clock beat so the
    round/commit logic runs with realistic streaming cadence instead of one
    instant EOF flush."""
    from type_as_you_speak import engine

    device = pytestconfig.getoption("--recognition-device")
    installed = pytestconfig.getoption("--recognition-installed-path")
    if installed:
        assert Path(engine.__file__).resolve().is_relative_to(Path(installed).resolve())

    def blocked(*args, **kwargs):
        pytest.fail("Recognition checks must not use network or desktop commands")

    monkeypatch.setattr(socket.socket, "connect", blocked)
    monkeypatch.setattr(socket, "create_connection", blocked)
    monkeypatch.setattr(engine.subprocess, "run", blocked)
    monkeypatch.setattr(engine.subprocess, "Popen", blocked)
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    monkeypatch.setattr(engine.models, "build_model", lambda: recognition_model)
    original = recognition_model.transcribe
    monkeypatch.setattr(
        recognition_model,
        "transcribe",
        lambda audio, **kw: original(audio, beam_size=5, temperature=0, **kw),
    )

    def no_fallback(*args, **kwargs):
        pytest.fail("Explicit hardware recognition must not load a fallback model")

    monkeypatch.setattr(engine.models, "_load_model", no_fallback)
    monkeypatch.setattr(engine.typing, "notify_done", lambda: None)
    monkeypatch.setattr(engine.typing, "notify_ready", lambda: None)
    settings = dict(
        SR=16000,
        CHUNK_S=0.3,
        CHUNK_BYTES=19200,
        TRANSCRIBE_EVERY_S=1e12,
        MIN_PENDING_S=0.7,
        MAX_SESSION_S=600,
        VAD_THRESHOLD=0.5,
        LANG="en",
        PROMPT_TAIL_WORDS=12,
        HOTWORDS="",
        HOTWORD_ENTRIES=[],
        NO_REPEAT_NGRAM_SIZE=2,
        CONDITION_ON_PREVIOUS_TEXT=False,
        _stop={"flag": False},
        RUNTIME={"model": "tiny.en", "device": device},
    )
    if knobs:
        settings.update(knobs)
    # Patch the owner module: the session (session.py) reads these knobs via
    # `runtime.<name>`, so the facade binding (engine.<name>) would not reach it.
    for name, value in settings.items():
        monkeypatch.setattr(engine.runtime, name, value)
    monkeypatch.setattr(
        engine.runtime,
        "WHISPER_HALLUCINATION_TAILS",
        list(engine._cfgmod.DEFAULTS["hallucination_tails"]),
    )
    typed = []
    monkeypatch.setattr(
        engine.typing,
        "make_type",
        lambda: lambda t: typed.append(t) or True,
    )

    def run(audio):
        chunks = [audio[i : i + 4800] for i in range(0, len(audio), 4800)]
        if not paced:
            iterator = iter(chunks)

            def read_chunk(**kw):
                return next(iterator, None)
        else:
            # One chunk per wall-clock beat (CHUNK_S), like a live mic: the
            # session's VAD, round cadence, commit gate and prompt carryover
            # all run against real time instead of an instant EOF flush.
            state = {"i": 0}

            def read_chunk(**_kw):
                if state["i"] >= len(chunks):
                    return None
                chunk = chunks[state["i"]]
                state["i"] += 1
                if state["i"] < len(chunks):
                    time.sleep(settings["CHUNK_S"])
                return chunk

        reader = SimpleNamespace(
            read_chunk=read_chunk,
            close=lambda: None,
            _src="",
            _buf=b"",
            _thread=SimpleNamespace(is_alive=lambda: False),
        )
        start = time.perf_counter()
        status = engine.run_session(reader, time.time())
        elapsed = time.perf_counter() - start
        support().verified_backend(recognition_model, device)
        assert engine.runtime.RUNTIME["device"] == device, (
            "Session changed the requested device"
        )
        return status, "".join(typed), elapsed

    return run


@pytest.fixture
def recognized(recognition_model, monkeypatch, tmp_path, pytestconfig):
    return _build_recognizer(recognition_model, monkeypatch, tmp_path, pytestconfig)


@pytest.fixture
def recognized_paced(recognition_model, monkeypatch, tmp_path, pytestconfig):
    # Realistic streaming cadence (the "patient" profile users actually run —
    # issue #113 A/B used commit_lag_s ~2.5 / silence_commit_s ~2.0): a
    # re-transcribe round at most every 1.0 s, words finalising 2.0 s after
    # they end, a full commit after a 2.0 s pause.
    return _build_recognizer(
        recognition_model,
        monkeypatch,
        tmp_path,
        pytestconfig,
        knobs=dict(
            TRANSCRIBE_EVERY_S=1.0,
            COMMIT_LAG_S=2.0,
            SILENCE_COMMIT_S=2.0,
            MAX_PENDING_S=300,
            MIN_PENDING_S=0.7,
        ),
        paced=True,
    )


@pytest.mark.parametrize("noise", [0.0, 0.002], ids=["clean", "seeded-noise"])
def test_known_recording_reaches_commit_with_bounded_error(recognized, noise):
    tools = support()
    recording = tools.manifest()["recording"]
    tools.verify_files(tools.FIXTURES, {recording["path"]: recording["sha256"]})
    with wave.open(str(tools.FIXTURES / recording["path"]), "rb") as source:
        assert (
            source.getnchannels(),
            source.getsampwidth(),
            source.getframerate(),
        ) == (1, 2, 16000)
        audio = (
            np.frombuffer(source.readframes(source.getnframes()), dtype="<i2").astype(
                np.float32
            )
            / 32768
        )
    if noise:
        audio = audio + np.random.default_rng(0).normal(0, noise, len(audio)).astype(
            np.float32
        )
    status, text, elapsed = recognized(audio)
    wer, cer = tools.error_rates(recording["reference"], text)
    print(
        json.dumps(
            dict(
                fixture=recording["id"],
                noise_std=noise,
                wer=wer,
                cer=cer,
                elapsed_s=round(elapsed, 3),
                audio_s=len(audio) / 16000,
                model_revision=tools.manifest()["model"]["revision"],
            )
        )
    )
    assert status == 0
    assert wer <= recording["max_wer"]
    assert cer <= recording["max_cer"]
    _assert_within_latency_budget(tools, audio, elapsed)


def test_silence_never_reaches_the_input_boundary(recognized):
    status, text, _ = recognized(np.zeros(32000, dtype=np.float32))
    assert status == 3
    assert text == ""


def _assert_within_latency_budget(tools, audio, elapsed):
    """Latency budget (manifest `latency_rtf_budget`): recognition must finish
    in at most N times the audio's real time. The baseline is ~0.3x, so this
    is a catastrophe ceiling for slow/shared CI hosts, not a speed target."""
    budget = tools.manifest()["latency_rtf_budget"]
    limit = budget * (len(audio) / 16000)
    assert elapsed <= limit, (
        f"elapsed {elapsed:.2f}s exceeds {budget}x RTF budget {limit:.2f}s"
    )


def _load_fixture(tools, recording):
    tools.verify_files(tools.FIXTURES, {recording["path"]: recording["sha256"]})
    with wave.open(str(tools.FIXTURES / recording["path"]), "rb") as source:
        assert (
            source.getnchannels(),
            source.getsampwidth(),
            source.getframerate(),
        ) == (1, 2, 16000)
        audio = (
            np.frombuffer(source.readframes(source.getnframes()), dtype="<i2").astype(
                np.float32
            )
            / 32768
        )
    return audio


@pytest.mark.parametrize(
    "recording",
    support().manifest()["recordings"],
    ids=lambda r: r["id"],
)
def test_each_reviewed_recording_reaches_commit_with_bounded_error(
    recognized, recording
):
    """Every reviewed recording in the manifest must commit with bounded error:
    a second and third speaker, a ~11 s utterance (long audio, natural pauses)
    and the explicit pause composite (speech + 2 s silence + speech)."""
    tools = support()
    audio = _load_fixture(tools, recording)
    status, text, elapsed = recognized(audio)
    wer, cer = tools.error_rates(recording["reference"], text)
    print(
        json.dumps(
            dict(
                fixture=recording["id"],
                wer=wer,
                cer=cer,
                elapsed_s=round(elapsed, 3),
                audio_s=len(audio) / 16000,
                model_revision=tools.manifest()["model"]["revision"],
            )
        )
    )
    assert status == 0
    assert wer <= recording["max_wer"]
    assert cer <= recording["max_cer"]
    _assert_within_latency_budget(tools, audio, elapsed)


def test_first_recording_with_colored_noise_profile_stays_within_bounds(recognized):
    """The realistic-noise case: a deterministic 1/f (pink-ish) profile at the
    same std as the seeded Gaussian profile. The canonical generator lives in
    scripts/recognition.py so the README, the manifest and the test agree."""
    tools = support()
    recording = tools.manifest()["recording"]
    audio = _load_fixture(tools, recording)
    profile = next(
        p for p in tools.manifest()["noise_profiles"] if p["id"] == "colored-1over-f"
    )
    audio = audio + tools.colored_noise(
        len(audio), std=profile["std"], seed=profile["seed"]
    )
    status, text, elapsed = recognized(audio)
    wer, cer = tools.error_rates(recording["reference"], text)
    print(
        json.dumps(
            dict(
                fixture=recording["id"],
                noise_profile="colored-1over-f",
                wer=wer,
                cer=cer,
                elapsed_s=round(elapsed, 3),
            )
        )
    )
    assert status == 0
    assert wer <= recording["max_wer"]
    assert cer <= recording["max_cer"]
    _assert_within_latency_budget(tools, audio, elapsed)


def test_paced_streaming_session_preserves_words(recognized_paced):
    """Live streaming cadence: the long recording delivered one 0.3 s chunk
    per wall-clock beat, with realistic round/commit knobs. Words must land
    across multiple live rounds — no duplicated or lost words from the prompt
    carryover and commit gate. The streaming run commits over growing partial
    context, so it is bounded by the manifest's dedicated `streaming` limits
    (a documented trade-off band — the single-pass reading keeps the fixture's
    strict limits in the other tests). (The short F1 clip is deliberately not
    used here: tiny.en consistently misreads its first word over growing
    partial context ("Concord" -> "before it"), and the commit gate then
    commits that reading — the streaming trade-off, documented in the fixture
    README.)"""
    tools = support()
    streaming = tools.manifest()["streaming"]
    recording = next(
        r for r in tools.manifest()["recordings"] if r["id"] == streaming["recording"]
    )
    audio = _load_fixture(tools, recording)
    status, text, elapsed = recognized_paced(audio)
    wer, cer = tools.error_rates(recording["reference"], text)
    print(
        json.dumps(
            dict(
                fixture=recording["id"],
                paced=True,
                wer=wer,
                cer=cer,
                elapsed_s=round(elapsed, 3),
            )
        )
    )
    assert status == 0
    assert wer <= streaming["max_wer"]
    assert cer <= streaming["max_cer"]


def test_prepared_model_download_validation_stays_offline(
    recognition_model, pytestconfig, monkeypatch
):
    """Setup validates on CPU independently of the configured inference device."""
    from type_as_you_speak import model_cache

    directory = pytestconfig.getoption("--recognition-model") or os.environ.get(
        "TAYS_TEST_MODEL_DIR"
    )
    assert directory

    def no_network(*args, **kwargs):
        pytest.fail("Prepared-model validation must not contact the network")

    monkeypatch.setattr(socket.socket, "connect", no_network)
    monkeypatch.setattr(socket, "create_connection", no_network)
    assert model_cache.cached_model_path(directory) == Path(directory)
    assert model_cache.download_command(directory) == 0
    support().verified_backend(
        recognition_model, pytestconfig.getoption("--recognition-device")
    )
