"""#869: the "start speaking now" promise is answered by the dying child on
every death path, not only the preparation window.

#858 generalised: notify_prep_failed covered only the _prepare_model window.
Every other death — the generic crash handler, the strict-offline guard
refusal — was log-only on the primary path, where stderr is invisible (#861's
sink routing: detached spawns merge stderr into their own log, the launcher's
goes nowhere under a desktop shortcut). Contracts pinned here: the failure
notification fires from the dying child; the body carries only the classified
category or product-authored facts — never raw backend text, paths or inputs
(#784/#378); the open Monitor window is guided like every refused-or-dead
surface (#288 walk); a dry run never notifies (#794); and the prep helper's
contract is untouched (its own file pins it).

#970 adds the failure-time offer on top: the session-failure surfaces carry
a product-authored pointer line naming both report submission surfaces — the
GUI button and the CLI command — under the same no-raw-text contract (the
pointer is copy, not diagnosis).
"""

from types import SimpleNamespace

import pytest

from type_as_you_speak import cli, engine, lifecycle, session_log, system


@pytest.fixture
def sinks(monkeypatch):
    """Capture the notification and guidance sinks hermetically."""
    notified = []
    guided = []
    monkeypatch.setattr(
        system, "_notify", lambda summary, body: notified.append((summary, body))
    )
    monkeypatch.setattr(
        lifecycle, "_request_window_guidance", lambda: guided.append(True)
    )
    return notified, guided


# ---------------------------------------------------------------- the helper


def test_session_failed_helper_notifies_and_guides(sinks):
    notified, guided = sinks
    engine.typing.notify_session_failed("Dictation interrupted: backend failure.")
    assert len(notified) == 1
    summary, body = notified[0]
    assert summary
    # #970: the diagnosis rides first, then the product-authored pointer —
    # a broken session still offers the report flow.
    assert body == (
        "Dictation interrupted: backend failure.\n\n" + engine.typing.BUG_REPORT_POINTER
    )
    # The dying session guides the open window like every dead surface (#288).
    assert guided == [True]


def test_bug_report_pointer_names_both_submission_surfaces():
    # #970: the pointer is product-authored copy — it names the GUI button
    # and the CLI command and carries no raw text: copy, not diagnosis.
    pointer = engine.typing.BUG_REPORT_POINTER
    assert "Submit bug report" in pointer
    assert "tays bug-report" in pointer


def test_round_failures_helper_notifies_with_product_facts_only(sinks):
    # #961: the streak notification carries only the count and where the
    # cause identifiers live — the helper never receives backend text, so
    # none can ride the surface (#784/#378). The open window is guided
    # like every refused-or-dead surface (#288).
    notified, guided = sinks
    engine.typing.notify_round_failures(3)
    assert len(notified) == 1
    summary, body = notified[0]
    assert summary == engine.typing.ROUND_FAILURES_SUMMARY
    assert "3 consecutive rounds" in body
    assert "session log" in body
    # #970: the failure-time offer rides the streak stop too — a session
    # that lives while failing every round is a broken session.
    assert body.endswith(engine.typing.BUG_REPORT_POINTER)
    assert guided == [True]


def test_dry_run_never_notifies_session_failure(monkeypatch):
    # The real system._notify's dry-run guard (#794) owns this: a dry run
    # spawns nothing, notifications included.
    monkeypatch.setenv("DICTATE_DRY_RUN", "1")
    ran = []
    monkeypatch.setattr(system.subprocess, "run", lambda *a, **k: ran.append(a))
    monkeypatch.setattr(lifecycle, "_request_window_guidance", lambda: None)
    engine.typing.notify_session_failed("boom")
    assert ran == []


# ------------------------------------------------- crash handler: generic death


@pytest.fixture
def start_scaffold(monkeypatch):
    """cmd_start's hermetic scaffold: the same patch set the privacy pin
    (test_session_crash_logs_a_payload_free_fingerprint) uses, so the crash
    handler runs without touching the real desktop."""
    monkeypatch.setattr(cli._config, "load_config", lambda: {"strict_offline": False})
    monkeypatch.setattr(cli.system, "_prepare_env", lambda: None)
    monkeypatch.setattr(cli.system, "_ensure_ydotool_daemon", lambda: None)
    monkeypatch.setattr(
        cli.lifecycle, "_acquire_lock", lambda filename, pid=None: cli._NullLock()
    )
    monkeypatch.setattr(cli.lifecycle, "_start_blocked_hint", lambda engine, model: "")
    monkeypatch.setattr(cli.system, "_remove_pid", lambda expected_pid=None: True)
    monkeypatch.setattr(cli.system, "_duck_restore_stale", lambda: None)
    monkeypatch.setattr(cli.system, "_duck_on", lambda pid: None)
    monkeypatch.setattr(cli.system, "_duck_off", lambda: None)


def test_crash_handler_notifies_with_category_only(
    start_scaffold, sinks, monkeypatch, capsys
):
    notified, _guided = sinks
    monkeypatch.setattr(cli.system, "_log_line", lambda msg: None)

    def fail():
        raise RuntimeError("a private-sentinel phrase")

    monkeypatch.setattr(engine, "main", fail)
    assert cli.cmd_start(SimpleNamespace()) == 2
    # The notification fires — the death is never log-only (#869).
    assert len(notified) == 1
    _summary, body = notified[0]
    # The classified category only — the raw text never rides (#784/#378).
    assert "backend failure" in body
    assert "private-sentinel" not in body
    # The stderr line is unchanged (the privacy pin's contract holds).
    err = capsys.readouterr().err
    assert "Dictation interrupted: backend failure" in err
    assert "private-sentinel" not in err


# ------------------------------------------------- guard refusal: authored text


def test_guard_failure_notifies_with_the_authored_refusal(sinks, monkeypatch):
    notified, _guided = sinks
    refusal = RuntimeError(
        "Strict offline protection unavailable: seccomp cannot resolve a "
        "required syscall"
    )
    monkeypatch.setattr(engine.runtime, "CFG", {"strict_offline": True})
    monkeypatch.setattr(
        engine._offline, "enforce", lambda: (_ for _ in ()).throw(refusal)
    )
    logs = []
    monkeypatch.setattr(session_log, "log", logs.append)
    monkeypatch.setattr(engine, "_identity_line", lambda: "test identity")
    assert engine.main() == 2
    assert len(notified) == 1
    _summary, body = notified[0]
    # The guard's own product-authored refusal rides verbatim — it is the
    # diagnosis (the ModelSetupError pattern, #858): system facts, never
    # inputs. #970: the bug-report pointer is appended under it.
    assert body.startswith(str(refusal))
    assert body.endswith(engine.typing.BUG_REPORT_POINTER)
    assert any("Strict offline protection unavailable" in line for line in logs)
