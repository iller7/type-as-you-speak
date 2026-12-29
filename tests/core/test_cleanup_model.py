# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""The #455 cleanup-model pass: chunking, the validation gate, the fail-safe
and the download plumbing.

Hermetic — no model, no network, no torch. The runtime path runs against a
fake tokenizer/generator pair; the rejection fixtures are the failure
signatures the #455 measurements actually produced (the 248 -> 464-word
repetition loop, early-EOS truncation, the meta-commentary leak)."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from type_as_you_speak import cleanup_model as cm

# Above the minimum-words gate so the pass actually runs; below one chunk.
SOURCE = (
    "um so we shipped the fix on wednesday morning and I would like "
    "someone else to review the migration script before the deploy"
)


# ---- chunking ------------------------------------------------------------------


def test_chunking_preserves_every_word():
    src = (
        "so the thing is we shipped the fix on wednesday, or was it thursday. "
        "um and then the review came back with two comments and one of them "
        "was about the migration script. Also can you check the deploy log?"
    )
    chunks = cm.chunk_transcript(src)
    assert " ".join(chunks) == " ".join(src.split())


def test_chunking_merges_short_sentences_up_to_the_cap():
    src = "One two three. Four five six."
    assert cm.chunk_transcript(src) == [src]


def test_chunking_respects_the_word_cap_without_punctuation():
    src = " ".join(f"word{i}" for i in range(200))
    chunks = cm.chunk_transcript(src, max_words=50)
    assert all(len(c.split()) <= 50 for c in chunks)
    assert len(chunks) == 4
    assert " ".join(chunks) == src


def test_chunking_splits_a_long_sentence_at_clause_punctuation():
    clause = " ".join(f"w{i}" for i in range(10))
    src = f"{clause}, {clause}; {clause}: {clause} end"
    chunks = cm.chunk_transcript(src, max_words=15)
    assert all(len(c.split()) <= 15 for c in chunks)
    assert " ".join(chunks) == " ".join(src.split())


@pytest.mark.parametrize("blank", ["", "   ", "\n\t "])
def test_chunking_blank_input_is_empty(blank):
    assert cm.chunk_transcript(blank) == []


# ---- validation gate -------------------------------------------------------------


def test_validation_accepts_a_faithful_cleanup():
    accepted, reason = cm.validate_transcript(
        "um so we shipped the fix on wednesday morning",
        "So we shipped the fix on Wednesday morning.",
    )
    assert (accepted, reason) == (True, None)


def test_validation_rejects_inflation():
    # The measured loop signature at its real scale: 248 words in, 464 out
    # (the repetition cycle ran to the token cap).
    source = " ".join(f"w{i}" for i in range(248))
    cleaned = source + " " + " ".join(f"c{i}" for i in range(216))
    accepted, reason = cm.validate_transcript(source, cleaned)
    assert not accepted
    assert reason == "length-ratio"


def test_validation_rejects_a_repeated_shingle():
    # Same word count, but the 8-word tail repeats exactly — the loop
    # signature that survives the ratio bound.
    base = " ".join(f"w{i}" for i in range(92))
    tail = "alpha beta gamma delta epsilon zeta eta theta"
    accepted, reason = cm.validate_transcript(f"{base} {tail}", f"{base} {tail} {tail}")
    assert not accepted
    assert reason == "repetition"


def test_validation_rejects_a_massive_drop():
    # The early-EOS signature: the output lost most of the input.
    source = " ".join(f"w{i}" for i in range(100))
    accepted, reason = cm.validate_transcript(source, "two words left")
    assert not accepted
    assert reason == "length-ratio"


@pytest.mark.parametrize(
    "leak",
    [
        "Here's the cleaned version of your dictation: fix the bug.",
        "The corrected version follows below.",
        "As an AI language model I fixed your text.",
        "Hope this helps! Let me know if you need anything else.",
    ],
)
def test_validation_rejects_meta_commentary(leak):
    accepted, reason = cm.validate_transcript("um fix the bug now please", leak)
    assert not accepted
    assert reason == "meta-phrase"


def test_validation_empty_input_needs_empty_output():
    assert cm.validate_transcript("", "") == (True, None)
    accepted, reason = cm.validate_transcript("", "something appeared")
    assert not accepted


def test_validation_rejects_empty_output():
    accepted, reason = cm.validate_transcript("um fix the bug", "")
    assert not accepted
    assert reason == "empty-output"


# ---- prompt envelope -------------------------------------------------------------


def test_envelope_round_trip_and_prompt_build(tmp_path):
    (tmp_path / cm.ENVELOPE_FILE).write_text(
        json.dumps(
            {"system": cm.SYSTEM_PROMPT, "prefix": "PREFIX", "suffix": "SUFFIX"}
        ),
        encoding="utf-8",
    )
    envelope = cm.load_envelope(tmp_path)
    assert envelope == ("PREFIX", "SUFFIX")
    assert cm.build_prompt(envelope, "hello") == "PREFIXhelloSUFFIX"


# ---- the runtime pass (fake CT2 pair) ---------------------------------------------


@pytest.fixture
def model_dir(tmp_path):
    (tmp_path / cm.ENVELOPE_FILE).write_text(
        json.dumps({"prefix": "P", "suffix": "S"}), encoding="utf-8"
    )
    return tmp_path


@pytest.fixture
def fake_runtime(monkeypatch):
    """A tokenizer/generator pair standing in for the CT2 runtime.

    The tokenizer splits on whitespace (one token per word) and the
    generator replies with a queued list of token lists, one per call.
    """
    prompts = []
    replies = []

    class FakeTokenizer:
        def encode(self, prompt):
            prompts.append(prompt)
            return SimpleNamespace(tokens=prompt.split())

        def decode(self, ids, skip_special_tokens=True):
            return " ".join(ids)

    class FakeGenerator:
        def generate_batch(self, batch, **kwargs):
            assert len(batch) == 1
            return [SimpleNamespace(sequences_ids=[replies.pop(0)])]

    def load(directory):
        return FakeTokenizer(), FakeGenerator()

    monkeypatch.setattr(cm, "_load_runtime", load)
    return SimpleNamespace(prompts=prompts, replies=replies)


def test_clean_transcript_happy_path(model_dir, fake_runtime):
    cleaned_text = (
        "So we shipped the fix on Wednesday morning, and I would like "
        "someone else to review the migration script before the deploy."
    )
    fake_runtime.replies.append(cleaned_text.split())
    cleaned, reason = cm.clean_transcript(SOURCE, model_dir=model_dir)
    assert reason is None
    assert cleaned == cleaned_text
    # The prompt carries the envelope around the chunk.
    assert len(fake_runtime.prompts) == 1
    assert fake_runtime.prompts[0].startswith("P")
    assert fake_runtime.prompts[0].endswith("S")
    assert SOURCE in fake_runtime.prompts[0]


def test_clean_transcript_splits_long_input_into_chunks(model_dir, fake_runtime):
    source = " ".join(f"w{i}" for i in range(150))  # > MAX_CHUNK_WORDS
    first = " ".join(f"w{i}" for i in range(63))  # the trimmed first chunk
    second = " ".join(f"w{i}" for i in range(64, 128))
    third = " ".join(f"w{i}" for i in range(128, 150))
    fake_runtime.replies.extend([first.split(), second.split(), third.split()])
    cleaned, reason = cm.clean_transcript(source, model_dir=model_dir)
    assert len(fake_runtime.prompts) == 3
    assert (cleaned, reason) == (f"{first} {second} {third}", None)


def test_clean_transcript_returns_nothing_when_the_model_agrees(
    model_dir, fake_runtime
):
    fake_runtime.replies.append(SOURCE.split())
    cleaned, reason = cm.clean_transcript(SOURCE, model_dir=model_dir)
    assert cleaned is None
    assert reason is None


def test_clean_transcript_reports_a_validation_rejection(model_dir, fake_runtime):
    # Same length as the input, but the opening 8 words repeat verbatim —
    # the repetition-loop signature the gate exists for.
    words = SOURCE.split()
    fake_runtime.replies.append((words + words[:8]))
    cleaned, reason = cm.clean_transcript(SOURCE, model_dir=model_dir)
    assert cleaned is None
    assert reason == "repetition"


@pytest.mark.parametrize("blank", ["", "um hi", "   \n "])
def test_clean_transcript_skips_short_input(blank):
    # Below the minimum-words gate: silence, not a failure — and the model
    # must never load for it.
    cleaned, reason = cm.clean_transcript(blank, model_dir="/nonexistent")
    assert (cleaned, reason) == (None, None)


def test_clean_transcript_without_a_model_says_how_to_get_one(tmp_path):
    cleaned, reason = cm.clean_transcript(SOURCE, model_dir=tmp_path / "absent")
    assert cleaned is None
    assert "tays download --cleanup" in reason


def test_clean_transcript_fail_safe_names_only_the_exception_class(
    model_dir, monkeypatch
):
    def boom(directory):
        raise RuntimeError("ctranslate2 blew up on /home/user/secret/path")

    monkeypatch.setattr(cm, "_load_runtime", boom)
    cleaned, reason = cm.clean_transcript(SOURCE, model_dir=model_dir)
    assert cleaned is None
    assert reason == "pass failed (RuntimeError)"
    # Privacy: the message and any paths it carried never reach the reason.
    assert "blew up" not in reason
    assert "secret" not in reason


def test_clean_transcript_fail_safe_covers_generation_errors(model_dir, monkeypatch):
    class Broken:
        def generate_batch(self, batch, **kwargs):
            raise ValueError("bad token")

    class FakeTok:
        def encode(self, prompt):
            return SimpleNamespace(tokens=prompt.split())

        def decode(self, ids, skip_special_tokens=True):
            return " ".join(ids)

    monkeypatch.setattr(cm, "_load_runtime", lambda directory: (FakeTok(), Broken()))
    cleaned, reason = cm.clean_transcript(SOURCE, model_dir=model_dir)
    assert cleaned is None
    assert reason == "pass failed (ValueError)"


# ---- download plumbing ------------------------------------------------------------


def test_mem_available_gb_parses_meminfo(tmp_path):
    meminfo = tmp_path / "meminfo"
    meminfo.write_text(
        "MemTotal:       16384000 kB\nMemAvailable:    8388608 kB\n",
        encoding="utf-8",
    )
    assert cm.mem_available_gb(str(meminfo)) == 8.0


def test_mem_available_gb_unreadable_is_none():
    assert cm.mem_available_gb("/nonexistent/meminfo") is None


def test_download_command_refuses_when_memory_is_short(monkeypatch, capsys):
    monkeypatch.setattr(cm, "mem_available_gb", lambda: 1.0)
    assert cm.download_command() == 1
    err = capsys.readouterr().err
    assert "free" in err and "memory" in err


def test_download_command_maps_a_toolchain_failure(monkeypatch, capsys):
    from type_as_you_speak.model_cache import ModelToolsError, TOOLS_FAILED

    monkeypatch.setattr(cm, "mem_available_gb", lambda: 16.0)
    # The hosted artifact is unavailable (#481 prep): the local path's
    # toolchain mapping is what this test pins.
    monkeypatch.setattr(cm, "_download_hosted_snapshot", lambda force: None)

    def no_tools():
        raise ModelToolsError

    monkeypatch.setattr(cm, "_conversion_toolchain", no_tools)
    assert cm.download_command() == TOOLS_FAILED
    err = capsys.readouterr().err
    # #487: the cleanup path carries its own guidance, not the engine-tools text.
    assert "one-time conversion" in err
    assert "Install system tools" in err
    assert "[granite]" in err
    assert "Engine tools" not in err
    assert "Cause: ModelToolsError" in err


def test_download_command_maps_a_validation_failure(monkeypatch, capsys):
    from type_as_you_speak.model_cache import ModelValidationError

    def fail_snapshot(force):
        raise ModelValidationError()

    monkeypatch.setattr(cm, "mem_available_gb", lambda: 16.0)
    # The hosted artifact is unavailable (#481 prep): the local path's
    # validation mapping is what this test pins.
    monkeypatch.setattr(cm, "_download_hosted_snapshot", lambda force: None)
    monkeypatch.setattr(cm, "_conversion_toolchain", lambda: None)
    monkeypatch.setattr(cm, "_download_snapshot", fail_snapshot)
    assert cm.download_command() == 4
    capsys.readouterr()


def test_convert_requests_a_cpu_native_quantization(tmp_path, monkeypatch):
    # #488: the source checkpoint is bfloat16. A plain "int8" conversion
    # quantizes the weights but leaves the non-quantizable leftovers
    # (biases, norms) in the source dtype, so CTranslate2 infers the saved
    # compute type as int8_bfloat16 — which the CPU backend does not
    # support — and warns and reconverts the weights on every load. The
    # conversion must request a scheme that stores a CPU-native compute
    # type instead.
    import ctranslate2.converters

    captured = {}

    class FakeConverter:
        def __init__(self, source, copy_files=None):
            pass

        def convert(self, target, quantization=None, force=False):
            captured["quantization"] = quantization

    monkeypatch.setattr(ctranslate2.converters, "TransformersConverter", FakeConverter)
    source = tmp_path / "snapshot"
    source.mkdir()
    cm._convert(source, tmp_path / "converted")
    # Schemes whose saved compute type the CPU backend loads natively:
    # int8 weights with float32 leftovers, or plain float32. Everything
    # else (int8, int8_float16, int8_bfloat16, float16, bfloat16) leaves
    # a compute type CPU reconverts at load time.
    assert captured["quantization"] in {"int8_float32", "float32"}


# ---- the hosted artifact preference (#481) --------------------------------------


def _hosted_artifact(directory, system=None):
    """A complete fake hosted-artifact snapshot: the converted weights,
    their CT2 config, the runtime tokenizer and the envelope rendered
    from the pinned recipe."""
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "model.bin").write_bytes(b"\0fake-weights")
    (directory / "config.json").write_text('{"fake": true}', encoding="utf-8")
    (directory / "tokenizer.json").write_text('{"fake": true}', encoding="utf-8")
    (directory / cm.ENVELOPE_FILE).write_text(
        json.dumps(
            {
                "system": cm.SYSTEM_PROMPT if system is None else system,
                "prefix": "P",
                "suffix": "S",
            }
        ),
        encoding="utf-8",
    )
    return directory


def test_download_command_prefers_the_hosted_artifact(monkeypatch, tmp_path, capsys):
    # The hosted artifact is there: the torch toolchain, the source
    # snapshot, the conversion and the local envelope rendering are all
    # skipped, the install replaces an existing directory fresh, and the
    # calibration runs against the installed copy.
    monkeypatch.setattr(cm, "mem_available_gb", lambda: 16.0)
    hosted = _hosted_artifact(tmp_path / "hosted-cache")
    target = tmp_path / "model"
    target.mkdir()
    (target / "stale.bin").write_text("old", encoding="utf-8")
    monkeypatch.setattr(cm, "cleanup_model_dir", lambda: target)
    monkeypatch.setattr(cm, "_download_hosted_snapshot", lambda force: hosted)

    def forbidden(*args, **kwargs):
        raise AssertionError("the hosted path must not need the conversion chain")

    monkeypatch.setattr(cm, "_conversion_toolchain", forbidden)
    monkeypatch.setattr(cm, "_download_snapshot", forbidden)
    monkeypatch.setattr(cm, "_convert", forbidden)
    monkeypatch.setattr(cm, "_write_envelope", forbidden)

    calibrated = []
    monkeypatch.setattr(
        cm,
        "_calibrate",
        lambda directory, artifact=None: calibrated.append((directory, artifact)),
    )

    assert cm.download_command() == 0
    assert (target / "model.bin").is_file()
    assert (target / cm.ENVELOPE_FILE).is_file()
    assert not (target / "stale.bin").exists()
    assert calibrated == [(target, cm.HOSTED_CT2_REPO)]
    assert cm.HOSTED_CT2_REPO in capsys.readouterr().out


def test_download_command_falls_back_when_the_hosted_artifact_is_unavailable(
    monkeypatch, tmp_path, capsys
):
    # The Hub has no usable pre-converted artifact (the state until the
    # maintainer uploads it, #481): the local conversion path runs
    # exactly as today, and the metadata records no hosted artifact.
    monkeypatch.setattr(cm, "mem_available_gb", lambda: 16.0)
    target = tmp_path / "model"
    monkeypatch.setattr(cm, "cleanup_model_dir", lambda: target)
    monkeypatch.setattr(cm, "_download_hosted_snapshot", lambda force: None)
    monkeypatch.setattr(cm, "_conversion_toolchain", lambda: None)
    source = tmp_path / "snapshot"
    monkeypatch.setattr(cm, "_download_snapshot", lambda force: source)

    converted = []

    def convert(src, dst):
        converted.append((src, dst))
        dst.mkdir(parents=True, exist_ok=True)

    monkeypatch.setattr(cm, "_convert", convert)
    monkeypatch.setattr(cm, "_write_envelope", lambda src, dst: None)
    calibrated = []
    monkeypatch.setattr(
        cm,
        "_calibrate",
        lambda directory, artifact=None: calibrated.append(artifact),
    )

    assert cm.download_command() == 0
    assert converted == [(source, target)]
    assert calibrated == [None]


def test_download_command_rejects_a_hosted_envelope_that_disagrees(
    monkeypatch, tmp_path, capsys
):
    # The artifact is there but its envelope does not carry the pinned
    # system prompt: an upload defect — fail loudly (4), never reconvert
    # over it, and never touch an existing model directory.
    monkeypatch.setattr(cm, "mem_available_gb", lambda: 16.0)
    hosted = _hosted_artifact(tmp_path / "hosted-cache", system="A DIFFERENT PROMPT")
    target = tmp_path / "model"
    target.mkdir()
    (target / "keep.bin").write_text("existing model", encoding="utf-8")
    monkeypatch.setattr(cm, "cleanup_model_dir", lambda: target)
    monkeypatch.setattr(cm, "_download_hosted_snapshot", lambda force: hosted)
    monkeypatch.setattr(
        cm,
        "_calibrate",
        lambda directory, artifact=None: pytest.fail("must not calibrate"),
    )

    assert cm.download_command() == 4
    assert (target / "keep.bin").is_file()  # untouched: the defect is the artifact's
    # The failure is named honestly — the artifact's envelope, not a vague
    # validation message.
    err = capsys.readouterr().err
    assert "envelope" in err and cm.HOSTED_CT2_REPO in err


def test_hosted_snapshot_fetch_is_private_and_pinned(monkeypatch, tmp_path):
    # The hosted fetch honours the same contract as the source fetch:
    # telemetry off, no Hub token, only the artifact's files.
    import contextlib

    import huggingface_hub
    from type_as_you_speak import model_cache, privacy

    captured = {}

    def fake_snapshot(repo, **kwargs):
        captured["repo"] = repo
        captured.update(kwargs)
        return str(_hosted_artifact(tmp_path / "snap"))

    monkeypatch.setattr(huggingface_hub, "snapshot_download", fake_snapshot)
    monkeypatch.setattr(model_cache, "cache_root", lambda: tmp_path / "cache")
    monkeypatch.setattr(
        model_cache, "download_progress", lambda *a, **k: contextlib.nullcontext()
    )
    monkeypatch.setattr(privacy, "disable_inference_telemetry", lambda: None)

    directory = cm._download_hosted_snapshot(False)
    assert directory is not None and (Path(directory) / "model.bin").is_file()
    assert captured["repo"] == cm.HOSTED_CT2_REPO
    assert captured["token"] is False
    assert captured["allow_patterns"] == cm.HOSTED_CT2_FILES
    assert captured["force_download"] is False


def _hosted_absent_error():
    import httpx2
    from huggingface_hub import errors as hf_errors

    return hf_errors.RepositoryNotFoundError(
        "stub",
        response=httpx2.Response(
            404, request=httpx2.Request("GET", "https://huggingface.co/api/models/stub")
        ),
    )


@pytest.mark.parametrize(
    "failure",
    [
        pytest.param(_hosted_absent_error, id="repo-not-found"),
        pytest.param(lambda: ConnectionError("no network"), id="offline"),
    ],
)
def test_hosted_snapshot_falls_back_on_fetch_failure(
    monkeypatch, tmp_path, capsys, failure
):
    # Any infrastructure failure of the hosted fetch (the Hub answering
    # no, the network failing) falls back: the local path keeps today's
    # behaviour and error mapping for every machine state.
    import contextlib

    import huggingface_hub
    from type_as_you_speak import model_cache, privacy

    def failing_snapshot(repo, **kwargs):
        raise failure()

    monkeypatch.setattr(huggingface_hub, "snapshot_download", failing_snapshot)
    monkeypatch.setattr(model_cache, "cache_root", lambda: tmp_path / "cache")
    monkeypatch.setattr(
        model_cache, "download_progress", lambda *a, **k: contextlib.nullcontext()
    )
    monkeypatch.setattr(privacy, "disable_inference_telemetry", lambda: None)

    assert cm._download_hosted_snapshot(False) is None
    out = capsys.readouterr().out
    assert cm.HOSTED_CT2_REPO in out
    assert "locally" in out


def test_hosted_snapshot_falls_back_when_the_artifact_is_incomplete(
    monkeypatch, tmp_path, capsys
):
    # The repo exists but is missing artifact files (a partial upload):
    # the fallback names what is missing and the local path takes over.
    import contextlib

    import huggingface_hub
    from type_as_you_speak import model_cache, privacy

    def partial_snapshot(repo, **kwargs):
        directory = tmp_path / "snap"
        directory.mkdir()
        (directory / "model.bin").write_bytes(b"\0fake-weights")
        return str(directory)

    monkeypatch.setattr(huggingface_hub, "snapshot_download", partial_snapshot)
    monkeypatch.setattr(model_cache, "cache_root", lambda: tmp_path / "cache")
    monkeypatch.setattr(
        model_cache, "download_progress", lambda *a, **k: contextlib.nullcontext()
    )
    monkeypatch.setattr(privacy, "disable_inference_telemetry", lambda: None)

    assert cm._download_hosted_snapshot(False) is None
    out = capsys.readouterr().out
    assert "tokenizer.json" in out
    assert "locally" in out


# ---- real load / envelope / calibration / toolchain paths (#578) --------------
# The functions under test run for real against fake ctranslate2 /
# tokenizers / transformers modules in sys.modules. No model, no network,
# no torch: the fakes encode text as UTF-8 bytes so encode/decode round
# trip exactly, the way the real libraries do.


@pytest.fixture
def ct2_stack(monkeypatch):
    """Fake ctranslate2 + tokenizers modules; byte-id encoding."""
    import sys as _sys
    import types

    class FakeTokenizer:
        def __init__(self):
            self.from_file_calls = []

        @classmethod
        def from_file(cls, path):
            instance = cls()
            instance.path = path
            cls.last = instance
            return instance

        def encode(self, prompt):
            ids = list(prompt.encode("utf-8"))
            return SimpleNamespace(tokens=ids, ids=ids)

        def decode(self, ids, skip_special_tokens=True):
            return bytes(ids).decode("utf-8")

    class FakeGenerator:
        replies = []

        def __init__(self, directory, device=None, inter_threads=None):
            self.directory = directory
            self.device = device
            self.inter_threads = inter_threads
            FakeGenerator.instances.append(self)

        def generate_batch(self, batch, **kwargs):
            text = FakeGenerator.replies.pop(0)
            return [SimpleNamespace(sequences_ids=[list(text.encode("utf-8"))])]

    FakeGenerator.instances = []
    tokenizers = types.ModuleType("tokenizers")
    tokenizers.Tokenizer = FakeTokenizer
    ctranslate2 = types.ModuleType("ctranslate2")
    ctranslate2.Generator = FakeGenerator
    monkeypatch.setitem(_sys.modules, "tokenizers", tokenizers)
    monkeypatch.setitem(_sys.modules, "ctranslate2", ctranslate2)
    return SimpleNamespace(tokenizer=FakeTokenizer, generator=FakeGenerator)


@pytest.fixture
def fresh_runtime_cache(monkeypatch):
    monkeypatch.setattr(cm, "_RUNTIME_CACHE", {})
    return cm._RUNTIME_CACHE


def test_load_runtime_loads_once_and_caches(ct2_stack, fresh_runtime_cache, tmp_path):
    (tmp_path / "tokenizer.json").write_text("{}", encoding="utf-8")
    first = cm._load_runtime(tmp_path)
    second = cm._load_runtime(tmp_path)
    assert first[0] is second[0] and first[1] is second[1]
    assert len(ct2_stack.generator.instances) == 1
    assert ct2_stack.generator.instances[0].device == "cpu"
    assert ct2_stack.generator.instances[0].inter_threads == 1
    assert isinstance(first[0], ct2_stack.tokenizer)
    assert isinstance(first[1], ct2_stack.generator)


def test_load_runtime_caches_per_directory(ct2_stack, fresh_runtime_cache, tmp_path):
    other = tmp_path / "other"
    other.mkdir()
    for directory in (tmp_path, other):
        (directory / "tokenizer.json").write_text("{}", encoding="utf-8")
    assert cm._load_runtime(tmp_path) is not cm._load_runtime(other)
    assert len(ct2_stack.generator.instances) == 2


@pytest.fixture
def transformers_stack(monkeypatch, ct2_stack):
    """Fake transformers AutoTokenizer whose encode matches the plain
    tokenizers fake (byte ids), plus a chat-template renderer."""
    import sys as _sys
    import types

    class FakeHFTokenizer:
        @classmethod
        def from_pretrained(cls, path, local_files_only=True):
            assert local_files_only is True
            return cls()

        def apply_chat_template(
            self, messages, tokenize=False, add_generation_prompt=True
        ):
            assert tokenize is False
            return (
                "<sys>"
                + messages[0]["content"]
                + "<user>"
                + messages[1]["content"]
                + "<gen>"
            )

        def encode(self, prompt, add_special_tokens=True):
            return list(prompt.encode("utf-8"))

    transformers = types.ModuleType("transformers")
    transformers.AutoTokenizer = FakeHFTokenizer
    monkeypatch.setitem(_sys.modules, "transformers", transformers)
    return transformers


def _envelope_dirs(tmp_path):
    source = tmp_path / "source"
    target = tmp_path / "target"
    source.mkdir()
    target.mkdir()
    (target / "tokenizer.json").write_text("{}", encoding="utf-8")
    return source, target


def test_write_envelope_renders_and_proves_equivalence(
    monkeypatch, transformers_stack, ct2_stack, tmp_path
):
    monkeypatch.setenv("USE_HUB_KERNELS", "NO")
    source, target = _envelope_dirs(tmp_path)
    cm._write_envelope(source, target)
    data = json.loads((target / cm.ENVELOPE_FILE).read_text(encoding="utf-8"))
    assert data["system"] == cm.SYSTEM_PROMPT
    assert data["prefix"].endswith("<user>")
    assert data["suffix"] == "<gen>"


def test_write_envelope_refuses_a_tokenizer_mismatch(
    monkeypatch, transformers_stack, tmp_path
):
    # The plain tokenizer disagreeing with the rendered template must
    # fail validation before anything is written.
    import sys as _sys

    monkeypatch.setenv("USE_HUB_KERNELS", "NO")
    source, target = _envelope_dirs(tmp_path)

    class DriftedTokenizer:
        @classmethod
        def from_file(cls, path):
            return cls()

        def encode(self, prompt):
            return SimpleNamespace(ids=list(prompt.encode("utf-8")) + [999])

    from type_as_you_speak.model_cache import ModelValidationError

    drifted = _sys.modules["tokenizers"]
    monkeypatch.setattr(drifted, "Tokenizer", DriftedTokenizer)
    with pytest.raises(ModelValidationError):
        cm._write_envelope(source, target)
    assert not (target / cm.ENVELOPE_FILE).exists()


def _calibration_dir(tmp_path):
    (tmp_path / cm.ENVELOPE_FILE).write_text(
        json.dumps({"prefix": "P", "suffix": "S"}), encoding="utf-8"
    )
    (tmp_path / "tokenizer.json").write_text("{}", encoding="utf-8")
    return tmp_path


def test_calibrate_writes_metadata_on_a_valid_generation(
    ct2_stack, fresh_runtime_cache, tmp_path, capsys
):
    _calibration_dir(tmp_path)
    ct2_stack.generator.replies.append(cm.CALIBRATION_PROBE)
    cm._calibrate(tmp_path, artifact="hosted")
    metadata = json.loads((tmp_path / cm.METADATA_FILE).read_text(encoding="utf-8"))
    assert metadata["repo"] == cm.MODEL_REPO
    assert metadata["quantization"] == cm.QUANTIZATION
    assert metadata["artifact"] == "hosted"
    assert metadata["calibrated_at"]
    assert "Cleanup model ready" in capsys.readouterr().out


def test_calibrate_rejects_an_invalid_generation(
    ct2_stack, fresh_runtime_cache, tmp_path
):
    from type_as_you_speak.model_cache import ModelValidationError

    _calibration_dir(tmp_path)
    ct2_stack.generator.replies.append("two words")
    with pytest.raises(ModelValidationError):
        cm._calibrate(tmp_path)
    assert not (tmp_path / cm.METADATA_FILE).exists()


def test_conversion_toolchain_uses_the_native_tools_dir(monkeypatch, tmp_path):
    from type_as_you_speak import model_cache

    tools = tmp_path / "tools"
    for name in ("torch", "transformers"):
        package = tools / name
        package.mkdir(parents=True)
        (package / "__init__.py").write_text("", encoding="utf-8")
    monkeypatch.setattr(model_cache, "native_tools_dir", lambda: tools)
    monkeypatch.setattr("sys.path", [str(tmp_path / "bin")])
    cm._conversion_toolchain()
    import sys

    assert str(tools) in sys.path


def test_conversion_toolchain_refuses_a_native_dir_missing_a_package(
    monkeypatch, tmp_path
):
    from type_as_you_speak import model_cache

    tools = tmp_path / "tools"
    package = tools / "torch"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("", encoding="utf-8")
    monkeypatch.setattr(model_cache, "native_tools_dir", lambda: tools)
    with pytest.raises(model_cache.ModelToolsError):
        cm._conversion_toolchain()


def test_conversion_toolchain_falls_back_to_the_active_environment(monkeypatch):
    import importlib.util

    from type_as_you_speak import model_cache

    monkeypatch.setattr(model_cache, "native_tools_dir", lambda: None)
    monkeypatch.setattr(
        importlib.util, "find_spec", lambda name: SimpleNamespace(name=name)
    )
    cm._conversion_toolchain()  # no raise: both chain packages found


def test_conversion_toolchain_refuses_a_missing_chain(monkeypatch):
    import importlib.util

    from type_as_you_speak import model_cache

    monkeypatch.setattr(model_cache, "native_tools_dir", lambda: None)
    monkeypatch.setattr(importlib.util, "find_spec", lambda name: None)
    with pytest.raises(model_cache.ModelToolsError):
        cm._conversion_toolchain()


def test_conversion_toolchain_tolerates_a_broken_find_spec(monkeypatch):
    import importlib.util

    from type_as_you_speak import model_cache

    def boom(name):
        raise ImportError(name)

    monkeypatch.setattr(model_cache, "native_tools_dir", lambda: None)
    monkeypatch.setattr(importlib.util, "find_spec", boom)
    with pytest.raises(model_cache.ModelToolsError):
        cm._conversion_toolchain()


def test_download_snapshot_fetches_with_the_shared_settings(monkeypatch, tmp_path):
    import contextlib
    import sys as _sys

    import huggingface_hub
    from type_as_you_speak import model_cache, privacy

    calls = {}

    def fake_snapshot(repo, **kwargs):
        calls.update(repo=repo, **kwargs)
        return str(tmp_path / "snap")

    monkeypatch.setattr(huggingface_hub, "snapshot_download", fake_snapshot)
    monkeypatch.setattr(model_cache, "cache_root", lambda: tmp_path / "cache")
    monkeypatch.setattr(
        model_cache, "download_progress", lambda *a, **k: contextlib.nullcontext()
    )
    monkeypatch.setattr(privacy, "disable_inference_telemetry", lambda: None)

    assert cm._download_snapshot(True) == tmp_path / "snap"
    assert calls["repo"] == cm.MODEL_REPO
    assert calls["cache_dir"] == str(tmp_path / "cache")
    assert calls["allow_patterns"] == cm.DOWNLOAD_FILES
    assert calls["force_download"] is True
    assert calls["token"] is False
    assert _sys.modules["huggingface_hub"] is huggingface_hub


# ---- the CLI surface ----------------------------------------------------------


def test_cleanup_download_help_states_the_disabled_pass():
    """#875: the --cleanup download help promised "enable it with
    cleanup_model in the config", but the session ignores the key while the
    pass is disabled (#490 descope — session.py logs it on every such
    session). The help must state the disabled state, not the promise."""
    import argparse

    from type_as_you_speak import cli

    parser = cli.build_parser()
    download = next(
        action.choices["download"]
        for action in parser._actions
        if isinstance(action, argparse._SubParsersAction)
        and "download" in action.choices
    )
    cleanup_action = next(
        a for a in download._actions if "--cleanup" in a.option_strings
    )
    assert "enable it with" not in cleanup_action.help
    assert "currently disabled" in cleanup_action.help
