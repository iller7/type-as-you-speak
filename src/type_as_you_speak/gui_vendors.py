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

The About page's links carry badges of the same contract (icons/link-*.svg,
#910): one small mark per project and donation link, rendered through the
same machinery and carried into rich text as a data URI (link_badge_uri).
"""

from __future__ import annotations

import base64
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, Qt
from PySide6.QtGui import QGuiApplication, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

from . import gui_data, gui_wave

# The logo's height in pixels; the width follows each mark's viewBox, and a
# wide mark (IBM's 8-bar wordmark) is capped so its visual weight sits with
# the square marks in the row (#750 review). Shared by the chooser's radios
# and the Help panel so the two surfaces stay in step.
LOGO_HEIGHT = 18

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

# The About page's link badges (#910): one small mark per project and
# donation link, rendered by the same pipeline as the vendor marks below.
# Colour classes (#930, re-shaped by #945): github and issues bake the
# scheme's ink (the __INK__ fill swapped at render time — dark-on-light,
# light-on-dark); the donation pair carries the brands' own marks — the
# Sponsors heart solid in the muted pink that clears >= 3:1 against both
# product faces (#933), and the Ko-fi symbol exactly as Ko-fi's
# brand-asset kit publishes it, its outline through the ink token so the
# light face gets the kit's dark outline and the dark face its white
# variant. Monochrome hue badges were the #930/#933 shape and read as
# grain at badge size (the maintainer's walk, #945): a mark needs its
# outline, interior and accent to legibly fill 24 px. The badges are
# decorative link identifiers, the words carry the facts, and no
# endorsement is implied. Each file's header comment records the mark's
# source and licence. The three square marks carry a 24-viewBox; the
# Ko-fi symbol is 241×194, so the row sizes each badge by its own
# proportions (link_badge_geometry).
LINK_MARKS: dict[str, str] = {
    "github": "link-github.svg",
    "issues": "link-issues.svg",
    "sponsor": "link-sponsor.svg",
    "kofi": "link-kofi.svg",
}

# The badge's height in pixels: inline with the link's words. The marks'
# art lives on a 24-unit grid (simple-icons), so a 16 px blit area-averages
# the octocat and the cup into grain (the maintainer's test walk, #919) —
# 24 px reads clean at native scale on both device pixel ratios.
LINK_HEIGHT = 24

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


def _mark_spec(name: str) -> tuple[str, bool, int | None] | None:
    """The (svg, ink, max-width) behind a mark name — a vendor engine or a
    link badge (#910) — or None for an unknown name."""
    vendor = VENDORS.get(name)
    if vendor is not None:
        return vendor.svg, vendor.ink, vendor.max_width
    svg = LINK_MARKS.get(name)
    if svg is not None:
        return svg, True, None
    return None


def _mark(
    svg: str, ink: bool, max_width: int | None, size: int, scale: int
) -> QPixmap | None:
    """The mark rendered at `scale` times the logical height. None when the
    mark's file is missing — a broken install degrades to an icon-less
    surface (the tray's icon pattern), it never crashes the host."""
    path = ICONS_DIR / svg
    if not path.is_file():
        return None
    text = path.read_text(encoding="utf-8")
    if ink:
        text = text.replace(INK_TOKEN, gui_wave.current_palette()["ink"])
    renderer = QSvgRenderer(QByteArray(text.encode("utf-8")))
    box = renderer.viewBox()
    aspect = box.width() / box.height()
    width = max(1, round(size * scale * aspect))
    height = size * scale
    if max_width is not None and width > max_width * scale:
        # The cap shrinks the width and lets the height follow, aspect
        # kept: the wordmark ends up a little wider than the square
        # marks but a shade shorter, so the row stays even (#750,
        # maintainer's screenshot review).
        width = max_width * scale
        height = max(1, round(width / aspect))
    pixmap = QPixmap(width, height)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    renderer.render(painter)
    painter.end()
    return pixmap


def _cached_mark(name: str, size: int, dark: bool, scale: int) -> QPixmap | None:
    """The cached mark, with the file check per call: a broken install
    (mark gone) must degrade on every call — the cache never masks the
    missing file."""
    spec = _mark_spec(name)
    if spec is None:
        return None
    svg, ink, max_width = spec
    if not (ICONS_DIR / svg).is_file():
        return None
    key = (name, size, dark, scale)
    if key not in _CACHE:
        _CACHE[key] = _mark(svg, ink, max_width, size, scale)
    return _CACHE[key]


def logo_pixmap(engine: str, size: int) -> QPixmap | None:
    """The engine's vendor mark at its logical size (the width follows the
    mark's viewBox), rendered for the active colour scheme. The chooser's
    radios blit it 1:1. See logo_rich_pixmap for the Help panel's path.
    None when the mark's file is missing — a broken install degrades to an
    icon-less surface (the tray's icon pattern), it never crashes the host."""
    return _cached_mark(engine, size, gui_wave.scheme_is_dark(), 1)


def logo_rich_pixmap(engine: str, size: int) -> QPixmap | None:
    """The same mark at device resolution for the Help panel's rich text
    (#947): logical x device_scale, the HTML's width/height carrying the
    logical geometry, so QTextDocument blits the raster 1:1 instead of
    point-sampling it into speckle. None degrades like logo_pixmap."""
    return _cached_mark(engine, size, gui_wave.scheme_is_dark(), device_scale())


def link_rich_pixmap(name: str, size: int) -> QPixmap | None:
    """A link badge (#937) at device resolution for the Help panel's rich
    text: the same path logo_rich_pixmap takes for a vendor mark, so the
    panel's link tips lead with their badge at the quality the About page's
    rows show — one surface, one treatment. None degrades like the rest."""
    return _cached_mark(name, size, gui_wave.scheme_is_dark(), device_scale())


def device_scale() -> int:
    """The factor the rich-text marks render at: the device pixel ratio,
    rounded, so the raster equals its <img> slot's device-pixel geometry
    and QTextDocument blits it 1:1 — pixel-identical, verified offscreen
    bare and inside a valign="middle" row (#947). QTextDocument resamples
    a mismatched raster with point sampling, not smoothing (a synthetic 3:1
    pattern comes back binary, never greyed), so supersampling only ever
    grains the thin edges off its grid — the #750-era "headroom to soften
    into" was the grain, not the cure. A fractional ratio rounds to the
    nearest integer; the mark keeps its proportions either way
    (link_badge_geometry)."""
    app = QGuiApplication.instance()
    ratio = app.devicePixelRatio() if app is not None else 1.0
    return max(1, round(ratio))


def link_badge_uri(name: str, size: int) -> str | None:
    """A link badge (#910) for the About page's rich-text links: the mark
    at device resolution (device_scale — #947: the document blits it 1:1
    instead of point-sampling it) carried as a PNG data URI. QLabel —
    unlike QTextBrowser — has no document resource surface, so the badge
    rides the HTML itself; the img's width/height carry the logical
    geometry, exactly as the Help panel's vendor marks do. None when the
    mark's file is missing — the words alone, never a crash."""
    pixmap = _cached_mark(name, size, gui_wave.scheme_is_dark(), device_scale())
    if pixmap is None:
        return None
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    if not pixmap.save(buffer, "PNG"):
        return None
    return "data:image/png;base64," + base64.b64encode(buffer.data().data()).decode(
        "ascii"
    )


def link_badge_geometry(name: str, height: int) -> tuple[int, int] | None:
    """The badge's logical (width, height) at `height`: the mark's own
    viewBox proportions, so a non-square mark (the Ko-fi symbol, 241×194)
    keeps its shape in the row's <img> slot instead of being squeezed into
    a square (#945). None degrades like the rest — the words alone."""
    pixmap = _cached_mark(name, height, gui_wave.scheme_is_dark(), 1)
    if pixmap is None:
        return None
    return pixmap.width(), pixmap.height()
