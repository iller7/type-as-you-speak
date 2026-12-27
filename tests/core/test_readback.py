"""Speech readback (#441): the optional spoken confirmation of dictation.

The contract under test, settled in the #441 design decision comment:

- off unless ``speech_readback`` is on (config key, default False;
  ``DICTATE_SPEECH_READBACK`` env override);
- the session stashes the LAST DELIVERED segment at delivery time; the
  readback speaks a confirmation of what was just captured, not the whole
  transcript;
- cmd_start fires it AFTER the duck is fully restored — deterministic
  ordering, the readback never fights the duck — and only on the delivered
  (exit 0) path; cancelled, overrun and crashed sessions never speak;
- the text travels to ``spd-say`` pipe mode on the child's stdin only —
  never argv, never environment, never logs (char counts only);
- SSIP injection guard: pipe mode interprets a line starting with ``!-!``
  as a daemon command, so a payload beginning with that marker is
  neutralised before it rides the pipe;
- fire-and-forget: a detached child (``start_new_session=True``) with
  DEVNULL stdio; launch/handoff failures log the exception type only and
  never raise — the session never lingers on synthesis;
- dry-run skips (no side effects); a missing ``spd-say`` degrades quietly
  (a config warning names the key when the feature is enabled);
- runs under strict offline — the deliberate deviation from the text hook
  (#456): the hook runs arbitrary user code and is refused; readback runs
  a fixed local toolchain whose network sockets the inherited seccomp
  guard denies, while local AF_UNIX speech-dispatcher IPC stays.

Subprocess is mocked throughout; every fixture string is synthetic. No
test ever synthesises or records real audio."""

import shutil
import subprocess
from types import SimpleNamespace

import pytest

from type_as_you_speak import (
    config,
    engine,
    lifecycle,
    readback,
    runtime,
    session_log,
    system,
)


# ---- the config key -------------------------------------------------------------


def _write_config(text: str) -> None:
    p = config.user_config_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


def test_readback_is_off_by_default():
    # The acceptance criteria ask for an opt-in key, off unless asked for.
    assert config.DEFAULTS["speech_readback"] is False
    assert runtime.SPEECH_READBACK is False
    assert config._ENV_MAP["DICTATE_SPEECH_READBACK"][0] == "speech_readback"


def test_env_override_enables_readback(monkeypatch):
    monkeypatch.setenv("DICTATE_SPEECH_READBACK", "1")
    assert config.load_config()["speech_readback"] is True
    monkeypatch.setenv("DICTATE_SPEECH_READBACK", "0")
    assert config.load_config()["speech_readback"] is False


def test_a_wrong_typed_readback_value_warns_and_names_the_key():
    _write_config('speech_readback = "yes"\n')
    warnings = config.config_warnings()
    assert any("speech_readback" in w for w in warnings), warnings


def test_enabled_readback_without_spd_say_warns(monkeypatch):
    # The "enabled but will not run" shape (the text_hook / resident_engine
    # precedent): the warning names the key and the tool, never a value.
    monkeypatch.setenv("DICTATE_SPEECH_READBACK", "1")
    monkeypatch.setattr(shutil, "which", lambda name: None)
    warnings = config.config_warnings()
    assert any("speech_readback" in w and "spd-say" in w for w in warnings), warnings


def test_enabled_readback_with_spd_say_does_not_warn(monkeypatch):
    monkeypatch.setenv("DICTATE_SPEECH_READBACK", "1")
    monkeypatch.setattr(shutil, "which", lambda name: "/usr/bin/spd-say")
    assert config.config_warnings() == []


def test_disabled_readback_never_warns_about_spd_say(monkeypatch):
    # Off means off — no warning noise on a machine without the stack.
    monkeypatch.setattr(shutil, "which", lambda name: None)
    assert config.config_warnings() == []


# ---- the readback module ---------------------------------------------------------


@pytest.fixture
def env(monkeypatch):
    """Readback enabled, stash clean, Popen mocked, tool pinned, logs captured.

    Returns a namespace with ``readback`` (the module), ``spawned`` (the
    kwargs of every Popen call), ``written`` (every stdin write) and
    ``logs`` (session_log lines)."""
    monkeypatch.setattr(runtime, "SPEECH_READBACK", True)
    readback._pending = None

    spawned: list[dict] = []
    written: list[str] = []
    logs: list[str] = []

    def fake_popen(args, **kwargs):
        spawned.append({"args": args, **kwargs})
        return SimpleNamespace(
            stdin=SimpleNamespace(write=written.append, close=lambda: None)
        )

    # Patch the module attribute on readback's own subprocess reference so
    # the global subprocess module stays untouched for the rest of the suite.
    monkeypatch.setattr(
        readback,
        "subprocess",
        SimpleNamespace(
            Popen=fake_popen, PIPE=subprocess.PIPE, DEVNULL=subprocess.DEVNULL
        ),
    )
    monkeypatch.setattr(shutil, "which", lambda name: "/usr/bin/spd-say")
    monkeypatch.setattr(session_log, "log", logs.append)
    return SimpleNamespace(
        readback=readback, spawned=spawned, written=written, logs=logs
    )


def test_set_pending_is_gated_by_the_key(monkeypatch, env):
    env.readback.set_pending("hello there")
    assert env.readback._pending == "hello there"
    # Off means the stash is never filled — nothing can fire later.
    monkeypatch.setattr(runtime, "SPEECH_READBACK", False)
    env.readback._pending = None
    env.readback.set_pending("hello there")
    assert env.readback._pending is None


def test_fire_spawns_pipe_mode_and_writes_stdin(env):
    env.readback.set_pending("Hello world.")
    env.readback.fire()
    assert len(env.spawned) == 1
    call = env.spawned[0]
    # Pipe mode: the text rides stdin, argv carries only the tool and the
    # mode flag. Detached, no stdio — the session never waits for speech.
    assert call["args"] == ["/usr/bin/spd-say", "-e"]
    assert call["start_new_session"] is True
    assert call["stdout"] == subprocess.DEVNULL
    assert call["stderr"] == subprocess.DEVNULL
    assert env.written == ["Hello world.\n"]


def test_text_never_rides_argv_or_environment(env):
    phrase = "synthetic private phrase"
    env.readback.set_pending(phrase)
    env.readback.fire()
    assert all(phrase not in str(arg) for arg in env.spawned[0]["args"])
    # No env override: the child inherits the session environment (it must
    # integrate with the user's audio stack); the privacy boundary is the
    # stdin-only text channel, not env minimisation.
    assert "env" not in env.spawned[0]


def test_ssip_marker_is_neutralised(env):
    # Pipe mode reads a leading "!-!" line as a raw daemon command. Dictated
    # text is always one line (text.norm), so the only vector is a segment
    # that literally starts with the marker — neutralise it with a space.
    env.readback.set_pending("!-!set-name synthetic")
    env.readback.fire()
    assert env.written == [" !-!set-name synthetic\n"]


def test_dry_run_skips(env, monkeypatch):
    # Dry-run means no side effects — the same convention as ducking and
    # notifications (system._dry).
    monkeypatch.setenv("DICTATE_DRY_RUN", "1")
    env.readback.set_pending("Hello world.")
    env.readback.fire()
    assert env.spawned == []
    assert any("dry" in line for line in env.logs), env.logs


def test_missing_spd_say_skips_quietly(env, monkeypatch):
    # A machine without speech-dispatcher: readback simply does not sound —
    # dictation is never affected, and the log names the reason, not text.
    monkeypatch.setattr(shutil, "which", lambda name: None)
    env.readback.set_pending("Hello world.")
    env.readback.fire()
    assert env.spawned == []
    assert any("spd-say" in line for line in env.logs), env.logs


def test_fire_consumes_the_stash(env):
    # One stash, one fire: cmd_start fires once per session, and a second
    # fire (a re-entry, a test, a future caller) never re-speaks.
    env.readback.set_pending("Hello world.")
    env.readback.fire()
    env.readback.fire()
    assert len(env.spawned) == 1


def test_launch_failure_never_raises(env, monkeypatch):
    def boom(args, **kwargs):
        raise OSError("synthetic launch failure")

    monkeypatch.setattr(
        env.readback,
        "subprocess",
        SimpleNamespace(Popen=boom, PIPE=subprocess.PIPE, DEVNULL=subprocess.DEVNULL),
    )
    env.readback.set_pending("Hello world.")
    env.readback.fire()  # must not raise — the session is already over
    assert any("OSError" in line for line in env.logs), env.logs
    assert not any("Hello world." in line for line in env.logs), env.logs


def test_handoff_failure_never_raises(env, monkeypatch):
    def broken_popen(args, **kwargs):
        def explode(_data):
            raise OSError("synthetic pipe gone")

        return SimpleNamespace(stdin=SimpleNamespace(write=explode, close=lambda: None))

    monkeypatch.setattr(
        env.readback,
        "subprocess",
        SimpleNamespace(
            Popen=broken_popen, PIPE=subprocess.PIPE, DEVNULL=subprocess.DEVNULL
        ),
    )
    env.readback.set_pending("Hello world.")
    env.readback.fire()
    assert any("OSError" in line for line in env.logs), env.logs
    assert not any("Hello world." in line for line in env.logs), env.logs


def test_logs_carry_counts_never_text(env):
    # The existing log contract: char counts only — never dictated text.
    phrase = "synthetic private phrase about the quarterly report"
    env.readback.set_pending(phrase)
    env.readback.fire()
    assert any(str(len(phrase)) in line for line in env.logs), env.logs
    assert not any(phrase in line for line in env.logs), env.logs


def test_readback_runs_under_strict_offline(env):
    # The deliberate deviation from the text hook (#456): the hook runs
    # arbitrary user code and is refused under strict offline. Readback runs
    # a fixed local toolchain — the inherited seccomp guard denies its
    # network sockets, local AF_UNIX speech-dispatcher IPC stays. The
    # hermetic conftest keeps strict_offline True; fire anyway.
    assert runtime.CFG.get("strict_offline") is True
    env.readback.set_pending("Hello world.")
    env.readback.fire()
    assert len(env.spawned) == 1


# ---- cmd_start ordering (#441 design point 4) ------------------------------------


@pytest.fixture
def start_env(monkeypatch):
    """cmd_start with every dependency stubbed; records observable order.

    ``result["rc"]`` is what the stubbed engine.main() returns (or raises
    when ``result["boom"]``); ``order`` collects duck/main/fire events."""
    order: list[str] = []
    cfg = {"strict_offline": False, "engine": "whisper", "model_name": "small.en"}
    monkeypatch.setattr(config, "load_config", lambda: dict(cfg))
    monkeypatch.setattr(config, "config_warnings", lambda: [])
    monkeypatch.setattr(system, "_prepare_env", lambda: None)
    monkeypatch.setattr(system, "_reset_capture_state", lambda: None)
    monkeypatch.setattr(system, "_ensure_ydotool_daemon", lambda: None)
    monkeypatch.setattr(system, "_logfile", lambda: "/tmp/synthetic-live.log")
    monkeypatch.setattr(system, "_bounded_log", lambda path: None)
    monkeypatch.setattr(system, "_log_line", lambda msg: order.append(f"log:{msg}"))
    monkeypatch.setattr(
        system, "_duck_restore_stale", lambda: order.append("duck_stale")
    )
    monkeypatch.setattr(system, "_duck_on", lambda pid: order.append("duck_on"))
    monkeypatch.setattr(system, "_duck_off", lambda: order.append("duck_off"))
    monkeypatch.setattr(system, "_remove_pid", lambda pid: True)
    monkeypatch.setattr(lifecycle, "_acquire_lock", lambda name, pid: object())
    monkeypatch.setattr(lifecycle, "_release_lock", lambda lock: None)
    monkeypatch.setattr(lifecycle, "_start_blocked_hint", lambda name, model: "")

    result = {"rc": 0, "boom": False}

    def fake_main():
        order.append("main")
        if result["boom"]:
            raise RuntimeError("synthetic crash")
        return result["rc"]

    monkeypatch.setattr(engine, "main", fake_main)
    monkeypatch.setattr(readback, "fire", lambda: order.append("fire"))
    args = SimpleNamespace(json=False, model=None, engine=None)
    return SimpleNamespace(order=order, result=result, args=args)


def test_readback_fires_after_the_duck_is_restored(start_env):
    # Deterministic ordering (#441): duck on -> session -> pid removed and
    # the duck ramp finished -> readback. The readback never fights the duck.
    lifecycle.cmd_start(start_env.args)
    order = start_env.order
    assert (
        order.index("duck_on")
        < order.index("main")
        < order.index("duck_off")
        < order.index("fire")
    ), order


def test_overrun_and_cancelled_sessions_are_never_read_back(start_env):
    # Exit 2 (overrun) and exit 3 (cancel / nothing delivered) never speak —
    # the duck is still restored; only the readback is gated.
    start_env.result["rc"] = 2
    lifecycle.cmd_start(start_env.args)
    assert "fire" not in start_env.order
    assert "duck_off" in start_env.order
    start_env.order.clear()
    start_env.result["rc"] = 3
    lifecycle.cmd_start(start_env.args)
    assert "fire" not in start_env.order
    assert "duck_off" in start_env.order


def test_a_crashed_session_is_never_read_back(start_env):
    # A crash carries no delivery guarantee — the stash (if any) never
    # reaches the pipe; the duck is still restored.
    start_env.result["boom"] = True
    assert lifecycle.cmd_start(start_env.args) == 2
    assert "fire" not in start_env.order
    assert "duck_off" in start_env.order
