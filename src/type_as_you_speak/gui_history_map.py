# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""The history mind map's window (#678): the read-only view that paints
:mod:`history_map`'s projection — a QWidget canvas in the painting
language of :mod:`gui_card` (scheme tokens, live restyle), in its own
window opened from the History tab.

The map is a projection, never a second store: it reads through
:func:`history.entries` like the list does (saved retention,
purge-on-access), holds no state of its own, and logs nothing — the
history's privacy contract covers this surface too."""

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

# Paint metrics, in pixels: the spiral's positions scale to the window,
# the node discs and labels keep their size, so the map stays readable
# at any scale.
_NODE_RADIUS_PX = 5.0
_LABEL_FONT_PX = 8
_LABEL_OFFSET_PX = 8.0
_LABEL_MAX_PX = 120
_MARGIN_PX = 48.0


class HistoryMapView(QWidget):
    """The read-only canvas: the nodes on the spiral, the temporal chain
    and the semantic links. No interaction beyond resizing — the History
    tab remains the surface that acts on entries."""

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
        # The temporal chain first (under everything), then the semantic
        # chords: dashed accent, distinct from the chain's solid hairline.
        painter.setPen(QPen(QColor(self._tokens["stroke"]), 1.0))
        for e in m.edges:
            if e.kind == "temporal":
                painter.drawLine(QPointF(*positions[e.a]), QPointF(*positions[e.b]))
        painter.setPen(QPen(QColor(self._tokens["accent"]), 1.4, Qt.PenStyle.DashLine))
        for e in m.edges:
            if e.kind == "semantic":
                painter.drawLine(QPointF(*positions[e.a]), QPointF(*positions[e.b]))
        # The nodes and their labels: the newest entry wears the accent,
        # the rest the tint; each label rides outward along its radius,
        # elided to a fixed width so the rim stays legible.
        font = QFont()
        font.setPixelSize(_LABEL_FONT_PX)
        painter.setFont(font)
        metrics = painter.fontMetrics()
        for i, n in enumerate(m.nodes):
            sx, sy = positions[i]
            newest = i == m.shown - 1
            painter.setBrush(
                QColor(self._tokens["accent"] if newest else self._tokens["tint"])
            )
            # The ring rides the muted token: the stroke hairline that
            # draws the edges disappears against the surface at this size,
            # and a node the eye cannot find is not a map.
            painter.setPen(QPen(QColor(self._tokens["muted"]), 1.2))
            painter.drawEllipse(QPointF(sx, sy), _NODE_RADIUS_PX, _NODE_RADIUS_PX)
            r = math.hypot(n.x, n.y)
            ux, uy = (n.x / r, n.y / r) if r > 1e-9 else (1.0, 0.0)
            lx = sx + ux * (_NODE_RADIUS_PX + _LABEL_OFFSET_PX)
            ly = sy + uy * (_NODE_RADIUS_PX + _LABEL_OFFSET_PX)
            text = metrics.elidedText(
                n.text, Qt.TextElideMode.ElideRight, _LABEL_MAX_PX
            )
            painter.setPen(QColor(self._tokens["ink"]))
            if ux >= 0:
                painter.drawText(QPointF(lx, ly + 3), text)
            else:
                painter.drawText(
                    QPointF(lx - metrics.horizontalAdvance(text), ly + 3), text
                )


class HistoryMapWindow(QMainWindow):
    """The map in its own window (#678), opened from the History tab: a
    caption that says what is shown, and the canvas. The window reads
    the store on every show — "showing is the event", the same contract
    as the History page itself — and never writes to it."""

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
        elif m.shown < m.total:
            self.caption_label.setText(
                self.tr(
                    "Showing the newest {shown} of {total} saved — oldest "
                    "at the centre, newest at the rim."
                ).format(shown=m.shown, total=m.total)
            )
        else:
            self.caption_label.setText(
                self.tr(
                    "{total} saved — oldest at the centre, newest at the rim."
                ).format(total=m.total)
            )

    def _scheme_changed(self, _scheme) -> None:
        self._apply_tokens()
        self.view.update()

    def _apply_tokens(self) -> None:
        self.caption_label.setStyleSheet(
            f"color: {gui_wave.current_palette()['muted']};"
        )
