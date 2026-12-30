# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""The documentation illustration's card language as ONE shared widget (#671).

The floating pill and the Monitor's Live tab render from this card, so the
two live surfaces share one implementation and cannot drift apart — the
same philosophy as the shared ``waveform.qml``. Since #682 the card is
exactly the parts the two surfaces share: the voice-bar band (the shared
scope), a privacy-dot status line, an inset rounded transcript box and the
action row. There is no faux top bar — the window title lives in the
desktop's native decoration, which is also what moves the window (a
client-side drag cannot move a Wayland window, so #676's drag machinery
went with the top bar).

Colours come from the shared token table (:mod:`gui_wave`) and follow the
system colour scheme the way the docs illustration follows the site theme
(light / dark); a scheme change restyles the card live.
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtGui import (
    QFont,
    QColor,
    QIcon,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from . import gui_wave
from .gui_wave import ScopeView

# The docs figure's metrics, translated to widget pixels (docs/assets/site.css
# .dictation-illustration / .voice-signal / .illustration-text).
CARD_RADIUS = 14
STATUS_HEIGHT = 24


def glyph_icon(glyph: str, color: str, px: int = 16) -> QIcon:
    """#688: a glyph as a button icon, ink-centred in its own pixmap.

    An inline glyph in button text rides the baseline, not the optical
    centre of the text (the maintainer's screenshot); Qt, on the other
    hand, centres an icon with the text as one unit. The colour is baked
    into the pixmap — hosts redraw the icon when the scheme or the
    button's state changes."""
    pix = QPixmap(px, px)
    pix.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pix)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    font = QFont()
    font.setPixelSize(int(px * 0.8))
    path = QPainterPath()
    path.addText(0.0, 0.0, font, glyph)
    ink = path.boundingRect()
    if ink.isEmpty():
        # The font lacks the glyph: fall back to centred text. The pen
        # carries the requested colour — the fallback rides the scheme
        # like every other glyph, not the painter's default black (the
        # scheme-flip test caught it: a runner without an emoji font
        # drew both schemes' glyphs in black).
        painter.setPen(QColor(color))
        painter.drawText(pix.rect(), Qt.AlignmentFlag.AlignCenter, glyph)
    else:
        painter.translate(
            (px - ink.width()) / 2.0 - ink.x(),
            (px - ink.height()) / 2.0 - ink.y(),
        )
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(color))
        painter.drawPath(path)
    painter.end()
    return QIcon(pix)


# The action row's glyphs and colour roles, in ONE place: every surface
# that renders a card action button calls style_action_button() for it,
# so the pill's row and the Monitor's Live row cannot drift (#689
# re-iconed the Live row and left the pill's row behind; the
# maintainer's walk caught the disconnect). A role is a key of
# gui_wave.current_palette(). The glyph set is the maintainer's pick
# of 2026-12-27 (#714), revised the same day for cross-machine
# certainty: the bin and eye codepoints render monochrome on some machines and colour emoji
# on others (the codepoints live in both symbol and colour-emoji
# fonts), so Clear and the pill button carry DejaVu Sans geometric
# glyphs instead — ⊘ and ◎ — and Stop carries ◼, the DejaVu-safe
# square, in the amber role.
ACTION_GLYPHS = {
    "copy": ("◇", "accent"),
    "clear": ("⊘", "ink"),
    "cancel": ("✕", "ink"),
    "pill": ("◎", "ink"),
    "pin": ("▲", "ink"),
    "start": ("▶", "accent"),
    "stop": ("◼", "amber"),
}


def style_action_button(btn: QPushButton, kind: str) -> None:
    """Give one action-row button its glyph and colour role: the glyph
    as a real centred icon (#688 — Qt centres an icon with the text as
    one unit), the text colour on the button, and the disabled mute
    restated so a host card's own disabled rule cannot win over the
    button's state colour. The word alone stays the text and the
    accessible name; hosts keep the behaviour (handlers, focus policy,
    tooltips, help registration)."""
    glyph, role = ACTION_GLYPHS[kind]
    t = gui_wave.current_palette()
    color = t[role]
    btn.setIcon(glyph_icon(glyph, color))
    btn.setStyleSheet(
        f"QPushButton {{ color: {color}; }}"
        f"QPushButton:disabled {{ color: {t['muted']}; }}"
    )


def session_kind(word: str, stop_word: str, start_word: str) -> str | None:
    """The kind of a Start/Stop control from the word it shows; None for
    the unavailable state's plain Toggle, which promises no action. Both
    card surfaces own a Start/Stop control — this is the one place the
    word-to-kind mapping lives."""
    if word == stop_word:
        return "stop"
    if word == start_word:
        return "start"
    return None


def place_session_controls_end(layout, cancel_btn, session_btn, *, ahead=()) -> None:
    """#703: the one home for where the session controls sit — the right
    end of the action row: a stretch, then Cancel, then Start/Stop, so
    Start/Stop sits rightmost. #993: ``ahead`` names widgets of the row's
    always-present zone that sit left of the session controls — the
    Monitor's global bottom row passes its Show Pill button there (the
    pill is a global utility, not a Live-tab control); the pill's own row
    passes nothing, so its placement is unchanged. Both surfaces that
    render a card action row place them through this one helper — the
    Monitor's global bottom row through the status panel's relocation
    method (#991; it rides the row present on every tab), the pill's row
    directly — so the placement cannot drift between the two the way the
    glyphs did before #689's table (#682's stance, applied to placement)."""
    layout.addStretch(1)
    for w in ahead:
        layout.addWidget(w)
    layout.addWidget(cancel_btn)
    layout.addWidget(session_btn)


class _DoubleTapFilter(QObject):
    """#682: a double click on a display-only surface toggles dictation.
    A single click stays inert; the transcript is not a surface here, so
    selection-by-drag stays the mouse's. Both hosts install it through
    ``DictationCard.set_double_click_toggle`` — one implementation."""

    def __init__(self, callback, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.callback = callback

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        if (
            event.type() == QEvent.Type.MouseButtonDblClick
            and event.button() == Qt.MouseButton.LeftButton
        ):
            self.callback()
            return True
        return False


class DictationCard(QWidget):
    """One rounded card in the docs illustration's language.

    Hosts read the parts they need (``wave``, ``status``, ``transcript``,
    ``actions``) and keep ownership of the timers and feeds — the card is
    chrome, not behaviour. Since #682 there is no top bar: the window
    title lives in the desktop's native decoration. Since #993 the action
    row is optional (``actions=False``): the Monitor's card hosts none —
    its controls ride the window's global bottom row — while the pill's
    card keeps the row by default.
    """

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        transcript_label: str = "Transcript",
        actions: bool = True,
    ) -> None:
        super().__init__(parent)
        self._tokens = gui_wave.current_palette()
        self._double_tap: _DoubleTapFilter | None = None

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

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
        # #993: the Monitor's card hosts no row — its controls ride the
        # window's global bottom row instead (the #671 drift the issue
        # accepts: the pill keeps its own row, so the default stays).
        if actions:
            self._actions_row = QWidget(self)
            self.actions = QHBoxLayout(self._actions_row)
            # #686: top breathing room — the buttons used to sit hard
            # against the transcript box's bottom edge.
            self.actions.setContentsMargins(12, 10, 12, 10)
        else:
            self._actions_row = None
            self.actions = None

        # The scope leads the split and the transcript follows (issue #224 —
        # the waveform is the bigger of the two); the hosts size the band
        # to taste (the pill raises the minimum, #676), the card's stretches
        # distribute the rest.
        lay.addWidget(self.wave, 2)
        lay.addWidget(self.status_row)
        lay.addWidget(self.box, 1)
        if self._actions_row is not None:
            lay.addWidget(self._actions_row)

        # Follow the colour scheme live through the bridge (#836): the
        # platform's changes and the appearance override (#830) both
        # restyle the card, wherever the platform emits or not.
        gui_wave.scheme_changed.connect(self._scheme_changed)
        self._apply_tokens()

    # ---- chrome -----------------------------------------------------------

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = self.rect().adjusted(0.5, 0.5, -0.5, -0.5)
        painter.setPen(QPen(QColor(self._tokens["stroke"]), 1))
        painter.setBrush(QColor(self._tokens["face"]))
        painter.drawRoundedRect(rect, CARD_RADIUS, CARD_RADIUS)

    def set_double_click_toggle(self, callback) -> None:
        """#682: a double click on the display-only surfaces (the wave band,
        the status line) fires the host's toggle — the same affordance on
        both hosts. A single click does nothing; the transcript keeps mouse
        selection (it carries no filter)."""
        if self._double_tap is None:
            self._double_tap = _DoubleTapFilter(callback, self)
            # The status line's labels are the deepest widgets under the
            # cursor — carry the filter on them too, so the gesture is
            # caught wherever it lands (a consumed event fires once).
            for surface in (self.wave, self.status_row, self.dot, self.status):
                surface.installEventFilter(self._double_tap)
        else:
            self._double_tap.callback = callback

    def _scheme_changed(self, _scheme) -> None:
        self._tokens = gui_wave.current_palette()
        self._apply_tokens()
        self.update()

    def _apply_tokens(self) -> None:
        t = self._tokens
        letter = "letter-spacing: 2px; font-weight: 650;"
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
        # on it like stickers): push buttons get the panel step. The copy
        # control carries its own scheme colour on top (#677).
        self.setStyleSheet(
            f"QPushButton {{ background: {t['panel']}; color: {t['ink']};"
            f" border: 1px solid {t['stroke']}; border-radius: 8px;"
            f" padding: 6px 14px; }}"
            f"QPushButton:hover {{ border-color: {t['accent']}; }}"
            f"QPushButton:pressed {{ background: {t['tint']}; }}"
            f"QPushButton:disabled {{ color: {t['muted']}; }}"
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
