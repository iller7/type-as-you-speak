"""#858: the failure-side counterpart to the "Preparing dictation…" promise.

A session that dies during model preparation must answer the preparing
notification itself — the dying child is the only surface that always hears
about it (the launcher polls once at spawn, the tray discards its output).
Contracts pinned here: a ModelSetupError rides its own application-authored
text (surface-safe by its contract, and it already carries the actionable
instruction); anything else rides the classified category (#765/#799) with
the product's generic instruction — raw backend text, paths and card names
never ride the surface (#784); the open Monitor window is guided like every
other refused-or-dead surface (#288 walk); a dry run never notifies (#794);
and the ready side is untouched.
"""

from types import SimpleNamespace

import pytest

from type_as_you_speak import engine, engines, lifecycle, models, session_log, system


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


def test_model_setup_error_rides_its_own_authored_text(sinks):
    notified, guided = sinks
    error = engines.ModelSetupError(
        "device=cuda was requested but the CUDA runtime library is missing "
        "or could not load, so no GPU decode can run. (product-authored text)"
    )
    engine.typing.notify_prep_failed(error)
    assert len(notified) == 1
    summary, body = notified[0]
    assert summary
    assert body == str(error)
    # The dying session guides the open window like every dead surface (#288).
    assert guided == [True]


def test_generic_error_rides_the_category_never_the_raw_text(sinks):
    notified, _ = sinks
    raw = (
        "vendor XRT-9000 kernel at /home/private/model failed: "
        "libcudnn_ops.so.9 is not found or cannot be loaded"
    )
    engine.typing.notify_prep_failed(RuntimeError(raw))
    summary, body = notified[0]
    # The precise CTranslate2 pattern classifies as RUNTIME_LIBRARY (#553).
    assert "GPU runtime library missing or unloadable" in body
    assert "XRT-9000" not in body
    assert "/home/private/model" not in body
    assert "libcudnn_ops" not in body
    assert engine.typing.GENERIC_PREP_HINT in body


def test_unrecognised_error_rides_the_backend_category(sinks):
    notified, _ = sinks
    engine.typing.notify_prep_failed(ValueError("some vendor token zzz"))
    ((_, body),) = notified
    assert "backend failure" in body
    assert "zzz" not in body


def test_dry_run_never_notifies(monkeypatch):
    # The real system._notify's dry-run guard (#794) owns this: a dry run
    # spawns nothing, notifications included.
    monkeypatch.setenv("DICTATE_DRY_RUN", "1")
    ran = []
    monkeypatch.setattr(system.subprocess, "run", lambda *a, **k: ran.append(a))
    monkeypatch.setattr(lifecycle, "_request_window_guidance", lambda: None)
    engine.typing.notify_prep_failed(RuntimeError("boom"))
    assert ran == []


def _patch_prep_inputs(monkeypatch, build_error, logs=None):
    """The hermetic preparation inputs: the preload never touches the real
    wheel family, and the engine build raises the scripted error."""
    monkeypatch.setattr(models, "_preload_nvidia", lambda: None)
    monkeypatch.setattr(
        engines,
        "get",
        lambda name: SimpleNamespace(build=lambda: (_ for _ in ()).throw(build_error)),
    )
    if logs is not None:
        monkeypatch.setattr(session_log, "log", lambda msg: logs.append(msg))


def test_setup_error_branch_surfaces_and_returns_none(monkeypatch):
    logs = []
    notified = []
    monkeypatch.setattr(
        engine.typing, "notify_prep_failed", lambda error: notified.append(error)
    )
    _patch_prep_inputs(
        monkeypatch, engines.ModelSetupError("product-authored text"), logs
    )
    assert engine._prepare_model(None) is None
    assert len(notified) == 1
    assert isinstance(notified[0], engines.ModelSetupError)
    # The branch still logs the error's own text.
    assert logs and "product-authored text" in logs[0]


def test_unexpected_branch_surfaces_and_returns_none(monkeypatch):
    logs = []
    notified = []
    monkeypatch.setattr(
        engine.typing, "notify_prep_failed", lambda error: notified.append(error)
    )
    # The fingerprint line goes to the private log file — never the live one.
    monkeypatch.setattr(system, "_log_line", lambda msg: None)
    _patch_prep_inputs(monkeypatch, RuntimeError("vendor raw text"), logs)
    assert engine._prepare_model(None) is None
    assert len(notified) == 1
    assert isinstance(notified[0], RuntimeError)
    # The logged sentence names the type and carries the shared instruction.
    assert logs and "RuntimeError" in logs[0]
    assert engine.typing.GENERIC_PREP_HINT in logs[0]


def test_success_path_returns_the_pair_without_any_notification(monkeypatch):
    def boom(_error):
        raise AssertionError("the ready side must stay untouched (#858)")

    monkeypatch.setattr(engine.typing, "notify_prep_failed", boom)
    _patch_prep_inputs(monkeypatch, RuntimeError("unreachable"))
    monkeypatch.setattr(
        engines, "get", lambda name: SimpleNamespace(build=lambda: "model")
    )
    monkeypatch.setattr(models, "get_vad", lambda: "vad")
    assert engine._prepare_model(None) == ("model", "vad")
