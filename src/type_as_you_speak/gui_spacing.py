# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""#1056: one spacing scale for the settings surfaces.

The form surfaces (System, Model & device, Corrections, Typing/Stability,
History) rode Qt's style defaults for row, group and page spacing — the
defaults differ per platform, and here they read cramped (maintainer,
2026-12-31 QA pass). The scale is 4-based, the standard rhythm:
related rows 12, groups 16, page margin 24 — the maintainer's review
pass asked for "a bit more spacing" over the first cut (8/12/16), and
the group's top margin clears its title (a uniform inset leaves the
header tight against the first item while the bottom looks clean). The
page root's top margin is the group step, not the page margin: the tab
strip's pane is ~1px, so the strip-to-first-section gap reads like the
between-section gap (maintainer's review, 2026-12-31, second pass).
One place, worn by every settings page — the one-implementation
discipline, the way the palette tokens live in gui_wave and the
chrome in gui_card.

The register's chrome keeps its own values: the status bar (#1035), the
action row's button padding (#992), the card's inner rhythm — those are
the styling language, not a cramped form. History's rows keep #683's
padding; they were never the complaint.
"""

from PySide6.QtWidgets import QFormLayout, QGroupBox, QLayout

SPACE_ROW = 12  # between related rows inside a form or group
SPACE_GROUP = 16  # between groups on a page
SPACE_PAGE = 24  # page root margin
SPACE_GROUP_INSET = 12  # group box inner padding (sides and bottom)
# The group's title rides the top margin zone, so a uniform inset leaves
# the header tight against the first item while the bottom looks clean
# (maintainer's review, 2026-12-31, with the crop of "When dictation
# ends"). The top clears the title by its own step.
SPACE_GROUP_TOP = 28


def space_margins(layout: QLayout) -> None:
    """The page root's margin — explicit, never a platform default. The
    top is the between-section step (#1056 review, maintainer): the tab
    strip's pane is ~1px, so the strip-to-first-section gap reads like
    the between-section gap instead of the page margin stacked on it.
    The sides and the bottom keep the full page margin."""
    layout.setContentsMargins(SPACE_PAGE, SPACE_GROUP, SPACE_PAGE, SPACE_PAGE)


def space_groups(layout: QLayout) -> None:
    """The page root's spacing between its groups."""
    layout.setSpacing(SPACE_GROUP)


def space_form(form: QFormLayout) -> None:
    """A settings form's row spacing."""
    form.setSpacing(SPACE_ROW)


def space_group(box: QGroupBox) -> None:
    """A group box's inner inset and its rows' spacing. The top clears
    the title (SPACE_GROUP_TOP) — a uniform inset leaves the header
    tight against the first item while the bottom looks clean."""
    inset = SPACE_GROUP_INSET
    box.setContentsMargins(inset, SPACE_GROUP_TOP, inset, inset)
    inner = box.layout()
    if inner is not None:
        inner.setSpacing(SPACE_ROW)
