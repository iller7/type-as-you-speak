"""The replace-at-end session hook (#468): the gate conditions, the silent
success path and the D4 fail-safe notification. The AT-SPI client itself is
stubbed — no bus, no display, no mic — and tested in tests/core/test_atspi.py."""

from type_as_you_speak import engine


def _hook(
    monkeypatch,
    *,
    expected="hello world",
    final="hello, world!",
    enabled=True,
    typed_any=True,
    copied_any=False,
    dry=False,
    outcome="replaced",
):
    """Drive session._replace_at_end with a stubbed client; return the
    recorded calls (replace args, notifications, log lines)."""
    calls = {"replace": [], "notify": [], "log": []}
    monkeypatch.setattr(engine.runtime, "REPLACE_AT_END", enabled)
    monkeypatch.setattr(engine.session.system, "_dry", lambda: dry)
    monkeypatch.setattr(engine.session_log, "log", lambda msg: calls["log"].append(msg))
    monkeypatch.setattr(
        engine.session.system,
        "_notify",
        lambda summary, body: calls["notify"].append((summary, body)),
    )
    monkeypatch.setattr(
        engine.session.atspi,
        "replace_span",
        lambda e, f, sender: calls["replace"].append((e, f, sender)) or outcome,
    )
    engine.session._replace_at_end(expected, final, typed_any, copied_any)
    return calls


def test_replaces_the_span_silently_on_success(monkeypatch):
    calls = _hook(monkeypatch)
    assert calls["replace"] == [
        ("hello world", "hello, world!", engine.typing.type_exact)
    ]
    assert calls["notify"] == []  # no window, no notification — silent
    assert any("replaced" in m for m in calls["log"])


def test_gate_toggle_off_skips(monkeypatch):
    calls = _hook(monkeypatch, enabled=False)
    assert calls["replace"] == []
    assert calls["notify"] == []


def test_gate_copied_session_skips(monkeypatch):
    # Clipboard delivery never entered the field — the committed transcript
    # is not a valid field replacement for it.
    calls = _hook(monkeypatch, copied_any=True)
    assert calls["replace"] == []


def test_gate_nothing_typed_skips(monkeypatch):
    calls = _hook(monkeypatch, typed_any=False)
    assert calls["replace"] == []


def test_gate_dry_run_skips(monkeypatch):
    calls = _hook(monkeypatch, dry=True)
    assert calls["replace"] == []


def test_gate_no_divergence_is_a_no_op(monkeypatch):
    # The typed stream and the committed transcript are the same text in
    # the common case — re-typing it would be redundant (design point 3):
    # the hook must not even reach the client. The skip is logged (reason
    # only) so a session that ended without a replace is attributable.
    calls = _hook(monkeypatch, expected="same text", final="same text")
    assert calls["replace"] == []
    assert calls["notify"] == []
    assert any("matches the typed span" in m for m in calls["log"])
    assert not any("same text" in m for m in calls["log"])


def test_failure_notifies_and_keeps_the_log_content_free(monkeypatch):
    calls = _hook(monkeypatch, outcome="verify-failed")
    assert len(calls["replace"]) == 1  # the client was tried
    assert calls["notify"] and "capture panel" in calls["notify"][0][1]
    # The reason code is logged; the text itself never is.
    assert any("verify-failed" in m for m in calls["log"])
    assert not any("hello" in m for m in calls["log"])
