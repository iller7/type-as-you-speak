# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""The read-only mind-map projection of the transcript history (#678): the
pure layout half — entries become nodes on a spiral, consecutive dictations
are chained, related texts are linked. No Qt here: the widget that paints
the map lives in gui_history_map.py; these tests pin the model underneath
it. The model never logs entry content — the history's privacy contract."""

import math

from type_as_you_speak import history_map, text


def entry(ts: float, text_: str) -> dict:
    return {"ts": ts, "text": text_}


def entries(count: int, step: float = 60.0) -> list[dict]:
    """count distinct filler entries, oldest first, one minute apart. The
    filler never links to itself: two fillers share only the generic words
    (session/about/and), which stays under the Jaccard floor — so a test
    sees exactly the semantic edges it asked for."""
    return [
        entry(1000.0 + i * step, f"session {i} about thing{i} and detail{i}z")
        for i in range(count)
    ]


def semantic_pairs(m: history_map.HistoryMap) -> set[tuple[int, int]]:
    return {(e.a, e.b) for e in m.edges if e.kind == "semantic"}


def temporal_pairs(m: history_map.HistoryMap) -> list[tuple[int, int]]:
    return [(e.a, e.b) for e in m.edges if e.kind == "temporal"]


def test_empty_store_maps_to_an_empty_map():
    m = history_map.build_map([])
    assert m.nodes == ()
    assert m.edges == ()
    assert m.total == 0
    assert m.shown == 0


def test_single_entry_sits_at_the_centre_with_no_edges():
    m = history_map.build_map([entry(1000.0, "first words")])
    assert len(m.nodes) == 1
    assert m.nodes[0].x == 0.0
    assert m.nodes[0].y == 0.0
    assert m.edges == ()


def test_positions_are_deterministic_and_the_spiral_grows_outward():
    es = entries(40)
    first = history_map.build_map(es)
    second = history_map.build_map(es)
    assert first.nodes == second.nodes  # frozen values compare by content
    radii = [math.hypot(n.x, n.y) for n in first.nodes]
    assert radii[0] == 0.0
    assert all(b > a for a, b in zip(radii, radii[1:]))


def test_the_map_keeps_the_newest_entries_under_the_cap():
    es = entries(150)
    m = history_map.build_map(es)
    assert m.total == 150
    assert m.shown == 100
    assert m.shown == history_map.MAX_NODES
    # Oldest shown is the 51st of 150; newest is the last.
    assert m.nodes[0].ts == es[50]["ts"]
    assert m.nodes[-1].ts == es[-1]["ts"]
    assert [n.index for n in m.nodes] == list(range(100))


def test_ordering_follows_the_timestamp_not_the_file_order():
    # The store is the user's plain-text file: the view must not lean on
    # the file's own (append) order — the History list's rule (#683).
    es = entries(5)
    shuffled = [es[2], es[4], es[0], es[3], es[1]]
    m = history_map.build_map(shuffled)
    assert [n.ts for n in m.nodes] == sorted(e["ts"] for e in es)
    assert temporal_pairs(m) == [(0, 1), (1, 2), (2, 3), (3, 4)]


def test_temporal_edges_chain_consecutive_nodes():
    m = history_map.build_map(entries(10))
    assert len(temporal_pairs(m)) == 9
    assert temporal_pairs(m) == [(i, i + 1) for i in range(9)]


def test_semantic_edges_link_similar_texts_within_the_window():
    es = entries(6)
    es[1]["text"] = "a quick brown fox leaps over the lazy dog"
    es[4]["text"] = "the quick brown fox jumps over the lazy dog"
    m = history_map.build_map(es)  # three apart — inside the default window
    assert semantic_pairs(m) == {(1, 4)}


def test_similar_texts_outside_the_window_do_not_link():
    es = entries(14)
    es[0]["text"] = "the quick brown fox jumps over the lazy dog"
    es[13]["text"] = "the quick brown fox leaps over the lazy dog"
    assert semantic_pairs(history_map.build_map(es)) == set()  # 13 > window 10
    widened = history_map.build_map(es, window=13)
    assert (0, 13) in semantic_pairs(widened)


def test_the_shared_word_floor_blocks_what_jaccard_alone_would_allow():
    es = entries(3)
    es[0]["text"] = "apple banana"
    es[2]["text"] = "apple"
    # Jaccard is exactly 0.5, but one shared word is a coincidence, not a
    # link — the floor of two shared words is what says so.
    assert semantic_pairs(history_map.build_map(es)) == set()


def test_the_jaccard_floor_is_inclusive_at_half():
    es = entries(3)
    es[0]["text"] = "alpha beta gamma delta"  # four tokens
    es[2]["text"] = "alpha beta"  # two shared of four — Jaccard 0.5 exactly
    assert (0, 2) in semantic_pairs(history_map.build_map(es))


def test_just_below_the_jaccard_floor_is_no_link():
    es = entries(3)
    es[0]["text"] = "alpha beta gamma delta epsilon"  # five tokens
    es[2]["text"] = "alpha beta"  # two shared of five — Jaccard 0.4
    assert (0, 2) not in semantic_pairs(history_map.build_map(es))


def test_consecutive_entries_are_not_double_linked():
    # The temporal chain already links i and i+1; similarity must not add a
    # second edge for the same pair.
    es = entries(3)
    es[0]["text"] = "the same words repeated here today"
    es[1]["text"] = "the same words repeated here today"
    m = history_map.build_map(es)
    assert (0, 1, "temporal") in [(e.a, e.b, e.kind) for e in m.edges]
    assert not any(e.a == 0 and e.b == 1 and e.kind == "semantic" for e in m.edges)


def test_a_zero_window_disables_semantic_links():
    es = entries(3)
    es[0]["text"] = "identical words twice"
    es[2]["text"] = "identical words twice"
    assert not any(
        e.kind == "semantic" for e in history_map.build_map(es, window=0).edges
    )


def test_a_non_positive_cap_still_maps_one_entry():
    # The safe direction: a nonsensical cap shows something, never crashes.
    m = history_map.build_map(entries(5), max_nodes=0)
    assert m.shown == 1
    assert len(m.nodes) == 1


def test_nodes_carry_the_full_entry_text():
    # Truncation is a paint concern; the model keeps the entry whole.
    long_text = "word " * 80
    es = entries(2)
    es[1]["text"] = long_text
    m = history_map.build_map(es)
    assert m.nodes[1].text == long_text


def test_tokens_follow_the_house_wordkey_normalisation():
    # The link semantics reuse the app's comparison word-keys (text._wordkey
    # behind text.word_keys): lowercase, [a-z0-9'] kept — accented letters
    # are dropped, not transliterated (the house normalisation the echo
    # strip shares), punctuation-only words vanish.
    keys = text.word_keys("Café, ça — DON'T stop!")
    assert keys == frozenset({"caf", "a", "don't", "stop"})
