"""The review surface (review.py, #459): the dialog's two honest exits.

Insert delivers the final text exactly once — typed through reactivation
where the desktop allows it, clipboard otherwise — and Cancel discards it.
No real keystrokes are injected and no window is reactivated: the focus
helpers and the typing path are stubbed. The worker thread is exercised
through the real ``_on_insert`` path (with event pumping) as well as
synchronously, so the threading contract is pinned in both shapes."""

import time

import pytest


@pytest.fixture
def review(idle_status, monkeypatch, tmp_path):
    """An offscreen QApplication plus the ``review`` module, with the settle
    delay collapsed so the worker paths run fast."""
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.delenv("DICTATE_STRICT_OFFLINE", raising=False)
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])

    from type_as_you_speak import review

    monkeypatch.setattr(review, "_REACTIVATE_SETTLE_S", 0.0)
    return review


@pytest.fixture
def make_dialog(review, destroy_window):
    made = []

    def factory(text="held words", winid=None):
        dlg = review.ReviewDialog(text, winid)
        made.append(dlg)
        return dlg

    yield factory
    for d in made:
        destroy_window(d)


def _pump_until(app, predicate, timeout_s=5.0):
    """Run the event loop until `predicate` holds (or the timeout) — the
    worker thread hands results back through queued signals, which only
    arrive while events are processed."""
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        app.processEvents()
        if predicate():
            return True
        time.sleep(0.005)
    return predicate()


# ---- the two honest exits ------------------------------------------------------


def test_insert_without_reactivation_copies_and_says_so(
    make_dialog, review, monkeypatch
):
    # Wayland (or X11 without xdotool): no winid — Insert must not pretend
    # to type. The text goes to the clipboard and the outcome says so.
    from PySide6.QtWidgets import QApplication

    QApplication.clipboard().setText("")
    dlg = make_dialog(winid=None)
    outcomes = []
    dlg.delivered.connect(outcomes.append)

    dlg._on_insert()
    assert outcomes == ["copied"]
    assert QApplication.clipboard().text() == "held words"
    assert not dlg.isVisible()


def test_insert_with_reactivation_types_once(make_dialog, review, monkeypatch):
    # X11 with the window captured: reactivate, settle, type — exactly one
    # injection through the existing typing path, and never the clipboard.
    from PySide6.QtWidgets import QApplication

    QApplication.clipboard().setText("")
    reactivated, typed = [], []
    monkeypatch.setattr(
        review._typing,
        "reactivate_window",
        lambda winid: reactivated.append(winid) or True,
    )
    monkeypatch.setattr(
        review,
        "type_once",
        lambda text: typed.append(text) or "typed",
    )

    dlg = make_dialog(winid="424242")
    outcomes = []
    dlg.delivered.connect(outcomes.append)

    dlg._on_insert()
    assert _pump_until(QApplication.instance(), lambda: outcomes == ["typed"]), (
        "the delivery worker must hand its result back"
    )
    assert reactivated == ["424242"]
    assert typed == ["held words"]
    assert not dlg.isVisible()
    assert QApplication.clipboard().text() == "", "typed, never copied"


def test_cancel_discards_and_a_late_worker_does_not_type(
    make_dialog, review, monkeypatch
):
    # Cancel is the discard exit — and a cancel that lands while the worker
    # is mid-flight still wins: no reactivation, no typing, no outcome.
    typed = []
    monkeypatch.setattr(review._typing, "reactivate_window", lambda winid: True)
    monkeypatch.setattr(review, "type_once", lambda text: typed.append(text) or "typed")

    dlg = make_dialog(winid="424242")
    dlg.show()
    outcomes = []
    dlg.delivered.connect(outcomes.append)

    dlg.reject()  # Cancel
    assert not dlg.isVisible()
    dlg._deliver_typed("held words")
    assert typed == []
    assert outcomes == []


# ---- honest degradation ---------------------------------------------------------


def test_failed_reactivation_degrades_to_the_clipboard(
    make_dialog, review, monkeypatch
):
    # The window went away (or its id was reused): never type into an
    # unknown focused window — copy instead, and say so.
    from PySide6.QtWidgets import QApplication

    QApplication.clipboard().setText("")
    monkeypatch.setattr(review._typing, "reactivate_window", lambda winid: False)
    monkeypatch.setattr(
        review,
        "type_once",
        lambda text: pytest.fail("must not type after a failed reactivation"),
    )

    dlg = make_dialog(winid="424242")
    outcomes = []
    dlg.delivered.connect(outcomes.append)

    dlg._deliver_typed("held words")
    assert outcomes == ["copied"]
    assert QApplication.clipboard().text() == "held words"


def test_failed_injection_keeps_the_dialog_open_with_a_note(
    make_dialog, review, monkeypatch
):
    # Nothing delivered: the text must not be lost — the dialog stays with
    # the note and a working Insert button.
    monkeypatch.setattr(review._typing, "reactivate_window", lambda winid: True)
    monkeypatch.setattr(review, "type_once", lambda text: "failed")

    dlg = make_dialog(winid="424242")
    dlg.show()
    outcomes = []
    dlg.delivered.connect(outcomes.append)

    dlg._deliver_typed("held words")
    assert outcomes == []
    assert dlg.isVisible()
    assert dlg._note.isVisible()
    assert dlg._insert_btn.isEnabled()


def test_unexpected_worker_failure_keeps_the_dialog_open_with_a_note(
    make_dialog, review, monkeypatch
):
    # The worker must never die silently: an unexpected exception (a
    # corrupted window id, a subprocess quirk) takes the same
    # keep-open-with-note path as a clean failure, and the queued
    # hand-off still lands on the GUI thread.
    from PySide6.QtWidgets import QApplication

    def _boom(winid):
        raise ValueError("embedded null byte")

    monkeypatch.setattr(review._typing, "reactivate_window", _boom)

    dlg = make_dialog(winid="424242")
    dlg.show()
    outcomes = []
    dlg.delivered.connect(outcomes.append)

    dlg._on_insert()  # spawns the real worker thread
    assert _pump_until(QApplication.instance(), lambda: dlg._note.isVisible()), (
        "the caught failure must reach the GUI thread"
    )
    assert outcomes == []
    assert dlg._insert_btn.isEnabled()
    assert dlg._edit.toPlainText() == "held words", "the text stays in the box"


# ---- the editing contract -------------------------------------------------------


def test_insert_delivers_the_edited_text(make_dialog, review, monkeypatch):
    from PySide6.QtWidgets import QApplication

    QApplication.clipboard().setText("")
    dlg = make_dialog(winid=None)
    dlg._edit.setPlainText("edited words")

    dlg._on_insert()
    assert QApplication.clipboard().text() == "edited words"


def test_inserting_empty_text_closes_without_delivering(
    make_dialog, review, monkeypatch
):
    from PySide6.QtWidgets import QApplication

    QApplication.clipboard().setText("keep me")
    dlg = make_dialog(text="   ", winid=None)
    dlg.show()

    dlg._on_insert()
    assert not dlg.isVisible()
    assert QApplication.clipboard().text() == "keep me", (
        "nothing to deliver: the clipboard is untouched"
    )
