# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""The history topic map's window (#736, refining #678): the read-only view
that paints :mod:`history_map`'s projection — a QWidget canvas in the
painting language of :mod:`gui_card` (scheme tokens, live restyle), in its
own window opened from the History tab.

The map is a projection, never a second store: it reads through
:func:`history.entries` like the list does (saved retention, purge-on-access),
holds no state of its own, and logs nothing — the history's privacy contract
covers this surface too."""

import math

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QGuiApplication
from PySide6.QtWidgets import (
    QLabel,
    QMainWindow,
    QVBoxLayout,
    QWidget,
)

from . import gui_wave, history, history_map
from .config import load_config

# Paint metrics, in pixels: the circle's positions scale to the window, the
# node discs and label fonts grow with how often a topic comes up, so the
# map stays readable at any scale.
_MIN_NODE_RADIUS_PX = 5.0
_MAX_NODE_RADIUS_PX = 24.0
_MIN_LABEL_FONT_PX = 9
_MAX_LABEL_FONT_PX = 22
_LABEL_OFFSET_PX = 6.0
_LABEL_MAX_PX = 160
_MARGIN_PX = 48.0


class HistoryMapView(QWidget):
    """The read-only canvas: topic nodes on the circle, sized by how often
    they come up, with the co-occurrence links between them. No interaction
    beyond resizing — the History tab remains the surface that acts on
    entries."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._map = history_map.HistoryMap((), (), 0, 0)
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

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor(self._tokens["face"]))
        m = self._map
        if not m.nodes:
            return  # the window's caption carries the empty state
        w, h = float(self.width()), float(self.height())
        extent = max(math.hypot(n.x, n.y) for n in m.nodes) or 1.0
        avail = min(w, h) - 2.0 * _MARGIN_PX
        scale = max(avail / (2.0 * extent), 0.1)
        cx, cy = w / 2.0, h / 2.0
        positions = [(cx + n.x * scale, cy + n.y * scale) for n in m.nodes]
        # The co-occurrence chords first (under the nodes): dashed accent,
        # thickened by how many entries mention both topics together.
        for e in m.edges:
            width = 0.8 + 0.35 * min(e.weight, 5)
            painter.setPen(
                QPen(QColor(self._tokens["accent"]), width, Qt.PenStyle.DashLine)
            )
            painter.drawLine(QPointF(*positions[e.a]), QPointF(*positions[e.b]))
        # The node discs and labels. The disc radius and the label font both
        # grow with the topic's frequency; the most frequent topic wears the
        # accent, the rest the tint.
        freqs = [n.freq for n in m.nodes]
        lo, hi = min(freqs), max(freqs)
        span = hi - lo
        for i, n in enumerate(m.nodes):
            sx, sy = positions[i]
            t = (n.freq - lo) / span if span > 0 else 0.5
            r = _MIN_NODE_RADIUS_PX + t * (_MAX_NODE_RADIUS_PX - _MIN_NODE_RADIUS_PX)
            painter.setBrush(
                QColor(self._tokens["accent"] if i == 0 else self._tokens["tint"])
            )
            # The ring rides the muted token: the stroke hairline that draws
            # the edges disappears against the surface at this size, and a
            # node the eye cannot find is not a map.
            painter.setPen(QPen(QColor(self._tokens["muted"]), 1.2))
            painter.drawEllipse(QPointF(sx, sy), r, r)
            font_px = _MIN_LABEL_FONT_PX + t * (_MAX_LABEL_FONT_PX - _MIN_LABEL_FONT_PX)
            font = QFont()
            font.setPixelSize(int(round(font_px)))
            painter.setFont(font)
            metrics = painter.fontMetrics()
            text = metrics.elidedText(
                n.label, Qt.TextElideMode.ElideRight, _LABEL_MAX_PX
            )
            # The label rides outward along the node's radius, elided to a
            # fixed width so the rim stays legible.
            rr = math.hypot(n.x, n.y)
            ux, uy = (n.x / rr, n.y / rr) if rr > 1e-9 else (1.0, 0.0)
            lx = sx + ux * (r + _LABEL_OFFSET_PX)
            ly = sy + uy * (r + _LABEL_OFFSET_PX) + font_px * 0.35
            painter.setPen(QColor(self._tokens["ink"]))
            if ux >= 0:
                painter.drawText(QPointF(lx, ly), text)
            else:
                painter.drawText(
                    QPointF(lx - metrics.horizontalAdvance(text), ly), text
                )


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
