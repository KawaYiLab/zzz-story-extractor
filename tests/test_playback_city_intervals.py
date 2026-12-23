"""A unique battle and both callback boundaries are needed for inline interactions."""

from copy import deepcopy
from types import SimpleNamespace

import pytest

from zzz_story.playback.legacy_order import _between_interactions
from zzz_story.playback.reading_links import cross_chapter


def _pair():
    return {
        "calls": [
            {"node": 4, "ids": [1], "before": [3, 5]},
            {"node": 3, "ids": [6], "before": [5]},
            {"node": 5, "ids": [2], "after": [4, 3, 8, 7]},
        ],
        "interactions": [
            {"node": 7, "ids": [40], "macro": {"requires_interaction": True}, "after": [4, 3, 8]},
            {"node": 8, "ids": [50], "macro": {"requires_interaction": True}, "after": [4, 3]},
        ],
    }


def _project(stage):
    media = {f"perform:{n}": {"lines": ["one"], "dialogue": {"node": 2}} for n in (40, 50)}
    return _between_interactions(
        SimpleNamespace(media=media),
        stage,
        "perform:1",
        "perform:2",
        set(),
        [{"node": 3, "tokens": ["perform:6"]}],
    )


def test_causal_order_controls_insertion_not_node_numbers_or_resource_ids():
    stage = _pair()
    assert [v["node"] for v in _project(stage)] == [3, 8, 7]
    stage["calls"][2]["after"].remove(7)
    assert [v["node"] for v in _project(stage)] == [3, 8]


@pytest.mark.parametrize("case", ["anchor", "order", "both", "switched", "duplicate", "bypass", "pending"])
def test_ambiguous_or_unordered_callbacks_do_not_move_into_the_replay(case):
    stage = _pair()
    if case == "anchor":
        stage["calls"][0]["ids"] = [23]
    elif case == "order":
        stage["calls"][2]["after"] = [4, 3, 7, 8]
    elif case == "both":
        stage["interactions"][0]["after"].remove(8)
    elif case == "switched":
        stage["switch"] = {"variable": "x"}
    elif case == "duplicate":
        stage["calls"].append(deepcopy(stage["calls"][0]))
    elif case == "bypass":
        stage["calls"][2]["after"].remove(4)
    else:
        for row in stage["interactions"]:
            row["waits"] = [{"unknown": True}]
    assert not _project(stage)


def test_cross_chapter_requires_unique_task_battle_and_two_bounding_interlude_links():
    index = SimpleNamespace(episodes={11: {"entries": [{"media": "a"}, {"media": "b"}]}})
    plans = {"A": SimpleNamespace(keys=lambda _: [100]), "B": SimpleNamespace(keys=lambda _: [200])}
    report = {
        "witnesses": [
            {"scope": "interlude", "episode": 11, "position": i, "tasks": [100], "missions": [88], "battles": [90]}
            for i in range(2)
        ],
        "between_entries": [
            {
                "episode": 11,
                "position": 0,
                "task": 100,
                "event": 90,
                "area": 91,
                "calls": [{"tokens": ["c"], "node": 16}],
            }
        ],
    }
    links = cross_chapter(index, plans, {"B": report})
    assert links["A"][90, 91, 16, "c"] == ("B", "interlude-11-0-90-91-16")
    assert links["A"][90, "a"] == ("B", "entry-11-0")
    report["witnesses"][1]["battles"].append(92)
    assert (90, 91, 16, "c") not in cross_chapter(index, plans, {"B": report})["A"]
    plans["C"] = plans["A"]
    assert not cross_chapter(index, plans, {"B": report})
