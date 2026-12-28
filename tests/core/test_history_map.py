# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""The topic map of the transcript history (#736, refining #678, #745): the
pure model half. The map is built from WHAT the user talks about, not from
when: recurring content words become ranked topics, sized by how many
entries mention them. The view paints them as a dense word cloud (#745) —
no circle, no links — so the model is just the ranked topics plus the
store's totals. No Qt here: the widget that paints the map lives in
gui_history_map.py; these tests pin the model underneath it. The model
never logs entry content — the history's privacy contract."""

import dataclasses

from type_as_you_speak import history_map


def entry(ts: float, text_: str) -> dict:
    return {"ts": ts, "text": text_}


def topic_words(m: history_map.HistoryMap) -> list[str]:
    return [n.label for n in m.nodes]


def node_by_label(m: history_map.HistoryMap, label: str):
    return next(n for n in m.nodes if n.label == label)


def test_the_topic_node_is_just_a_label_and_a_frequency():
    # The cloud view owns pixels; the model owns what the map IS — a topic
    # and how often it came up. No circle coordinates, no links (#745).
    assert [f.name for f in dataclasses.fields(history_map.TopicNode)] == [
        "label",
        "freq",
    ]
    assert not hasattr(history_map.HistoryMap, "edges")


def test_empty_store_maps_to_an_empty_map():
    m = history_map.build_map([])
    assert m.nodes == ()
    assert m.total == 0
    assert m.considered == 0


def test_a_word_repeated_across_entries_becomes_a_topic():
    es = [
        entry(1000.0, "the python keyboard"),
        entry(1060.0, "python and the keyboard"),
        entry(1120.0, "a python idea"),
    ]
    m = history_map.build_map(es)
    words = topic_words(m)
    assert "python" in words
    assert "keyboard" in words
    # Frequency is how many entries mention the topic, not raw occurrences.
    assert node_by_label(m, "python").freq == 3
    assert node_by_label(m, "keyboard").freq == 2


def test_function_words_never_become_topics():
    # "the", "and", "of" are stop words: frequent, but never an interest.
    es = [
        entry(1000.0, "the the the and of"),
        entry(1060.0, "the and of"),
        entry(1120.0, "the of"),
    ]
    m = history_map.build_map(es)
    assert not (set(topic_words(m)) & {"the", "and", "of"})
    # Nothing but stop words in store: no topics at all, never a crash.
    assert m.nodes == ()


def test_a_word_mentioned_once_is_not_a_topic():
    # The pattern floor: a single mention is not an interest yet.
    es = [
        entry(1000.0, "python"),
        entry(1060.0, "keyboard"),
        entry(1120.0, "garden"),
    ]
    assert history_map.build_map(es).nodes == ()


def test_topics_are_ranked_by_frequency_then_alphabetically():
    es = [
        entry(1000.0, "zebra apple mango"),
        entry(1060.0, "zebra apple mango"),
        entry(1120.0, "apple zebra"),
        entry(1180.0, "mango"),
    ]
    m = history_map.build_map(es)
    # All three reach frequency 3, so the alphabetical tie-break decides.
    assert topic_words(m) == ["apple", "mango", "zebra"]


def test_more_frequent_topics_rank_first():
    es = [
        entry(1000.0, "zebra apple"),
        entry(1060.0, "zebra apple cherry"),
        entry(1120.0, "zebra"),
    ]
    m = history_map.build_map(es)
    # zebra 3, apple 2, cherry 1 (below the floor). zebra leads apple.
    assert topic_words(m) == ["zebra", "apple"]


def test_the_topic_cap_keeps_the_most_frequent_topics():
    es = []
    ts = 1000.0
    for i in range(6):
        w = f"word{i}"
        es.append(entry(ts, f"alpha {w}"))
        ts += 60.0
        es.append(entry(ts, f"alpha {w}"))
        ts += 60.0
    m = history_map.build_map(es, max_topics=3)
    # alpha 12 leads; word0..word5 tie at 2, alphabetical fills the cap.
    assert topic_words(m) == ["alpha", "word0", "word1"]


def test_only_the_newest_entries_are_considered():
    es = [
        entry(1000.0, "elephant zoo"),  # old: outside the window
        entry(1060.0, "elephant zoo"),  # old: outside the window
        entry(1120.0, "python keyboard"),
        entry(1180.0, "python keyboard"),
    ]
    m = history_map.build_map(es, max_entries=2)
    assert m.total == 4
    assert m.considered == 2
    assert set(topic_words(m)) == {"python", "keyboard"}


def test_the_map_is_deterministic():
    es = [
        entry(1000.0, "python keyboard mouse"),
        entry(1060.0, "keyboard mouse"),
        entry(1120.0, "python mouse"),
    ]
    first = history_map.build_map(es)
    second = history_map.build_map(es)
    assert first.nodes == second.nodes  # frozen values compare by content


def test_topic_labels_use_the_house_normalisation():
    # The same word-keys the echo strip compares (text._wordkey behind
    # text.word_keys): "Café" and "café" are one topic, casing is ignored.
    es = [entry(1000.0, "Café garden"), entry(1060.0, "café GARDEN")]
    m = history_map.build_map(es)
    assert set(topic_words(m)) == {"caf", "garden"}


def test_contractions_are_not_topics():
    # "I'm" is speech glue, not an interest: the apostrophe rule drops it
    # even when it recurs, while a real topic beside it survives.
    es = [
        entry(1000.0, "I'm working on the keyboard"),
        entry(1060.0, "I'm testing the keyboard"),
    ]
    m = history_map.build_map(es)
    labels = set(topic_words(m))
    assert "i'm" not in labels
    assert "keyboard" in labels


def test_common_glue_words_are_not_topics():
    # Frequent function words and casual verbs never become topics.
    es = [
        entry(1000.0, "work today"),
        entry(1060.0, "work now"),
    ]
    m = history_map.build_map(es)
    assert m.nodes == ()


def test_a_non_positive_topic_cap_yields_no_topics_never_crashes():
    es = [entry(1000.0, "python keyboard"), entry(1060.0, "python keyboard")]
    m = history_map.build_map(es, max_topics=0)
    assert m.nodes == ()
