# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""Configuration for type-as-you-speak.

Precedence (highest wins):
  1. Environment variables — quick, per-run overrides (DICTATE_*).
  2. User config file — ~/.config/type-as-you-speak/config.toml
     (copy config/default.toml there and edit).
  3. Built-in defaults — the values the engine always worked with.

The engine reads a flat dict of keys from load_config(); see the keys below.
"""

import os
import re
import shutil
import socket
import stat
from collections.abc import Callable
from pathlib import Path

from . import engines as _engines
from .xdg import xdg_base

# Built-in defaults (identical to the original hard-coded values).
DEFAULTS = {
    "strict_offline": True,
    # model / device
    "engine": "whisper",  # recognition engine: whisper | granite | parakeet | cohere
    "model_name": "small.en",  # whisper: good everyday balance (tiny/base/small.en, medium.en, large-v3, …)
    "granite_model": "470m",  # granite: the 470M TurboCTC (the only release); a full owner/repo id works too
    "parakeet_model": "0.6b-v3",  # parakeet: the 0.6B TDT v3 (25 European languages, CC-BY-4.0); a full owner/repo id works too
    "cohere_model": "2.0-nano",  # cohere: transcribe 2 nano (450M, 14 languages, Apache-2.0); "2.0" is the 2B sibling; a full owner/repo id works too
    "language": "en",
    "cohere_language": "auto",  # cohere: one of its 14 ISO 639-1 codes, or "auto" to detect; granite/parakeet accept no hint
    "device": "auto",  # one of DEVICE_VALUES (auto = GPU if present, else CPU)
    "cpu_threads": 2,  # CTranslate2 CPU-side threads (caps the per-round CPU spike)
    # ---- resident engine (opt-in, #427) ---------------------------------------
    # Keep the ASR model warm between sessions: a separate long-lived holder
    # process loads the model once (including the warmup decode), serves
    # transcribe requests over a Unix-domain socket in the owner-only state
    # dir, and exits after holder_idle_s with no open session connection,
    # releasing RAM/VRAM completely. Off by default: while warm the holder
    # keeps the whole model resident (VRAM can contend with other GPU
    # tenants), and the first session after the holder starts still pays the
    # cold load. Linux-only (flock + AF_UNIX + the process guard): elsewhere
    # the key is ignored with a warning. Every registered engine is a valid
    # holder engine (maintainer decision 2026-12-28, recorded on #427).
    "resident_engine": False,
    # Idle bound for the holder (#427): it exits after this many seconds with
    # no open session connection and no in-flight request — a running session
    # holds one persistent connection, so the timer can never fire
    # mid-session, and the connection drop at session end starts the
    # countdown. A value that is not a positive finite number falls back to
    # the default (the text_hook_timeout_s pattern): there is deliberately no
    # 0-means-forever sentinel, because a forgotten holder pinning VRAM
    # forever is a footgun.
    "holder_idle_s": 300.0,
    # Capture device dictation listens to (#431): "default" follows the audio
    # server's default source, or a source name from `tays devices`
    # (PulseAudio / PipeWire). An unknown name warns at session start and
    # falls back to the default. DICTATE_INPUT overrides it for one run.
    "input_device": "default",
    # typing
    "type_ms": 10,  # ydotool ms per key (raise further if an app still drops chars)
    # Clipboard fallback (#429): when ydotool is unavailable, dictated text
    # lands on the clipboard instead of being typed. Snapshot the previous
    # clipboard before the first overwrite and restore it this many seconds
    # after the session ends — but only while the clipboard still holds the
    # dictation text (anything the user copied meanwhile wins). 0 = never
    # restore: the clipboard keeps the dictation text (the old behaviour).
    "clipboard_restore_s": 30.0,
    # Replace-at-end (#468): at session end, silently replace the dictated
    # span with the finalised transcript — span-only, verified against the
    # field first, fail-safe (anything else leaves the field untouched and
    # tells the user where the final text is). Off = words stay exactly as
    # typed live.
    "replace_at_end": True,
    # Copy-on-end (#920, #1030): at session end, copy the final transcript
    # to the clipboard — the text stays (no #429 restore rides this path).
    # On by default (#1030): the clipboard carries the final transcript
    # unless the user opts out. With it off, a session that could not
    # place its text shows the pill with the transcript instead.
    "copy_on_end": True,
    # streaming (Mac-like) behaviour
    "chunk_s": 0.3,  # audio chunk size (loop pacing)
    "vad_threshold": 0.5,  # mean Silero probability that counts as speech
    "preroll_s": 2.0,  # pre-speech audio retained so a soft sentence onset isn't clipped
    "transcribe_every_s": 0.9,  # re-transcribe the pending audio this often while talking; per-engine bundles may override when the user has not set it — see ENGINE_DEFAULTS below
    "commit_lag_s": 1.2,  # hold this much recent audio uncommitted (words finalise with context); per-engine floors clamp it — see COMMIT_LAG_FLOORS_S below
    "silence_commit_s": 1.0,  # after this much silence, commit the remaining tail
    "silence_timeout_s": 20.0,  # auto-end the session after this much silence (0 = off)
    "min_pending_s": 0.7,  # don't transcribe less than this of pending audio
    "max_pending_s": 8.0,  # safety cap: force progress if pending keeps growing
    # After a whole-commit (force/pause) the region tail this long stays
    # decodable, so the next round re-hears the boundary in full and a word
    # truncated at the region edge is recovered there (#448). 0 = off.
    "overlap_s": 1.5,
    "prompt_tail_words": 12,  # committed words used as context for the next chunk
    "max_session_s": 600.0,  # safety cap only (10 min) so a forgotten session can't run forever
    "prebuf_cap_s": 15.0,  # bound on audio recorded but not yet consumed — during model load and live capture; a full live buffer pauses capture until the consumer catches up (#635)
    # Decode stability (matters when the GPU is busy — e.g. Ollama on the same card):
    # under contention the beam search degenerates into repetition loops
    # ("Cl- Cl- Cl-") and re-emitted phrases. These two suppress that at the source.
    "no_repeat_ngram_size": 2,  # 0 = off; block repeated N-grams (kills the repetition loops)
    "condition_on_previous_text": False,  # don't let whisper re-emit earlier segments in a call
    # Diagnostic logging master switch (default on, #965): the whole
    # diagnostic family rides it — session lines, system lifecycle lines,
    # the tray/monitor/pill children's stamped output, Qt category messages
    # and the model download's outcome lines. Off: no diagnostic output
    # anywhere (notifications and on-screen surfaces are unaffected; the
    # content contract — states and counts, never dictated text — holds
    # either way). The diagnostic keys below need it on to show anything.
    # Settings: System tab -> "Write diagnostic logs".
    "diagnostics": True,
    # Diagnostic (default off): log the head-trim's exact decision each round —
    # first VAD-speech frame, noise floor/threshold, onset boundary, and the RMS
    # profile of the lead-in it keeps. For diagnosing first-word drops: it tells
    # you whether the model gets a clean onset, lead-in noise, or an abrupt cut.
    "debug_head": False,
    # Diagnostic (default off): log the actual decoded text of every decode —
    # tagged main vs tail-recovery — to the live log, for attributing an
    # end-of-speech hallucination to the path that injected it (#470). Off by
    # default: normal diagnostics carry char counts, never dictated text.
    # Enable only for an evidence dictation, then turn it back off.
    "log_decoded_text": False,
    # Bias the decoder toward words it otherwise mishears (proper nouns, jargon,
    # names). Plain string, separate entries with commas; "" = off.
    # Warning: a strong bias can also make the decoder INSERT the word where
    # you never said it (notably at sentence ends) — remove it if that happens.
    # Whisper only: the other engines have no prompt API to inject them into
    # (they transcribe hotwords as ordinary words — never dropped as leaks).
    "hotwords": "",
    # Optional text file of hotwords (one per line, '#' comments and blank
    # lines ignored) — shareable with other users. Combined with the inline
    # list above. "" = no file; a missing/unreadable file is skipped with a
    # warning (the inline list still applies).
    "hotwords_file": "",
    # While the mic is live, background audio is ducked (lowered) instead of
    # hard-muted, then ramped back up on stop — music keeps playing quietly.
    # duck_volume_pct = 0 restores the old hard-mute behaviour.
    "duck_volume_pct": 5,
    "duck_ramp_ms": 400,
    # Desktop surface (NOT an engine setting — the settings window applies it
    # immediately, and it needs no session to mean anything): the system tray
    # icon (`tays tray`, for GNOME/XFCE/…) and its login autostart entry.
    # On KDE the panel applet can fill the same role; turning this off there
    # avoids the double icon.
    "tray_visible": True,
    # Opt-in floating pill (#452, own window since #647): starting a
    # dictation shows the compact edge pill (phase, waveform, full
    # transcript, stop/cancel) in its own window, and it stays up between
    # dictations. Default off — the pill is a new surface, not a
    # replacement for the window.
    "pill_mode": False,
    # #1029: KDE carries the Monitor's keep-above through the desktop
    # itself (the title-bar menu item, the persistent window rule) — the
    # app cannot force it there, and does not try. The settings
    # checkbox on KDE records the choice and streams the steps into the
    # Help panel; the key is inert everywhere else, where the Monitor's
    # Pin button carries the preference unchanged.
    "keep_above": False,
    # Appearance (#830): the app's palette choice, independent of the
    # desktop. "system" (default) follows the desktop colour scheme; any
    # other value names a theme in gui_wave.THEMES (light, dark, dracula,
    # one-dark, ...) and forces that palette on every surface that reads the
    # shared table. The settings window applies it immediately.
    "appearance": "system",
    # Whisper "end-of-speech" hallucinations: when it hits trailing silence it emits a
    # stock closing line (or re-emits your last phrase). These trailing phrases are
    # stripped before typing (see clean_hallucinations in engine.py). Add any you spot.
    "hallucination_tails": [
        "thanks for watching",
        "thank you for watching",
        "don't forget to subscribe",
        "dont forget to subscribe",
        "don't forget to like the video",
        "subscribe to my channel",
        "hope you enjoyed this video",
        "see you in the next video",
        "i'll see you in the next video",
        "ill see you in the next video",
        "see you in the next one",
        "see you next time",
        "voice to text",
    ],
    # Optional file with extra tail phrases (one per line; '#' comments and
    # blank lines ignored), combined with the inline list above and deduped.
    # "" = no file; a missing/unreadable file is skipped with a warning (the
    # inline list still applies).
    "hallucination_tails_file": "",
    # ---- text cleanup (tier 1: local rules — no model, no network) ----------
    # Pass over recognized text before it is typed: spoken fillers are
    # dropped and unambiguous self-corrections are resolved ("X — I mean Y"
    # keeps Y; "never mind ..." drops the retraction). Rules only, engine-
    # agnostic, on by default (#1078) — fillers are tidied unless you turn
    # the pass off.
    "cleanup_text": True,
    # Filler words/phrases dropped when they stand alone (word-boundary
    # matched, so "uh-oh" and "dumb" are safe). Editable like hotwords:
    # inline list + optional file; a missing file is skipped with a warning.
    "cleanup_fillers": ["um", "uh", "erm"],
    "cleanup_fillers_file": "",
    # Extra self-correction rules (one per line):
    #   drop-after: <phrase>   — drop the phrase and everything after it
    #   keep-after: <phrase>   — keep only what follows the phrase
    # '#' comments and blank lines ignored; malformed lines are counted and
    # skipped. The built-in rules ("I mean", "never mind") always apply.
    # The defaults ship worked sample lines (#865) — active values, active
    # because cleanup is on by default; each is pinned by a before→after test.
    # An explicit empty list in a user config stays empty.
    "cleanup_rules": [
        "drop-after: oops",
        "keep-after: I mean",
        "keep-after: no wait",
    ],
    "cleanup_rules_file": "",
    # ---- cleanup model (tier 2: opt-in session-end model pass, #455) --------
    # A small LOCAL model rewrites the committed transcript once the session
    # ends (grammar, punctuation, capitalisation — never content), before the
    # final replace-at-end swap. Off by default; live typing is untouched.
    # Needs an explicit one-time download first: `tays download --cleanup`.
    # English-only in v1. Any rejection or failure keeps the finalised text.
    # CURRENTLY DISABLED (#491, owned by #954): the feature flag
    # cleanup_model.FEATURE_ENABLED gates the whole pass off — see its
    # status comment there for the delivery-side decision that revives it.
    # The default stays False throughout; a user config turning the key on
    # changes nothing until the flag goes back on.
    "cleanup_model": False,
    # ---- replacements (post-recognition substitutions, #457) ----------------
    # A user-defined table applied to committed text after cleanup and before
    # commit/injection: the hotwords complement (hotwords steer recognition,
    # replacements fix the text after the fact). One "from => to" substitution
    # per line; the first "=>" splits, '#' comments and blank lines are
    # ignored. Matching is case-insensitive and word-boundary based; the
    # longest source applies first. An empty target removes the phrase.
    # Purely local and engine-agnostic; an empty table is off.
    "replacements": [],
    # Optional file with extra substitutions (same line format), combined
    # with the inline list above. "" = no file; a missing/unreadable file is
    # skipped with a warning (the inline list still applies).
    "replacements_file": "",
    # ---- voice commands (whole-utterance editing commands, #430) ------------
    # Always-on (design decision recorded in #430): a recognized segment
    # that matches a command phrase EXACTLY — the whole utterance, after
    # case/punctuation normalisation — is delivered as key events through
    # the existing injection backend instead of being typed. An embedded
    # phrase never fires ("I said delete that file" stays dictation). The
    # matching is purely local: no speech, no dictated text and no command
    # content leaves the process, and the log carries counts only. The
    # built-in table covers the everyday editing commands; entries in
    # voice_commands_file add to or override it ("phrase => key combo"
    # lines, hotwords-file style). Off = commands are not matched and
    # everything is typed as before.
    "voice_commands": False,
    # Optional file with extra commands (same line format), combined with
    # the built-in table. "" = no file; a missing/unreadable file is skipped
    # with a warning (the built-ins still apply).
    "voice_commands_file": "",
    # ---- user text hook (opt-in pre-injection rewrite, #456) ------------------
    # Path to YOUR own executable, run as a child process outside the
    # dictation process to rewrite each committed segment before injection:
    # the text arrives on the child's stdin, the rewritten text on its
    # stdout (one trailing newline ignored). "" (default) = off. Refused
    # under strict offline (decision recorded in #456): a user script's
    # network behaviour is unverifiable, and unchecking strict offline is
    # the explicit user choice. Timeout, failure or empty output inject the
    # ORIGINAL text — a broken hook never costs you the dictation. The path
    # is validated at config time (exists + executable); warnings name the
    # key, never the path, and no log channel carries the text, the hook's
    # output or the path. The child's environment is a minimal documented
    # allowlist (PATH, HOME, LANG, every LC_*, the hook's own
    # DICTATE_TEXT_HOOK* overrides — decision Q3 in #456); it is not run
    # through a shell, so use absolute paths for anything it calls itself.
    "text_hook": "",
    # Per-commit timeout bound for the hook (decision Q2 in #456): the
    # configurable bound on how long the hook may take before the segment
    # falls back to the original text. No automatic retry — a script that
    # timed out will not succeed on retry. A value that is not a positive
    # number keeps the default: a bound of 0 would mean "no bound", and a
    # hung hook must never block injection.
    "text_hook_timeout_s": 30.0,
    # ---- transcript history (opt-in local record, #409) -----------------------
    # When on, the final text of every dictation session is appended to a
    # SQLite database the user owns: $XDG_DATA_HOME/type-as-you-speak/
    # history.db (owner-only permissions). Text only — never audio, never
    # which application received it; a pre-migration plain JSONL file is
    # imported once on first access. Review and delete from the settings
    # History tab; retention auto-purges older entries on the next store
    # access ("off" | "7d" | "30d" — purge-on-access, no timer). On by
    # default (local-only, owner-only file); the Settings toggle turns
    # it off.
    "transcript_history": True,
    "history_retention": "off",
    # ---- speech readback (opt-in spoken confirmation, #441) --------------------
    # When on, the LAST delivered segment of a session is read back through
    # the desktop's speech-dispatcher stack (spd-say pipe mode) after the
    # duck is restored — a spoken confirmation of what was just captured,
    # not the whole transcript. The text rides the child's stdin only —
    # never argv, never environment, never logs (char counts only). Off by
    # default. Runs under strict offline too (the inherited process guard
    # denies the child's network sockets; local speech-dispatcher IPC
    # stays) — the deliberate deviation from text_hook, whose arbitrary
    # user code is refused. A machine without spd-say simply does not
    # speak; the config warning names the key.
    "speech_readback": False,
}

# The device row's vocabulary — the one home for the fact (#1080). The
# GUI's Device radios are built from it and the enum check further down
# reads it; the DEFAULTS comment points here instead of re-spelling it.
# The GPU subset that demands a GPU proof is toolchain.GPU_DEVICES' own
# declaration — a different fact, not a copy of this one.
DEVICE_VALUES = ("auto", "cuda", "rocm", "cpu")

# Per-engine commit-lag floors (#288 install-tools walk, 2026-12-15): a lag
# under ~2.5 s commits words before Whisper's first-sentence context forms
# and before TDT's clipped-window re-decodes settle — the walk saw flipped
# readings, duplicates and dropped words at 0.5 s. Granite's blob gate only
# commits a reading that survives a re-decode, so it tolerates a shorter
# lag. Sessions clamp a short configured value to the floor; the settings
# spin offers none below it (saving Settings then stores the floored
# value).
# Cohere's floor is #753's measurement (2026-12-28), not the word-gate
# precedent it started at: its chat-template readings prefix-match best at
# 1.5 s (0.87 word-match on the long fixture — the sweep's peak), and
# holding longer drifts (2.5 s committed a duplicated word, 3.5 s a dropped
# one), so the hold that stabilises the CTC/TDT engines destabilises
# cohere's re-decodes. 1.5 s is also the only clean lag on both fixtures
# (WER 0.000 long, 0.050 pause); lower (0.5–1.2) churns the boundary.
COMMIT_LAG_FLOORS_S = {"whisper": 2.5, "granite": 0.5, "parakeet": 2.5, "cohere": 1.5}


def commit_lag_floor_for(engine: str) -> float:
    """The minimum commit lag for `engine` — an unknown engine takes
    whisper's floor. The session (commit_lag_for) and the settings spin
    share this one owner (#783), so the control's minimum and the session's
    clamp cannot diverge."""
    return COMMIT_LAG_FLOORS_S.get(engine, COMMIT_LAG_FLOORS_S["whisper"])


def commit_lag_for(configured: float, engine: str) -> float:
    """Apply the engine minimum, using Whisper for unknown engines."""
    return max(configured, commit_lag_floor_for(engine))


# Per-engine model config key: whisper keeps its model in the generic
# model_name; the torch-chain engines use <engine>_model. One owner so the
# report, the cache check and the ladder read the same key — and the same
# default from DEFAULTS — as the rest of the package (#783).
ENGINE_MODEL_KEYS = {
    "whisper": "model_name",
    "granite": "granite_model",
    "parakeet": "parakeet_model",
    "cohere": "cohere_model",
}


def model_key_for(engine: str) -> str:
    """The config key holding `engine`'s model name."""
    return ENGINE_MODEL_KEYS.get(engine, "model_name")


def default_model_for(engine: str) -> str:
    """DEFAULTS' model for `engine` — the single source of truth (#783)."""
    return str(DEFAULTS[model_key_for(engine)])


# Per-engine session defaults (#752): the values each engine's cost structure
# justifies, applied to a session strictly below an explicit user key and the
# env override. #753 measured and finalised the cohere bundle (2026-12-28);
# change a line here only with fresh evidence.
ENGINE_DEFAULTS: dict[str, dict[str, object]] = {
    "cohere": {
        # Cohere decodes conditionally — a fixed chat template carries the
        # language and the transcript mode (cohere_asr) — and #753's
        # measurement (2026-12-28) confirmed the 1.2 s spacing on gate
        # stability, not cost: at the shared 0.9 s cadence its re-decodes
        # churn measurably (long-fixture WER 0.000 → 0.103, word-match
        # 0.87 → 0.70), while the rounds themselves are modest (166–338 ms
        # CPU, 38–78 ms GPU — well under either cadence). The spacing is
        # what stabilises the chat-template readings.
        "transcribe_every_s": 1.2,
    },
}

# Which engines honour which shared control (#752): one applicability
# registry behind the grey-out rule — a control the selected engine cannot
# honour disables instead of posing as a false affordance. A key absent here
# applies to every engine. The whisper-only set is #274 step 5 / #288's
# greyed controls, codified; #752's audit of the remaining controls found no
# other enabled-but-not-honoured case (prompt_tail_words is whisper-only in
# consumption but has no GUI control — config/env only).
ENGINE_SCOPE: dict[str, frozenset[str]] = {
    # faster-whisper decode options — CTranslate2 knobs with no equivalent
    # in the torch-chain engines (their model cards carry no prompt/context
    # API: the granite/parakeet/cohere asr modules).
    "no_repeat_ngram_size": frozenset({"whisper"}),
    "condition_on_previous_text": frozenset({"whisper"}),
    # CTranslate2's CPU-side bookkeeping (models.py); the torch engines run
    # their own thread pools.
    "cpu_threads": frozenset({"whisper"}),
    # Hotword injection: only the whisper decode takes them — the adapter
    # engines document no hotword injection (their asr modules).
    "hotwords": frozenset({"whisper"}),
    "hotwords_file": frozenset({"whisper"}),
    # Language hint: whisper takes every code (and picks the model family);
    # Cohere's API a fixed set; granite/parakeet accept none (verified
    # against their processors — see _rebuild_lang_combo).
    "language": frozenset({"whisper", "cohere"}),
}


def _env_bool(raw: str) -> bool:
    return raw.strip().lower() in ("1", "true", "yes", "on")


def _env_list(raw: str) -> list[str]:
    return [e.strip() for e in re.split(r"[,;]", raw) if e.strip()]


def _env_lines(raw: str) -> list[str]:
    """Lines-only list for keys whose file contract is lines-only (#873):
    one entry per line, entries separated by newlines — a comma or
    semicolon inside a line is content, exactly as in the file channel.
    The comma/semicolon split of _env_list belongs to the comma-list keys
    (fillers) only."""
    return [e.strip() for e in raw.splitlines() if e.strip()]


# Environment variable -> config key (quick overrides).
_ENV_MAP: dict[str, tuple[str, Callable[[str], object]]] = {
    "DICTATE_STRICT_OFFLINE": (
        "strict_offline",
        lambda raw: raw.strip().lower() not in ("0", "false", "no", "off"),
    ),
    "DICTATE_ENGINE": ("engine", str),
    "DICTATE_MODEL": ("model_name", str),
    "DICTATE_GRANITE_MODEL": ("granite_model", str),
    "DICTATE_PARAKEET_MODEL": ("parakeet_model", str),
    "DICTATE_COHERE_MODEL": ("cohere_model", str),
    "DICTATE_LANG": ("language", str),
    "DICTATE_COHERE_LANG": ("cohere_language", str),
    "DICTATE_DEVICE": ("device", str),
    "DICTATE_INPUT": ("input_device", str),
    "DICTATE_TYPE_MS": ("type_ms", int),
    "DICTATE_CLIPBOARD_RESTORE_S": ("clipboard_restore_s", float),
    "DICTATE_PILL_MODE": ("pill_mode", _env_bool),
    "DICTATE_REPLACE_AT_END": ("replace_at_end", _env_bool),
    "DICTATE_COPY_ON_END": ("copy_on_end", _env_bool),
    "DICTATE_CPU_THREADS": ("cpu_threads", int),
    "DICTATE_RESIDENT_ENGINE": ("resident_engine", _env_bool),
    "DICTATE_HOLDER_IDLE_S": ("holder_idle_s", float),
    "DICTATE_COMMIT_LAG_S": ("commit_lag_s", float),
    "DICTATE_TRANSCRIBE_EVERY_S": ("transcribe_every_s", float),
    "DICTATE_SILENCE_TIMEOUT_S": ("silence_timeout_s", float),
    "DICTATE_NO_REPEAT_NGRAM_SIZE": ("no_repeat_ngram_size", int),
    "DICTATE_CONDITION_ON_PREVIOUS_TEXT": ("condition_on_previous_text", _env_bool),
    "DICTATE_HOTWORDS": ("hotwords", str),
    "DICTATE_HOTWORDS_FILE": ("hotwords_file", str),
    "DICTATE_TAILS_FILE": ("hallucination_tails_file", str),
    "DICTATE_CLEANUP": ("cleanup_text", _env_bool),
    "DICTATE_CLEANUP_FILLERS": ("cleanup_fillers", _env_list),
    "DICTATE_CLEANUP_FILLERS_FILE": ("cleanup_fillers_file", str),
    "DICTATE_CLEANUP_RULES": ("cleanup_rules", _env_lines),
    "DICTATE_CLEANUP_RULES_FILE": ("cleanup_rules_file", str),
    "DICTATE_CLEANUP_MODEL": ("cleanup_model", _env_bool),
    "DICTATE_REPLACEMENTS": ("replacements", _env_lines),
    "DICTATE_REPLACEMENTS_FILE": ("replacements_file", str),
    "DICTATE_VOICE_COMMANDS": ("voice_commands", _env_bool),
    "DICTATE_VOICE_COMMANDS_FILE": ("voice_commands_file", str),
    "DICTATE_TEXT_HOOK": ("text_hook", str),
    "DICTATE_TEXT_HOOK_TIMEOUT_S": ("text_hook_timeout_s", float),
    "DICTATE_DUCK_VOLUME_PCT": ("duck_volume_pct", int),
    "DICTATE_DUCK_RAMP_MS": ("duck_ramp_ms", int),
    "DICTATE_DIAGNOSTICS": ("diagnostics", _env_bool),
    "DICTATE_DEBUG_HEAD": ("debug_head", _env_bool),
    "DICTATE_LOG_DECODED_TEXT": ("log_decoded_text", _env_bool),
    "DICTATE_TRANSCRIPT_HISTORY": ("transcript_history", _env_bool),
    "DICTATE_HISTORY_RETENTION": ("history_retention", str),
    "DICTATE_SPEECH_READBACK": ("speech_readback", _env_bool),
}


def read_corrections(target: Path, *, missing_ok: bool = False) -> str:
    """Read a regular UTF-8 file. Settings can create a missing list on Save."""
    try:
        mode = target.stat().st_mode
    except FileNotFoundError:
        if missing_ok:
            return ""
        raise
    if not stat.S_ISREG(mode):
        raise OSError("Expected a regular corrections file")
    return target.read_text(encoding="utf-8")


def correction_entries(
    inline: str | list[str], text: str, *, full_lines: bool = False
) -> list[str]:
    """Merge inline entries and file lines, preserving the first spelling and order.

    The default comment rule (the hotwords contract, shared by tails and
    fillers) cuts each FILE line at the first '#' anywhere in it, while inline
    values are stripped only. With ``full_lines`` the line contract of
    ``cleanup_rule_entries`` and ``replacement_entries`` applies instead
    (#463): inline entries and file lines are treated identically — a '#' at
    the start of a stripped line starts a comment, the rest is verbatim — and
    a string inline splits on lines rather than commas.
    """
    if isinstance(inline, str):
        values = inline.splitlines() if full_lines else re.split(r"[,;]", inline)
    else:
        values = inline
    entries = [str(value).strip() for value in values]
    if full_lines:
        # The parsers treat inline entries and file lines identically: skip
        # blanks and leading-# lines, keep the rest verbatim.
        entries = [e for e in entries if not e.startswith("#")]
        entries.extend(
            line.strip()
            for line in text.splitlines()
            if line.strip() and not line.strip().startswith("#")
        )
    else:
        entries.extend(line.partition("#")[0].strip() for line in text.splitlines())
    unique: dict[str, str] = {}
    for entry in entries:
        if entry:
            unique.setdefault(entry.casefold(), entry)
    return list(unique.values())


def cleanup_rule_entries(
    inline: object, text: str
) -> tuple[list[tuple[str, str]], int]:
    """Parse cleanup rule lines into ``(rules, malformed_count)``.

    Each line is ``drop-after: <phrase>`` or ``keep-after: <phrase>`` (the
    directive is case-insensitive; a blank line or a line starting with '#'
    is ignored). Inline entries come first, then file lines. Malformed lines
    are only counted — their content is never logged (the loaders' contract).
    A phrase may contain ':' (only the first one splits the directive).
    """
    if isinstance(inline, str):
        inline_lines = inline.splitlines()
    elif isinstance(inline, list):
        inline_lines = [str(value) for value in inline]
    else:
        inline_lines = []
    rules: list[tuple[str, str]] = []
    bad = 0
    for line in inline_lines + text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        directive, sep, phrase = line.partition(":")
        directive = directive.strip().lower()
        phrase = phrase.strip()
        if not sep or directive not in ("drop-after", "keep-after") or not phrase:
            bad += 1
            continue
        rules.append((directive, phrase))
    return rules, bad


def replacement_entries(inline: object, text: str) -> tuple[list[tuple[str, str]], int]:
    """Parse substitution lines into ``(replacements, malformed_count)``.

    Each line is ``from => to``: the first "=>" splits source from target,
    the target may be empty (the phrase is then removed), and both sides are
    stripped. A blank line or a line starting with '#' is ignored. Inline
    entries come first, then file lines. Malformed lines (no separator or an
    empty source) are only counted — their content is never logged (the
    loaders' contract). A side may contain ',' (lines split on lines only).
    """
    if isinstance(inline, str):
        inline_lines = inline.splitlines()
    elif isinstance(inline, list):
        inline_lines = [str(value) for value in inline]
    else:
        inline_lines = []
    pairs: list[tuple[str, str]] = []
    bad = 0
    for line in inline_lines + text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        source, sep, target = line.partition("=>")
        source = source.strip()
        target = target.strip()
        if not sep or not source:
            bad += 1
            continue
        pairs.append((source, target))
    # First rule wins for a repeated source (case-insensitive), the same
    # contract correction_entries uses for plain words.
    unique: dict[str, tuple[str, str]] = {}
    for pair in pairs:
        unique.setdefault(pair[0].casefold(), pair)
    return list(unique.values()), bad


def user_config_path() -> Path:
    return xdg_base("XDG_CONFIG_HOME", ".config") / "type-as-you-speak" / "config.toml"


def monitor_conf_path() -> Path:
    """The per-user UI-state INI (``monitor.conf``) next to config.toml —
    the settings window, the Monitor, the pill, keybind and doctor all read
    and write this one file, so the path has one owner (#807). Deliberately
    not the engine's config.toml: desktop-binding chrome stays out of the
    engine config. An explicit path (not ``QSettings(org, app)``) so the
    file is resolved from the *current* XDG_CONFIG_HOME on every access:
    the org/app form caches its storage process-wide and would ignore a
    changed environment."""
    return user_config_path().parent / "monitor.conf"


def backup_user_config() -> Path | None:
    """#1072: a byte copy of the current config file under the .bak-
    naming — what the save path does before it writes over a file that
    could not be parsed. Returns None when there was no file to back up.
    The backup is a plain byte copy, so an overwrite is always reversible
    by hand."""
    import time

    path = user_config_path()
    if not path.is_file():
        return None
    base = path.name + ".bak-" + time.strftime("%Y%m%d-%H%M%S")
    backup = path.with_name(base)
    # Two episodes inside one second must not lose the earlier backup:
    # a taken name steps to -1, -2, …
    step = 1
    while backup.exists():
        backup = path.with_name(f"{base}-{step}")
        step += 1
    shutil.copy2(path, backup)
    return backup


def reset_to_defaults(sample_text: str) -> Path | None:
    """Overwrite the user config with the shipped sample, backing up the
    current file first. Returns the backup path, or None when there was
    no config to back up. The backup is a plain byte copy, so a reset is
    always reversible by hand."""
    backup = backup_user_config()
    path = user_config_path()
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    path.write_text(sample_text, encoding="utf-8")
    return backup


def _flatten(data: dict) -> dict:
    """Top-level keys with one level of [group] nesting flattened away —
    ``[model] name = …`` style grouping reads as bare keys. The load path
    and the warning path share this so both see exactly the same keys
    (#807: one owner of the flattening)."""
    flat = {}
    for k, v in data.items():
        if isinstance(v, dict):
            flat.update(v)
        else:
            flat[k] = v
    return flat


# The on-screen fragment's clip (#1072) — long enough to recognise the
# line in the callout, short enough to read there; and the ceiling on the
# lines an array continuation may span before the fragment is called
# broken.
_SALVAGE_CLIP = 60
_SALVAGE_MAX_CONTINUATION = 20

# Which keys carry a closed vocabulary (#1072). A file value outside the
# vocabulary names no setting the app can honour — the callout says so
# instead of the value falling back in silence. Each vocabulary has its
# one home: the engine's is the registry (engines.names()), the device
# row's is DEVICE_VALUES beside DEFAULTS.
_ENUM_KEYS = ("engine", "device")


def _enum_value_ok(key: str, value: str) -> bool:
    """Can the app honour this value? The engine check rides the
    resolution's normalisation (strip + lower against the registry, so a
    value the app WOULD honour is never called out); the device check is
    DEVICE_VALUES' — the row's one vocabulary."""
    if key == "engine":
        return value.strip().lower() in _engines.names()
    return value in DEVICE_VALUES


def _line_of_key(path: Path, key: str) -> int | None:
    """The file's first line naming the key — the callout's "where" for
    a value that parses but cannot be honoured (tomllib gives no
    positions, and the salvage walker only runs on a failed parse)."""
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        return None
    pattern = re.compile(rf'^\s*(?:{re.escape(key)}|"{re.escape(key)}")\s*=')
    for i, line in enumerate(text.splitlines(), 1):
        if pattern.match(line):
            return i
    return None


def _clip_fragment(text: str) -> str:
    """The fragment of a broken line, clipped for the callout. The
    fragment carries the file's own text and stays on the user's screen —
    config_warnings keeps its redaction contract for everything that
    leaves the machine."""
    flat = " ".join(text.split())
    return flat if len(flat) <= _SALVAGE_CLIP else flat[: _SALVAGE_CLIP - 1] + "…"


def _salvage_user_config(path: Path) -> tuple[dict, list[dict]]:
    """#1072: recover what a file that cannot be parsed whole still
    supplies. The config is flat — top-level ``key = value`` lines with
    comments — so the salvage walks the lines: a valid pair parses with
    tomllib and type-checks against DEFAULTS (a recovered value keeps its
    type), an unreadable line is recorded with its number and clipped
    fragment for the callout, and a bracket-spanning array is followed to
    its close. Unknown keys are ignored as always (the warnings'
    territory); a file with nothing recoverable returns the empty dict
    the all-or-nothing path returned before."""
    recovered: dict = {}
    problems: list[dict] = []
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        return recovered, problems
    import tomllib

    lines = text.splitlines()
    index = 0
    while index < len(lines):
        raw = lines[index]
        line_no = index + 1
        index += 1
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            continue
        match = re.match(r'^([A-Za-z0-9_-]+|"[^"]+")\s*=', stripped)
        if match is None:
            problems.append(
                {
                    "key": None,
                    "line": line_no,
                    "fragment": _clip_fragment(stripped),
                    "reason": "unreadable",
                }
            )
            continue
        key = match.group(1)
        plain_key = key.strip('"')
        fragment = stripped[match.end() :].strip()
        # An array spanning lines is one value: follow the brackets.
        consumed = 0
        while (
            (
                fragment.count("[") > fragment.count("]")
                or fragment.count("{") > fragment.count("}")
            )
            and index < len(lines)
            and consumed < _SALVAGE_MAX_CONTINUATION
        ):
            fragment += " " + lines[index].strip()
            index += 1
            consumed += 1
        try:
            parsed = tomllib.loads(f"{key} = {fragment}")
        except Exception:
            problems.append(
                {
                    "key": plain_key,
                    "line": line_no,
                    "fragment": _clip_fragment(fragment),
                    "reason": "unreadable",
                }
            )
            continue
        value = parsed[plain_key]
        if plain_key not in DEFAULTS:
            continue  # the warnings' territory, ignored as always
        expectation = _type_expectation(value, DEFAULTS[plain_key])
        if expectation is not None:
            problems.append(
                {
                    "key": plain_key,
                    "line": line_no,
                    "fragment": _clip_fragment(fragment),
                    "reason": "wrong-type",
                    "expected": expectation,
                }
            )
            continue
        # #1072: the value parses but names nothing the app can honour —
        # the setting keeps its default like a broken line does, and the
        # callout names the valid set.
        if plain_key in _ENUM_KEYS and not _enum_value_ok(plain_key, str(value)):
            problems.append(
                {
                    "key": plain_key,
                    "line": line_no,
                    "fragment": _clip_fragment(fragment),
                    "reason": "unknown-value",
                }
            )
            continue
        recovered[plain_key] = value
    return recovered, problems


def config_problems() -> list[dict]:
    """#1072: the settings the user's file could not supply — the feed
    for the settings window's callout (what the config specifies, what is
    valid, where). Two ways a setting goes unsupplied: the file failed to
    parse whole (the salvage records each unreadable line), or the file
    parses but a value names nothing the app can honour (an unknown
    engine or device — the resolution would fall back in silence). An
    odd-but-valid value stays config_warnings' territory. The fragments
    carry the file's own text — the callout shows them on the user's
    screen, and this list must never reach logs, doctor output or bug
    reports."""
    p = user_config_path()
    if not p.is_file():
        return []
    try:
        import tomllib

        with open(p, "rb") as f:
            data = tomllib.load(f)
    except Exception:
        return _salvage_user_config(p)[1]
    problems: list[dict] = []
    flat = _flatten(data)
    for key in _ENUM_KEYS:
        value = flat.get(key)
        if not isinstance(value, str) or _enum_value_ok(key, value):
            continue
        problems.append(
            {
                "key": key,
                "line": _line_of_key(p, key),
                "fragment": _clip_fragment(value),
                "reason": "unknown-value",
            }
        )
    return problems


def _load_user_config() -> dict:
    p = user_config_path()
    if not p.is_file():
        return {}
    try:
        import tomllib

        with open(p, "rb") as f:
            data = tomllib.load(f)
    except Exception:
        # #1072: the file failed whole — recover the lines that parse
        # rather than falling back to bare defaults.
        return _salvage_user_config(p)[0]
    return _flatten(data)


def user_set_keys() -> set[str]:
    """The config keys the user's file sets explicitly (#752). The settings
    window reads this to tell a user choice from an engine default — Save
    writes spin values, and a default must never be flattened into a
    choice."""
    return set(_load_user_config())


def load_config(engine: str | None = None) -> dict:
    cfg = {k: (list(v) if isinstance(v, list) else v) for k, v in DEFAULTS.items()}
    user = _load_user_config()
    for k, v in user.items():
        if k in cfg:
            cfg[k] = v
    for env, (key, conv) in _ENV_MAP.items():
        if env in os.environ:
            raw = os.environ[env]
            try:
                cfg[key] = conv(raw)
            except (ValueError, TypeError):
                pass
    if not isinstance(cfg["strict_offline"], bool):
        cfg["strict_offline"] = True
    # Resolve the session engine: the caller's candidate (the GUI reads a
    # view before the switch is saved) or the config/env's engine. An
    # unknown engine (typo, or a config written for a not-yet-installed
    # engine) falls back to whisper — a session must never brick on it.
    resolved = cfg.get("engine") if engine is None else engine
    resolved = str(resolved).strip().lower()
    if resolved not in _engines.names():
        resolved = "whisper"
    # Per-engine session defaults (#752): applied after the user file and
    # the env, so they fill only the keys the user has not set — explicit-
    # set detection reads the raw user dict, env-set keys stay the env's.
    env_keys = {key for env, (key, _) in _ENV_MAP.items() if env in os.environ}
    for key, value in ENGINE_DEFAULTS.get(resolved, {}).items():
        if key not in user and key not in env_keys:
            cfg[key] = value
    cfg["engine"] = resolved
    return cfg


def _type_expectation(value: object, default: object) -> str | None:
    """None when the value fits the DEFAULTS type, else the expected shape.

    Numeric slots are checked against what the expectation text promises:
    an int slot takes a whole number — a float there is a type error, and
    the env path rejects it the same way (its int conversion fails); a
    float slot also accepts an int. Booleans never count as numbers, even
    though Python says bool is an int."""
    if isinstance(default, bool):
        ok, expect = isinstance(value, bool), "true or false"
    elif isinstance(default, int):
        ok = isinstance(value, int) and not isinstance(value, bool)
        expect = "a whole number"
    elif isinstance(default, float):
        ok = isinstance(value, (int, float)) and not isinstance(value, bool)
        expect = "a number"
    elif isinstance(default, str):
        ok, expect = isinstance(value, str), "text"
    elif isinstance(default, list):
        ok, expect = isinstance(value, list), "a list"
    else:
        return None
    return None if ok else expect


def config_warnings() -> list[str]:
    """Surface configuration problems that load_config() would silently absorb (#436).

    Additive signal only: load_config()'s behaviour is untouched — unknown
    keys are still dropped, failed env overrides still fall back, a broken
    file still recovers via the defaults. Redaction-safe: a warning names
    keys, env var names and TOML positions, never values — values can be
    hotwords, credentials or private paths."""
    warnings: list[str] = []
    p = user_config_path()
    flat = None
    if p.is_file():
        import tomllib

        try:
            with open(p, "rb") as f:
                data = tomllib.load(f)
        except Exception as error:
            # tomllib's messages are position-only ("at line X, column Y")
            # and never echo the file's content; the path is the user's own.
            warnings.append(f"could not parse {p}: {error}")
        else:
            flat = _flatten(data)
            for key in sorted(flat):
                if key not in DEFAULTS:
                    warnings.append(f"unknown setting '{key}' in {p} - ignored")
                    continue
                expectation = _type_expectation(flat[key], DEFAULTS[key])
                if expectation:
                    warnings.append(
                        f"'{key}' in {p} has the wrong type - expected {expectation}"
                    )
    # The effective engine (env wins over the file) must be a known name.
    raw_engine = os.environ.get("DICTATE_ENGINE")
    if raw_engine is None and flat is not None:
        raw_engine = flat.get("engine")
    if raw_engine is not None:
        name = str(raw_engine).strip().lower()
        if name not in _engines.names():
            warnings.append(
                f"unknown engine '{_engines.diagnostic_model(name)}' - falling back to 'whisper'"
            )
    # Env overrides: name the variable and the key, never the raw value.
    for env, (key, conv) in _ENV_MAP.items():
        if env not in os.environ:
            continue
        try:
            conv(os.environ[env])
        except (ValueError, TypeError):
            kinds: dict[object, str] = {int: "whole number", float: "number"}
            kind = kinds.get(conv, "value")
            warnings.append(
                f"{env} is not a valid {kind} for '{key}' - keeping the configured value"
            )
    # The user text hook (#456): the effective path (env wins over the
    # file, exactly like the engine above) must exist and be executable.
    # The warning names the key and the source, never the path - a path
    # can be private - and load_config()'s value stands: the session
    # injects the original text whenever the hook fails, so a bad path
    # never bricks a session. A non-string value is already reported by
    # the type check above, so only strings are validated here.
    raw_hook = os.environ.get("DICTATE_TEXT_HOOK")
    source = "from DICTATE_TEXT_HOOK"
    if raw_hook is None and flat is not None:
        raw_hook = flat.get("text_hook")
        source = f"in {p}"
    if isinstance(raw_hook, str) and raw_hook.strip():
        hook = Path(raw_hook).expanduser()
        if not hook.is_file():
            warnings.append(
                f"'text_hook' {source} does not point to an existing file - the hook will not run"
            )
        elif not os.access(hook, os.X_OK):
            warnings.append(
                f"'text_hook' {source} is not executable - the hook will not run"
            )
    # The resident engine (#427): opt-in, Linux-only (flock + AF_UNIX + the
    # process guard); every registered engine is a valid holder engine
    # (maintainer decision 2026-12-28, recorded on #427). The warning names
    # the key, never a value, and load_config()'s behaviour is untouched:
    # the key simply has no effect where it cannot work.
    # One load_config() call serves both checks below (#807: it used to
    # run twice more, parsing the config a third time per surface).
    cfg = load_config()
    if cfg.get("resident_engine"):
        if os.name != "posix" or not hasattr(socket, "AF_UNIX"):
            warnings.append(
                "resident_engine is Linux-only (flock + AF_UNIX + the process "
                "guard) - ignored on this platform"
            )
    # Speech readback (#441): opt-in; a machine without the speech stack
    # simply does not speak, but an enabled key deserves the visible
    # "enabled but will not run" signal. The warning names the key and the
    # tool — load_config()'s value stands either way (env wins over the
    # file, exactly like the engine above).
    if cfg.get("speech_readback") and not shutil.which("spd-say"):
        warnings.append(
            "speech_readback is enabled but spd-say (speech-dispatcher) "
            "was not found - readback will not sound"
        )
    return warnings


def corrections_warnings() -> list[str]:
    """#897: the doctor/status surface of the runtime's malformed-count
    contract (#872): each corrections file with a line grammar is checked
    with the same parser the session's loader uses, and the malformed-line
    count reported per label — counts only, never line content. Files
    without a grammar (hotwords, tails, fillers: every non-empty line is a
    valid entry) have nothing to count; the inline entries are checked
    exactly as the session's loader sees them; a missing file is reported
    as missing — a valid state (#958) whose inline entries are still
    checked — and an unreadable file, one that exists but cannot be read,
    is reported by exception type only."""
    from . import commands

    cfg = load_config()
    warnings: list[str] = []
    for label, path_key, inline, parse in (
        (
            "cleanup rules",
            "cleanup_rules_file",
            cfg.get("cleanup_rules"),
            cleanup_rule_entries,
        ),
        (
            "replacements",
            "replacements_file",
            cfg.get("replacements"),
            replacement_entries,
        ),
        ("voice commands", "voice_commands_file", [], commands.parse_entries),
    ):
        raw = str(cfg.get(path_key) or "").strip()
        if not raw:
            # No file configured: the inline entries are the whole list.
            _entries, bad = parse(inline, "")
            if bad:
                warnings.append(f"{label}: {bad} malformed line(s) skipped")
            continue
        path = Path(raw).expanduser()
        try:
            text = read_corrections(path)
        except FileNotFoundError:
            # #958: a missing file is a valid state — the inline entries
            # are the whole list, exactly as with no file configured —
            # but the signal stays: a typo'd path is still reported.
            warnings.append(f"{label} file {path} missing")
            text = ""
        except (OSError, UnicodeError, RuntimeError) as exc:
            warnings.append(f"{label} file {path} unreadable ({type(exc).__name__})")
            continue
        _entries, bad = parse(inline, text)
        if bad:
            warnings.append(f"{label} file {path}: {bad} malformed line(s) skipped")
    return warnings
