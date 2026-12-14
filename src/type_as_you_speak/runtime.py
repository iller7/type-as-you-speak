# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""Session runtime environment: every tunable, the shared mutable state, and
the live-state / logging helpers.

All config-derived knobs live here as plain module globals so the rest of the
package reads them as patchable globals (tests monkeypatch ``runtime.X``). This
is the single source of truth for the values that used to be scattered across
the top of ``engine.py``.
"""
import os
import re
import sys
import tempfile
from pathlib import Path

try:
    from . import config as _cfgmod
except ImportError:      # also allow running the file directly
    import config as _cfgmod

# All tunables live in config.py (defaults in config/default.toml), overridable
# by the user config file or DICTATE_* env vars. Loaded once at import so the
# rest of the package can keep reading plain module globals.
CFG = _cfgmod.load_config()

# What build_model() actually resolved (model, device) — written to live.json
# so `tays status --json` (GUI, applet) can report the EXACT runtime device.
RUNTIME: dict = {}

# Session stop flag: set by the SIGINT/SIGTERM handler so the read loop can
# break out cleanly.
_stop = {"flag": False}


def _log(msg):
    print(f"[live] {msg}", file=sys.stderr, flush=True)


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


def _level_file() -> Path:
    xdg = os.environ.get("XDG_STATE_HOME", os.path.expanduser("~/.local/state"))
    return Path(xdg) / "type-as-you-speak" / "level.json"


def _write_level(level: float) -> None:
    """Atomically publish the most recent input level (0–1) + timestamp.

    Written once per audio chunk while a session runs (amplitude only — never
    audio content). Temp + rename, so a concurrent reader can never see a
    partial file; the parent dir is 0700 like live.json, keeping the 0600 file
    owner-only.
    """
    import json
    import time

    temporary = None
    try:
        p = _level_file()
        p.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        p.parent.chmod(0o700)
        payload = {"level": round(float(level), 4), "ts": round(time.time(), 3)}
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=p.parent, prefix=".level-", delete=False
        ) as stream:
            temporary = Path(stream.name)
            json.dump(payload, stream)
        os.replace(temporary, p)
    except (OSError, TypeError, ValueError):
        pass
    finally:
        if temporary is not None:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass


def _clear_level() -> None:
    try:
        _level_file().unlink()
    except OSError:
        pass


def _transcript_file() -> Path:
    xdg = os.environ.get("XDG_STATE_HOME", os.path.expanduser("~/.local/state"))
    return Path(xdg) / "type-as-you-speak" / "transcript.json"


def _write_transcript(text: str) -> None:
    """Atomically publish the full committed text of the current session.

    Written on every commit (``session.commit``) so the applet panel can show
    a live transcript of exactly what the engine has committed — the same text
    it types. Amplitude-only ``level.json`` is the sibling; this is the text.
    Temp + rename, so a concurrent reader never sees a partial file; the parent
    dir is 0700 like live.json, keeping the 0600 file owner-only. The content
    is never logged (the log is diagnostics-only); see the privacy contract.
    """
    import json
    import time

    temporary = None
    try:
        p = _transcript_file()
        p.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        p.parent.chmod(0o700)
        payload = {"text": str(text), "ts": round(time.time(), 3)}
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=p.parent, prefix=".transcript-", delete=False
        ) as stream:
            temporary = Path(stream.name)
            json.dump(payload, stream)
        os.replace(temporary, p)
    except (OSError, TypeError, ValueError):
        pass
    finally:
        if temporary is not None:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass


TRANSCRIPT_MAX_AGE_S = 3600


def _read_transcript(path: Path) -> str:
    """Read the last session for up to one hour; expire the file on access.

    Physical deletion requires an app process to run. This is bounded display retention, not secure erasure or a background deletion service.
    """
    import json
    import math
    import time

    try:
        snapshot = path.read_text(encoding="utf-8")
        payload = json.loads(snapshot)
        stamp = float(payload["ts"] if "ts" in payload else path.stat().st_mtime)
        age = time.time() - stamp
        if not math.isfinite(age) or age < -60 or age >= TRANSCRIPT_MAX_AGE_S:
            from .lifecycle import _acquire_lock, _release_lock

            # Every engine writer owns live.lock. Recheck under that guard so expiry cannot unlink a new session or final commit that replaced the initial snapshot.
            lock = _acquire_lock("live.pid")
            if lock is not None:
                try:
                    if path.read_text(encoding="utf-8") == snapshot:
                        path.unlink(missing_ok=True)
                finally:
                    _release_lock(lock)
            return ""
        return str(payload.get("text", ""))
    except (OSError, ValueError, TypeError, AttributeError):
        return ""


def _clear_transcript() -> None:
    try:
        _transcript_file().unlink()
    except OSError:
        pass


def _detect_gpu_name() -> str | None:
    """Human-readable GPU name, if a driver exposes one (for logging)."""
    import subprocess

    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"],
            capture_output=True, text=True, timeout=5).stdout.strip().splitlines()
        if out and out[0].strip():
            return out[0].strip()
    except Exception:
        pass
    return None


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
GRANITE_MODEL = str(CFG.get("granite_model", "470m"))  # granite: size name or full repo id
ENGINE = str(CFG.get("engine", "whisper")).lower()  # recognition engine (config `engine`)
LANG = CFG["language"]
TYPE_MS = int(CFG["type_ms"])                   # ydotool ms per key
CHUNK_S = float(CFG["chunk_s"])                 # audio chunk size (loop pacing)
VAD_THRESHOLD = float(CFG["vad_threshold"])     # mean Silero prob that is speech
PREROLL_S = float(CFG["preroll_s"])             # pre-speech audio retained (onset margin)
TRANSCRIBE_EVERY_S = float(CFG["transcribe_every_s"])  # re-transcribe cadence
COMMIT_LAG_S = float(CFG["commit_lag_s"])       # words finalise with sentence context
SILENCE_COMMIT_S = float(CFG["silence_commit_s"])
SILENCE_TIMEOUT_S = float(CFG["silence_timeout_s"])  # 0 = off (stay open until the key)
MIN_PENDING_S = float(CFG["min_pending_s"])
MAX_PENDING_S = float(CFG["max_pending_s"])
PROMPT_TAIL_WORDS = int(CFG["prompt_tail_words"])
MAX_SESSION_S = float(CFG["max_session_s"])     # safety cap only (10 min)
PREBUF_CAP_S = float(CFG["prebuf_cap_s"])
NO_REPEAT_NGRAM_SIZE = int(CFG["no_repeat_ngram_size"])
CONDITION_ON_PREVIOUS_TEXT = bool(CFG["condition_on_previous_text"])
DEBUG_HEAD = bool(CFG["debug_head"])            # log the head-trim's decision (diagnostic)
HOTWORDS = load_hotwords(str(CFG["hotwords"]).strip(),
                         str(CFG.get("hotwords_file", "")).strip())
HOTWORD_ENTRIES = [e.strip() for e in HOTWORDS.split(",") if e.strip()]

SR = 16000                                       # Whisper requires 16 kHz mono
CHUNK_SAMPLES = SR * CHUNK_S
CHUNK_BYTES = int(CHUNK_SAMPLES) * 4

# Whisper "end-of-speech" hallucinations: on trailing silence it emits a stock
# closing line (or re-emits your last phrase). These trailing phrases are
# stripped before typing (see clean_hallucinations). Edit in your config file.
WHISPER_HALLUCINATION_TAILS = load_tail_lines(
    list(CFG["hallucination_tails"]),
    str(CFG.get("hallucination_tails_file", "")).strip())

# A tail is only worth re-decoding if at least this much of it is speech —
# re-decoding a silent tail is exactly how whisper hallucinates a closing
# word over the pause ("Hi." after "So be it." — observed in the log).
TAIL_SPEECH_FRACTION = 0.10
