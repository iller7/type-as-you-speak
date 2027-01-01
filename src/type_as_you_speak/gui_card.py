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
    QAbstractButton,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QToolButton,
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
# maintainer's walk caught the disconnect). #1052 extended the table
# past the rows: the Help toggle wears its glyph from here too. A role
# is a key of gui_wave.current_palette(). The glyph set is the
# maintainer's pick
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
    # #1052: the Help toggle's mark — the universal help question,
    # DejaVu-safe like the rest of the set (#714's cross-machine
    # discipline). The ink role rides with the utility toggles'
    # (Clear, the pill button, Pin): the Help button is a toggle, not a
    # product verb, so the glyph rides the word's ink and the register's
    # accent stays the hover/focus affordance.
    "help": ("?", "ink"),
}

# The dynamic property a styled control remembers its kind under, so ONE
# walk (restyle_action_buttons) can re-wear the register on a scheme flip.
# The values are the ACTION_GLYPHS keys plus the two glyph-less stances:
# "plain" (a raised control with no glyph of its own) and "unavailable"
# (the disabled Toggle — #688's quiet word, #992's chrome).
ACTION_KIND_PROPERTY = "taysActionKind"

# The dynamic property an output label remembers its error state under
# (#1083 QA walk), so the scheme flip's pass can re-derive the ink from
# the new tokens — the same memory shape the register uses above.
ERROR_INK_PROPERTY = "taysErrorInk"


def _register_selector(btn: QAbstractButton) -> str:
    """The stylesheet's type selector for one control: the raised text
    controls come in two widget families (the push buttons and History's
    QToolButtons) and a QSS type selector only matches its own family."""
    return "QToolButton" if isinstance(btn, QToolButton) else "QPushButton"


def _register_qss(selector: str, color: str, t: dict[str, str]) -> str:
    """The designed register's chrome, every state (#992): the panel
    step, the stroke border, the radius and the padding, the accent
    hover/focus affordance, the tinted checked and press (the two
    checkable controls — Pin and Help — keep their on-state readable:
    a full stylesheet would otherwise flatten it), and the muted
    disabled — all from the token table, so both schemes fall out for
    free. One implementation: the card's row, the settings family and
    the pill's row wear the same language because there is only this
    one place that speaks it (the card-scoped copy that made the
    settings family native by omission is gone)."""
    return (
        f"{selector} {{ background: {t['panel']}; color: {color};"
        f" border: 1px solid {t['stroke']}; border-radius: 8px;"
        f" padding: 6px 14px; }}"
        f"{selector}:hover {{ border-color: {t['accent']}; }}"
        f"{selector}:focus {{ border-color: {t['accent']}; }}"
        f"{selector}:checked {{ background: {t['tint']};"
        f" border-color: {t['accent']}; }}"
        f"{selector}:pressed {{ background: {t['tint']}; }}"
        f"{selector}:disabled {{ color: {t['muted']}; }}"
    )


def style_action_button(btn: QAbstractButton, kind: str) -> None:
    """Give one action control its glyph, colour role AND the register's
    chrome in a single call (#992 — one styling language: the settings
    family wore native buttons while the card wore this register, and
    that split was the inconsistency). The glyph is a real centred icon
    (#688 — Qt centres an icon with the text as one unit); the word
    alone stays the text and the accessible name; hosts keep the
    behaviour (handlers, focus policy, tooltips, help registration).
    The kind rides a dynamic property so the flip walk can re-wear it."""
    glyph, role = ACTION_GLYPHS[kind]
    t = gui_wave.current_palette()
    color = t[role]
    btn.setIcon(glyph_icon(glyph, color))
    btn.setProperty(ACTION_KIND_PROPERTY, kind)
    btn.setStyleSheet(_register_qss(_register_selector(btn), color, t))


def style_plain_button(btn: QAbstractButton) -> None:
    """A raised action control with no glyph of its own (the settings
    action row, the file rows' Browse/Open in editor, History's raised
    text controls): the register's chrome with the word on the ink.
    The same one implementation — same states, same flip walk."""
    t = gui_wave.current_palette()
    btn.setProperty(ACTION_KIND_PROPERTY, "plain")
    btn.setStyleSheet(_register_qss(_register_selector(btn), t["ink"], t))


def style_unavailable_button(btn: QAbstractButton) -> None:
    """The unavailable Toggle (#688's stance, extended by #992): it
    promises no action, so it carries no glyph and its word rides the
    muted ink — but it still wears the register's chrome, because its
    disabled neighbour (Cancel) does, and one bare native button beside
    a registered one is the split #992 removes. The memory lets the
    flip walk re-wear it."""
    t = gui_wave.current_palette()
    btn.setIcon(QIcon())
    btn.setProperty(ACTION_KIND_PROPERTY, "unavailable")
    btn.setStyleSheet(_register_qss(_register_selector(btn), t["muted"], t))


def unstyle_action_button(btn: QAbstractButton) -> None:
    """Clear a control back to bare — glyph, stylesheet AND the memory
    the flip walk reads. Nothing calls this for a styled row control
    today; it is the documented exit for a host that takes one back
    (and the stance the unavailable Toggle used to need before #992
    gave it chrome)."""
    btn.setIcon(QIcon())
    btn.setStyleSheet("")
    if btn.property(ACTION_KIND_PROPERTY) is not None:
        # PySide6 has no deleteProperty; setting the value to None is
        # the documented way to remove a dynamic property.
        btn.setProperty(ACTION_KIND_PROPERTY, None)


# The callout row's frame, in one home: the stylesheet below and the
# caller that floors a multi-line callout's height both read these, so
# the padding can never drift from the height the row is given.
CALLOUT_PAD_H = 14
CALLOUT_PAD_V = 6
CALLOUT_BORDER = 1
CALLOUT_FRAME_V = 2 * CALLOUT_PAD_V + 2 * CALLOUT_BORDER


def style_callout_label(label: QLabel) -> None:
    """The first-run callout row's treatment (#990): a highlighted row
    in the register's family — the tint step, the accent border, the
    radius and the padding, the word on the ink — token-driven, so both
    schemes fall out for free. One mechanism, one treatment: the row
    rises beside whichever control the guidance points at, and the
    settings family's chrome stays out of it (this is a row, not a
    raised action — the register's button language does not apply)."""
    t = gui_wave.current_palette()
    label.setStyleSheet(
        f"QLabel {{ background: {t['tint']}; color: {t['ink']};"
        f" border: {CALLOUT_BORDER}px solid {t['accent']};"
        f" border-radius: 8px;"
        f" padding: {CALLOUT_PAD_V}px {CALLOUT_PAD_H}px; }}"
    )


def style_error_label(label: QLabel, error: bool) -> None:
    """Error ink on an output label (#1083 QA walk's ruling): the scheme's
    danger token for error text, plain ink otherwise — one treatment,
    token-driven, both schemes. The callout row says an action is needed
    (#990); this says something went wrong — the maintainer's split:
    errors never wear the callout treatment. The dynamic property marks
    the state so the flip's pass re-derives it through the same token."""
    label.setProperty(ERROR_INK_PROPERTY, error)
    if error:
        label.setStyleSheet(f"color: {gui_wave.current_palette()['danger']};")
    else:
        label.setStyleSheet("")


def restyle_action_buttons(root: QWidget) -> None:
    """Re-wear the register on every control that remembers its kind
    (#992): one walk per scheme flip per surface — the Monitor delegates
    its whole window here, the standalone settings window walks itself,
    the pill and the shared bar re-style their rows directly (their
    buttons sit in layouts the walks also cover; the direct calls keep
    the session button's state word-to-kind mapping in one place).
    Controls with no memory — nothing styled, or deliberately bare —
    are left be."""
    for btn in root.findChildren(QAbstractButton):
        kind = btn.property(ACTION_KIND_PROPERTY)
        if kind is None:
            continue
        if kind == "plain":
            style_plain_button(btn)
        elif kind == "unavailable":
            style_unavailable_button(btn)
        else:
            style_action_button(btn, kind)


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
    glyphs did before #689's table (#682's stance, applied to placement).
    #1031: ``cancel_btn`` may be None — the Monitor's unbusy row carries
    no Cancel (discard stays on the pill's row and `tays cancel`); the
    pill's row keeps passing its own."""
    layout.addStretch(1)
    for w in ahead:
        layout.addWidget(w)
    if cancel_btn is not None:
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
        # #992: the buttons' chrome is NOT here any more. Every raised
        # action control wears the register from its own stylesheet
        # (style_action_button / style_plain_button /
        # style_unavailable_button — one implementation, tokens, every
        # state), so the card cannot drift from the settings family's
        # language the way the card-scoped copy did. The card's own
        # surfaces keep their tokens above.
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
