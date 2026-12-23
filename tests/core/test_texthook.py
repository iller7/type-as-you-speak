"""The user text hook (#456): an opt-in, user-provided executable rewrites
the final dictation text in a child process OUTSIDE the dictation process.

The contract under test, settled in #456:

- off unless ``text_hook`` names a path; a blank segment never spawns it;
- refused under strict offline mode (decision 2): the original text is
  injected and the hook never spawns — a user script's network behaviour is
  unverifiable;
- the dictation text travels on the child's stdin only — never argv, never
  added environment, never logs — and the reply on stdout;
- timeout, spawn/exit failure, oversized or undecodable output and empty
  output all fall back to the ORIGINAL text, never nothing;
- logging carries exception types, exit codes and counts only — never
  script output, never dictated text, never the hook path.

Subprocess is mocked throughout; every fixture string is synthetic."""

import subprocess
from types import SimpleNamespace

import pytest

from type_as_you_speak import offline, runtime, texthook


@pytest.fixture
def hook(monkeypatch, tmp_path):
    """A configured, strict-off hook with a mocked subprocess.run.

    Returns (rewrite, spawned, logs, set_run): ``spawned`` collects the
    kwargs of every run() call; ``set_run`` installs the canned behaviour
    (a callable taking the captured kwargs and returning a CompletedProcess
    stand-in, or raising). Logs capture runtime._log lines."""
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
    monkeypatch.setattr(runtime, "_log", logs.append)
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


def test_timeout_bound_is_recorded():
    # The issue asks for a timeout "on the order of 30 s" per commit.
    assert texthook.TIMEOUT_S == 30.0
    assert texthook.MAX_OUTPUT_BYTES > 0


def test_hook_off_by_default(monkeypatch):
    monkeypatch.setattr(runtime, "TEXT_HOOK", "")
    monkeypatch.setitem(runtime.CFG, "strict_offline", False)
    logs = []
    monkeypatch.setattr(runtime, "_log", logs.append)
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
    assert call["timeout"] == texthook.TIMEOUT_S
    assert call["stderr"] == subprocess.DEVNULL
    # The dictation text never rides along in arguments or environment.
    assert "spoken words" not in " ".join(call["args"])
    assert "env" not in call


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
        raise subprocess.TimeoutExpired(cmd=call["args"], timeout=texthook.TIMEOUT_S)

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
