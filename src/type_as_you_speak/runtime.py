# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""Session runtime environment: every tunable and the shared mutable state.

All config-derived knobs live here as plain module globals so the rest of the
package reads them as patchable globals (tests monkeypatch ``runtime.X``). This
is the single source of truth for the values that used to be scattered across
the top of ``engine.py``.

The state-file protocol (live.json / level.json / transcript.json) lives in
``state_files.py`` and the diagnostic log line in ``session_log.py`` (#697) —
this module neither writes the state files nor logs.
"""

import math
from pathlib import Path

from . import config as _cfgmod
from . import commands as _cmdmod
from . import session_log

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
            session_log.log(
                f"{label} file unreadable ({type(exc).__name__}) — inline list only"
            )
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
            session_log.log(
                f"cleanup rules file unreadable ({type(exc).__name__}) — inline rules only"
            )
    rules, bad = _cfgmod.cleanup_rule_entries(inline or [], text)
    if bad:
        session_log.log(f"cleanup rules: {bad} malformed line(s) skipped")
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
            session_log.log(
                f"replacements file unreadable ({type(exc).__name__}) — inline list only"
            )
    pairs, bad = _cfgmod.replacement_entries(inline or [], text)
    if bad:
        session_log.log(f"replacements: {bad} malformed line(s) skipped")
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
            session_log.log(
                f"voice-commands file unreadable ({type(exc).__name__}) — built-ins only"
            )
    entries, bad = _cmdmod.parse_entries(inline or [], text)
    if bad:
        session_log.log(f"voice commands: {bad} malformed line(s) skipped")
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
commit_lag_floor_for = _cfgmod.commit_lag_floor_for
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

# Round-policy constants the session rounds share (#800): one owner each,
# no copy-pasted literals. Silero's frame grid first — the VAD callers and
# text.pad_to_vad_frames derive their padding and frame arithmetic from it.
VAD_FRAME = 512  # Silero scores in 512-sample frames; 16000 % 512 = 128 (#645)
DECODER_PAD_S = 0.4  # faster-whisper's context padding around a decode region
FIRST_SPEECH_WINDOW_S = 1.0  # how recent speech must be to hold a short buffer
DROP_SLACK_SAMPLES = 80  # slack past a dropped region's covered audio
