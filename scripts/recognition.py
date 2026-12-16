# SPDX-License-Identifier: AGPL-3.0-only
"""Shared integrity, backend and accuracy checks for public recognition tests."""

from collections import deque
import hashlib
import json
from pathlib import Path
import re
import unicodedata


FIXTURES = Path(__file__).resolve().parents[1] / "tests/fixtures/audio"

# The named Whisper models the preparation and benchmark tooling can select,
# mapped to the manifest entry that pins their files. tiny.en stays the CI
# default; small.en is the shipped app default, opt-in (#383).
WHISPER_MODELS = {"tiny.en": "model", "small.en": "model_small"}


def manifest():
    return json.loads((FIXTURES / "manifest.json").read_text())


def file_checksum(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def verify_files(directory, hashes):
    for name, expected in hashes.items():
        path = Path(directory) / name
        if not path.is_file():
            raise ValueError(f"missing recognition asset: {name}")
        if file_checksum(path) != expected:
            raise ValueError(f"recognition asset checksum differs: {name}")


def normalized(text):
    text = unicodedata.normalize("NFKC", text).casefold().replace("’", "'")
    return re.findall(r"\w+(?:'\w+)*", text)


def _edit_rows(reference, hypothesis):
    previous = list(range(len(hypothesis) + 1))
    yield previous
    for i, expected in enumerate(reference, 1):
        current = [i]
        for j, actual in enumerate(hypothesis, 1):
            current.append(
                min(
                    current[-1] + 1,
                    previous[j] + 1,
                    previous[j - 1] + (expected != actual),
                )
            )
        previous = current
        yield current


def edit_distance(reference, hypothesis):
    # Keep character error rate linear in space. Only word alignment needs the full matrix.
    return deque(_edit_rows(reference, hypothesis), maxlen=1)[0][-1]


def word_edits(reference, hypothesis):
    """Count deletions, insertions and inserted words repeating a neighbouring span."""
    words, result = normalized(reference), normalized(hypothesis)
    cost = list(_edit_rows(words, result))
    i, j = len(words), len(result)
    dropped = 0
    inserted = set()
    while i or j:
        if (
            i
            and j
            and cost[i][j] == cost[i - 1][j - 1] + (words[i - 1] != result[j - 1])
        ):
            i -= 1
            j -= 1
        elif i and cost[i][j] == cost[i - 1][j] + 1:
            dropped += 1
            i -= 1
        else:
            j -= 1
            inserted.add(j)

    # Count each inserted token once, including multiple copies of a word or phrase.
    repeated = set()
    for start in inserted:
        for end in range(start + 1, len(result) + 1):
            if end - 1 not in inserted:
                break
            width = end - start
            extra = result[start:end]
            if extra == result[end : end + width] or (
                start >= width and extra == result[start - width : start]
            ):
                repeated.update(range(start, end))
    return dropped, len(inserted), len(repeated)


def error_rates(reference, hypothesis):
    words = normalized(reference)
    if not words:
        raise ValueError("A nonempty reference is required; check silence separately")
    result = normalized(hypothesis)
    characters = " ".join(words)
    return (
        edit_distance(words, result) / len(words),
        edit_distance(characters, " ".join(result)) / len(characters),
    )


def colored_noise(n, std=0.002, seed=0, sample_rate=16000):
    """Deterministic 1/f ("pink-ish") noise profile: the rFFT of seeded
    Gaussian noise with a 1/sqrt(f) spectral tilt, normalized to `std`.
    Same energy as the gaussian-seeded profile, non-white spectrum — the
    realistic-noise case in the recognition suite."""
    import numpy as np

    rng = np.random.default_rng(seed)
    white = rng.standard_normal(n)
    spectrum = np.fft.rfft(white)
    freqs = np.fft.rfftfreq(n, 1.0 / sample_rate)
    freqs[0] = 1.0
    out = np.fft.irfft(spectrum / np.sqrt(freqs), n)
    return (out / np.std(out) * std).astype(np.float32)


def verified_backend(model, requested_device):
    device = model.model.device
    compute_type = model.model.compute_type
    expected = {"cpu": {"int8", "int8_float32"}, "cuda": {"float16"}}
    if device != requested_device or compute_type not in expected[requested_device]:
        raise ValueError(
            f"Requested {requested_device} recognition but loaded "
            f"{device}/{compute_type}; hardware validation forbids fallback"
        )
    return {"device": device, "compute_type": compute_type}
