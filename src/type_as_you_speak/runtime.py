# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""Session runtime environment: every tunable, the shared mutable state, and
the live-state / logging helpers.

All config-derived knobs live here as plain module globals so the rest of the
package reads them as patchable globals (tests monkeypatch ``runtime.X``). This
is the single source of truth for the values that used to be scattered across
the top of ``engine.py``.
"""

import math
import os
import stat
import sys
import tempfile
import time
from pathlib import Path

try:
    from . import config as _cfgmod
    from . import commands as _cmdmod
    from .xdg import xdg_base
except ImportError:  # also allow running the file directly
    import config as _cfgmod
    import commands as _cmdmod
    from xdg import xdg_base

# All tunables live in config.py (defaults in config/default.toml), overridable
# by the user config file or DICTATE_* env vars. Loaded once at import so the
# rest of the package can keep reading plain module globals.
CFG = _cfgmod.load_config()

# What build_model() actually resolved (model, device) — written to live.json
# so `tays status --json` (GUI, applet) can report the EXACT runtime device.
RUNTIME: dict = {}

# Session stop flags: set by the SIGINT/SIGTERM handler so the read loop can
# break out cleanly. ``cancel`` is set in addition by SIGUSR1 (``tays cancel``,
# #458): the loop still breaks, but the session discards its pending audio and
# held text instead of finalising them, and injects nothing. Reads go through
# ``.get("cancel")`` so a bare ``{"flag": False}`` (tests) stays compatible.
_stop = {"flag": False, "cancel": False}


def _log(msg):
    print(f"[live] {msg}", file=sys.stderr, flush=True)


def _live_state_file() -> Path:
    return (
        xdg_base("XDG_STATE_HOME", ".local", "state")
        / "type-as-you-speak"
        / "live.json"
    )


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
    return (
        xdg_base("XDG_STATE_HOME", ".local", "state")
        / "type-as-you-speak"
        / "level.json"
    )


class LevelPublisher:
    """One drainer owns the schedule. Keep a low-rate sample for status clients."""

    def __init__(self):
        self.directory = _level_file().parent
        self.next_check = self.next_status = self.next_plasma = 0.0
        self.monitor = self.pill = self.plasma = False

    def _requested(self, viewer: str, now: float) -> bool:
        try:
            marker = (self.directory / f"{viewer}.meter").lstat()
        except OSError:
            return False
        # Viewers renew every two seconds. Allow one missed renewal.
        return stat.S_ISREG(marker.st_mode) and -0.001 <= now - marker.st_mtime < 5.0

    def __call__(self, level: float) -> None:
        now = time.monotonic()
        if now >= self.next_check:
            wall = time.time()
            self.monitor = self._requested("monitor", wall)
            self.pill = self._requested("pill", wall)
            self.plasma = self._requested("plasma", wall)
            self.next_check = now + 0.25
        if self.monitor or self.pill or now >= self.next_status:
            _write_level(level)
            self.next_status = now + 0.25
        if self.plasma and now >= self.next_plasma:
            _write_level(level, plasma=True)
            self.next_plasma = now + 0.05


def _write_level(level: float, *, plasma: bool = False) -> None:
    """Atomically publish amplitude and time. QtCore.Settings reads INI directly."""
    import json

    temporary = None
    try:
        p = _level_file()
        if plasma:
            p = p.with_suffix(".ini")
        p.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        p.parent.chmod(0o700)
        payload = {"level": round(float(level), 4), "ts": round(time.time(), 3)}
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=p.parent, prefix=".level-", delete=False
        ) as stream:
            temporary = Path(stream.name)
            if plasma:
                stream.write(
                    f"[General]\nlevel={payload['level']}\nts={payload['ts']}\n"
                )
            else:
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
    for path in (_level_file(), _level_file().with_suffix(".ini")):
        try:
            path.unlink()
        except OSError:
            pass


def _transcript_file() -> Path:
    return (
        xdg_base("XDG_STATE_HOME", ".local", "state")
        / "type-as-you-speak"
        / "transcript.json"
    )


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
            mode="w",
            encoding="utf-8",
            dir=p.parent,
            prefix=".transcript-",
            delete=False,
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
        out = (
            subprocess.run(
                ["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"],
                capture_output=True,
                text=True,
                timeout=5,
            )
            .stdout.strip()
            .splitlines()
        )
        if out and out[0].strip():
            return out[0].strip()
    except Exception:
        pass
    return None


def _load_corrections(inline, path, label):
    text = ""
    if path:
        try:
            text = _cfgmod.read_corrections(Path(path).expanduser())
        except (OSError, UnicodeError, RuntimeError) as exc:
            _log(f"{label} file unreadable ({type(exc).__name__}) — inline list only")
    return _cfgmod.correction_entries(inline, text)


def load_tail_lines(inline_list, path):
    return _load_corrections(inline_list or [], path, "hallucination-tails")


def load_hotwords(inline, path):
    return ", ".join(_load_corrections(inline or "", path, "hotwords"))


def load_cleanup_rules(inline, path):
    """Parse the cleanup rules (inline entries + file lines). Malformed lines
    are counted for the warning only — line content is never logged, the same
    contract as the hotwords/tails loaders."""
    text = ""
    if path:
        try:
            text = _cfgmod.read_corrections(Path(path).expanduser())
        except (OSError, UnicodeError, RuntimeError) as exc:
            _log(
                f"cleanup rules file unreadable ({type(exc).__name__}) — inline rules only"
            )
    rules, bad = _cfgmod.cleanup_rule_entries(inline or [], text)
    if bad:
        _log(f"cleanup rules: {bad} malformed line(s) skipped")
    return rules


def load_replacements(inline, path):
    """Parse the substitution table (inline entries + file lines). Same
    contract as the cleanup-rules loader: malformed lines are counted for the
    warning only — line content is never logged."""
    text = ""
    if path:
        try:
            text = _cfgmod.read_corrections(Path(path).expanduser())
        except (OSError, UnicodeError, RuntimeError) as exc:
            _log(
                f"replacements file unreadable ({type(exc).__name__}) — inline list only"
            )
    pairs, bad = _cfgmod.replacement_entries(inline or [], text)
    if bad:
        _log(f"replacements: {bad} malformed line(s) skipped")
    return pairs


def load_voice_commands(inline, path):
    """Build the voice-command table (built-ins + inline + file lines). Same
    contract as the replacements loader: malformed lines are counted for the
    warning only — line content is never logged."""
    text = ""
    if path:
        try:
            text = _cfgmod.read_corrections(Path(path).expanduser())
        except (OSError, UnicodeError, RuntimeError) as exc:
            _log(
                f"voice-commands file unreadable ({type(exc).__name__}) — built-ins only"
            )
    entries, bad = _cmdmod.parse_entries(inline or [], text)
    if bad:
        _log(f"voice commands: {bad} malformed line(s) skipped")
    return _cmdmod.build_table(entries)


MODEL_NAME = CFG["model_name"]  # any faster-whisper model
GRANITE_MODEL = str(
    CFG.get("granite_model", "470m")
)  # granite: size name or full repo id
ENGINE = str(
    CFG.get("engine", "whisper")
).lower()  # recognition engine (config `engine`)
LANG = CFG["language"]
# Cohere's own language knob: whisper's `language` is its own, and an
# unsupported code degrades to detection in cohere_asr, never here.
COHERE_LANG = str(CFG.get("cohere_language", "auto")).strip().lower()
TYPE_MS = int(CFG["type_ms"])  # ydotool ms per key
# Clipboard fallback (#429): snapshot the previous clipboard before the
# fallback overwrites it, and restore it this many seconds after the
# session ends (config `clipboard_restore_s`; 0 = never restore).
CLIPBOARD_RESTORE_S = float(CFG.get("clipboard_restore_s", 30.0))
# Replace-at-end (#468): finalise the typed span at session end (config
# `replace_at_end`; default on). Loaded once at startup like the other
# knobs — a config change applies to the next session.
REPLACE_AT_END = bool(CFG.get("replace_at_end", True))
CHUNK_S = float(CFG["chunk_s"])  # audio chunk size (loop pacing)
VAD_THRESHOLD = float(CFG["vad_threshold"])  # mean Silero prob that is speech
PREROLL_S = float(CFG["preroll_s"])  # pre-speech audio retained (onset margin)
TRANSCRIBE_EVERY_S = float(CFG["transcribe_every_s"])  # re-transcribe cadence
# Per-engine commit-lag floors live in config (the settings window needs the
# same numbers to constrain its spin); runtime applies them here.
COMMIT_LAG_FLOORS_S = _cfgmod.COMMIT_LAG_FLOORS_S
commit_lag_for = _cfgmod.commit_lag_for
COMMIT_LAG_S = commit_lag_for(
    float(CFG["commit_lag_s"]), ENGINE
)  # words finalise with sentence context
SILENCE_COMMIT_S = float(CFG["silence_commit_s"])
SILENCE_TIMEOUT_S = float(CFG["silence_timeout_s"])  # 0 = off (stay open until the key)
MIN_PENDING_S = float(CFG["min_pending_s"])
MAX_PENDING_S = float(CFG["max_pending_s"])
OVERLAP_S = float(CFG["overlap_s"])  # boundary re-transcription tail (#448)
PROMPT_TAIL_WORDS = int(CFG["prompt_tail_words"])
MAX_SESSION_S = float(CFG["max_session_s"])  # safety cap only (10 min)
PREBUF_CAP_S = float(CFG["prebuf_cap_s"])
NO_REPEAT_NGRAM_SIZE = int(CFG["no_repeat_ngram_size"])
CONDITION_ON_PREVIOUS_TEXT = bool(CFG["condition_on_previous_text"])
DEBUG_HEAD = bool(CFG["debug_head"])  # log the head-trim's decision (diagnostic)
LOG_DECODED_TEXT = bool(
    CFG["log_decoded_text"]
)  # log decoded text per decode path (diagnostic, #470)
HOTWORDS = load_hotwords(
    str(CFG["hotwords"]).strip(), str(CFG.get("hotwords_file", "")).strip()
)
HOTWORD_ENTRIES = [e.strip() for e in HOTWORDS.split(",") if e.strip()]

# Text cleanup (tier 1 — local rules, #454): loaded once at startup like the
# hotwords; a config change applies to the next session. The fillers merge
# the inline list with the file (correction_entries); the rules parse the
# drop-after/keep-after DSL. Nothing here logs list content.
CLEANUP_TEXT = bool(CFG.get("cleanup_text", False))
CLEANUP_FILLERS = _load_corrections(
    CFG.get("cleanup_fillers", []),
    str(CFG.get("cleanup_fillers_file", "")).strip(),
    "cleanup-fillers",
)
CLEANUP_RULES = load_cleanup_rules(
    CFG.get("cleanup_rules", []), str(CFG.get("cleanup_rules_file", "")).strip()
)
# Cleanup model (tier 2 — #455): the session-end opt-in pass flag. The model
# itself loads lazily at session end (cleanup_model.clean_transcript); nothing
# heavy happens at startup. A config change applies to the next session.
CLEANUP_MODEL = bool(CFG.get("cleanup_model", False))

# Replacements (#457): the user's substitution table, loaded once at startup
# like the hotwords; a config change applies to the next session. An empty
# table is off — there is no separate toggle. Nothing here logs list content.
REPLACEMENTS = load_replacements(
    CFG.get("replacements", []), str(CFG.get("replacements_file", "")).strip()
)

# Voice commands (#430): the always-on whole-utterance command table, loaded
# once at startup like the other knobs — a config change applies to the next
# session. VOICE_COMMANDS is the feature toggle (on by default: the design
# decision for #430 is always-on matching); VOICE_COMMAND_TABLE maps normalised
# phrases to key-event combos (built-ins + user entries). Nothing here logs
# table content.
VOICE_COMMANDS = bool(CFG.get("voice_commands", True))
VOICE_COMMAND_TABLE = load_voice_commands(
    [], str(CFG.get("voice_commands_file", "")).strip()
)

# User text hook (#456): the opt-in path to the user's own rewrite
# executable, loaded once at startup like the other knobs — a config change
# applies to the next session. Empty = off. The spawn contract (stdin ->
# stdout, timeout, fallback to the original text) and the strict-offline
# refusal live in texthook.py. Nothing here logs the path.
TEXT_HOOK = str(CFG.get("text_hook", "")).strip()

# The hook's per-commit timeout bound (#456 decision Q2): configurable via
# text_hook_timeout_s, default the implemented 30 s. The bound only ever
# tightens or keeps the safe default — 0 would mean "no bound" to
# subprocess, and an unparseable value must not brick the session — so
# anything that is not a positive finite number falls back to the default.
# There is no automatic retry: a script that timed out will not succeed on
# retry, and retrying only delays the fall-back-to-original text.
DEFAULT_TEXT_HOOK_TIMEOUT_S = float(_cfgmod.DEFAULTS["text_hook_timeout_s"])


def _hook_timeout_bound(configured: object) -> float:
    """The effective per-commit bound for the text hook's child (#456 Q2)."""
    try:
        value = float(configured)
    except (TypeError, ValueError):
        return DEFAULT_TEXT_HOOK_TIMEOUT_S
    if value > 0 and math.isfinite(value):
        return value
    return DEFAULT_TEXT_HOOK_TIMEOUT_S


TEXT_HOOK_TIMEOUT_S = _hook_timeout_bound(CFG.get("text_hook_timeout_s"))

# Resident engine (#427): the opt-in warm-model holder's idle bound, loaded
# once at startup like the other knobs — a config change applies to the next
# holder. The bound only ever tightens or keeps the safe default (the
# text_hook_timeout_s pattern): a value that is not a positive finite number
# falls back to the default, because a forgotten holder pinning RAM/VRAM
# forever is a footgun — there is deliberately no 0-means-forever sentinel.
DEFAULT_HOLDER_IDLE_S = float(_cfgmod.DEFAULTS["holder_idle_s"])


def _holder_idle_bound(configured: object) -> float:
    """The effective idle bound for the resident holder (#427)."""
    try:
        value = float(configured)
    except (TypeError, ValueError):
        return DEFAULT_HOLDER_IDLE_S
    if value > 0 and math.isfinite(value):
        return value
    return DEFAULT_HOLDER_IDLE_S


HOLDER_IDLE_S = _holder_idle_bound(CFG.get("holder_idle_s"))

# Transcript history (#409): the opt-in local record of finalised dictation
# text. Loaded once at startup like the other knobs — a config change
# applies to the next session. Retention follows the same policy: purge
# happens on store access (history.append / history.entries), never on a
# timer. Nothing here logs entry content.
TRANSCRIPT_HISTORY = bool(CFG.get("transcript_history", True))
HISTORY_RETENTION = str(CFG.get("history_retention", "off"))

# Speech readback (#441): the opt-in spoken confirmation of the last
# delivered segment. Loaded once at startup like the other knobs — a config
# change applies to the next session. The session only stashes; cmd_start
# fires the detached spd-say child after the duck is restored, and only on
# the delivered (exit 0) path. Nothing here logs the text.
SPEECH_READBACK = bool(CFG.get("speech_readback", False))

SR = 16000  # Whisper requires 16 kHz mono
CHUNK_SAMPLES = SR * CHUNK_S
CHUNK_BYTES = int(CHUNK_SAMPLES) * 4

# Whisper "end-of-speech" hallucinations: on trailing silence it emits a stock
# closing line (or re-emits your last phrase). These trailing phrases are
# stripped before typing (see clean_hallucinations). Edit in your config file.
WHISPER_HALLUCINATION_TAILS = load_tail_lines(
    list(CFG["hallucination_tails"]),
    str(CFG.get("hallucination_tails_file", "")).strip(),
)

# A tail is only worth re-decoding if at least this much of it is speech —
# re-decoding a silent tail is exactly how whisper hallucinates a closing
# word over the pause ("Hi." after "So be it." — observed in the log).
TAIL_SPEECH_FRACTION = 0.10
