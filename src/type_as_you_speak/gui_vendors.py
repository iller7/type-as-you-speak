# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""The recognition engines' vendor identity (#750): one table carrying each
engine's vendor name, the model-weights licence line and the logo mark, so
the model chooser's radios and the Help panel's engine tips read from one
implementation and cannot drift.

The licences were verified against the model cards and licence files on
2026-12-28 (Parakeet CC-BY-4.0, Granite Apache-2.0, Cohere Apache-2.0,
Whisper MIT) — change a line here only with a fresh verification.

The marks ship as SVG templates beside the module (icons/vendor-*.svg):
single-colour marks carry an ``__INK__`` fill that the renderer replaces
with the scheme's ink colour, so they read on both schemes; the marks whose
sources carry brand colours (IBM's blue, Cohere's palette) keep them. Each
file's header comment records the mark's source and licence. The marks are
decorative identifiers of the engines' vendors — the words carry the facts,
and no endorsement is implied.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QByteArray, Qt
from PySide6.QtGui import QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

from . import gui_data, gui_wave

# The logo's height in pixels; the width follows each mark's viewBox, and a
# wide mark (IBM's 8-bar wordmark) is capped so its visual weight sits with
# the square marks in the row (#750 review). Shared by the chooser's radios
# and the Help panel so the two surfaces stay in step.
LOGO_HEIGHT = 18

# The Help panel's rich-text path resamples inline images (QTextDocument
# places them at fractional positions), so a 1:1 raster arrives
# soft-jagged (#750, maintainer's review). The panel's mark is rendered at
# this factor times the logical size and downscaled by the HTML's
# width/height; the radios keep the 1:1 raster — their icon blit is crisp
# as shipped.
RICH_SCALE = 3

# The fill placeholder the single-colour marks carry; the renderer swaps it
# for the active scheme's ink.
INK_TOKEN = "__INK__"

ICONS_DIR = Path(__file__).parent / "icons"


@dataclass(frozen=True)
class Vendor:
    """One engine's vendor identity."""

    engine: str
    name: str  # the byline's name ("by NVIDIA")
    licence: str  # the full line under the byline
    svg: str  # the mark's file under icons/
    ink: bool  # True: render in the scheme's ink; False: keep brand colours
    max_width: int | None = None  # wide marks are capped (#750 review)


VENDORS: dict[str, Vendor] = {
    "whisper": Vendor(
        "whisper",
        "OpenAI",
        "Model weights: MIT.",
        "vendor-openai.svg",
        ink=True,
    ),
    "cohere": Vendor(
        "cohere",
        "Cohere",
        "Model weights: Apache 2.0.",
        "vendor-cohere.svg",
        ink=False,
    ),
    "granite": Vendor(
        "granite",
        "IBM",
        "Model weights: Apache 2.0.",
        "vendor-ibm.svg",
        ink=False,
        max_width=40,
    ),
    "parakeet": Vendor(
        "parakeet",
        "NVIDIA",
        "Model weights: CC-BY-4.0 (attribution required).",
        "vendor-nvidia.svg",
        ink=True,
    ),
}

# The Help panel receives tips as plain strings, so it finds the vendor by
# the tip's text: the index is derived from the same constants the radios
# register, never a copy.
_TIP_INDEX: dict[str, Vendor] = {
    gui_data.TIPS[f"engine_{engine}"]: vendor for engine, vendor in VENDORS.items()
}

# (engine, size, dark, scale) → pixmap: the marks re-render only when the
# scheme, the size or the scale changes.
_CACHE: dict[tuple[str, int, bool, int], QPixmap | None] = {}


def for_tip(tip: str) -> Vendor | None:
    """The vendor behind an engine hover tip, or None for any other field."""
    return _TIP_INDEX.get(tip)


def _mark(vendor: Vendor, size: int, scale: int) -> QPixmap | None:
    """The mark rendered at `scale` times the logical height. None when the
    mark's file is missing — a broken install degrades to an icon-less
    surface (the tray's icon pattern), it never crashes the host."""
    path = ICONS_DIR / vendor.svg
    if not path.is_file():
        return None
    text = path.read_text(encoding="utf-8")
    if vendor.ink:
        text = text.replace(INK_TOKEN, gui_wave.current_palette()["ink"])
    renderer = QSvgRenderer(QByteArray(text.encode("utf-8")))
    box = renderer.viewBox()
    aspect = box.width() / box.height()
    width = max(1, round(size * scale * aspect))
    height = size * scale
    if vendor.max_width is not None and width > vendor.max_width * scale:
        # The cap shrinks the width and lets the height follow, aspect
        # kept: the wordmark ends up a little wider than the square
        # marks but a shade shorter, so the row stays even (#750,
        # maintainer's screenshot review).
        width = vendor.max_width * scale
        height = max(1, round(width / aspect))
    pixmap = QPixmap(width, height)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    renderer.render(painter)
    painter.end()
    return pixmap


def _cached_mark(engine: str, size: int, dark: bool, scale: int) -> QPixmap | None:
    """The cached mark, with the file check per call: a broken install
    (mark gone) must degrade on every call — the cache never masks the
    missing file."""
    if not (ICONS_DIR / VENDORS[engine].svg).is_file():
        return None
    key = (engine, size, dark, scale)
    if key not in _CACHE:
        _CACHE[key] = _mark(VENDORS[engine], size, scale)
    return _CACHE[key]


def logo_pixmap(engine: str, size: int) -> QPixmap | None:
    """The engine's vendor mark at its logical size (the width follows the
    mark's viewBox), rendered for the active colour scheme. The chooser's
    radios blit it 1:1. See logo_rich_pixmap for the Help panel's path.
    None when the mark's file is missing — a broken install degrades to an
    icon-less surface (the tray's icon pattern), it never crashes the host."""
    return _cached_mark(engine, size, gui_wave.scheme_is_dark(), 1)


def logo_rich_pixmap(engine: str, size: int) -> QPixmap | None:
    """The same mark supersampled for the Help panel's rich text:
    RICH_SCALE times the logical size, the HTML's width/height carrying the
    logical geometry so QTextDocument's resampling has headroom to soften
    into (#750, maintainer's review). None degrades like logo_pixmap."""
    return _cached_mark(engine, size, gui_wave.scheme_is_dark(), RICH_SCALE)
