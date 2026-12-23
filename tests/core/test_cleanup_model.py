# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""The #455 cleanup-model pass: chunking, the validation gate, the fail-safe
and the download plumbing.

Hermetic — no model, no network, no torch. The runtime path runs against a
fake tokenizer/generator pair; the rejection fixtures are the failure
signatures the #455 measurements actually produced (the 248 -> 464-word
repetition loop, early-EOS truncation, the meta-commentary leak)."""

import json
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
