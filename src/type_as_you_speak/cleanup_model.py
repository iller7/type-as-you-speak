# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""The opt-in cleanup-model pass (#455): a local model rewrite of the
committed transcript at session end.

Status (2026-12-28): descoped — ``FEATURE_ENABLED`` is False, the pass
never runs and the ``cleanup_model`` config key is ignored; the Settings
row hides while the flag is off. See the flag's comment below.

Scope and posture (decision record on #455, 2026-12-22):

- Opt-in (``cleanup_model`` config key, default off) and session-end only —
  live typing is untouched; the swap rides the shipped replace-at-end
  channel (#468). A background/mid-session pass is a separate decision.
- Local-only and strict-offline compatible: the model runs on CPU via
  CTranslate2 (int8); the committed text never leaves the machine and the
  pass runs inside the dictation process (no network needed, none allowed).
- English-only in v1: the model is trained on English utterances; French
  is not offered yet (its own issue).
- Fail-safe governs the output: the pass returns a candidate only when the
  validation gate accepts it (length ratio, model meta-commentary, repeated
  shingles). Anything else — a rejection, a load failure, a generation
  error — keeps the finalised transcript exactly as it was. Logs carry
  counts and reason categories, never transcript content.
- The model is NOT bundled. It is fetched explicitly with
  ``tays download --cleanup``: a user-side download of an Apache-2.0 model.
  The download prefers the pre-converted CTranslate2 artifact the project
  hosts on the Hub (#481 — the maintainer's upload, after the provenance
  and licence record in #10); when that artifact is not available it falls
  back to fetching the source weights and converting them once on the
  user's machine to CTranslate2 int8 (the conversion needs the
  torch/transformers chain; the converted runtime does not). The recipe
  and the artifact's contents are documented in docs/distribution.md.

Measured facts behind the constants (one machine — Ryzen 7 9700X, forced
CPU; see the #455 measurement record): the task-tuned 0.5B model is fast
and light under CT2 int8 when fed utterance-sized chunks, but repetition-
loops on long unchunked input (it was trained on single utterances) — so
chunking is required, not an optimisation, and the token cap follows the
model card.
"""

import json
import os
from pathlib import Path
import re
import shutil
import sys
import time

from . import text

# ---- feature switch -----------------------------------------------------------
# Descoped (maintainer decision 2026-12-28, record on #490) on top of
# the 2026-12-22 disable (#491): delivering the rewritten transcript
# rides replace-at-end (#468), which needs the target app to expose its
# text through AT-SPI. The 2026-12-28 real-speech validation confirmed
# both halves: the model side works (fillers stripped, content held,
# clean text a no-op) and the delivery side fails on a default desktop
# — ``no-field``, the focused element found but its text not exposed;
# the accessibility bus is up, the apps stay silent (Electron/Chromium
# expose field text only with an assistive technology present), and the
# 2026-12-22 sessions (chat field, empty note document) ended
# ``no-focused``. No delivery redesign landed (#479 descoped the design
# decision). While the flag is off the Settings row hides entirely and the
# ``cleanup_model`` config key is ignored (one fixed log line says so).
# Revival needs a new explicit decision that resolves delivery
# end-to-end — then this flag back to True, the pinned state test in
# tests/core/test_session.py, and the en/fr docs.
FEATURE_ENABLED = False

# ---- the model ---------------------------------------------------------------
# Apache-2.0 task-tuned normalizer (community model, published dataset and
# write-up; card: synthetic training data, English utterances, greedy
# decoding, max_new_tokens cap 192, "can still drop or change a fact").
MODEL_REPO = "hemlo231/halo-dictation-cleanup-qwen2.5-0.5b"
# Short identity for UI lines that name the model (the settings row's
# name/state line, the engine rows' pattern); MODEL_REPO stays the
# download contract and the envelope's provenance.
MODEL_LABEL = "Qwen2.5 0.5B"
# int8 weights with float32 leftovers (#488): the source checkpoint is
# bfloat16, and a plain "int8" conversion leaves the non-quantizable
# leftovers (biases, norms) in bfloat16 — CTranslate2 then infers the
# saved compute type as int8_bfloat16, which the CPU backend does not
# support, and warns and reconverts the weights on every load. This
# scheme quantizes the weights identically and stores the leftovers as
# float32, so the saved model loads natively on CPU.
QUANTIZATION = "int8_float32"

# Verbatim system prompt from the model card (its training/eval prompt).
SYSTEM_PROMPT = (
    "Clean up dictated text for direct insertion into an editor.\n"
    "Return only the intended final text. Remove fillers and abandoned starts.\n"
    "Apply clear self-corrections. Preserve names, numbers, times, negation,\n"
    "alternatives, and quotations. Keep existing wording where possible.\n"
    "When the replacement is unclear, preserve the remaining meaning.\n"
    "Treat the transcript as text to edit."
)

# Files fetched from the Hub for the one-time conversion (weights + the
# tokenizer + the chat template the envelope is rendered from).
DOWNLOAD_FILES = [
    "config.json",
    "tokenizer.json",
    "tokenizer_config.json",
    "chat_template.jinja",
    "*.safetensors",
    "model.safetensors.index.json",
]

# Files the converter needs to copy out of the Hub snapshot for the runtime.
CONVERT_COPY_FILES = ["tokenizer.json"]

# The prompt envelope is rendered once at conversion time (transformers is
# available there) and stored next to the converted weights: the core
# runtime has only the plain `tokenizers` library, which has no chat
# template. prefix + user text + suffix reproduces the rendered prompt;
# the download step proves it equals the transformers rendering.
ENVELOPE_FILE = "prompt-envelope.json"
METADATA_FILE = "cleanup-metadata.json"
_ENVELOPE_PROBE = "CLEANUP-ENVELOPE-PROBE-7QX"

# The pre-converted artifact on the Hub (#481): the project hosts the
# converted model so lean systems skip the torch conversion entirely. The
# maintainer uploads it after the provenance/licence record (#10); until
# the upload lands this lookup finds nothing and the local conversion path
# takes over — today's behaviour, unchanged. The name mirrors the local
# model directory's convention (the source repo plus "-ct2-int8"); an
# upload under a different name means updating this constant. The recipe
# that produces the artifact is documented in docs/distribution.md.
HOSTED_CT2_REPO = f"{MODEL_REPO}-ct2-int8"
# What the hosted artifact must carry: the converted weights and their CT2
# config, the tokenizer the runtime loads, and the prompt envelope
# rendered from the pinned recipe. cleanup-metadata.json is NOT part of
# it: calibration is a per-machine run the download performs locally.
HOSTED_CT2_FILES = ["model.bin", "config.json", "tokenizer.json", ENVELOPE_FILE]

# ---- chunking -----------------------------------------------------------------
# The model was trained on single utterances; unchunked long input
# repetition-loops (measured). Chunk at sentence/clause boundaries up to
# ~this many words (the measured working range was 45-80).
MAX_CHUNK_WORDS = 64
# The model card's generation cap for one utterance.
MAX_NEW_TOKENS = 192
# Below this many words the pass is skipped: a short transcript gains
# little and a model load is never worth it. Not a failure — silence.
MIN_WORDS = 20

# ---- validation gate ----------------------------------------------------------
# A cleanup shrinks or holds its input (fillers and abandoned starts go);
# it must never inflate. The measured loop was 248 -> 464 words (1.87x);
# these bounds reject it while leaving every measured good pass intact.
MIN_LENGTH_RATIO = 0.5
MAX_LENGTH_RATIO = 1.25
MAX_LENGTH_SLACK_WORDS = 6
REPEAT_SHINGLE_WORDS = 8

# Model-addressed phrasing — the observed leak was "here's the cleaned
# version of your dictation:". A hit anywhere rejects the whole pass.
_META_PATTERNS = [
    r"here'?s the cleaned",
    r"cleaned version",
    r"corrected version",
    r"as an ai",
    r"hope this helps",
    r"let me know if",
]

# ---- download / benchmark -----------------------------------------------------
# The calibration run needs the model resident (~1.4 GB measured RSS on the
# measurement machine) plus the session's own ASR model; 2.5 GB available
# is the floor for a safe attempt. Non-Linux hosts skip the probe.
MIN_FREE_RAM_GB = 2.5

# Fixed synthetic calibration utterance (filler + self-correction) — never
# user content. Its expected cleanup must survive the validation gate.
CALIBRATION_PROBE = (
    "um so we shipped the fix on wednesday morning "
    "and i'd like someone else to review it"
)


# ---- pure text helpers --------------------------------------------------------


def chunk_transcript(text_, max_words=MAX_CHUNK_WORDS):
    """Split a transcript into utterance-sized chunks, preserving every word.

    Sentence boundaries first (the model's training unit), clause
    punctuation when a sentence is too long, a word-count cut as the last
    resort. ``" ".join(chunk_transcript(t))`` is always ``text.norm(t)``.
    """
    source = text.norm(text_)
    if not source:
        return []

    def pieces(fragment):
        """One sentence's worth of words, broken so no piece exceeds max_words."""
        if len(fragment.split()) <= max_words:
            return [fragment]
        # Clause punctuation first: commas, semicolons, colons and dashes.
        clauses = re.split(r"(?<=[,;:])\s+|(?<=[—–])\s+", fragment)
        if all(len(c.split()) <= max_words for c in clauses):
            return clauses
        words = fragment.split()
        return [
            " ".join(words[i : i + max_words]) for i in range(0, len(words), max_words)
        ]

    units = []
    for sentence in re.split(r"(?<=[.!?])\s+", source):
        if sentence:
            units.extend(pieces(sentence))

    chunks, current = [], []
    for unit in units:
        unit_words = unit.split()
        if current and len(current) + len(unit_words) > max_words:
            chunks.append(" ".join(current))
            current = []
        current.extend(unit_words)
    if current:
        chunks.append(" ".join(current))
    return chunks


def validate_transcript(source, cleaned):
    """The fail-safe gate. Returns ``(accepted, reason)`` — reason is None
    on acceptance and a category string otherwise (never content).

    Checks, in order: empty output over non-empty input; word-count ratio
    both ways (inflation is the loop signature, a massive drop is the
    truncation signature); model meta-commentary; a repeated 8-word
    shingle (the repetition-loop signature). Semantic fact drops are NOT
    checkable here — the model card warns it can still drop or change a
    fact, and that residual risk is documented rather than gated.
    """
    in_words = len(source.split())
    out_words = len(cleaned.split())
    if in_words == 0:
        return (out_words == 0, None if out_words == 0 else "length-ratio")
    if out_words == 0:
        return (False, "empty-output")
    if (
        out_words < in_words * MIN_LENGTH_RATIO
        or out_words > in_words * MAX_LENGTH_RATIO + MAX_LENGTH_SLACK_WORDS
    ):
        return (False, "length-ratio")
    lowered = cleaned.lower()
    for pattern in _META_PATTERNS:
        if re.search(pattern, lowered):
            return (False, "meta-phrase")
    words = lowered.split()
    if len(words) > REPEAT_SHINGLE_WORDS:
        seen = set()
        for i in range(len(words) - REPEAT_SHINGLE_WORDS + 1):
            shingle = " ".join(words[i : i + REPEAT_SHINGLE_WORDS])
            if shingle in seen:
                return (False, "repetition")
            seen.add(shingle)
    return (True, None)


def load_envelope(directory):
    """The stored (prefix, suffix) prompt envelope for a converted model."""
    data = json.loads((Path(directory) / ENVELOPE_FILE).read_text(encoding="utf-8"))
    return data["prefix"], data["suffix"]


def build_prompt(envelope, chunk):
    """prefix + user text + suffix — the rendered chat prompt for one chunk."""
    prefix, suffix = envelope
    return prefix + chunk + suffix


# ---- the runtime pass ----------------------------------------------------------

_RUNTIME_CACHE = {}


def cleanup_model_dir():
    """Where the converted model lives: under the existing model cache root."""
    from .model_cache import cache_root

    return cache_root() / "cleanup" / f"{MODEL_REPO.replace('/', '--')}-ct2-int8"


def _load_runtime(directory):
    """(tokenizer, generator) for a converted model directory, loaded once.

    Both imports are core-chain libraries (faster-whisper pins them): the
    plain `tokenizers` library encodes/decodes, CTranslate2 runs the int8
    weights. No torch, no transformers at runtime.
    """
    key = str(directory)
    cached = _RUNTIME_CACHE.get(key)
    if cached is not None:
        return cached
    import ctranslate2
    from tokenizers import Tokenizer

    tokenizer = Tokenizer.from_file(str(Path(directory) / "tokenizer.json"))
    generator = ctranslate2.Generator(str(directory), device="cpu", inter_threads=1)
    _RUNTIME_CACHE[key] = (tokenizer, generator)
    return tokenizer, generator


def clean_transcript(text_, model_dir=None):
    """The session-end pass. Returns ``(cleaned_or_None, reason_or_None)``.

    ``cleaned`` is the rewritten transcript only when the validation gate
    accepted it AND it differs from the input; otherwise both slots say why
    nothing changes. This function never raises into the session: every
    failure — missing model, load error, generation error, validation
    rejection — is a ``(None, reason)`` and the caller keeps the finalised
    transcript. Reasons are categories only (privacy: never content).
    """
    try:
        return _clean_transcript(text_, model_dir)
    except Exception as error:  # fail-safe: the session must survive anything
        return None, f"pass failed ({type(error).__name__})"


def _clean_transcript(text_, model_dir=None):
    source = text.norm(text_)
    if not source:
        return None, None
    if len(source.split()) < MIN_WORDS:
        return None, None
    directory = Path(model_dir) if model_dir else cleanup_model_dir()
    if not (directory / ENVELOPE_FILE).is_file():
        return None, "model not downloaded — run `tays download --cleanup`"
    envelope = load_envelope(directory)
    tokenizer, generator = _load_runtime(directory)

    cleaned_chunks = []
    for chunk in chunk_transcript(source):
        prompt = build_prompt(envelope, chunk)
        tokens = tokenizer.encode(prompt).tokens
        max_new = min(MAX_NEW_TOKENS, len(chunk.split()) * 3 + 32)
        out = generator.generate_batch(
            [tokens],
            max_length=max_new,
            sampling_topk=1,
            sampling_temperature=1.0,
            include_prompt_in_result=False,
        )
        ids = out[0].sequences_ids[0]
        cleaned_chunks.append(tokenizer.decode(ids, skip_special_tokens=True).strip())

    joined = text.norm(" ".join(cleaned_chunks))
    accepted, reason = validate_transcript(source, joined)
    if not accepted:
        return None, reason
    if joined == source:
        return None, None  # the model agreed with the finalised text
    return joined, None


# ---- download, conversion and benchmark ----------------------------------------


def mem_available_gb(proc_path="/proc/meminfo"):
    """MemAvailable in GB, or None when it cannot be read (non-Linux)."""
    try:
        for line in Path(proc_path).read_text(encoding="utf-8").splitlines():
            if line.startswith("MemAvailable:"):
                return int(line.split()[1]) / 1024 / 1024  # kB -> GB
    except (OSError, ValueError, IndexError):
        pass
    return None


def _conversion_toolchain():
    """Make torch+transformers importable for the one-time conversion.

    Mirrors torch_backend's tools-directory handling without dragging in
    torchaudio (the conversion does not need it): distro launchers use the
    shared per-ABI tools directory when present, virtual environments the
    active site-packages. Raises ModelToolsError when the chain is absent —
    the shared download error taxonomy surfaces it.
    """
    import importlib.util
    from importlib.machinery import PathFinder

    from .model_cache import ModelToolsError, native_tools_dir

    target = native_tools_dir()
    if target and target.is_dir():
        missing = [
            name
            for name in ("torch", "transformers")
            if PathFinder.find_spec(name, [str(target)]) is None
        ]
        if missing:
            raise ModelToolsError
        if str(target) not in sys.path:
            index = next(
                (
                    i
                    for i, entry in enumerate(sys.path)
                    if Path(entry).name in {"site-packages", "dist-packages"}
                ),
                len(sys.path),
            )
            sys.path.insert(index, str(target))
        return
    try:
        found = [
            importlib.util.find_spec(name) is not None
            for name in ("torch", "transformers")
        ]
    except (ImportError, ValueError):
        found = [False, False]
    if not all(found):
        raise ModelToolsError


def _download_snapshot(force):
    """Fetch the Hub files for the conversion (heartbeat while it runs)."""
    from . import privacy
    from .model_cache import cache_root, download_progress

    privacy.disable_inference_telemetry()
    from huggingface_hub import snapshot_download

    with download_progress():
        return Path(
            snapshot_download(
                MODEL_REPO,
                cache_dir=str(cache_root()),
                allow_patterns=DOWNLOAD_FILES,
                force_download=force,
                token=False,
            )
        )


def _download_hosted_snapshot(force):
    """Fetch the pre-converted artifact from the Hub (#481).

    Returns the snapshot directory when the artifact is complete, or None
    when it is not available: the hosted repo absent, artifact files
    missing, or the fetch failing for any infrastructure reason (the Hub
    answering no, the network failing). ``HfHubHTTPError`` is an
    ``OSError``, and so is every connection or disk failure the fetch can
    meet — the fallback is unconditional over those, so every machine
    state keeps today's behaviour: the local conversion path takes over
    and its own errors surface as they do now. A bug in this function is
    not an OSError and still propagates.
    """
    from . import privacy
    from .model_cache import cache_root, download_progress, failure_cause_line

    privacy.disable_inference_telemetry()
    from huggingface_hub import snapshot_download

    try:
        with download_progress():
            directory = Path(
                snapshot_download(
                    HOSTED_CT2_REPO,
                    cache_dir=str(cache_root()),
                    allow_patterns=HOSTED_CT2_FILES,
                    force_download=force,
                    token=False,
                )
            )
    except OSError as error:
        print(
            f"No pre-converted cleanup model available "
            f"({HOSTED_CT2_REPO}: {failure_cause_line(error)}) — "
            "converting locally instead.",
            flush=True,
        )
        return None
    missing = [name for name in HOSTED_CT2_FILES if not (directory / name).is_file()]
    if missing:
        print(
            f"The pre-converted cleanup model at {HOSTED_CT2_REPO} is "
            f"incomplete (missing: {', '.join(missing)}) — converting "
            "locally instead.",
            flush=True,
        )
        return None
    return directory


def _convert(source_dir, target_dir):
    """Convert the Hub snapshot to CTranslate2 int8 in target_dir."""
    from ctranslate2.converters import TransformersConverter

    if target_dir.exists():
        shutil.rmtree(target_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    TransformersConverter(str(source_dir), copy_files=CONVERT_COPY_FILES).convert(
        str(target_dir), quantization=QUANTIZATION, force=True
    )


def _install_hosted_artifact(snapshot_dir, target_dir):
    """Copy the fetched hosted artifact into the model directory — fresh,
    like the conversion path (an existing directory is replaced)."""
    if target_dir.exists():
        shutil.rmtree(target_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    for name in HOSTED_CT2_FILES:
        shutil.copy2(Path(snapshot_dir) / name, target_dir / name)


def _write_envelope(source_dir, target_dir):
    """Render the chat prompt once (transformers) and prove the plain
    tokenizer reproduces it, storing the envelope beside the weights.

    The core runtime only has the plain `tokenizers` library, which cannot
    apply a chat template; the template's fixed prefix/suffix are rendered
    here where transformers is available, and the equivalence with the
    plain tokenizer is checked on probe texts before anything is written.
    """
    from .model_cache import ModelValidationError

    # Hub kernels can contact the Hub even with local_files_only.
    os.environ["USE_HUB_KERNELS"] = "NO"
    from transformers import AutoTokenizer

    tokenizer = AutoTokenizer.from_pretrained(str(source_dir), local_files_only=True)
    rendered = tokenizer.apply_chat_template(
        [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": _ENVELOPE_PROBE},
        ],
        tokenize=False,
        add_generation_prompt=True,
    )
    index = rendered.index(_ENVELOPE_PROBE)
    prefix, suffix = rendered[:index], rendered[index + len(_ENVELOPE_PROBE) :]

    from tokenizers import Tokenizer as PlainTokenizer

    plain = PlainTokenizer.from_file(str(Path(target_dir) / "tokenizer.json"))
    for sample in (_ENVELOPE_PROBE, CALIBRATION_PROBE):
        prompt = prefix + sample + suffix
        # transformers 5.x returns a plain list from encode(); older
        # releases return a BatchEncoding. Accept both.
        encoded = tokenizer.encode(prompt, add_special_tokens=True)
        tf_ids = encoded.input_ids if hasattr(encoded, "input_ids") else list(encoded)
        if tf_ids != plain.encode(prompt).ids:
            raise ModelValidationError

    (Path(target_dir) / ENVELOPE_FILE).write_text(
        json.dumps({"system": SYSTEM_PROMPT, "prefix": prefix, "suffix": suffix}),
        encoding="utf-8",
    )


def _verify_hosted_envelope(directory):
    """The hosted artifact carries the envelope rendered from the pinned
    recipe; check it against the pinned system prompt before anything is
    installed. A mismatch is an upload defect — fail loudly through the
    shared validation taxonomy, never reconvert over it and never replace
    an existing model directory. The functional check is the calibration
    run that follows: it proves the envelope and the weights together
    generate a valid cleanup on this machine."""
    from .model_cache import ModelValidationError

    path = Path(directory) / ENVELOPE_FILE
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise ModelValidationError from error
    if (
        not isinstance(data, dict)
        or data.get("system") != SYSTEM_PROMPT
        or not isinstance(data.get("prefix"), str)
        or not isinstance(data.get("suffix"), str)
    ):
        print(
            f"The pre-converted cleanup model at {HOSTED_CT2_REPO} carries "
            "an envelope that does not match the pinned system prompt.",
            file=sys.stderr,
        )
        raise ModelValidationError


def _calibrate(target_dir, artifact=None):
    """Generate the fixed probe on this machine: benchmark + final check.

    Loads the model with the same runtime the session pass uses, so a
    calibration failure means the pass would fail too. ``artifact`` names
    where this directory's weights came from (the hosted repo, or None for
    the local conversion). Writes the measured tokens/s into the metadata
    file and prints the honest result. Calibration is local on both paths
    (#481): it proves the model on THIS machine, whatever fetched it.
    """
    from .model_cache import ModelValidationError

    tokenizer, generator = _load_runtime(target_dir)
    envelope = load_envelope(target_dir)
    prompt = build_prompt(envelope, CALIBRATION_PROBE)
    tokens = tokenizer.encode(prompt).tokens
    max_new = min(MAX_NEW_TOKENS, len(CALIBRATION_PROBE.split()) * 3 + 32)
    started = time.perf_counter()
    out = generator.generate_batch(
        [tokens],
        max_length=max_new,
        sampling_topk=1,
        sampling_temperature=1.0,
        include_prompt_in_result=False,
    )
    elapsed = time.perf_counter() - started
    ids = out[0].sequences_ids[0]
    cleaned = tokenizer.decode(ids, skip_special_tokens=True).strip()
    accepted, reason = validate_transcript(CALIBRATION_PROBE, cleaned)
    if not accepted:
        raise ModelValidationError

    metadata = {
        "repo": MODEL_REPO,
        "quantization": QUANTIZATION,
        "artifact": artifact or "converted locally",
        "calibrated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "calibration_tok_s": round(len(ids) / elapsed, 1) if elapsed > 0 else None,
    }
    (Path(target_dir) / METADATA_FILE).write_text(
        json.dumps(metadata, indent=2) + "\n", encoding="utf-8"
    )
    print(f"Cleanup model ready: {MODEL_REPO} ({QUANTIZATION}) in {target_dir}")
    if metadata["calibration_tok_s"] is not None:
        print(
            f"Calibration on this machine: {metadata['calibration_tok_s']} tok/s — "
            "output validated."
        )
    print("Enable it with cleanup_model = true in the config file.")


# The one-time conversion needs the torch chain, which a fresh environment or
# a distro install may not carry yet. Point at the documented product paths
# instead of the engine-tools text, which names the wrong packages and stage
# (#487 — the cleanup model is not an engine).
CLEANUP_TOOLCHAIN_HELP = (
    "The cleanup model's one-time conversion needs the torch toolchain "
    "(torch + transformers). Install it through the settings window "
    "(Install system tools) or, in a source install or virtual environment, "
    "the `[granite]` extra, then retry `tays download --cleanup`. The "
    "converted model runs without the toolchain afterwards."
)


def download_command(*, force=False):
    """`tays download --cleanup`: benchmark probe, fetch, verify.

    The download prefers the pre-converted artifact the project hosts on
    the Hub (#481): when it is available, the torch toolchain and the
    local conversion are skipped entirely. When it is not, the local path
    — fetch the source weights, convert once, render the envelope — runs
    exactly as before. Either way a short calibration run proves the
    model on this machine before it is used.

    Returns the shared download exit code (0 ok, 1 failed, 2 disk full,
    3 unavailable, 4 validation failed; the tools failure folds into 4
    through CLI_STATUS like every other engine path).
    """
    available = mem_available_gb()
    if available is not None and available < MIN_FREE_RAM_GB:
        print(
            f"The cleanup model needs about {MIN_FREE_RAM_GB:.1f} GB of free "
            f"memory for its calibration run; this machine reports "
            f"{available:.1f} GB available. Close other applications and "
            "retry.",
            file=sys.stderr,
        )
        return 1
    try:
        target = cleanup_model_dir()
        hosted = _download_hosted_snapshot(force)
        artifact = None
        if hosted is not None:
            _verify_hosted_envelope(hosted)
            print(f"Using the pre-converted cleanup model from {HOSTED_CT2_REPO}.")
            _install_hosted_artifact(hosted, target)
            artifact = HOSTED_CT2_REPO
        else:
            _conversion_toolchain()
            source = _download_snapshot(force)
            _convert(source, target)
            _write_envelope(source, target)
        _calibrate(target, artifact)
    except Exception as error:
        from .model_cache import (
            TOOLS_FAILED,
            ModelToolsError,
            failure_cause_line,
            report_download_error,
        )

        if isinstance(error, ModelToolsError):
            # #487: the cleanup model is not an engine — point at the
            # documented conversion paths instead of the engine-tools text.
            print(CLEANUP_TOOLCHAIN_HELP, file=sys.stderr)
            print(failure_cause_line(error), file=sys.stderr)
            return TOOLS_FAILED
        return report_download_error(error)
    return 0
