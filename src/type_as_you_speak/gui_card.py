# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""The documentation illustration's card language as ONE shared widget (#671).

The floating pill and the Monitor's Live tab render from this card, so the
two live surfaces share one implementation and cannot drift apart — the
same philosophy as the shared ``waveform.qml``. The card paints the docs
figure's parts: a rounded surface with a hairline border, a top bar
(letter-spaced title, centred — #677: the illustration's window dots stand
for the DE's real decorations, which our surfaces do not fake), the
voice-bar band (the shared scope), a privacy-dot status line, and an inset
rounded transcript box.

Colours come from the shared token table (:mod:`gui_wave`) and follow the
system colour scheme the way the docs illustration follows the site theme
(light / dark); a scheme change restyles the card live.
"""

from __future__ import annotations

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QGuiApplication, QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QVBoxLayout,
    QWidget,
)

from . import gui_wave
from .gui_wave import ScopeView

# The docs figure's metrics, translated to widget pixels (docs/assets/site.css
# .dictation-illustration / .illustration-bar / .voice-signal / .illustration-text).
CARD_RADIUS = 14
TOP_BAR_HEIGHT = 34
STATUS_HEIGHT = 24


class WindowDragger:
    """The press-and-move logic behind dragging a window from a surface.

    The card's grip uses it (drag, plus click-to-toggle on a press that
    never moved); the pill installs the same logic as an event filter over
    its display-only surfaces so the whole body drags (#676)."""

    def __init__(self) -> None:
        self._offset: QPoint | None = None
        self._moved = False

    def press(self, surface: QWidget, event) -> bool:
        """True when a left press started a drag gesture."""
        if event.button() == Qt.MouseButton.LeftButton:
            self._offset = event.globalPosition().toPoint() - surface.window().pos()
            self._moved = False
            return True
        return False

    def move(self, surface: QWidget, event) -> bool:
        if self._offset is None:
            return False
        self._moved = True
        surface.window().move(event.globalPosition().toPoint() - self._offset)
        return True

    def release(self, surface: QWidget, event) -> bool:
        """True when the gesture ended as a click (press without move)."""
        if self._offset is None:
            return False
        click = not self._moved
        self._offset = None
        return click


class Grip(QWidget):
    """The card's drag/click surface (the top bar): dragging moves the
    window, a click without drag fires ``on_click``. Hosts opt in — the
    Monitor leaves both off; the pill drags and toggles."""

    def __init__(
        self,
        parent: QWidget | None = None,
        on_click=None,
        draggable: bool = False,
    ) -> None:
        super().__init__(parent)
        self._on_click = on_click
        self._draggable = draggable
        self._drag = WindowDragger()
        self.setMouseTracking(True)
        self.setFixedHeight(TOP_BAR_HEIGHT)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        self._drag.press(self, event)
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._draggable:
            self._drag.move(self, event)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if self._drag.release(self, event) and self._on_click:
            self._on_click()
        super().mouseReleaseEvent(event)


class DictationCard(QWidget):
    """One rounded card in the docs illustration's language.

    Hosts read the parts they need (``wave``, ``status``, ``transcript``,
    ``actions``, ``top_bar``) and keep ownership of the timers and feeds —
    the card is chrome, not behaviour.
    """

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        title: str = "Dictation",
        transcript_label: str = "Transcript",
        on_click=None,
        draggable: bool = False,
    ) -> None:
        super().__init__(parent)
        self._tokens = gui_wave.current_palette()

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        # ---- top bar: centred title (the grip), host controls at the end.
        # #677: no faux window dots or diamond glyph — the illustration's
        # dots stand for the DE's decorations; the Monitor gets real ones
        # and the pill is a frameless float, so neither fakes them.
        top = QHBoxLayout()
        top.setContentsMargins(14, 0, 10, 0)
        self.top_bar = Grip(self, on_click=on_click, draggable=draggable)
        bar = QHBoxLayout(self.top_bar)
        bar.setContentsMargins(0, 0, 0, 0)
        bar.setSpacing(0)
        self.title = QLabel(title.upper())
        bar.addStretch(1)
        bar.addWidget(self.title)
        bar.addStretch(1)
        top.addWidget(self.top_bar, 1)
        self._top_extra = QHBoxLayout()
        self._top_extra.setSpacing(6)
        top.addLayout(self._top_extra)

        # ---- the shared voice-bar band
        self.wave = ScopeView(self)
        self.wave.setMinimumHeight(56)
        # The QML root only exists once the file has loaded; push the palette
        # then, and on every scheme change.
        self.wave.statusChanged.connect(lambda *_: self._apply_wave_colors())

        # ---- status line: privacy dot + phase words
        self.status_row = QWidget(self)
        status_row = QHBoxLayout(self.status_row)
        status_row.setContentsMargins(18, 0, 18, 0)
        self.dot = QLabel("●")
        self.status = QLabel()
        status_row.addWidget(self.dot)
        status_row.addSpacing(7)
        status_row.addWidget(self.status)
        status_row.addStretch(1)
        self.status_row.setFixedHeight(STATUS_HEIGHT)

        # ---- the inset transcript box
        self.box = QFrame(self)
        self.box.setObjectName("dictation-box")
        box_lay = QVBoxLayout(self.box)
        box_lay.setContentsMargins(16, 12, 16, 12)
        box_lay.setSpacing(8)
        self.box_label = QLabel(transcript_label.upper())
        self.transcript = QPlainTextEdit(self.box)
        self.transcript.setFrameShape(QFrame.Shape.NoFrame)
        self.transcript.setReadOnly(True)
        box_lay.addWidget(self.box_label)
        box_lay.addWidget(self.transcript, 1)

        # ---- bottom action row (host buttons)
        self._actions_row = QWidget(self)
        self.actions = QHBoxLayout(self._actions_row)
        self.actions.setContentsMargins(12, 0, 12, 10)

        lay.addLayout(top)
        # The scope leads the split and the transcript follows (issue #224 —
        # the waveform is the bigger of the two); the hosts size the band
        # to taste (the pill raises the minimum, #676), the card's stretches
        # distribute the rest.
        lay.addWidget(self.wave, 2)
        lay.addWidget(self.status_row)
        lay.addWidget(self.box, 1)
        lay.addWidget(self._actions_row)

        # Follow the system colour scheme live, like the docs theme.
        QGuiApplication.styleHints().colorSchemeChanged.connect(self._scheme_changed)
        self._apply_tokens()

    # ---- chrome -----------------------------------------------------------

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = self.rect().adjusted(0.5, 0.5, -0.5, -0.5)
        painter.setPen(QPen(QColor(self._tokens["stroke"]), 1))
        painter.setBrush(QColor(self._tokens["face"]))
        painter.drawRoundedRect(rect, CARD_RADIUS, CARD_RADIUS)

    def add_top_control(self, widget: QWidget) -> None:
        """A control in the top bar's trailing end (the pill's Copy/✕)."""
        self._top_extra.addWidget(widget)

    def _scheme_changed(self, _scheme) -> None:
        self._tokens = gui_wave.current_palette()
        self._apply_tokens()
        self.update()

    def _apply_tokens(self) -> None:
        t = self._tokens
        letter = "letter-spacing: 2px; font-weight: 650;"
        self.title.setStyleSheet(f"color: {t['muted']}; {letter}")
        self.dot.setStyleSheet(f"color: {t['accent']}; font-size: 8pt;")
        self.status.setStyleSheet(f"color: {t['ink']};")
        self.box.setStyleSheet(
            f"QFrame#dictation-box {{ background: {t['panel']}; border: 1px solid"
            f" {t['stroke']}; border-radius: 10px; }}"
        )
        self.box_label.setStyleSheet(f"color: {t['muted']}; {letter}")
        self.transcript.setStyleSheet(
            f"QPlainTextEdit {{ background: transparent; border: none;"
            f" color: {t['ink']}; }}"
        )
        # The card's own controls, styled completely (the docs card is a
        # dark surface in the dark scheme; native light buttons would sit
        # on it like stickers). Push buttons get the panel step; tool
        # buttons (the top bar's ✕) stay quiet until hovered — the
        # diamond copy control carries its own scheme colour (#677).
        self.setStyleSheet(
            f"QPushButton {{ background: {t['panel']}; color: {t['ink']};"
            f" border: 1px solid {t['stroke']}; border-radius: 8px;"
            f" padding: 6px 14px; }}"
            f"QPushButton:hover {{ border-color: {t['accent']}; }}"
            f"QPushButton:pressed {{ background: {t['tint']}; }}"
            f"QPushButton:disabled {{ color: {t['muted']}; }}"
            f"QToolButton {{ background: transparent; color: {t['muted']};"
            f" border: none; border-radius: 6px; padding: 2px 6px; }}"
            f"QToolButton:hover {{ color: {t['accent']}; }}"
            f"QToolButton:disabled {{ color: {t['muted']}; }}"
        )
        self._apply_wave_colors()

    def _apply_wave_colors(self) -> None:
        t = self._tokens
        root = self.wave.rootObject()
        if root is None:
            return
        root.setProperty("faceColor", t["face"])
        root.setProperty("accentColor", t["accent"])
        root.setProperty("tintColor", t["tint"])

    def set_status(self, text: str) -> None:
        self.status.setText(text)

    def set_title(self, text: str) -> None:
        self.title.setText(text.upper())
