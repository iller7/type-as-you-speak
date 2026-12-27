# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""The transcript pane behaviour shared by the Monitor's Live tab and the
pill (#699).

Both surfaces render the last committed session from the same state file,
poll it on a timer and wipe it through the owner's writer. Before this
module the two hand-rolled the same polling loop and drifted: the pill
stripped the text and guarded the read with a bare ``except``, the monitor
did neither. The reader's contract resolves the guard question —
``state_files.read_transcript`` is best-effort and never raises (unreadable,
malformed and expired files all read as empty) — so the poller relies on it
instead of masking errors. The strip semantics are the pill's:
whitespace-only text is nothing to show, copy or clear.

The controller owns the remembered text and the pane update (including
scroll-to-bottom); the surfaces own their timers, their Clear/Copy wiring
and the enablement policy — which buttons ride the tick is the surface's
choice, passed in as the button list.
"""

from collections.abc import Callable, Sequence
from pathlib import Path

from PySide6.QtWidgets import QPushButton, QTextEdit

from . import state_files


class TranscriptPane:
    """Poll one transcript file into one pane.

    ``path_getter`` is called per tick; ``None`` means the canonical file,
    resolved at call time so tests can patch ``state_files.transcript_file``
    (the pill's seam). The monitor passes one bound to its own attribute so
    its age pre-check and its pane always look at the same file.
    """

    def __init__(
        self,
        pane: QTextEdit,
        buttons: Sequence[QPushButton] = (),
        path_getter: Callable[[], Path] | None = None,
    ) -> None:
        self._pane = pane
        self._buttons = list(buttons)
        self._path_getter = path_getter
        self._last_text = ""

    def tick(self) -> None:
        path = self._path_getter() if self._path_getter is not None else None
        text = state_files.read_transcript(path).strip()
        for button in self._buttons:
            button.setEnabled(bool(text))
        if text != self._last_text:
            self._last_text = text
            self._pane.setPlainText(text)
            bar = self._pane.verticalScrollBar()
            bar.setValue(bar.maximum())

    def clear(self) -> None:
        """Wipe the shared state file — every live surface clears together —
        then re-read it."""
        state_files.write_transcript("")
        self.tick()

    def reset(self) -> None:
        """Forget what the pane shows. The monitor calls this when the Live
        tab hides; the next tick redraws from the file."""
        self._last_text = ""
        self._pane.clear()
