import errno
import socket

import pytest


def cache_module():
    from type_as_you_speak import model_cache

    return model_cache


@pytest.fixture
def complete_model(tmp_path):
    model = tmp_path / "model"
    model.mkdir()
    for name in ("config.json", "tokenizer.json"):
        (model / name).write_text("{}", encoding="utf-8")
    (model / "model.bin").write_bytes(b"synthetic weights")
    (model / "vocabulary.txt").write_text("token\n", encoding="utf-8")
    return model


@pytest.mark.parametrize(
    "damage",
    [
        "empty",
        "partial",
        "zero",
        "json",
        "broken-link",
        "directory",
        "partial-vocabulary",
    ],
)
def test_incomplete_models_are_not_available(complete_model, damage):
    module = cache_module()
    if damage == "empty":
        for path in complete_model.iterdir():
            path.unlink()
    elif damage == "partial":
        (complete_model / "model.bin").rename(complete_model / "model.bin.incomplete")
    elif damage == "zero":
        (complete_model / "model.bin").write_bytes(b"")
    elif damage == "json":
        (complete_model / "config.json").write_text('{"unfinished":', encoding="utf-8")
    elif damage == "broken-link":
        (complete_model / "model.bin").unlink()
        (complete_model / "model.bin").symlink_to(complete_model / "missing-blob")
    elif damage == "partial-vocabulary":
        (complete_model / "vocabulary.txt").rename(
            complete_model / "vocabulary.txt.incomplete"
        )
    else:
        (complete_model / "model.bin").unlink()
        (complete_model / "model.bin").mkdir()
    assert module.cached_model_path(str(complete_model)) is None


def test_local_model_check_never_uses_network_or_loads_inference(
    monkeypatch, complete_model
):
    module = cache_module()
    import faster_whisper
    import huggingface_hub

    def forbidden(*args, **kwargs):
        pytest.fail("Readiness checks must stay local and must not load weights")

    monkeypatch.setattr(socket.socket, "connect", forbidden)
    monkeypatch.setattr(huggingface_hub, "snapshot_download", forbidden)
    monkeypatch.setattr(faster_whisper, "WhisperModel", forbidden)
    assert module.cached_model_path(str(complete_model)) == complete_model


def test_hub_readiness_uses_selected_revision_not_arbitrary_snapshot(
    monkeypatch, tmp_path, complete_model
):
    module = cache_module()
    from huggingface_hub import constants
    import shutil

    hub = tmp_path / "hub"
    repository = hub / "models--Systran--faster-whisper-tiny.en"
    revision = "a" * 40
    snapshot = repository / "snapshots" / revision
    snapshot.parent.mkdir(parents=True)
    shutil.copytree(complete_model, snapshot)
    monkeypatch.setattr(constants, "HF_HUB_CACHE", str(hub))
    monkeypatch.setattr(
        socket.socket, "connect", lambda *args: pytest.fail("No network")
    )
    assert module.cached_model_path("tiny.en") is None
    (repository / "refs").mkdir()
    (repository / "refs/main").write_text(revision, encoding="utf-8")
    assert module.cached_model_path("tiny.en") == snapshot
    (snapshot / "model.bin").unlink()
    assert module.cached_model_path("tiny.en") is None


def test_download_validates_locally_and_public_models_are_anonymous(
    monkeypatch, complete_model
):
    module = cache_module()
    import faster_whisper
    import huggingface_hub

    calls = []
    monkeypatch.setattr(
        module.privacy, "disable_inference_telemetry", lambda: calls.append("privacy")
    )
    monkeypatch.setattr(
        huggingface_hub,
        "snapshot_download",
        lambda repo, **kw: calls.append((repo, kw)) or str(complete_model),
    )
    monkeypatch.setattr(
        faster_whisper, "WhisperModel", lambda path, **kw: calls.append((path, kw))
    )
    assert module.download_command("tiny.en") == 0
    assert calls[0] == "privacy"
    assert calls[1][0] == "Systran/faster-whisper-tiny.en"
    assert calls[1][1]["token"] is False
    assert calls[1][1]["force_download"] is False
    assert calls[2] == (
        str(complete_model),
        {"local_files_only": True, "device": "cpu", "compute_type": "int8"},
    )


def test_explicit_repair_is_forwarded_to_hub(monkeypatch, complete_model):
    module = cache_module()
    import faster_whisper
    import huggingface_hub

    options = []
    monkeypatch.setattr(module.privacy, "disable_inference_telemetry", lambda: None)
    monkeypatch.setattr(
        huggingface_hub,
        "snapshot_download",
        lambda repo, **kw: options.append(kw) or str(complete_model),
    )
    monkeypatch.setattr(faster_whisper, "WhisperModel", lambda *args, **kw: None)
    assert module.download_command("tiny.en", force=True) == 0
    assert options[0]["force_download"] is True


@pytest.mark.parametrize(
    "failure,expected",
    [
        (OSError(errno.ENOSPC, "PRIVATE_PATH"), 2),
        (RuntimeError("PRIVATE_TOKEN"), 1),
        (ImportError("PRIVATE_TOKEN requires the torchaudio library"), 1),
    ],
)
def test_download_failures_do_not_claim_success_or_echo_payloads(
    monkeypatch, capsys, failure, expected
):
    module = cache_module()
    import huggingface_hub

    monkeypatch.setattr(module.privacy, "disable_inference_telemetry", lambda: None)

    def fail(*args, **kwargs):
        raise failure

    monkeypatch.setattr(huggingface_hub, "snapshot_download", fail)
    assert module.download_command("tiny.en") == expected
    output = capsys.readouterr()
    assert "PRIVATE" not in output.out + output.err
    assert "validated" not in output.out


def test_invalid_weights_do_not_claim_ready(monkeypatch, complete_model, capsys):
    module = cache_module()
    import faster_whisper
    import huggingface_hub

    monkeypatch.setattr(module.privacy, "disable_inference_telemetry", lambda: None)
    monkeypatch.setattr(
        huggingface_hub, "snapshot_download", lambda *args, **kw: str(complete_model)
    )

    def invalid(*args, **kwargs):
        raise RuntimeError("PRIVATE_MODEL_PATH")

    monkeypatch.setattr(faster_whisper, "WhisperModel", invalid)
    assert module.download_command("tiny.en") == 4
    assert "PRIVATE" not in capsys.readouterr().err


def test_failure_cause_line_never_echoes_messages():
    """Cause visibility under the privacy contract: the class name is
    always safe; a backend ImportError's static phrasing contributes
    exactly the library word and nothing else of the message."""
    module = cache_module()

    assert (
        module.failure_cause_line(RuntimeError("PRIVATE_TOKEN"))
        == "Cause: RuntimeError"
    )
    assert (
        module.failure_cause_line(ImportError("PRIVATE_MODULE")) == "Cause: ImportError"
    )
    assert (
        module.failure_cause_line(
            ImportError("PRIVATE_PATH requires the torchaudio library")
        )
        == "Missing dependency: torchaudio (ImportError)"
    )
    wrapped = module.ModelValidationError("files are fine")
    wrapped.__cause__ = ImportError("PRIVATE requires the torchaudio library")
    assert (
        module.failure_cause_line(wrapped)
        == "Missing dependency: torchaudio (ImportError)"
    )


def test_download_failure_echoes_only_the_missing_library(monkeypatch, capsys):
    module = cache_module()
    import huggingface_hub

    monkeypatch.setattr(module.privacy, "disable_inference_telemetry", lambda: None)

    def fail(*args, **kwargs):
        raise ImportError(
            "PRIVATE_TOKEN GraniteSpeech5FeatureExtractor requires the "
            "torchaudio library but it was not found"
        )

    monkeypatch.setattr(huggingface_hub, "snapshot_download", fail)
    assert module.download_command("tiny.en") == 1
    err = capsys.readouterr().err
    assert "Missing dependency: torchaudio" in err
    assert "PRIVATE" not in err


def test_interruption_keeps_partial_snapshot_unavailable(monkeypatch, complete_model):
    module = cache_module()
    import huggingface_hub

    monkeypatch.setattr(module.privacy, "disable_inference_telemetry", lambda: None)
    (complete_model / "model.bin").unlink()

    def interrupted(*args, **kwargs):
        (complete_model / "model.bin.incomplete").write_bytes(b"partial")
        raise KeyboardInterrupt

    monkeypatch.setattr(huggingface_hub, "snapshot_download", interrupted)
    with pytest.raises(KeyboardInterrupt):
        module.download_command("tiny.en")
    assert module.cached_model_path(str(complete_model)) is None


def test_custom_repository_preserves_explicit_hub_configuration(
    monkeypatch, complete_model
):
    module = cache_module()
    import faster_whisper
    import huggingface_hub

    options = []
    monkeypatch.setattr(module.privacy, "disable_inference_telemetry", lambda: None)
    monkeypatch.setattr(
        huggingface_hub,
        "snapshot_download",
        lambda repo, **kw: options.append((repo, kw)) or str(complete_model),
    )
    monkeypatch.setattr(faster_whisper, "WhisperModel", lambda *args, **kwargs: None)
    assert module.download_command("owner/custom-model") == 0
    assert options[0][0] == "owner/custom-model"
    assert options[0][1]["token"] is None
