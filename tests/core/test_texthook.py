"""The user text hook (#456): an opt-in, user-provided executable rewrites
the final dictation text in a child process OUTSIDE the dictation process.

The contract under test, settled in #456:

- off unless ``text_hook`` names a path; a blank segment never spawns it;
- refused under strict offline mode (decision 2): the original text is
  injected and the hook never spawns — a user script's network behaviour is
  unverifiable;
- the dictation text travels on the child's stdin only — never argv, never
  added environment, never logs — and the reply on stdout;
- the child's environment is the minimal documented allowlist (decision
  Q3, 2026-12-23): PATH, HOME, LANG, every LC_* locale variable and the
  hook's own DICTATE_TEXT_HOOK* overrides — nothing else is inherited, and
  the child is never run through a shell;
- the timeout bound is configurable (decision Q2, 2026-12-23; default the
  implemented 30 s) with NO automatic retry;
- timeout, spawn/exit failure, oversized or undecodable output and empty
  output all fall back to the ORIGINAL text, never nothing;
- logging carries exception types, exit codes and counts only — never
  script output, never dictated text, never the hook path.

Subprocess is mocked throughout; every fixture string is synthetic."""

import os
import subprocess
from types import SimpleNamespace

import pytest

from type_as_you_speak import config, offline, runtime, session_log, texthook


@pytest.fixture
def hook(monkeypatch, tmp_path):
    """A configured, strict-off hook with a mocked subprocess.run.

    Returns (rewrite, spawned, logs, set_run): ``spawned`` collects the
    kwargs of every run() call; ``set_run`` installs the canned behaviour
    (a callable taking the captured kwargs and returning a CompletedProcess
    stand-in, or raising). Logs capture session_log lines."""
    script = tmp_path / "rewrite.sh"
    script.write_text("#!/bin/sh\ncat\n")
    script.chmod(0o755)
    monkeypatch.setattr(runtime, "TEXT_HOOK", str(script))
    # The hermetic conftest reloads runtime against the default config, so
    # strict_offline is True: turn it off explicitly — running a hook is an
    # explicit opt-out of strict mode (the #456 decision).
    monkeypatch.setitem(runtime.CFG, "strict_offline", False)
    monkeypatch.setattr(offline, "_active", False)

    spawned: list[dict] = []
    logs: list[str] = []
    monkeypatch.setattr(session_log, "log", logs.append)
    behavior = {"run": None}

    def fake_run(args, **kwargs):
        spawned.append({"args": args, **kwargs})
        if behavior["run"] is not None:
            return behavior["run"](spawned[-1])
        return SimpleNamespace(returncode=0, stdout=b"")

    # Patch the module attribute on texthook's own subprocess reference so
    # the global subprocess module stays untouched for the rest of the suite.
    monkeypatch.setattr(
        texthook,
        "subprocess",
        SimpleNamespace(
            run=fake_run,
            TimeoutExpired=subprocess.TimeoutExpired,
            DEVNULL=subprocess.DEVNULL,
            PIPE=subprocess.PIPE,
        ),
    )

    def set_run(fn):
        behavior["run"] = fn

    return texthook.rewrite, spawned, logs, set_run, str(script)


def test_timeout_bound_defaults_to_thirty_seconds():
    # The issue asks for a timeout "on the order of 30 s" per commit, and
    # decision Q2 (2026-12-23) keeps that default while making the bound
    # configurable (text_hook_timeout_s).
    assert runtime.TEXT_HOOK_TIMEOUT_S == 30.0
    assert config.DEFAULTS["text_hook_timeout_s"] == 30.0
    assert texthook.MAX_OUTPUT_BYTES > 0


def test_configured_timeout_reaches_the_spawn(monkeypatch, hook):
    # Decision Q2 (#456): the bound is configurable — whatever the runtime
    # loaded is what bounds the child, not a fixed constant.
    rewrite, spawned, _logs, set_run, _path = hook
    monkeypatch.setattr(runtime, "TEXT_HOOK_TIMEOUT_S", 7.5)
    set_run(lambda call: SimpleNamespace(returncode=0, stdout=b"ok\n"))
    assert rewrite("hello") == "ok"
    assert spawned[0]["timeout"] == 7.5


def test_a_timeout_is_never_retried(hook):
    # Decision Q2 (#456): a script that timed out will not succeed on
    # retry, and retrying only delays the fall-back text — the segment is
    # spawned exactly once, then the original is injected.
    rewrite, spawned, _logs, set_run, _path = hook

    def stalled(call):
        raise subprocess.TimeoutExpired(
            cmd=call["args"], timeout=runtime.TEXT_HOOK_TIMEOUT_S
        )

    set_run(stalled)
    assert rewrite("hello world") == "hello world"
    assert len(spawned) == 1


def test_the_bound_only_tightens_to_the_safe_default():
    # A non-positive bound would mean "no bound" to subprocess — a hung
    # hook must never block injection forever — and an unparseable value
    # must not brick the session. Both fall back to the default bound.
    for bad in (0, -5, float("nan"), float("inf"), "never", None):
        assert runtime._hook_timeout_bound(bad) == 30.0
    assert runtime._hook_timeout_bound(7.5) == 7.5
    assert runtime._hook_timeout_bound(12) == 12.0


def test_hook_off_by_default(monkeypatch):
    monkeypatch.setattr(runtime, "TEXT_HOOK", "")
    monkeypatch.setitem(runtime.CFG, "strict_offline", False)
    logs = []
    monkeypatch.setattr(session_log, "log", logs.append)
    # No spawn machinery installed: rewrite() must not touch subprocess.
    assert texthook.rewrite("hello world") == "hello world"
    assert logs == []


def test_blank_segment_never_spawns_the_hook(monkeypatch, hook):
    rewrite, spawned, _logs, _set, _path = hook
    assert rewrite("") == ""
    assert rewrite("   ") == "   "
    assert spawned == []


def test_strict_offline_refuses_the_hook(monkeypatch, hook):
    # Decision 2 (#456): strict offline refuses the hook — fail closed.
    rewrite, spawned, logs, _set, _path = hook
    monkeypatch.setitem(runtime.CFG, "strict_offline", True)
    assert rewrite("hello world") == "hello world"
    assert spawned == [], "the hook must never spawn under strict offline"
    assert any("refused" in line for line in logs), logs


def test_active_guard_also_refuses_the_hook(monkeypatch, hook):
    # Defence in depth: the guard is only ever installed under strict mode
    # and a session that cannot install it never starts — but a refused
    # hook must not depend on which of the two signals it sees.
    rewrite, spawned, _logs, _set, _path = hook
    monkeypatch.setattr(offline, "_active", True)
    assert rewrite("hello world") == "hello world"
    assert spawned == []


def test_hook_rewrites_via_stdin_only(hook):
    # The happy path: the text travels on stdin, the reply on stdout, the
    # path is the only argument. One trailing newline is dropped.
    rewrite, spawned, _logs, set_run, path = hook
    set_run(lambda call: SimpleNamespace(returncode=0, stdout=b"Rewritten.\n"))
    assert rewrite("spoken words") == "Rewritten."
    assert len(spawned) == 1
    call = spawned[0]
    assert call["args"] == [path]
    assert call["input"] == b"spoken words"
    assert call["timeout"] == runtime.TEXT_HOOK_TIMEOUT_S
    assert call["stderr"] == subprocess.DEVNULL
    # The dictation text never rides along in arguments or environment.
    assert "spoken words" not in " ".join(call["args"])
    assert all("spoken words" not in value for value in call["env"].values())


def test_child_environment_is_the_minimal_allowlist(monkeypatch, hook):
    # Decision Q3 (#456, 2026-12-23): the child gets the documented
    # allowlist — PATH, HOME, LANG, every LC_* locale variable and the
    # hook's own DICTATE_TEXT_HOOK* overrides — and nothing else. The
    # application's environment is not inherited wholesale, and the child
    # is never run through a shell.
    rewrite, spawned, _logs, set_run, _path = hook
    monkeypatch.setenv("SENTINEL_HOOK_SECRET", "sentinel-env-value")
    monkeypatch.setenv("HF_TOKEN", "sentinel-env-value")
    monkeypatch.setenv("DICTATE_TEXT_HOOK", "/synthetic/rewrite.sh")
    monkeypatch.setenv("DICTATE_TEXT_HOOK_TIMEOUT_S", "12.5")
    monkeypatch.setenv("LC_ALL", "C")
    monkeypatch.setenv("LC_MESSAGES", "C.UTF-8")
    set_run(lambda call: SimpleNamespace(returncode=0, stdout=b"ok\n"))
    assert rewrite("hello") == "ok"
    env = spawned[0]["env"]
    # The allowlist arrives intact...
    assert env.get("PATH") == os.environ["PATH"]
    assert env.get("HOME") == os.environ["HOME"]
    assert env.get("LC_ALL") == "C"
    assert env.get("LC_MESSAGES") == "C.UTF-8"
    assert env.get("DICTATE_TEXT_HOOK") == "/synthetic/rewrite.sh"
    assert env.get("DICTATE_TEXT_HOOK_TIMEOUT_S") == "12.5"
    # ...and everything else stays with the application.
    assert "SENTINEL_HOOK_SECRET" not in env
    assert "HF_TOKEN" not in env
    assert all("sentinel-env-value" not in value for value in env.values())


def test_hook_path_is_expanded(monkeypatch, hook, tmp_path):
    rewrite, spawned, _logs, set_run, _path = hook
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(runtime, "TEXT_HOOK", "~/bin/rewrite.sh")
    set_run(lambda call: SimpleNamespace(returncode=0, stdout=b"ok\n"))
    assert rewrite("hello") == "ok"
    assert spawned[0]["args"] == [str(tmp_path / "bin" / "rewrite.sh")]


def test_timeout_injects_the_original(hook):
    rewrite, _spawned, logs, set_run, _path = hook

    def stalled(call):
        raise subprocess.TimeoutExpired(
            cmd=call["args"], timeout=runtime.TEXT_HOOK_TIMEOUT_S
        )

    set_run(stalled)
    assert rewrite("hello world") == "hello world"
    assert any("timed out" in line and "TimeoutExpired" in line for line in logs)


def test_spawn_failure_injects_the_original(hook):
    rewrite, _spawned, logs, set_run, _path = hook

    def denied(call):
        raise PermissionError("sentinel-detail")

    set_run(denied)
    assert rewrite("hello world") == "hello world"
    assert any("PermissionError" in line for line in logs)
    # The exception message (which could name the path) never reaches logs.
    assert not any("sentinel-detail" in line for line in logs)


def test_missing_file_injects_the_original(hook, monkeypatch):
    rewrite, _spawned, logs, set_run, _path = hook
    monkeypatch.setattr(runtime, "TEXT_HOOK", "/nonexistent/sentinel-hook.sh")

    def missing(call):
        raise FileNotFoundError("sentinel-detail")

    set_run(missing)
    assert rewrite("hello world") == "hello world"
    assert not any("sentinel" in line for line in logs)


def test_nonzero_exit_injects_the_original(hook):
    rewrite, _spawned, logs, set_run, _path = hook
    set_run(lambda call: SimpleNamespace(returncode=2, stdout=b"partial sentinel\n"))
    assert rewrite("hello world") == "hello world"
    assert any("exited 2" in line for line in logs)
    # Script output never reaches the log.
    assert not any("sentinel" in line for line in logs)


def test_empty_output_injects_the_original(hook):
    rewrite, _spawned, logs, set_run, _path = hook
    set_run(lambda call: SimpleNamespace(returncode=0, stdout=b""))
    assert rewrite("hello world") == "hello world"
    assert any("empty" in line for line in logs)


def test_whitespace_only_output_injects_the_original(hook):
    rewrite, _spawned, _logs, set_run, _path = hook
    set_run(lambda call: SimpleNamespace(returncode=0, stdout=b"  \n"))
    assert rewrite("hello world") == "hello world"


def test_oversized_output_injects_the_original(hook):
    rewrite, _spawned, logs, set_run, _path = hook
    set_run(
        lambda call: SimpleNamespace(
            returncode=0, stdout=b"x" * (texthook.MAX_OUTPUT_BYTES + 1)
        )
    )
    assert rewrite("hello world") == "hello world"
    assert any("cap" in line for line in logs)


def test_output_at_the_cap_is_accepted(hook):
    rewrite, _spawned, _logs, set_run, _path = hook
    payload = b"y" * texthook.MAX_OUTPUT_BYTES
    set_run(lambda call: SimpleNamespace(returncode=0, stdout=payload))
    assert rewrite("hello world") == payload.decode()


def test_invalid_utf8_output_injects_the_original(hook):
    rewrite, _spawned, logs, set_run, _path = hook
    set_run(lambda call: SimpleNamespace(returncode=0, stdout=b"\xff\xfe sentinel"))
    assert rewrite("hello world") == "hello world"
    assert any("UnicodeDecodeError" in line for line in logs)
    assert not any("sentinel" in line for line in logs)


def test_one_trailing_newline_is_dropped(hook):
    rewrite, _spawned, _logs, set_run, _path = hook
    set_run(lambda call: SimpleNamespace(returncode=0, stdout=b"Hello\n"))
    assert rewrite("hello") == "Hello"
    set_run(lambda call: SimpleNamespace(returncode=0, stdout=b"Hello\n\n"))
    assert rewrite("hello") == "Hello\n"
    set_run(lambda call: SimpleNamespace(returncode=0, stdout=b"Hello"))
    assert rewrite("hello") == "Hello"


def test_logs_never_carry_content_or_path(hook):
    # A successful rewrite adds no log line of its own (the commit's
    # char-count line covers the result): neither the dictated text, the
    # script's output nor the configured path can reach any log channel.
    rewrite, _spawned, logs, set_run, path = hook
    set_run(lambda call: SimpleNamespace(returncode=0, stdout=b"sentinel-output\n"))
    assert rewrite("sentinel dictation") == "sentinel-output"
    assert logs == []
    # The failure lines below are the only ones the hook ever writes, and
    # they carry exception types / exit codes / counts — never content.
    set_run(lambda call: SimpleNamespace(returncode=7, stdout=b"sentinel-output\n"))
    assert rewrite("sentinel dictation") == "sentinel dictation"
    joined = "\n".join(logs)
    for secret in ("sentinel dictation", "sentinel-output", path):
        assert secret not in joined
    assert any("exited 7" in line for line in logs)
