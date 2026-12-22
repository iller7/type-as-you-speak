# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""The review surface for review mode (#459): the dialog that shows the held
transcript when a session ends, and the single delivery of its final text.

Passive like the rest of the Monitor window — the dialog is opened by the
session's ``review`` request (``window.request``), never by typing into it.
The focused window was captured by the session at its end (the window the
text belongs to) and rides along in the request; delivery is best-effort
against the desktop's focus rules:

  * X11 with ``xdotool`` installed (optional — no new hard dependency, the
    same tool pick as the clipboard fallback in ``typing.py``): the captured
    window is reactivated and the text is typed exactly once through the
    existing typing path.
  * Everything else — Wayland (the compositor owns stacking and focus; no
    generic query or control exists), or X11 without ``xdotool`` — degrades
    honestly: the final text goes to the clipboard and the dialog says so;
    the user focuses the target window and pastes manually. A reactivation
    that fails mid-flight degrades to the same clipboard path rather than
    typing into an unknown focused window.

Requires the optional ``gui`` extra (PySide6); the core stays lean.
"""

import threading
import time

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QPlainTextEdit,
    QVBoxLayout,
)

from . import typing as _typing

# The settle delay gives the window manager a beat to move focus before the
# keystrokes fly. The subprocess timeouts live with the focus helpers.
_REACTIVATE_SETTLE_S = 0.15


def type_once(text: str) -> str:
    """One injection through the existing typing path. The result follows
    the #418 contract: "typed" (keystrokes injected, or dry run), "copied"
    (delivered via the clipboard fallback), "failed" (nothing delivered).
    Called from the worker thread — subprocesses only, no Qt."""
    result = _typing.make_type()(text)
    if result == "typed":
        return "typed"
    if result == "copied":
        return "copied"
    return "failed"


def _set_clipboard(text: str) -> bool:
    """Qt clipboard set — GUI thread only (QClipboard is not thread-safe)."""
    from PySide6.QtWidgets import QApplication

    try:
        QApplication.clipboard().setText(text)
        return True
    except RuntimeError:
        return False


class ReviewDialog(QDialog):
    """The held transcript, editable, with the two honest exits (#459):
    Insert delivers the final text exactly once; Cancel discards it.

    ``delivered`` fires on the GUI thread with the outcome key
    ("typed" | "copied") so the host can report it — typed and copied are
    never conflated. On failure the dialog stays open (with a note) so the
    user can copy the text manually and retry. Cancel is checked again by
    the delivery worker before the keystrokes fly, so a cancel that lands
    mid-flight still wins."""

    delivered = Signal(str)
    _worker_result = Signal(str)  # worker thread -> GUI thread hand-off

    def __init__(self, text: str, winid: str | None, parent=None) -> None:
        super().__init__(parent)
        self._winid = winid
        self._cancelled = False
        self.setWindowTitle(self.tr("Review dictation"))
        self._edit = QPlainTextEdit(text)
        self._edit.setAccessibleName(self.tr("Dictated text"))
        self._note = QLabel("")
        self._note.setWordWrap(True)
        self._note.setVisible(False)
        self._insert_btn = QPushButton(self.tr("Insert"))
        self._insert_btn.setDefault(True)
        self._insert_btn.clicked.connect(self._on_insert)
        cancel = QPushButton(self.tr("Cancel"))
        cancel.clicked.connect(self.reject)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        buttons.addWidget(cancel)
        buttons.addWidget(self._insert_btn)
        # Set the honest expectation up front (#459): with reactivation
        # available, Insert types once into the previous window; without,
        # it copies and the user pastes.
        hint = QLabel(
            self.tr("Insert re-focuses your previous window and types the text once.")
            if winid is not None
            else self.tr(
                "Re-focusing your previous window is not available on this "
                "desktop — Insert copies the text to the clipboard; focus "
                "the target window and paste (Ctrl+V)."
            )
        )
        hint.setWordWrap(True)
        layout = QVBoxLayout(self)
        layout.addWidget(hint)
        layout.addWidget(self._edit, 1)
        layout.addWidget(self._note)
        layout.addLayout(buttons)
        self.resize(560, 360)
        # Worker results are queued onto the GUI thread — the only place
        # widgets and the Qt clipboard may be touched.
        self._worker_result.connect(self._on_delivered)
        self.rejected.connect(self._on_cancelled)

    def _on_cancelled(self) -> None:
        # A cancel that lands while the delivery worker is mid-flight still
        # wins: the worker checks this flag before the keystrokes fly.
        self._cancelled = True

    def _on_insert(self) -> None:
        text = self._edit.toPlainText()
        if not text.strip():
            self.accept()  # nothing to deliver — close as confirmed
            return
        if self._winid is None:
            # Honest degradation (#459): no reactivation available. The
            # clipboard set is instant and stays on the GUI thread.
            self._on_delivered("copied" if _set_clipboard(text) else "failed")
            return
        self._insert_btn.setEnabled(False)
        threading.Thread(target=self._deliver_typed, args=(text,), daemon=True).start()

    def _deliver_typed(self, text: str) -> None:
        # Worker thread: reactivation and typing are subprocesses — never
        # the Qt UI thread. Only signal emission crosses back.
        try:
            if self._cancelled:
                return
            if not _typing.reactivate_window(self._winid):
                self._worker_result.emit("reactivate-failed")
                return
            time.sleep(_REACTIVATE_SETTLE_S)
            if self._cancelled:
                return
            self._worker_result.emit(type_once(text))
        except Exception:  # noqa: BLE001
            # The worker must never die silently: an unexpected failure
            # (a corrupted window id, a subprocess quirk) takes the
            # keep-open-with-note path — the text stays in the edit box
            # and Insert stays available. A Cancel that already landed
            # still wins: no outcome for a discarded session.
            if not self._cancelled:
                self._worker_result.emit("failed")

    def _on_delivered(self, key: str) -> None:
        """GUI thread. Resolve the outcome, close on delivery, keep open on
        failure so nothing is lost."""
        if key == "reactivate-failed":
            # Degrade honestly (#459) rather than type into an unknown
            # focused window — the clipboard fallback runs here, where Qt
            # is safe.
            key = "copied" if _set_clipboard(self._edit.toPlainText()) else "failed"
        if key == "failed":
            self._note.setText(
                self.tr(
                    "Could not deliver the text — copy it from the box "
                    "above, or try Insert again."
                )
            )
            self._note.setVisible(True)
            self._insert_btn.setEnabled(True)
            return
        self.accept()
        self.delivered.emit(key)
