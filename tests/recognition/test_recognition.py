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
    recognition_model,
    monkeypatch,
    tmp_path,
    pytestconfig=None,
    knobs=None,
    streaming=False,
    *,
    engine_name="whisper",
    device="cpu",
    replay=None,
):
    """Real-model harness; streaming replay schedules rounds by audio time rather than decoder speed."""
    from type_as_you_speak import engine

    installed = None
    if pytestconfig is not None:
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
    provider = engine.engines.get(engine_name)
    monkeypatch.setattr(provider, "build", lambda: recognition_model)
    if engine_name == "whisper":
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
    # #796: the outcome signal must not reach the desktop either.
    monkeypatch.setattr(engine.typing, "notify_undelivered", lambda: None)
    # #869: the pre-speech source-death signal is an outcome signal too —
    # the same sink-mocking contract: recognition measures recognition,
    # the desktop never hears from these checks.
    monkeypatch.setattr(engine.typing, "notify_session_failed", lambda body: None)
    # #1030: copy-on-end is ON by default — the clipboard is a desktop
    # surface too: the session's end-of-session copy must not reach a real
    # clipboard from a recognition check (this harness blocks subprocess
    # for exactly that reason). Same sink-mocking contract as the notify
    # mocks above; False keeps the honest "the desktop carries nothing".
    monkeypatch.setattr(engine.typing, "copy_for_end", lambda text: False)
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
        ENGINE=engine_name,
        RUNTIME={
            "model": {
                "whisper": "tiny.en",
                "granite": "granite-speech-470m",
                "parakeet": "parakeet-tdt-0.6b-v3",
                "cohere": "cohere-transcribe-2.0-nano",
            }[engine_name],
            "device": device,
        },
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

    def commit(text):
        if replay is not None:
            replay.commit()
        typed.append(text)
        return True

    monkeypatch.setattr(engine.typing, "make_type", lambda: commit)

    def run(audio):
        chunks = [audio[i : i + 4800] for i in range(0, len(audio), 4800)]
        iterator = iter(chunks)
        clock = SimpleNamespace(samples=0)
        if streaming:

            def audio_time():
                # Keep exact chunk boundaries eligible despite cancellation (1001.8 - 1000.9 < 0.9).
                # A picosecond per second is far below one sample. Real pacing stays unchanged.
                return 1000.0 + clock.samples / settings["SR"] * (1 + 1e-12)

            monkeypatch.setattr(
                engine.session, "time", SimpleNamespace(time=audio_time)
            )

        def read_chunk(**_kw):
            chunk = next(iterator, None)
            if chunk is not None:
                clock.samples += len(chunk)
                if replay is not None:
                    replay.pace(clock.samples / settings["SR"])
            elif replay is not None:
                replay.end_of_audio()
            return chunk

        reader = SimpleNamespace(
            read_chunk=read_chunk,
            close=lambda: None,
            is_realtime=False,
            describe=lambda: "drain=EOF, buf=0b, thread_alive=False",
        )
        start = time.perf_counter()
        status = engine.run_session(reader)
        elapsed = time.perf_counter() - start
        if engine_name == "whisper":
            support().verified_backend(recognition_model, device)
        else:
            assert recognition_model.model.device.type == "cpu"
        assert engine.runtime.RUNTIME["device"] == device, (
            "Session changed the requested device"
        )
        return status, "".join(typed), elapsed

    return run


@pytest.fixture
def recognized(recognition_model, monkeypatch, tmp_path, pytestconfig):
    return _build_recognizer(recognition_model, monkeypatch, tmp_path, pytestconfig)


# Replay 0.3 s audio chunks with 1 s rounds and a 2 s commit lag/pause gate.
STREAMING_SETTINGS = dict(
    TRANSCRIBE_EVERY_S=1.0,
    COMMIT_LAG_S=2.0,
    SILENCE_COMMIT_S=2.0,
    MAX_PENDING_S=300,
    MIN_PENDING_S=0.7,
)


@pytest.fixture
def recognized_streaming(recognition_model, monkeypatch, tmp_path, pytestconfig):
    return _build_recognizer(
        recognition_model,
        monkeypatch,
        tmp_path,
        pytestconfig,
        knobs=STREAMING_SETTINGS,
        streaming=True,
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
    dropped, inserted, repeated = tools.word_edits(recording["reference"], text)
    print(
        json.dumps(
            dict(
                fixture=recording["id"],
                dropped=dropped,
                inserted=inserted,
                repeated=repeated,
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


def test_streaming_session_preserves_words(recognized_streaming):
    """Commit words across partial audio windows using the manifest's streaming accuracy limits."""
    tools = support()
    streaming = tools.manifest()["streaming"]
    recording = next(
        r for r in tools.manifest()["recordings"] if r["id"] == streaming["recording"]
    )
    audio = _load_fixture(tools, recording)
    status, text, elapsed = recognized_streaming(audio)
    wer, cer = tools.error_rates(recording["reference"], text)
    print(
        json.dumps(
            dict(
                fixture=recording["id"],
                streaming=True,
                wer=wer,
                cer=cer,
                elapsed_s=round(elapsed, 3),
            )
        )
    )
    assert status == 0
    assert wer <= streaming["max_wer"]
    assert cer <= streaming["max_cer"]
    _assert_within_latency_budget(tools, audio, elapsed)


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
