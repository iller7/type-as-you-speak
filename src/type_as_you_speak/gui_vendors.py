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

The device options wear the same marks (#1058, #1066, #1068, #1073):
DEVICE_MARKS resolves cuda and rocm to the NVIDIA and AMD silhouettes and
auto and cpu to generic original marks (a processor chip with a sparkle die
for auto, a processor chip for cpu), through the one mark table, so the
Device row reads like the Engine row — fully marked. The CPU
option's mark is vendor-aware (#1068): CPU_MARKS lists the processor
vendors' marks and cpu_mark_name() picks the detected one, the generic
chip standing in when the vendor is unknown.

The About page's links carry badges of the same contract (icons/link-*.svg,
#910): one small mark per project and donation link, rendered through the
same machinery and blitted as widget pixmaps at device resolution
(mark_pixmap — the radios' pattern; a document image resamples with
point sampling and grains, #947).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QByteArray, Qt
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

# The device options' marks (#1058, completed by #1066, auto reshaped by
# #1073): the Device row's GPU options wear the same vendor silhouettes
# the engines do — cuda the NVIDIA mark, rocm the AMD mark — and the
# maintainer's review pass asked for the row to read fully marked, so auto
# and cpu wear generic original marks too: a processor chip with a
# sparkle die for auto (the option that lets the app choose; #1073 replaced
# the wand so the whole row reads processor-family), a processor chip for
# cpu. Every mark is a single-colour ink silhouette; the generic pair is
# the app's own work, the AMD mark's path data is from simple-icons
# (CC0-1.0) — the file headers record the sources.
DEVICE_MARKS: dict[str, str] = {
    "auto": "device-auto.svg",
    "cuda": "vendor-nvidia.svg",
    "rocm": "vendor-amd.svg",
    "cpu": "device-cpu.svg",
}

# The CPU option's icon list (#1068): the processor's vendor wears its
# mark — the same simple-icons sources as the GPU options' — and an
# unknown vendor (or a machine reporting no vendor_id) keeps the generic
# chip from DEVICE_MARKS. The list is the menu cpu_mark_name() picks
# from; the AMD mark's path data is from simple-icons (CC0-1.0), the
# Intel mark's likewise — the file headers record the sources.
CPU_MARKS: dict[str, str] = {
    "amd": "vendor-amd.svg",
    "intel": "vendor-intel.svg",
}


def cpu_mark_name(vendor: str | None) -> str:
    """The mark name for the CPU option (#1068): the detected vendor's
    entry from CPU_MARKS when the vendor is known, else "cpu" — the
    generic processor chip."""
    if vendor is not None and vendor in CPU_MARKS:
        return vendor
    return "cpu"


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

# The badge's height in pixels: the link marks ride smaller than the
# radios' LOGO_HEIGHT because they sit inline with a ~13 px text line
# (the maintainer's walk judged 18 and 16 both too big on the About rows,
# #948 — their eyes set the spec). The #919-era grain was the supersampled
# rich-text pipeline, not the art's grid: at device resolution and a 1:1
# widget blit the simple-icons silhouettes read clean even this small.
LINK_HEIGHT = 12

# The Help panel receives tips as plain strings, so it finds the vendor by
# the tip's text: the index is derived from the same constants the radios
# register, never a copy.
_TIP_INDEX: dict[str, Vendor] = {
    gui_data.TIPS[f"engine_{engine}"]: vendor for engine, vendor in VENDORS.items()
}

# (engine, size, dark, scale) → pixmap: the marks re-render only when the
# scheme, the size or the scale changes.
_CACHE: dict[tuple[str, int, str | None, int], QPixmap | None] = {}


def for_tip(tip: str) -> Vendor | None:
    """The vendor behind an engine hover tip, or None for any other field."""
    return _TIP_INDEX.get(tip)


def _mark_spec(name: str) -> tuple[str, bool, int | None] | None:
    """The (svg, ink, max-width) behind a mark name — a vendor engine, a
    device option (#1058), a CPU vendor mark (#1068) or a link badge
    (#910) — or None for an unknown name."""
    vendor = VENDORS.get(name)
    if vendor is not None:
        return vendor.svg, vendor.ink, vendor.max_width
    svg = DEVICE_MARKS.get(name)
    if svg is not None:
        return svg, True, None
    svg = CPU_MARKS.get(name)
    if svg is not None:
        return svg, True, None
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


def _cached_mark(name: str, size: int, scale: int) -> QPixmap | None:
    """The cached mark, with the file check per call: a broken install
    (mark gone) must degrade on every call — the cache never masks the
    missing file. The key carries the ink the render will actually use
    (#1082): the mark follows the palette (#1058), and two themes of the
    same darkness differ in ink (Dracula's #f8f8f2 vs the dark
    palette's #cdcdf4) — a key on the binary darkness flag served one
    theme's mark under the other's."""
    spec = _mark_spec(name)
    if spec is None:
        return None
    svg, ink, max_width = spec
    if not (ICONS_DIR / svg).is_file():
        return None
    ink_hex = gui_wave.current_palette()["ink"] if ink else None
    key = (name, size, ink_hex, scale)
    if key not in _CACHE:
        _CACHE[key] = _mark(svg, ink, max_width, size, scale)
    return _CACHE[key]


def logo_pixmap(name: str, size: int) -> QPixmap | None:
    """The mark behind a vendor engine, device option or appearance entry
    (#1058, #1074) at its logical size (the width follows the mark's
    viewBox), rendered for the active colour scheme. The chooser's radios
    blit it 1:1. See mark_pixmap
    for the device-resolution path.
    None when the mark's file is missing — a broken install degrades to an
    icon-less surface (the tray's icon pattern), it never crashes the host."""
    return _cached_mark(name, size, 1)


def mark_pixmap(name: str, size: int) -> QPixmap | None:
    """A mark — vendor engine or link badge — at device resolution: the
    raster equals its consuming slot's device-pixel geometry, so every
    surface renders the mark once and blits or embeds it 1:1 without
    resampling it into speckle (#947): the Help panel embeds it as a
    document resource, the About rows blit it as a widget pixmap (the
    radios' pattern). None degrades like logo_pixmap."""
    return _cached_mark(name, size, device_scale())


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


def link_badge_geometry(name: str, height: int) -> tuple[int, int] | None:
    """The badge's logical (width, height) at `height`: the mark's own
    viewBox proportions, so a non-square mark (the Ko-fi symbol, 241×194)
    keeps its shape in the row's <img> slot instead of being squeezed into
    a square (#945). None degrades like the rest — the words alone."""
    pixmap = _cached_mark(name, height, 1)
    if pixmap is None:
        return None
    return pixmap.width(), pixmap.height()
