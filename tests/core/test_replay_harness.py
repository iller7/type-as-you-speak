"""The replay harness's call into the session API is pinned here (#880).

tests/recognition/test_session_replay.py is the session lifecycle's
real-path pin, but it is opt-in and outside CI — a signature change that
orphans the harness call ships green precisely because nothing runs it
(that is how #880 happened: #821 dropped `run_session`'s `t0` parameter
without updating scripts/session_replay.py's call). These checks bind
the harness's call against the live signature, hermetically: no model,
no audio, no FIFO — they run in the normal suite.
"""

import ast
import inspect
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
HARNESS = ROOT / "scripts" / "session_replay.py"


def _run_session_calls():
    tree = ast.parse(HARNESS.read_text(encoding="utf-8"))
    return [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "run_session"
    ]


def test_harness_calls_run_session_once():
    calls = _run_session_calls()
    assert len(calls) == 1, (
        "the harness must call run_session exactly once — a second call "
        "site would escape the signature pin below"
    )


def test_harness_run_session_call_matches_the_live_signature():
    """#880: bind the harness's positional and keyword arguments against
    run_session's current signature. Signature drift that orphans the
    call fails here — in the normal suite — instead of silently killing
    the opt-in replay pins."""
    from type_as_you_speak import session

    call = _run_session_calls()[0]
    signature = inspect.signature(session.run_session)
    # Placeholder values stand in for the real ones (a reader, a prepared
    # pair): binding exercises parameter names and counts only.
    positional = [None] * len(call.args)
    keywords = {kw.arg: None for kw in call.keywords}
    try:
        signature.bind(*positional, **keywords)
    except TypeError as exc:
        pytest.fail(
            "scripts/session_replay.py's run_session call is orphaned by "
            f"a signature change: {exc}"
        )
