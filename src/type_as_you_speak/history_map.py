# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""The read-only mind-map projection of the transcript history (#678).

A map of the opt-in history store (:mod:`history`): entries become nodes
on a spiral — the oldest at the centre, the newest at the rim — chained
in time and linked where the words overlap. Pure layout: no Qt,
no I/O, no network, nothing logged. The view that paints it
(:mod:`gui_history_map`) owns pixels; this module owns what the map IS,
so the shape is testable without a display.

Determinism is a contract: the same entries always produce the same nodes
and edges, in the same order. Ordering follows the timestamps, never the
file's append order — the store is the user's plain-text file, the same
rule the History list keeps (#683).
"""

import math
from dataclasses import dataclass

from .text import word_keys

#: The node cap, mirroring the History list's MAX_ROWS: the map is a
#: review surface, not the storage — a map of the history shows the newest
#: entries, and the caption says when older ones are left out.
MAX_NODES = 100

#: How far back two entries may be and still be compared for a semantic
#: link. The comparison stays O(n·window) and deterministic, and the
#: chords stay between genuinely related nearby dictations.
LINK_WINDOW = 10

#: A link needs at least this many shared words: one shared word is a
#: coincidence, not a relationship — the same reasoning as the two-word
#: minimum in ``text.split_on_screen_prefix`` (#474).
MIN_SHARED_WORDS = 2

#: ...and the shared share of the two word sets (Jaccard) must reach this.
MIN_JACCARD = 0.5

# The spiral's growth step in layout units (the view scales to pixels) and
# the angle step between successive nodes. A slow step keeps consecutive
# dictations close on the spiral, so the temporal chain reads as a path
# winding outward rather than as chords thrown across the whole disc; the
# radius still grows with the square root of the index, so same-angle
# neighbours a revolution apart stay far enough apart not to touch.
_SPIRAL_STEP = 1.0
_ANGLE_STEP = 0.55


@dataclass(frozen=True)
class MapNode:
    """One mapped entry. ``index`` runs over the shown nodes (0 = oldest
    shown); ``text`` is the entry whole — truncation is the paint's job."""

    index: int
    x: float
    y: float
    ts: float
    text: str


@dataclass(frozen=True)
class MapEdge:
    """One link. ``a`` is earlier than ``b`` in shown order; ``kind`` is
    ``"temporal"`` (consecutive dictations, the chain) or ``"semantic"``
    (overlapping words within the window)."""

    a: int
    b: int
    kind: str


@dataclass(frozen=True)
class HistoryMap:
    """The whole projection: nodes and edges, plus the store's totals so
    the view can say what it shows (``total`` vs ``shown``)."""

    nodes: tuple[MapNode, ...]
    edges: tuple[MapEdge, ...]
    total: int
    shown: int


def _position(index: int) -> tuple[float, float]:
    """One spiral point: the radius grows with the square root of the
    index, the angle steps by the constant angle step. Index 0 is the
    centre."""
    radius = _SPIRAL_STEP * math.sqrt(index)
    theta = index * _ANGLE_STEP
    return radius * math.cos(theta), radius * math.sin(theta)


def build_map(
    entries: list[dict],
    *,
    max_nodes: int = MAX_NODES,
    window: int = LINK_WINDOW,
    min_shared: int = MIN_SHARED_WORDS,
    min_jaccard: float = MIN_JACCARD,
) -> HistoryMap:
    """The map of ``entries`` — the store's ``{ts, text}`` dicts in any
    order. Timestamps decide the ordering, the newest ``max_nodes`` are
    mapped, consecutive entries are chained and word-overlapping pairs
    within ``window`` are linked. Empty input is an empty map, never an
    error; a nonsensical cap still maps one entry (the safe direction)."""
    total = len(entries)
    ordered = sorted(entries, key=lambda e: e["ts"])
    shown_entries = ordered[max(0, total - max(1, max_nodes)) :]
    shown = len(shown_entries)
    nodes = tuple(
        MapNode(
            index=i,
            x=_position(i)[0],
            y=_position(i)[1],
            ts=e["ts"],
            text=e["text"],
        )
        for i, e in enumerate(shown_entries)
    )
    token_sets = [word_keys(e["text"]) for e in shown_entries]
    edges: list[MapEdge] = []
    for i in range(1, shown):
        # The temporal chain: consecutive dictations are always linked.
        edges.append(MapEdge(i - 1, i, "temporal"))
        # Semantic links: word overlap with the earlier entries in the
        # window. i-1 is excluded — the temporal edge already links that
        # pair, and one pair carries one kind of relationship at a time.
        ti = token_sets[i]
        for j in range(max(0, i - window), i - 1):
            tj = token_sets[j]
            shared = len(ti & tj)
            if shared < min_shared:
                continue
            union = len(ti | tj)
            if union and shared / union >= min_jaccard:
                edges.append(MapEdge(j, i, "semantic"))
    return HistoryMap(nodes=nodes, edges=tuple(edges), total=total, shown=shown)
