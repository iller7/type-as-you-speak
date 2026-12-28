# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""The history topic map's window (#736, refining #678, #745): the read-only
view that paints :mod:`history_map`'s projection — a dense word cloud, the
shape the maintainer asked for: topics packed edge-to-edge, sized by how
often they come up, in a mixed palette, no circle and no links. A QWidget
canvas in the painting language of :mod:`gui_card` (scheme tokens, live
restyle), in its own window opened from the History tab.

The map is a projection, never a second store: it reads through
:func:`history.entries` like the list does (saved retention, purge-on-access),
holds no state of its own, and logs nothing — the history's privacy contract
covers this surface too."""

import math
from dataclasses import dataclass

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QGuiApplication
from PySide6.QtWidgets import (
    QLabel,
    QMainWindow,
    QVBoxLayout,
    QWidget,
)

from . import gui_wave, history, history_map
from .config import load_config

# Paint metrics, in pixels: the cloud packs into the window, a word's size
# grows with how often its topic comes up, and the packing stays dense —
# words sit edge-to-edge like the reference word cloud, with a hair of air
# between them so no two glyphs touch. The font bounds scale with the
# window so a big window gets a big cloud, the reference's look.
_MIN_FONT_FRACTION = 0.025  # of the window height
_MAX_FONT_FRACTION = 0.10
_MIN_FONT_PX = 9.0
_MAX_FONT_PX = 72.0
_PACK_PADDING_PX = 3.0
_MARGIN_PX = 10.0
# A topic word wider than this fraction of the window is elided, so one
# monster word cannot stretch past the canvas; the fraction scales with the
# window so big windows keep big words whole.
_LABEL_MAX_FRACTION = 0.6
# Each word walks an outward spiral from the centre until it clears every
# placed word — collision-based packing, so words sit edge-to-edge and the
# cloud grows as one dense mass like the reference word cloud (the reference
# reaches the edges only because it carries ~90 words; ours caps at 40).
# Angle step in radians, radius growth in pixels per radian, sample cap so a
# hopeless spot fails fast instead of spinning.
_SPIRAL_STEP_RAD = 0.25
_SPIRAL_GROWTH_PX_PER_RAD = 2.0
_MAX_SPIRAL_SAMPLES = 1200

# The cloud's palette, per scheme: saturated hues that hold contrast on the
# docs' light and dark faces. The chrome stays on the scheme tokens; the
# cloud is data, and a word cloud is meant to wear many colours (the
# maintainer's reference). Rank order cycles the palette, so the most
# frequent topic always opens on the first hue.
_CLOUD_COLOURS_LIGHT = (
    "#7c3aed",  # violet
    "#2563eb",  # blue
    "#0d9488",  # teal
    "#16a34a",  # green
    "#ea580c",  # orange
    "#dc2626",  # red
    "#c026d3",  # fuchsia
)
_CLOUD_COLOURS_DARK = (
    "#c4b5fd",
    "#93c5fd",
    "#5eead4",
    "#86efac",
    "#fdba74",
    "#fca5a5",
    "#f0abfc",
)


@dataclass(frozen=True)
class PlacedWord:
    """One packed word: the rect it occupies (top-left plus size), the font
    size it wears, the colour it is drawn in, and the ascent its baseline
    hangs from."""

    label: str
    x: float
    y: float
    width: float
    height: float
    font_px: int
    colour: str
    ascent: float


def _clears(
    x: float,
    y: float,
    tw: float,
    th: float,
    placed: list[tuple[float, float, float, float]],
) -> bool:
    """True when a word at ``(x, y)`` of size ``tw`` x ``th`` stays clear of
    every placed word's rect, with the packing's hair of air."""
    pad = _PACK_PADDING_PX
    return not any(
        x - pad < ox1 and x + tw + pad > ox0 and y - pad < oy1 and y + th + pad > oy0
        for (ox0, oy0, ox1, oy1) in placed
    )


def _find_spot(
    cx: float,
    cy: float,
    tw: float,
    th: float,
    placed: list[tuple[float, float, float, float]],
    w: float,
    h: float,
) -> tuple[float, float] | None:
    """The first spot on an outward spiral from the centre that keeps a word
    of size ``tw`` x ``th`` inside the margins and clear of every placed
    word — the classic packed-cloud placement, deterministic by construction.
    ``None`` when the spiral ran out without a clear spot (a blocked ray or
    a too-small window); the caller falls back to the grid scan."""
    rw, rh = tw + 2 * _PACK_PADDING_PX, th + 2 * _PACK_PADDING_PX
    theta = 0.0
    for _ in range(_MAX_SPIRAL_SAMPLES):
        r = _SPIRAL_GROWTH_PX_PER_RAD * theta
        x = cx - rw / 2 + r * math.cos(theta)
        y = cy - rh / 2 + r * math.sin(theta)
        if (
            x < _MARGIN_PX
            or y < _MARGIN_PX
            or x + rw > w - _MARGIN_PX
            or y + rh > h - _MARGIN_PX
        ):
            theta += _SPIRAL_STEP_RAD
            continue
        if _clears(x + _PACK_PADDING_PX, y + _PACK_PADDING_PX, tw, th, placed):
            return x + _PACK_PADDING_PX, y + _PACK_PADDING_PX
        theta += _SPIRAL_STEP_RAD
    return None


_GRID_STEP_PX = 24.0


def _scan_grid(
    tw: float,
    th: float,
    placed: list[tuple[float, float, float, float]],
    w: float,
    h: float,
) -> tuple[float, float] | None:
    """Row-major scan of the whole canvas for the first clear spot — the
    fallback when the centre spiral ran out, so a word never drops while
    empty canvas remains and the cloud reaches the edges like the reference.
    Deterministic: same map and size, same scan."""
    y = _MARGIN_PX
    while y + th + _PACK_PADDING_PX <= h - _MARGIN_PX:
        x = _MARGIN_PX
        while x + tw + _PACK_PADDING_PX <= w - _MARGIN_PX:
            if _clears(x, y, tw, th, placed):
                return x, y
            x += _GRID_STEP_PX
        y += _GRID_STEP_PX
    return None


class HistoryMapView(QWidget):
    """The read-only canvas: a dense word cloud of the topics, packed
    largest-first and sized by how often they come up. No interaction
    beyond resizing — the History tab remains the surface that acts on
    entries."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._map = history_map.HistoryMap((), 0, 0)
        self._tokens = gui_wave.current_palette()
        self.setMinimumSize(240, 180)
        # Follow the system colour scheme live, like the card (#671).
        QGuiApplication.styleHints().colorSchemeChanged.connect(self._scheme_changed)

    def current_map(self) -> history_map.HistoryMap:
        """The projection currently painted (empty until the first set)."""
        return self._map

    def set_map(self, m: history_map.HistoryMap) -> None:
        self._map = m
        self.update()

    def _scheme_changed(self, _scheme) -> None:
        self._tokens = gui_wave.current_palette()
        self.update()

    def cloud_layout(self, w: float, h: float) -> list[PlacedWord]:
        """Pack the topics into a ``w`` x ``h`` window: largest first, each
        word at the first spot on an outward spiral that clears every placed
        word. Deterministic — the same map and size always pack the same —
        and a word that cannot fit is dropped rather than overlapped, so a
        window too small for its cloud degrades instead of colliding."""
        m = self._map
        if not m.nodes or w <= 0 or h <= 0:
            return []
        freqs = [n.freq for n in m.nodes]
        lo, hi = min(freqs), max(freqs)
        span = hi - lo
        min_px = max(_MIN_FONT_PX, _MIN_FONT_FRACTION * h)
        max_px = min(_MAX_FONT_PX, max(_MIN_FONT_PX + 1.0, _MAX_FONT_FRACTION * h))
        colours = (
            _CLOUD_COLOURS_DARK if gui_wave.scheme_is_dark() else _CLOUD_COLOURS_LIGHT
        )
        placed: list[tuple[float, float, float, float]] = []
        result: list[PlacedWord] = []
        for i, n in enumerate(m.nodes):
            t = (n.freq - lo) / span if span > 0 else 0.5
            font_px = int(round(min_px + t * (max_px - min_px)))
            font = QFont()
            font.setPixelSize(font_px)
            fm = QFontMetrics(font)
            text = fm.elidedText(
                n.label, Qt.TextElideMode.ElideRight, max(120.0, 0.6 * w)
            )
            tw = fm.horizontalAdvance(text)
            th = fm.ascent() + fm.descent()
            spot = _find_spot(w / 2.0, h / 2.0, tw, th, placed, w, h)
            if spot is None:
                # The centre spiral ran out (blocked ray): scan the whole
                # canvas so no word drops while empty space remains.
                spot = _scan_grid(tw, th, placed, w, h)
            if spot is None:
                continue
            placed.append((spot[0], spot[1], spot[0] + tw, spot[1] + th))
            result.append(
                PlacedWord(
                    label=text,  # the elided form: what the rect was measured for
                    x=spot[0],
                    y=spot[1],
                    width=tw,
                    height=th,
                    font_px=font_px,
                    colour=colours[i % len(colours)],
                    ascent=fm.ascent(),
                )
            )
        return result

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor(self._tokens["face"]))
        for p in self.cloud_layout(float(self.width()), float(self.height())):
            font = QFont()
            font.setPixelSize(p.font_px)
            painter.setFont(font)
            painter.setPen(QColor(p.colour))
            painter.drawText(QPointF(p.x, p.y + p.ascent), p.label)


class HistoryMapWindow(QMainWindow):
    """The map in its own window (#678), opened from the History tab: a
    caption that says what is shown, and the canvas. The window reads the
    store on every show — "showing is the event", the same contract as the
    History page itself — and never writes to it."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(self.tr("History map"))
        self.view = HistoryMapView(self)
        self.caption_label = QLabel("")
        self.caption_label.setWordWrap(True)
        central = QWidget(self)
        lay = QVBoxLayout(central)
        lay.addWidget(self.caption_label)
        lay.addWidget(self.view, 1)
        self.setCentralWidget(central)
        self.resize(880, 640)
        QGuiApplication.styleHints().colorSchemeChanged.connect(self._scheme_changed)
        self._apply_tokens()

    def showEvent(self, event) -> None:
        # The window is a live view of the store: re-read when it becomes
        # visible, no timer — like the History page's own showEvent.
        super().showEvent(event)
        self.refresh()

    def refresh(self) -> None:
        """Read the store through the list's own reader (the saved
        retention, purge-on-access) and rebuild the projection."""
        retention = str(load_config().get("history_retention", "off"))
        m = history_map.build_map(history.entries(retention))
        self.view.set_map(m)
        if m.total == 0:
            self.caption_label.setText(
                self.tr(
                    "No entries yet — dictations appear here once the "
                    "history is on and you dictate."
                )
            )
        elif not m.nodes:
            self.caption_label.setText(
                self.tr(
                    "No recurring topics yet — talk about something across "
                    "a couple of entries and it appears here."
                )
            )
        elif m.considered < m.total:
            self.caption_label.setText(
                self.tr(
                    "{count} topics from the newest {considered} of {total} "
                    "saved entries — the more you talk about a topic, the "
                    "larger it appears."
                ).format(count=len(m.nodes), considered=m.considered, total=m.total)
            )
        else:
            self.caption_label.setText(
                self.tr(
                    "{count} topics from your {considered} saved entries — "
                    "the more you talk about a topic, the larger it appears."
                ).format(count=len(m.nodes), considered=m.considered)
            )

    def _scheme_changed(self, _scheme) -> None:
        self._apply_tokens()
        self.view.update()

    def _apply_tokens(self) -> None:
        self.caption_label.setStyleSheet(
            f"color: {gui_wave.current_palette()['muted']};"
        )
