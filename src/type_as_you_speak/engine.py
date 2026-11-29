#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""Run a dictation session that types into the focused application.

Strict-offline enforcement and model preparation complete before microphone capture starts. The session retranscribes recent audio and commits stable words while retaining sentence context.

Set DICTATE_WAV=/path/to.wav to exercise the same chunk, VAD, flush and stop logic using a recording instead of a microphone.
"""
import ctypes
import tempfile
import numpy as np
import os
import re
import signal
import shutil
import site
import subprocess
import sys
import threading
import time
from pathlib import Path

# ---- configuration ----------------------------------------------------------
# All tunables live in config.py (defaults in config/default.toml), overridable by the user config file or DICTATE_* env vars. Loaded once at import so the rest of this file can keep reading plain module globals.
try:
    from . import config as _cfgmod
    from . import privacy as _privacy
    from . import offline as _offline
except ImportError:      # also allow running the file directly
    import config as _cfgmod
    import privacy as _privacy
    import offline as _offline

_privacy.configure_environment()

CFG = _cfgmod.load_config()

# What build_model() actually resolved (model, device) — written to live.json
# so `tays status --json` (GUI, applet) can report the EXACT runtime device.
RUNTIME: dict = {}


def _live_state_file() -> Path:
    xdg = os.environ.get("XDG_STATE_HOME", os.path.expanduser("~/.local/state"))
    return Path(xdg) / "type-as-you-speak" / "live.json"


def _write_live_state() -> None:
    import json

    temporary = None
    try:
        p = _live_state_file()
        p.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        p.parent.chmod(0o700)
        state = {**RUNTIME, "pid": os.getpid()}
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=p.parent, prefix=".live-", delete=False
        ) as stream:
            temporary = Path(stream.name)
            json.dump(state, stream)
        os.replace(temporary, p)
    except (OSError, TypeError, ValueError):
        pass
    finally:
        if temporary is not None:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass


def _clear_live_state() -> None:
    try:
        _live_state_file().unlink()
    except OSError:
        pass


def _detect_gpu_name() -> str | None:
    """Human-readable GPU name, if a driver exposes one (for logging)."""
    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"],
            capture_output=True, text=True, timeout=5).stdout.strip().splitlines()
        if out and out[0].strip():
            return out[0].strip()
    except Exception:
        pass
    return None


def _log(msg):
    print(f"[live] {msg}", file=sys.stderr, flush=True)


def load_tail_lines(inline_list, path):
    """Combine the inline `hallucination_tails` list with an optional file
    (one tail phrase per line; '#' comments and blank lines ignored).
    Entries are deduped case-insensitively (first occurrence wins). A
    missing/unreadable file warns and falls back to the inline list —
    never crashes a session. Same shape as load_hotwords for the tails."""
    entries = [str(t).strip() for t in (inline_list or []) if str(t).strip()]
    if path:
        p = os.path.expanduser(str(path))
        try:
            with open(p, encoding="utf-8") as f:
                for line in f:
                    e = line.split("#", 1)[0].strip()
                    if e:
                        entries.append(e)
        except OSError as e:
            _log(f"hallucination-tails file unreadable ({type(e).__name__}) — inline list only")
    seen, out = set(), []
    for e in entries:
        k = e.casefold()
        if k not in seen:
            seen.add(k)
            out.append(e)
    return out


def load_hotwords(inline, path):
    """Combine the inline `hotwords` string with an optional hotwords file
    (one word or phrase per line; '#' comments and blank lines ignored).
    Entries are deduped case-insensitively (first occurrence wins) and
    returned as one comma-separated string. A missing/unreadable file warns
    and falls back to the inline list — never crashes a session."""
    entries = [e.strip() for e in re.split(r"[,;]", inline or "") if e.strip()]
    if path:
        p = os.path.expanduser(str(path))
        try:
            with open(p, encoding="utf-8") as f:
                for line in f:
                    e = line.split("#", 1)[0].strip()
                    if e:
                        entries.append(e)
        except OSError as e:
            _log(f"hotwords file unreadable ({type(e).__name__}) — inline list only")
    seen, out = set(), []
    for e in entries:
        k = e.casefold()
        if k not in seen:
            seen.add(k)
            out.append(e)
    return ", ".join(out)

MODEL_NAME = CFG["model_name"]                  # any faster-whisper model
LANG = CFG["language"]
TYPE_MS = int(CFG["type_ms"])                   # ydotool ms per key
CHUNK_S = float(CFG["chunk_s"])                 # audio chunk size (loop pacing)
VAD_THRESHOLD = float(CFG["vad_threshold"])     # mean Silero prob that is speech
PREROLL_S = float(CFG["preroll_s"])             # pre-speech audio retained (onset margin)
TRANSCRIBE_EVERY_S = float(CFG["transcribe_every_s"])  # re-transcribe cadence
COMMIT_LAG_S = float(CFG["commit_lag_s"])       # words finalise with sentence context
SILENCE_COMMIT_S = float(CFG["silence_commit_s"])
PROVISIONAL_TYPED = bool(CFG.get("provisional_typed", True))  # live preview; the sentence settles at the pause
SILENCE_TIMEOUT_S = float(CFG["silence_timeout_s"])  # 0 = off (stay open until the key)
MIN_PENDING_S = float(CFG["min_pending_s"])
MAX_PENDING_S = float(CFG["max_pending_s"])
PROMPT_TAIL_WORDS = int(CFG["prompt_tail_words"])
MAX_SESSION_S = float(CFG["max_session_s"])     # safety cap only (10 min)
PREBUF_CAP_S = float(CFG["prebuf_cap_s"])
NO_REPEAT_NGRAM_SIZE = int(CFG["no_repeat_ngram_size"])
CONDITION_ON_PREVIOUS_TEXT = bool(CFG["condition_on_previous_text"])
HOTWORDS = load_hotwords(str(CFG["hotwords"]).strip(),
                         str(CFG.get("hotwords_file", "")).strip())
HOTWORD_ENTRIES = [e.strip() for e in HOTWORDS.split(",") if e.strip()]


def hotword_leak(text, min_distinct=3):
    """True if `text` contains at least `min_distinct` distinct hotwords —
    the signature of whisper re-emitting the hotword *prompt* as
    "transcription" (observed in the log: 'for the Linux, glue, productised,
    per-disk, for all the' stamped over 0.06 s of silence). Real dictation
    naming three-plus of your own hotwords in one breath is vanishingly
    unlikely, so a segment like that is dropped as a whole."""
    if len(HOTWORD_ENTRIES) < min_distinct:
        return False
    t = text.casefold()
    return sum(1 for h in HOTWORD_ENTRIES if h.casefold() in t) >= min_distinct

SR = 16000                                       # Whisper requires 16 kHz mono
CHUNK_SAMPLES = SR * CHUNK_S
CHUNK_BYTES = int(CHUNK_SAMPLES) * 4


class Preroll:
    """A ring of the most recent pre-speech audio, capped at cap_samples.

    Before the first VAD-positive chunk the old code dropped every chunk,
    so a soft sentence onset could be lost (#116). The ring keeps the last
    cap_samples of pre-speech audio; the first speech chunk seeds the
    pending buffer with it, and silence_bounds trims the leading silence
    before decode, so the retained margin costs nothing at decode time."""

    def __init__(self, cap_samples: int):
        self.cap = cap_samples
        self._buf: list = []
        self._size = 0

    def feed(self, chunk) -> None:
        self._buf.append(chunk)
        self._size += chunk.size
        while self._size > self.cap and self._buf:
            self._size -= self._buf.pop(0).size

    def pop(self) -> tuple[list, float]:
        """Return (chunks, oldest first; total seconds) and empty the ring."""
        out, total = self._buf, self._size
        self._buf = []
        self._size = 0
        return out, total / SR

# Whisper "end-of-speech" hallucinations: on trailing silence it emits a stock
# closing line (or re-emits your last phrase). These trailing phrases are
# stripped before typing (see clean_hallucinations). Edit in your config file.
WHISPER_HALLUCINATION_TAILS = load_tail_lines(
    list(CFG["hallucination_tails"]),
    str(CFG.get("hallucination_tails_file", "")).strip())
# -----------------------------------------------------------------------------


def norm(s):
    """Collapse any whitespace runs to single spaces."""
    return " ".join(s.split())


def render_delta(displayed, desired):
    """Keystrokes to rewrite what is on screen (`displayed`) into `desired`:
    (backspaces, suffix). The shared prefix is kept in place; everything
    after it is deleted and retyped — so a one-word fix costs a handful of
    keys, not a full re-type (issue #113)."""
    i, n = 0, min(len(displayed), len(desired))
    while i < n and displayed[i] == desired[i]:
        i += 1
    return len(displayed) - i, desired[i:]


def _wordkey(x):
    """Normalise a word for comparison: lowercase, keep [a-z0-9] and apostrophes."""
    return re.sub(r"[^a-z0-9']", "", x.lower())


def clean_hallucinations(text):
    """Strip Whisper hallucinations before typing:

    (0) repetition loops — under GPU contention the decode can lock onto a
        single token and emit it over and over ("Cl- Cl- Cl- Cl-", "you you
        you"). A run of the same word 2+ times (anywhere in the text) is
        dropped entirely: real dictation speech almost never says one word
        back-to-back twice.
    (1) stock "closing" phrases — Whisper inserts these *anywhere* it wants (it
        splices them mid-stream, not only at the end), so every contiguous
        occurrence is removed. Longest-first, so "i'll see you in the next
        video" wins over its suffix "see you in the next video" (no dangling
        word left behind).
    (2) a trailing exact "X X" repeat (the last K words duplicate the K before).

    Called at the single commit point, so it catches both the main transcribe
    pass and the tail-recovery re-transcribe.
    """
    words = norm(text).split()
    if not words:
        return ""

    # (0) drop repetition-loop runs: "cl cl cl" -> "", "option a still cl cl"
    #     -> "option a still". Whole run (incl. first copy) is dropped.
    kept, prev = [], None
    for w in words:
        k = _wordkey(w)
        if not k:                       # punctuation-only token: keep, no loop
            kept.append(w)
            continue
        if k == prev:
            if kept and _wordkey(kept[-1]) == k:
                del kept[-1]
            continue
        kept.append(w)
        prev = k
    words = kept

    # (1) remove stock hallucination phrases wherever they occur.
    tails = [[_wordkey(w) for w in p.split()] for p in WHISPER_HALLUCINATION_TAILS]
    tails.sort(key=len, reverse=True)
    changed = True
    while changed and words:
        changed = False
        keys = [_wordkey(w) for w in words]
        for t in tails:
            if not t or len(t) > len(keys):
                continue
            for i in range(len(keys) - len(t) + 1):
                if keys[i:i + len(t)] == t:
                    words = words[:i] + words[i + len(t):]
                    changed = True
                    break
            if changed:
                break

    # (2) dedup a trailing exact repeat: "X X" -> "X" (K words, K >= 2)
    n = len(words)
    if n:
        keys = [_wordkey(w) for w in words]
        for k in range(n // 2, 1, -1):
            if keys[-k:] == keys[-2 * k:-k]:
                words = words[:-k]
                break
    if not any(_wordkey(w) for w in words):
        return ""      # nothing but punctuation survived the stripping
    return " ".join(words)


def has_repetition_loop(words, min_run=3):
    """True if the same word occurs back-to-back `min_run` or more times —
    the signature of a degenerate beam-search decode ("Cl- Cl- Cl-").

    Two back-to-back is NOT enough to trip the CPU fallback: now that
    no_repeat_ngram_size blocks most loops at the source, a double occurrence
    is more often a Whisper segmentation stutter on a legit word (or a
    speaker stutter) than degeneration."""
    prev, run = None, 0
    for w in words:
        k = _wordkey(w)
        if not k:
            prev, run = None, 0
            continue
        run = run + 1 if k == prev else 1
        prev = k
        if run >= min_run:
            return True
    return False


def trim_fast_tail(words, min_span_s=0.10):
    """Drop a trailing run of words stamped faster than speech can go.

    Over trailing silence Whisper hallucinates a short closing word/phrase and
    stamps it implausibly fast — observed "All right." on 0.14 s (0.07 s/word)
    and a lone "you" on 0.08 s. Real speech can't sustain < ~0.1 s per word
    (even fast), so a trailing run that fast is a hallucination. Position-
    scoped to the tail: real words mid-sentence are never touched.
    """
    i = len(words)
    while i > 0 and (words[i - 1].end - words[i - 1].start) < min_span_s:
        i -= 1
    return words[:i]


def span_has_speech(vad, audio, start_s, end_s, min_prob=0.5):
    """VAD probability over one word's span of `audio` (word timestamps are
    relative to `audio`). Whisper can stamp a hallucinated word with plausible
    speed ("ships." on 0.18 s); if there is no speech energy in its span, it
    was invented over silence. A span too short to judge is kept."""
    s = max(0, int(start_s * SR))
    e = min(len(audio), int(end_s * SR))
    span = np.ascontiguousarray(audio[s:e], dtype=np.float32)
    if span.size < 512:          # too short to judge — keep the word
        return True
    rem = span.size % 512
    if rem:
        span = np.concatenate([span, np.zeros(512 - rem, dtype=np.float32)])
    return float(np.mean(vad(span))) >= min_prob


def guard_trailing(words, audio, vad):
    """Drop a trailing hallucination run from a decoded word list (timestamps
    relative to `audio`), shared by the main commit path and the tail
    recovery path:
    1) trim_fast_tail — stamped faster than speech can go;
    2) up to two words whose audio span has no VAD speech energy
       (invented over silence, e.g. "Hi." after a long pause).
    Returns the surviving words — possibly empty for a hallucination-only
    decode (the caller decides what to do with an empty result)."""
    words = trim_fast_tail(words)
    if len(words) > 1:
        dropped = 0
        while dropped < 2:
            w = words[-1]
            if span_has_speech(vad, audio, w.start, w.end):
                break
            words = words[:-1]
            dropped += 1
    return words


def speech_fraction(vad, audio):
    """Fraction of `audio` the VAD scores as speech (block prob >= 0.5).
    More robust than a mean when a region mixes real speech with silence:
    a silent tail scores ~0, a tail containing any real speech scores well
    above the recovery gate."""
    arr = np.ascontiguousarray(audio, dtype=np.float32)
    if arr.size < 512:
        return 0.0
    rem = arr.size % 512
    if rem:
        arr = np.concatenate([arr, np.zeros(512 - rem, dtype=np.float32)])
    probs = np.asarray(vad(arr), dtype=np.float64)
    return float(np.count_nonzero(probs >= 0.5) / probs.size)


# A tail is only worth re-decoding if at least this much of it is speech —
# re-decoding a silent tail is exactly how whisper hallucinates a closing
# word over the pause ("Hi." after "So be it." — observed in the log).
TAIL_SPEECH_FRACTION = 0.10

_stop = {"flag": False}


def _on_signal(signum, frame):
    _stop["flag"] = True


def _preload_nvidia():
    try:
        sp = site.getsitepackages()[0]
    except Exception:
        return
    for sub, name in (
        ("nvidia/cublas/lib", "libcublas.so.12"),
        ("nvidia/cuda_runtime/lib", "libcudart.so.12"),
        ("nvidia/cuda_nvrtc/lib", "libnvrtc.so.12"),
    ):
        p = os.path.join(sp, sub, name)
        if os.path.exists(p):
            try:
                ctypes.CDLL(p, mode=ctypes.RTLD_GLOBAL)
            except OSError:
                pass


def _load_model(name, **options):
    _privacy.disable_inference_telemetry()
    from faster_whisper import WhisperModel
    from huggingface_hub.errors import LocalEntryNotFoundError
    try:
        return WhisperModel(name, local_files_only=CFG.get("strict_offline", True), **options)
    except LocalEntryNotFoundError as error:
        raise RuntimeError("Model is not cached. Use the GUI Download button or `tays download` before strict offline dictation.") from error


def build_model():
    """Pick a model + device from config.

    device (config key `device` / DICTATE_DEVICE):
      auto  (default) — GPU if it can hold a model, else CPU.
                        (Ollama may be reserving most of the VRAM for its KV
                        cache, so a big model can fail and a smaller one fit.)
      cuda             — force the NVIDIA GPU; if nothing loads, fail clearly
                         rather than silently falling back to slow CPU.
      rocm             — force an AMD GPU. CTranslate2's ROCm build exposes
                         the GPU through the same "cuda" device string (HIP),
                         so this path is shared — the difference is the build:
                         standard pip wheels are CUDA/CPU only.
      cpu              — force CPU (int8); never touch the GPU.

    `model_name` is the primary choice. On the GPU we try it first, then fall
    back down the standard ladder if it doesn't fit in the current VRAM
    headroom. cpu_threads (config `cpu_threads` / DICTATE_CPU_THREADS) caps
    CTranslate2's CPU-side bookkeeping on every transcription round, which
    narrows the per-round CPU spike; the GPU does the actual ASR, so capping
    barely costs speed. On a CPU model the threads *are* the compute, so we
    leave that at the library default."""
    device = CFG["device"]
    name = CFG["model_name"]
    cpu_threads = int(CFG["cpu_threads"])

    if device == "cpu":
        m = _load_model(name, device="cpu", compute_type="int8")
        _log(f"model: {name} on cpu (int8) [device=cpu]")
        RUNTIME.update(model=name, device="cpu")
        return m

    # device in (auto, cuda, rocm): try the GPU, biggest model that fits first.
    # (A CTranslate2 ROCm build presents its AMD GPU as a "cuda" device via
    # HIP, so all GPU paths use the same device string.)
    gpu_label = device if device in ("cuda", "rocm") else "cuda"
    actual_gpu = _detect_gpu_name()
    ladder = [name] + [n for n in ("medium.en", "small.en", "base.en") if n != name]
    for cand in ladder:
        try:
            m = _load_model(cand, device="cuda", compute_type="float16",
                             cpu_threads=cpu_threads)
            _log(f"model: {cand} on {gpu_label} (cpu_threads={cpu_threads})"
                 + (f" [actual GPU: {actual_gpu}]" if actual_gpu else ""))
            RUNTIME.update(model=cand, device=gpu_label)
            return m
        except Exception as e:
            _log(f"{gpu_label} {cand} unavailable ({type(e).__name__})")

    # No GPU model loaded.
    if device == "cuda":
        raise RuntimeError(
            "device=cuda was requested but no CUDA model could load. Check the "
            "NVIDIA driver, and that faster-whisper is built with CUDA support "
            "(on a fresh install: `pip install -U faster-whisper`).")
    if device == "rocm":
        raise RuntimeError(
            "device=rocm was requested but no GPU model could load. AMD ROCm "
            "support needs CTranslate2's ROCm wheel — the standard pip wheel "
            "is CUDA/CPU only. See https://github.com/OpenNMT/CTranslate2/releases "
            "for the ROCm build (then reinstall faster-whisper against it).")
    m = _load_model(name, device="cpu", compute_type="int8")
    _log(f"model: {name} on cpu (int8)")
    RUNTIME.update(model=name, device="cpu")
    return m


def get_vad():
    _privacy.disable_inference_telemetry()
    from faster_whisper.vad import get_vad_model
    return get_vad_model()


class AudioReader:
    """Reads 16 kHz mono float32 audio in CHUNK_BYTES units, from the mic
    (ffmpeg) or from a wav file (DICTATE_WAV). A drainer thread keeps
    collecting while the model loads, so no early speech is lost."""

    def __init__(self):
        import numpy as np
        self._np = np
        self._buf = bytearray()
        self._lock = threading.Lock()
        self._closed = False
        self._src = os.environ.get("DICTATE_WAV", "")
        input_dev = os.environ.get("DICTATE_INPUT", "default")
        if self._src:
            self._proc = subprocess.Popen(
                ["ffmpeg", "-hide_banner", "-loglevel", "error", "-i", self._src,
                 "-ar", str(SR), "-ac", "1", "-f", "f32le", "-"],
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            self._fh = self._proc.stdout
        else:
            self._proc = subprocess.Popen(
                ["ffmpeg", "-hide_banner", "-loglevel", "error",
                 "-f", "pulse", "-i", input_dev,
                 "-ar", str(SR), "-ac", "1", "-f", "f32le", "-"],
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            # IMPORTANT: _drain() reads the raw fd (os.read), bypassing the
            # BufferedReader — that blocks read(n) until n full bytes arrive,
            # delivering audio in 1 s quanta and starving the session.
            self._fh = self._proc.stdout
        self._thread = threading.Thread(target=self._drain, daemon=True)
        self._thread.start()

    def _drain(self):
        cap = int(PREBUF_CAP_S * SR * 4)
        self._drain_exit = "running"
        fd = self._fh.fileno()
        while not self._closed:
            try:
                # os.read() on a pipe returns as soon as >=1 byte is
                # available. BufferedReader.read(n) would block until n full
                # bytes arrive, delivering audio in 1 s quanta.
                data = os.read(fd, 65536)
            except (OSError, ValueError) as e:
                self._drain_exit = f"read error: {e!r}"
                break
            if not data:
                self._drain_exit = "EOF"
                break
            with self._lock:
                self._buf.extend(data)
                if len(self._buf) > cap:
                    del self._buf[: len(self._buf) - cap]
        if self._proc is not None:
            rc = self._proc.poll()
            if rc is not None:
                self._drain_exit += f" ffmpeg_exit={rc}"
        self._eof = True

    def read_chunk(self, timeout_s=1.0):
        """Return up to CHUNK_BYTES of float32 audio, or None at end."""
        deadline = time.time() + timeout_s
        while True:
            with self._lock:
                ended = self._thread is not None and not self._thread.is_alive()
                if len(self._buf) >= CHUNK_BYTES or (ended and self._buf):
                    count = min(len(self._buf), CHUNK_BYTES)
                    if count % 4:
                        raise ValueError("Incomplete float32 audio frame at end of source")
                    data = bytes(self._buf[:count])
                    del self._buf[:count]
                else:
                    data = None
            if data is not None:
                return self._np.frombuffer(data, dtype=self._np.float32)
            # none in buffer yet
            with self._lock:
                empty = len(self._buf) == 0
            if empty and self._thread is not None and not self._thread.is_alive():
                return None  # source ended
            if time.time() > deadline:
                return None  # no audio arriving (mic dead?)
            time.sleep(0.01)

    def close(self):
        self._closed = True
        if self._proc is not None:
            try:
                self._proc.terminate()
                self._proc.wait(timeout=2)
            except Exception:
                self._proc.kill()


def _clipboard_args():
    """Command to place text on the system clipboard, chosen per desktop.

    Wayland -> `wl-copy` (wl-clipboard); X11 -> `xclip -selection clipboard`.
    If neither display env var is set (e.g. launched by a trimmed agent), pick
    whichever clipboard tool is actually installed."""
    if os.environ.get("WAYLAND_DISPLAY"):
        return ["wl-copy"]
    if os.environ.get("DISPLAY"):
        return ["xclip", "-selection", "clipboard"]
    if shutil.which("xclip"):
        return ["xclip", "-selection", "clipboard"]
    return ["wl-copy"]


def make_type():
    # DICTATE_DRY_RUN=1: run the whole pipeline (VAD, transcribe, commit,
    # hallucination filter) but log character counts instead of injecting
    # keystrokes — handy for testing without a display/mic or touching windows.
    dry = os.environ.get("DICTATE_DRY_RUN") == "1"
    if not dry:
        runtime = os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
        os.environ.setdefault("YDOTOOL_SOCKET", f"{runtime}/.ydotool_socket")

    def _run(args):
        if dry:
            _log(f"dry-run type: {len(args[-1])} chars")
            return True
        try:
            subprocess.run(args, timeout=30, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, check=True)
            return True
        except Exception as e:
            _log(f"ydotool failed: {type(e).__name__}")
            return False

    def _type(text, delay):
        # Collapse whitespace runs to single spaces — but PRESERVE a leading
        # space: commit() prepends one to separate this chunk from whatever
        # was already typed. (" ".join(text.split()) would strip it and glue
        # the chunks together — the 2026-11-22 "missing spaces" bug.)
        text = re.sub(r"\s+", " ", text).rstrip()
        core = text.lstrip()
        if not core or re.fullmatch(r"\(.*\)", core):
            return False
        if _run(["ydotool", "type", "--key-delay", str(delay),
                 "--key-hold", str(delay), text]):
            return True
        try:
            subprocess.run(_clipboard_args(), input=text.encode(), timeout=10, check=True)
            _log("copied to clipboard instead")
            return True
        except Exception as e2:
            _log(f"clipboard fallback failed: {type(e2).__name__}")
            return False

    def type_text(text):
        return _type(text, TYPE_MS)

    def type_space():
        _run(["ydotool", "type", "--key-delay", str(TYPE_MS),
              "--key-hold", str(TYPE_MS), " "])

    def rewrite(n_backspaces, text):
        """Settle burst (#113): erase n_backspaces chars then type `text`,
        both at the user's typing speed (type_ms) — the only correction
        moment, at the pause, when the app is idle and can keep up. The
        erase half has no clipboard fallback: if it can't be delivered we
        report failure and the caller switches the session to append-only
        (never a half-erased sentence)."""
        if n_backspaces > 0:
            if dry:
                _log(f"dry-run rewrite: erase {n_backspaces}")
            else:
                try:
                    subprocess.run(
                        ["ydotool", "key",
                         "--key-delay", str(TYPE_MS)] + ["8"] * n_backspaces,
                        timeout=30, stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL, check=True)
                except Exception as e:
                    _log(f"ydotool rewrite erase failed: {type(e).__name__}")
                    return False
        if text:
            if not _type(text, TYPE_MS):
                return False
        if dry and text:
            _log(f"dry-run rewrite: +{len(text)} chars")
        return True

    return type_text, type_space, rewrite


def unmute_out():
    """Session always leaves the output unmuted (bash also unmuting on manual
    stop — idempotent)."""
    try:
        subprocess.run(["pactl", "set-sink-mute", "@DEFAULT_SINK@", "0"],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       timeout=5)
    except Exception:
        pass


def notify_ready():
    from .cli import _notify

    _notify("Listening…", "Speak now — it types as you talk; press the key again to stop.")


def notify_done():
    try:
        subprocess.run(["notify-send", "-a", "type-as-you-speak",
                        "-i", "audio-microphone", "Dictation",
                        "Finished — output un-muted."],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       timeout=5)
    except Exception:
        pass


def main():
    if CFG.get("strict_offline", True):
        try:
            _offline.enforce()
        except RuntimeError as error:
            _log(str(error))
            return 2
    RUNTIME.update(state="preparing", strict_offline=bool(CFG.get("strict_offline", True)), network_guard=_offline.active())
    signal.signal(signal.SIGTERM, _on_signal)
    signal.signal(signal.SIGINT, _on_signal)

    t0 = time.time()
    prepared = None
    if CFG.get("strict_offline", True):
        try:
            _preload_nvidia()
            prepared = (build_model(), get_vad())
        except RuntimeError as error:
            _log(str(error))
            return 2
    if _stop["flag"]:
        return 3
    reader = AudioReader()
    _log(f"audio source: {os.environ.get('DICTATE_WAV', 'mic')}")
    exit_code = 3
    try:
        exit_code = run_session(reader, t0, prepared=prepared)
    finally:
        reader.close()
        unmute_out()
        _clear_live_state()
    return exit_code


def run_session(reader, t0, prepared=None):
    RUNTIME["state"] = "preparing"
    _write_live_state()

    if prepared is None:
        _preload_nvidia()
        model, vad = build_model(), get_vad()
    else:
        model, vad = prepared
    _write_live_state()   # status/GUI/applet can now report the exact device
    _log(f"engine pid={os.getpid()}")

    def warmup():
        try:
            import numpy as np
            model.transcribe(np.zeros(SR * 2, dtype=np.float32), language=LANG)
            # Warm the VAD model too: a cold first scoring on the first real
            # chunk is part of the onset-clip mechanism (#116).
            for _ in range(3):
                vad(np.zeros(SR, dtype=np.float32))
        except Exception:
            pass

    warmup()
    type_text, type_space, rewrite = make_type()

    # ---- streaming state ----------------------------------------------------
    # pending: audio heard but not yet committed; re-transcribed each round.
    # committed: everything typed so far; seeds the next transcription as
    # context so Whisper continues your sentence instead of restarting it.
    # typed_total: the exact text currently on screen (committed + the live
    # preview tail) — provisional typing rewrites this in place, so we must
    # know precisely what is already there to compute each delta (#113).
    pending = []
    pending_dur = 0.0
    preroll = Preroll(int(PREROLL_S * SR))   # pre-speech onset margin (#116)
    committed = ""
    typed_total = ""
    last_speech = None
    last_round_at = 0.0
    session_start = time.time()
    typed_any = False
    _cpu_fallback = [None]
    provisional_ok = [True]   # flips False if backspaces become unavailable
    prev_reading = [None]     # last round's word list — the commit gate's baseline

    def engage_cpu_fallback(reason):
        """Build the CPU fallback model once; every round after this uses it.
        Triggers: a GPU transcribe exception (OOM), or the GPU decode produced
        a repetition loop (it degenerates under VRAM/compute contention — e.g.
        Ollama serving on the same GPU). small.en int8: good quality, and the
        CPU isn't the scarce resource here."""
        if _cpu_fallback[0] is None:
            _cpu_fallback[0] = _load_model("small.en", device="cpu",
                                            compute_type="int8")
            RUNTIME.update(model="small.en", device="cpu")
            _write_live_state()
            _log(f"{reason} — cpu small.en for the rest of this session")

    def transcribe(audio, prompt):
        """GPU model first; if it OOMs mid-session (or was engaged as the
        fallback after unstable decodes), use the CPU model instead. Word
        timestamps let us commit at word granularity (only words older than
        the commit lag are finalised). no_repeat_ngram_size +
        condition_on_previous_text keep the decode from looping/re-emitting
        under GPU contention (config `no_repeat_ngram_size`,
        `condition_on_previous_text`)."""
        kwargs = dict(language=LANG, vad_filter=False, word_timestamps=True,
                      no_repeat_ngram_size=NO_REPEAT_NGRAM_SIZE,
                      condition_on_previous_text=CONDITION_ON_PREVIOUS_TEXT)
        if HOTWORDS:
            kwargs["hotwords"] = HOTWORDS
        if prompt:
            kwargs["initial_prompt"] = prompt

        def _decode(m):
            segments, info = m.transcribe(audio, **kwargs)
            # Inference runs when the segment generator is consumed.
            return list(segments), info

        if _cpu_fallback[0] is not None:
            return _decode(_cpu_fallback[0])
        try:
            return _decode(model)
        except Exception:
            engage_cpu_fallback("GPU transcribe failed")
            return _decode(_cpu_fallback[0])

    def speech_prob(chunk):
        arr = chunk
        rem = len(arr) % 512
        if rem:
            arr = np.concatenate([arr, np.zeros(512 - rem, dtype=np.float32)])
        probs = vad(arr)
        return float(np.mean(probs))

    def strip_echo(prompt_text, text):
        """Drop leading words of `text` that merely repeat the prompt tail.
        Whisper primed with context either re-emits the prompt or skips over
        it — either way the repeated words are already typed, so strip them
        (largest overlap wins; a full re-echo strips to empty)."""
        words = text.split()
        pw = [_wordkey(x) for x in prompt_text.split()]
        fw = [_wordkey(x) for x in words]
        if not pw or not fw:
            return text
        for k in range(min(len(pw), len(fw)), 0, -1):
            if fw[:k] == pw[-k:]:
                return " ".join(words[k:])
        return text

    def silence_bounds(audio, min_speech_s=0.5):
        """Sample range of the speech region (with small margins), or None if
        there is none (whisper hallucinates on pure silence)."""
        rem = len(audio) % 512
        arr = audio if not rem else np.concatenate(
            [audio, np.zeros(512 - rem, dtype=np.float32)])
        speech = np.where(np.asarray(vad(arr)) >= 0.5)[0]
        if len(speech) == 0:
            return None
        start = max(0, int(speech[0]) * 512 - 256)
        end = min(len(audio), int(speech[-1]) * 512 + 768)
        if end - start < SR * min_speech_s:
            return None
        return start, end

    def commit(text):
        """Type brand-new words after everything committed so far."""
        nonlocal committed, typed_any
        text = norm(text)
        if not text:
            return False
        lead = " " if committed else ""
        if type_text(lead + text):
            committed = norm(committed + lead + text)
            typed_any = True
            _log(f"typed (+{len(text)} chars)")
            return True
        return False

    def do_round(commit_lag, now, force_commit=False):
        """Transcribe the pending audio; commit only the part older than
        `commit_lag`. The tail stays pending and is re-transcribed next round
        with more context, so words finalise with the sentence, not with our
        cut — that is what keeps punctuation and word choice accurate.
        `force_commit` (max-pending guard, final round) takes the current
        best reading whole — progress over purity."""
        nonlocal pending, pending_dur, last_round_at, committed, typed_total, typed_any, prev_reading
        if not pending:
            return
        audio = np.concatenate(pending)
        b = silence_bounds(audio)
        if b is None:
            pending, pending_dur = [], 0.0
            return
        start, end = b
        segment = audio[start:end]
        dur = (end - start) / SR
        if dur < MIN_PENDING_S:
            return
        # Decode prompt: prime whisper with what is already ON SCREEN (the
        # committed part plus any live preview) so it continues the sentence
        # instead of re-emitting it.
        prompt = None
        if typed_total or committed:
            base = typed_total or committed
            tail = base.split()[-PROMPT_TAIL_WORDS:]
            if tail:
                prompt = " ".join(tail)
        # Echo-strip anchor: the COMMITTED text only — the live preview tail
        # may still be revised, so stripping against the screen would drop
        # words that are on screen and about to be confirmed.
        commit_prompt = None
        if committed:
            tail = committed.split()[-PROMPT_TAIL_WORDS:]
            if tail:
                commit_prompt = " ".join(tail)
        _log(f"round: lag={commit_lag:.1f}s region={start/SR:.2f}-{end/SR:.2f}s "
             f"dur={dur:.2f}s prompt={bool(prompt)}")
        try:
            segs, _ = transcribe(segment, prompt)
            segs = list(segs)
        except Exception as e:
            _log(f"transcribe error: {type(e).__name__}")
            last_round_at = now
            return
        # Hotword prompt leak: whisper can re-emit the hotword prompt itself
        # as "transcription" (observed: 'for the Linux, glue, productised,
        # per-disk, for all the' over 0.06 s of silence). A segment naming
        # 3+ distinct hotwords is a leak — drop just that segment; the real
        # words around it survive.
        leaked = [s for s in segs if hotword_leak(s.text)]
        if leaked:
            for s in leaked:
                _log(f"hotword leak dropped: {len(s.text.strip())} chars")
            segs = [s for s in segs if not hotword_leak(s.text)]
        last_round_at = now
        for s in segs:
            _log(f"segment [{s.start:5.2f} -> {s.end:5.2f}]: {len(s.text.strip())} chars")
        words = [w for s in segs for w in (s.words or [])]
        if not words:
            _log("no word timestamps — skipping round")
            return
        # Word-level stability: a word is finalised once it ended more than
        # `commit_lag` ago — exactly the Mac behaviour (words land a beat
        # after you say them, and the live tail re-transcribes next round
        # with more context). This also works for one long unbroken phrase,
        # where segment-end filtering could never finalise anything.
        limit = dur - commit_lag
        if PROVISIONAL_TYPED:
            # Live preview (#113): show the model's reading as soon as it has
            # one — even before any word crossed the commit lag — and let
            # each later round rewrite it in place as the reading changes.
            #
            # Commit gate (the chaos-killer): a word may be COMMITTED (locked
            # in + its audio consumed) only once it has survived a re-decode —
            # it appears in the previous round's reading too — AND has crossed
            # the commit lag. Whisper's reading of the same audio can change
            # wholesale between rounds, so a word seen in only one round is
            # provisional: it may be displayed (and quietly corrected), but a
            # word and its contradictory revision can never both be committed.
            # force_commit (max-pending guard / final round) bypasses the
            # gate and takes the current best reading whole.
            all_words = guard_trailing(words, segment, vad)
            if not all_words:
                return                    # hallucination-only round — re-try next
            if commit_lag == 0.0 or force_commit:
                stable_words = all_words  # settle on the current best reading
            elif prev_reading[0] is None:
                stable_words = []         # first reading: display, confirm next round
            else:
                # Contiguous confirmed prefix: scan from the first word while
                # each word survived the re-decode (it was in the previous
                # reading too). A single revised word in the middle stops the
                # scan — commits are always a prefix, because the audio is
                # consumed up to the last committed word.
                past_lag = [w for w in all_words if w.end <= limit]
                prev = {p.strip() for p in prev_reading[0]}
                i = 0
                while i < len(past_lag) and past_lag[i].word.strip() in prev:
                    i += 1
                stable_words = past_lag[:i]
            prev_reading[0] = [w.word for w in all_words]
        else:
            stable_words = [w for w in words if w.end <= limit]
            if not stable_words:
                if commit_lag == 0.0:
                    stable_words = words      # final commit: take everything
                else:
                    return  # nothing finalised yet — re-try next round
            # Drop trailing hallucinations: stamped faster than speech can go
            # ("All right." on 0.14 s) or with no speech energy in their span
            # ("ships." on 0.18 s over silence).
            stable_words = guard_trailing(stable_words, segment, vad)
            if not stable_words:
                return                    # hallucination-only round — re-try next
        parts = []
        for w in stable_words:
            p = w.word.strip()
            if not p:
                continue
            if p.startswith("-") and parts:
                parts[-1] += p          # "open" + "-source" -> "open-source"
            else:
                parts.append(p)
        # Degenerate-decode tripwire: the GPU is looping the same word (this
        # happens under VRAM/compute contention). The loop itself is stripped
        # by clean_hallucinations below; this switches the *session* to the CPU
        # model so the next rounds decode cleanly.
        if has_repetition_loop(parts):
            engage_cpu_fallback("GPU decode produced a repetition loop")
        stable_text = norm(" ".join(parts))
        covered = stable_words[-1].end if stable_words else 0.0
        if commit_prompt:
            stable_text = norm(strip_echo(commit_prompt, stable_text))
        # Provisional typing (#113): the model's current reading of the words
        # that are still tentative (newer than the commit lag). Showing it
        # live — and letting the next round revise it in place — is what makes
        # the sentence appear while it finalises. Off (provisional_typed =
        # false) it stays empty and behaviour is exactly the old append-only.
        tail_text = ""
        if PROVISIONAL_TYPED:
            stable_ids = {id(w) for w in stable_words}
            tail_parts = []
            for w in all_words:
                if id(w) in stable_ids:
                    continue
                p = w.word.strip()
                if not p:
                    continue
                if p.startswith("-") and tail_parts:
                    tail_parts[-1] += p
                else:
                    tail_parts.append(p)
            tail_text = norm(" ".join(tail_parts))

        # --- tail recovery (final commits only) ------------------------------
        # GPU decodes can silently stop before the audio does (observed with
        # medium.en under VRAM pressure — words vanish, or the whole segment
        # comes back empty). Re-transcribe the untranscribed tail primed with
        # what we already have — but ONLY if the VAD shows speech in it:
        # re-decoding a silent tail is exactly how whisper hallucinates a
        # closing word over your pause ("Hi." after "So be it." — observed
        # in the log). A silent tail is VAD-certified, so it is consumed.
        if commit_lag == 0.0 and dur - covered > 0.7:
            tail = segment[max(0, int(covered * SR)):]
            # Log the measured speech fraction either way: it is the
            # near-silence evidence for the stray-word investigation (#118)
            # — a fraction just over the 0.10 gate means we re-decoded a
            # mostly-silent tail.
            fraction = speech_fraction(vad, tail)
            if fraction >= TAIL_SPEECH_FRACTION:
                base = norm(committed + " " + stable_text)
                tail_prompt = " ".join(base.split()[-PROMPT_TAIL_WORDS:])
                _log(f"tail recovery: {dur - covered:.2f}s untranscribed "
                     f"(speech {fraction:.2f})")
                try:
                    segs2 = list(transcribe(tail, tail_prompt)[0])
                except Exception as e:
                    segs2 = []
                    _log(f"tail transcribe error: {type(e).__name__}")
                tw = guard_trailing([w for s in segs2 for w in (s.words or [])],
                                   tail, vad)
                t2 = norm(strip_echo(tail_prompt,
                                     " ".join(w.word.strip() for w in tw)))
                if t2:
                    stable_text = norm((stable_text + " " + t2).strip())
                    covered = dur
                    _log(f"tail recovered: {len(t2)} chars")
            else:
                skipped = dur - covered
                covered = dur
                _log(f"tail silent ({skipped:.2f}s, VAD {fraction:.2f}) — "
                     f"not re-decoded")

        # The full sentence as the model currently reads it: the finalised
        # part plus the tentative tail (empty in append-only mode).
        full_text = (norm((stable_text + " " + tail_text).strip())
                     if tail_text else stable_text)
        # Echo-strip the screen path too: the decode was primed with the
        # committed tail, so the model may re-emit a committed word at the
        # head of the reading — the screen must not repeat it.
        if commit_prompt and full_text:
            full_text = norm(strip_echo(commit_prompt, full_text))

        # Strip Whisper end-of-speech hallucinations before typing (a stock
        # closing line and/or a trailing "X X" repeat). If the region turned
        # out to be hallucination-only (whisper filling silence), drop the
        # covered audio so we don't re-transcribe the same silence and
        # re-hallucinate on every round.
        stable_text = clean_hallucinations(stable_text)
        full_text = clean_hallucinations(full_text)
        if not stable_text and stable_words:
            # The "finalised" words stripped away. Two very different
            # reasons: (a) a full re-echo of words already committed (the
            # decode was primed with them) — they are already on screen, so
            # advance the audio and let the tail render; (b) a genuine
            # hallucination over silence — drop the region and render
            # nothing, or we re-transcribe the same silence every round.
            drop = start + int(min(dur, covered) * SR) + 80
            keep = audio[drop:] if drop < len(audio) else np.zeros(0, dtype=np.float32)
            already_on_screen = bool(committed) and all(
                w.word.strip() in committed for w in stable_words)
            if not already_on_screen:
                pending, pending_dur = ([keep], keep.size / SR) if keep.size >= 1600 \
                    else ([], 0.0)
                _log("hallucination-only region dropped (nothing typed)")
                return
            pending, pending_dur = ([keep], keep.size / SR) if keep.size >= 1600 \
                else ([], 0.0)
            _log("committed re-echo dropped; tail still renders")
        if committed and (stable_text or full_text):
            # Continuation fixes: whisper treats every transcription as the
            # start of a new sentence, so it capitalises the first word and
            # sometimes prepends a stray period. Both are wrong mid-sentence.
            # (stable_text heads full_text, so the fixes apply to both.)
            head = (stable_text or full_text)[:1]
            if head in ".!?":
                if stable_text:
                    stable_text = norm(stable_text.lstrip(".!?"))
                full_text = norm(full_text.lstrip(".!?"))
                if not full_text:
                    return
            last_char = committed.rstrip()[-1]
            if last_char not in ".!?'\"" and head.isupper():
                if stable_text:
                    stable_text = stable_text[0].lower() + stable_text[1:]
                full_text = full_text[0].lower() + full_text[1:]
        if PROVISIONAL_TYPED and provisional_ok[0]:
            # Live preview (#113, v4): while you speak, the screen only GROWS
            # — new words are appended as the model reads them, at your
            # typing speed. When a later reading revises what is on screen we
            # touch nothing: the target app drops keys around erase+retype
            # bursts (2026-11-29 live tests, at both 20ms and 5ms), so there
            # are no mid-sentence corrections — the correction waits for the
            # settle.
            #
            # Settle (the one allowed correction): a round that commits words
            # (gate-confirmed: survived a re-decode + past the lag) or ends
            # the sentence (silence/final/force round) rewrites the screen to
            # the model's current best reading in one burst at typing speed,
            # while you have paused and the app is idle. That is when the
            # sentence settles. If the burst can't be delivered (ydotool
            # down) the on-screen text becomes the baseline and the session
            # goes append-only: the next round's echo-strip anchors on it, so
            # nothing on screen is typed twice and nothing is half-erased.
            if not full_text:
                return                        # nothing to show this round
            target = (full_text if not committed
                      else norm(committed + " " + full_text))
            if target != typed_total:
                if target.startswith(typed_total):
                    # Pure growth: append the new words at typing speed.
                    if not type_text(target[len(typed_total):]):
                        _log(f"preview render failed "
                             f"(suffix={len(target) - len(typed_total)}c) — "
                             f"retrying next round")
                        return
                    typed_total = target
                elif stable_text or commit_lag == 0.0 or force_commit:
                    # Settle: this round commits words (or ends the sentence),
                    # so the final reading must be on screen — one rewrite
                    # burst (erase to the first difference + retype) at
                    # typing speed.
                    backspaces, suffix = render_delta(typed_total, target)
                    ok = rewrite(backspaces, suffix)
                    if not ok:
                        if backspaces:
                            provisional_ok[0] = False
                            # The erase may have landed; the retype did not.
                            # Resync our screen model to the erased state and
                            # continue append-only from there.
                            committed = norm(typed_total[:max(0, len(typed_total) - backspaces)])
                            _log("rewrite unavailable — append-only for the "
                                 "rest of this session")
                            # Deliver this round's words through the
                            # append-only path so the sentence still
                            # completes (degraded mode: never a half-erased
                            # sentence, never a stuck one).
                            if not commit(stable_text):
                                return
                            drop = start + int(min(dur, covered) * SR) + 80
                            keep = audio[drop:] if drop < len(audio) else np.zeros(0, dtype=np.float32)
                            pending, pending_dur = ([keep], keep.size / SR) if keep.size >= 1600 else ([], 0.0)
                        else:
                            _log(f"settle render failed (suffix={len(suffix)}c) "
                                 "— retrying next round")
                        return
                    typed_total = target
                    _log(f"settle: screen settled to {len(target)}c "
                         f"({backspaces} erased, {len(suffix)} typed)")
                else:
                    # The preview reading churned and nothing commits this
                    # round: hold the screen. The correction settles on the
                    # next committing/silence round.
                    _log(f"preview churned — screen holds "
                         f"({len(typed_total)}c on screen, {len(target)}c read)")
            if stable_text:
                committed = (norm(committed + " " + stable_text)
                             if committed else norm(stable_text))
                typed_any = True
                _log(f"preview: finalised +{len(stable_text)}c, "
                     f"tentative {len(tail_text)}c")
                # Drop the covered audio; keep the rest (a little overlap so
                # the boundary word can't be lost) for the next round.
                drop = start + int(min(dur, covered) * SR) + 80
                keep = audio[drop:] if drop < len(audio) else np.zeros(0, dtype=np.float32)
                if keep.size >= 1600:
                    pending, pending_dur = [keep], keep.size / SR
                else:
                    pending, pending_dur = [], 0.0
            else:
                _log(f"preview: {len(full_text)}c on screen, "
                     f"nothing finalised yet")
            return
        if not commit(stable_text):
            return
        # Drop the covered audio; keep the rest (a little overlap so the
        # boundary word can't be lost) for the next round.
        drop = start + int(min(dur, covered) * SR) + 80
        keep = audio[drop:] if drop < len(audio) else np.zeros(0, dtype=np.float32)
        if keep.size >= 1600:
            pending, pending_dur = [keep], keep.size / SR
        else:
            pending, pending_dur = [], 0.0

    while not _stop["flag"]:
        elapsed = time.time() - session_start
        if elapsed > MAX_SESSION_S:
            _log("max session time reached")
            break
        chunk = reader.read_chunk(timeout_s=1.0)
        if chunk is None:
            _log(f"audio source ended: drain={getattr(reader, '_drain_exit', '?')}, "
                 f"buf={len(reader._buf)}b, thread_alive={reader._thread.is_alive()}")
            break
        if chunk.size == 0:
            continue
        if not _stop["flag"] and RUNTIME["state"] != "listening":
            RUNTIME["state"] = "listening"
            _write_live_state()
            _log(f"ready in {time.time() - t0:.2f}s — speak now")
            notify_ready()
        now = time.time()
        # Test mode: DICTATE_WAV + DICTATE_REALTIME=1 paces file playback
        # like a live mic, so the round/commit logic behaves realistically.
        if reader._src and os.environ.get("DICTATE_REALTIME"):
            time.sleep(CHUNK_S)

        prob = speech_prob(chunk)
        if prob >= VAD_THRESHOLD:
            if last_speech is None:
                # First speech of the session: seed pending with the retained
                # pre-roll so a soft sentence onset isn't lost (#116), and log
                # the window so any residual clip is measurable.
                kept, kept_dur = preroll.pop()
                _log(f"first speech after {now - session_start:.2f}s "
                     f"(pre-roll kept {len(kept)} chunks / {kept_dur:.2f}s "
                     f"of a {PREROLL_S:.1f}s ring, chunk VAD {prob:.2f})")
                pending.extend(kept)
                pending_dur = kept_dur
            last_speech = now

        # Auto-stop on sustained silence (silence_timeout_s, 0 = off). Measured
        # from the last speech chunk, or from session start if there was none —
        # a pressed-and-forgotten session ends too. Breaking here takes the
        # same teardown as a key-press stop: final commit below, then the
        # parent restores the ducked volume and clears state.
        since_speech = last_speech if last_speech is not None else session_start
        if SILENCE_TIMEOUT_S > 0 and now - since_speech >= SILENCE_TIMEOUT_S:
            _log(f"auto-stop: {now - since_speech:.0f}s of silence")
            break

        if last_speech is None:
            # No word yet — retain the last preroll_s (not the whole pre-roll)
            # so a soft sentence onset isn't dropped before the first
            # VAD-positive chunk (#116).
            preroll.feed(chunk)
            continue

        pending.append(chunk)
        pending_dur += CHUNK_S

        silent_for = now - last_speech
        # One transcription round per TRANSCRIBE_EVERY_S wall time (GPU is
        # busy; this also avoids hammering when a round couldn't commit).
        if (now - last_round_at) >= TRANSCRIBE_EVERY_S and pending_dur >= 0.2:
            if silent_for >= SILENCE_COMMIT_S:
                # You paused: commit the whole tail — end-of-sentence
                # punctuation lands here, with full context.
                do_round(0.0, now)
            elif pending_dur > MAX_PENDING_S:
                # Safety: something isn't finalising (e.g. the reading keeps
                # churning under the commit gate); force the current best
                # reading to commit so the session still makes progress.
                do_round(0.3, now, force_commit=True)
            elif silent_for < 1.0 and pending_dur >= MIN_PENDING_S:
                do_round(COMMIT_LAG_S, now)

    # final commit of anything pending
    do_round(0.0, time.time())
    if not _stop["flag"]:
        notify_done()
    reader.close()
    _log(f"done in {time.time() - session_start:.1f}s typed_any={typed_any}")
    return 0 if typed_any else 3  # 3 = session ended, nothing typed


if __name__ == "__main__":
    sys.exit(main())
