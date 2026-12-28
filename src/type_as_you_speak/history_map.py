# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""The topic map of the transcript history (#736, refining #678).

A map of the opt-in history store (:mod:`history`), built from WHAT the user
talks about rather than WHEN: recurring content words become topic nodes —
the more entries mention a topic, the larger its frequency — and topics
mentioned in the same entries are linked. Pure layout: no Qt, no I/O, no
network, nothing logged. The view that paints it (:mod:`gui_history_map`)
owns pixels; this module owns what the map IS, so the shape is testable
without a display.

Determinism is a contract: the same entries always produce the same nodes
and edges, in the same order. Topics rank by frequency then alphabetically,
and ordering follows the timestamps, never the file's append order — the
store is the user's plain-text file, the same rule the History list keeps
(#683).

This is a lexical map, not a semantic one: no model, no network, no
understanding of meaning. A "topic" is a recurring content word (the house
``word_keys`` normalisation, stop-words filtered out). That is the honest
ceiling under the strict-offline contract — the map shows what the user
keeps talking about, not what it means.
"""

import math
from dataclasses import dataclass

from .text import word_keys

#: The newest entries considered for topic frequency. The map is a review
#: surface, not the storage: counting over an unbounded store would be
#: wasteful, and the recent entries are what the user is talking about now.
MAX_ENTRIES = 200

#: The topic nodes shown. A map of everything the user ever said is not a
#: map; the caption tells the view what is shown.
MAX_TOPICS = 40

#: How many entries a word must appear in to be a topic. One mention is not
#: an interest pattern yet — the same "two is a pattern" reasoning as the
#: house word minimums.
MIN_DOC_FREQ = 2

#: Two topics are linked when they are mentioned in the same entry at least
#: this many times. One shared entry is a coincidence, not a relationship.
MIN_CO_OCCURRENCE = 2

#: The shortest topic word. Stop-words carry most of the filtering, so this
#: is a mild guard — it still keeps two-letter topics like "ai".
MIN_TOPIC_LEN = 2

#: English words that are speech glue, not interests: function words,
#: pronouns, auxiliaries, the commonest verbs and adverbs, and the casual
#: time/manner words a dictation leans on. A map of every language's
#: "the/and/of/I'm" is not a map of interests, so these are filtered out;
#: contractions are dropped separately by the apostrophe rule below. This
#: is the house default — dictation in other languages degrades gracefully
#: (their glue words are not filtered), which the docs say plainly. The list
#: is deliberately broad: a word frequent enough to sit in the top tier of
#: English is rarely the distinguishing subject, and the salient topic is
#: what survives.
_STOPWORDS = frozenset(
    """a about above across after again against age ago all almost alone
    along already also although always am among an and another any anybody
    anyhow anyone anything anyway anywhere are area areas around as ask
    asked asking asks at away back bad be became because become becomes
    becoming been before began begin behind being believe below best better
    between big bit both bring brought but by call called came can cannot
    care case cases certain chance change children clear close come coming
    common consider continue control could course create cut dark day days
    deal did die different do does doesn't doing done down drop during
    each early eat end enough even ever every example eye eyes face fact
    fall family far feel felt few field five for form found four from full
    further gave get girl give gone got great green ground group grow had
    half hand hands hard has have having he head hear heard held help her
    here high him himself his hold home hope house how however human idea
    important in include indeed interest into is issue it its itself join
    just keep kept kind knew know known large last late later least leave
    left less let letter life light like line list little live long look
    looked looking love low made make man many may me mean means men might
    mind miss moment month more morning most mother move much music must my
    name near need never new next night no nor north not nothing now number
    of off often old on once one only open or order other others our out
    over own part parts people per perhaps person place point possible
    present problem public put question quite raise ran rather read real
    really reason receive record remember render report rest result return
    right run said same saw say says second see seem seemed seem seen send
    sent set seven several she ship short should show side simple since six
    size so some something son soon sort sound speak special stand start
    state stay still stop story strong such sudden sure take talk tell ten
    than that the their them then there these they thing things think third
    this those though thought three through throw thus time times to today
    together told tomorrow too took top toward turn twelve twenty two under
    until up upon us use used useful using usual value very want watch
    water way we wear week well went were what when where whether which
    while white who whole whom whose why wide will win wind with within
    without woman women words work world would write year years yes yet you
    young your yours yourself yourselves""".split()
)


@dataclass(frozen=True)
class TopicNode:
    """One topic. ``label`` is the topic word (house-normalised); ``freq``
    is how many considered entries mention it — the size the view scales
    from. ``(x, y)`` is the layout position on the unit circle."""

    label: str
    x: float
    y: float
    freq: int


@dataclass(frozen=True)
class TopicEdge:
    """One link. ``a`` and ``b`` are node indices (``a`` before ``b`` in
    rank order); ``weight`` is how many entries mention both topics."""

    a: int
    b: int
    weight: int


@dataclass(frozen=True)
class HistoryMap:
    """The whole projection: topic nodes and co-occurrence edges, plus the
    store's totals so the view can say what it shows (``total`` entries in
    the store, ``considered`` of them fed to the map)."""

    nodes: tuple[TopicNode, ...]
    edges: tuple[TopicEdge, ...]
    total: int
    considered: int


def build_map(
    entries: list[dict],
    *,
    max_entries: int = MAX_ENTRIES,
    max_topics: int = MAX_TOPICS,
    min_doc_freq: int = MIN_DOC_FREQ,
    min_co_occurrence: int = MIN_CO_OCCURRENCE,
) -> HistoryMap:
    """The map of ``entries`` — the store's ``{ts, text}`` dicts in any
    order. Timestamps decide the ordering, the newest ``max_entries`` are
    considered, recurring content words become topic nodes ranked by
    frequency, and topics co-mentioned in at least ``min_co_occurrence``
    entries are linked. Empty input is an empty map, never an error; a
    nonsensical cap still returns a map (the safe direction)."""
    total = len(entries)
    ordered = sorted(entries, key=lambda e: e["ts"])
    considered_entries = ordered[max(0, total - max(1, max_entries)) :]
    considered = len(considered_entries)

    # Document frequency: how many considered entries contain each house
    # word-key, with stop-words and too-short tokens dropped.
    doc_freq: dict[str, int] = {}
    entry_sets: list[frozenset[str]] = []
    for e in considered_entries:
        keys = frozenset(
            w
            for w in word_keys(e["text"])
            if w not in _STOPWORDS
            and len(w) >= MIN_TOPIC_LEN
            and "'" not in w  # contractions ("i'm", "don't") are speech, not topics
        )
        entry_sets.append(keys)
        for w in keys:
            doc_freq[w] = doc_freq.get(w, 0) + 1

    # Rank: frequency first, then alphabetically — a total, deterministic
    # order. The most frequent topic is node 0.
    candidates = [w for w, f in doc_freq.items() if f >= min_doc_freq]
    candidates.sort(key=lambda w: (-doc_freq[w], w))
    topics = candidates[:max_topics] if max_topics > 0 else []

    # Layout: evenly spaced on the unit circle in rank order; a lone topic
    # sits at the centre. The view scales the circle to the window.
    n = len(topics)
    nodes = tuple(
        TopicNode(
            label=w,
            x=0.0 if n == 1 else math.cos(2 * math.pi * i / n),
            y=0.0 if n == 1 else math.sin(2 * math.pi * i / n),
            freq=doc_freq[w],
        )
        for i, w in enumerate(topics)
    )

    # Co-occurrence: for each considered entry, count every pair of shown
    # topics it mentions. Sorted indices keep each pair ordered (a < b).
    topic_index = {w: i for i, w in enumerate(topics)}
    co: dict[tuple[int, int], int] = {}
    for keys in entry_sets:
        present = sorted(topic_index[w] for w in keys if w in topic_index)
        for ai in range(len(present)):
            for bi in range(ai + 1, len(present)):
                pair = (present[ai], present[bi])
                co[pair] = co.get(pair, 0) + 1

    edges = tuple(
        sorted(
            (TopicEdge(a, b, w) for (a, b), w in co.items() if w >= min_co_occurrence),
            key=lambda e: (e.a, e.b),
        )
    )
    return HistoryMap(nodes=nodes, edges=edges, total=total, considered=considered)
