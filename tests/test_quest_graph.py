"""Small scrambled fixtures for the link patterns seen in 3.4.0."""

import random

import pytest

from zzz_story.sources.tables import Quest, Replay, quests, replays
from zzz_story.story.quests import QuestGraph, description_matches
from zzz_story.textmap import TextMap


def node(key, before=(), after=()):
    return Quest(key, f"n{key}", f"d{key}", f"t{key}", 5, before, after)


def graph(*items):
    return QuestGraph({q.id: q for q in items})


def test_reciprocal_graph_ignores_id_and_file_order():
    items = [
        node(4240409, (4240423,)),
        node(4240408, after=(4240423,)),
        node(4240423, (4240408,), (4240409,)),
        node(4240502),
    ]
    for seq in (items, reversed(items)):
        steps = graph(*seq)
        assert [[q.id for q in c] for c in steps.chains()] == [[4240408, 4240423, 4240409], [4240502]]
        text = TextMap({"t4240409": "继续前进", "t4240423": "继续前进"}, "CHS")
        assert steps.summary(text) == {
            "nodes": 4,
            "edges": 2,
            "decreasing_ids": 1,
            "unknown_links": 0,
            "isolated": 1,
            "forks": 0,
            "joins": 0,
            "unnamed_with_target": 2,
            "linked_unnamed_with_target": 2,
            "direction": "inferred_from_config",
        }


def test_forks_and_joins_break_paths_without_losing_nodes():
    steps = graph(
        node(1, after=(2,)),
        node(2, (1,), (3, 4)),
        node(3, (2,), (5,)),
        node(4, (2,), (5,)),
        node(5, (3, 4), (6,)),
        node(6, (5,)),
    )
    assert [[q.id for q in c] for c in steps.chains()] == [[1, 2], [3], [4], [5, 6]]
    records = {r["id"]: r for r in steps.records(TextMap({}, "CHS"))}
    assert records[2]["next"] == [3, 4]
    assert records[5]["previous"] == [3, 4]
    assert QuestGraph.from_records(records.values()).nodes == steps.nodes


def test_graph_partition_keeps_each_node_once_and_only_unambiguous_neighbours():
    rng = random.Random(240)
    for size in range(1, 101):
        keys = rng.sample(range(1, 100_000), size)
        previous = {k: [] for k in keys}
        following = {k: [] for k in keys}
        # Construct an acyclic graph in random ID order with forks and joins.
        for i, a in enumerate(keys):
            for b in keys[i + 1 :]:
                if rng.random() < 0.053:
                    following[a].append(b)
                    previous[b].append(a)
        items = [node(k, tuple(previous[k]), tuple(following[k])) for k in keys]
        paths = list(graph(*items).chains())
        assert paths == list(graph(*reversed(items)).chains())
        assert sorted(q.id for chain in paths for q in chain) == sorted(keys)
        consecutive = {(a.id, b.id) for chain in paths for a, b in zip(chain, chain[1:])}
        assert consecutive == {
            (a, b) for a in keys for b in following[a] if len(following[a]) == len(previous[b]) == 1
        }


@pytest.mark.parametrize(
    ("nodes", "message"),
    [
        ([node(1, after=(2,))], "缺失"),
        ([node(1, (2,))], "缺失"),
        ([node(1, (1,), (1,))], "循环"),
        ([node(1, (2,), (2,)), node(2, (1,), (1,))], "循环"),
        ([node(1, after=(2,)), node(2)], "双向"),
        ([node(1), node(2, (1,))], "双向"),
        ([node(1, None, ())], "方向"),
    ],
)
def test_incoherent_graph_fails_closed(nodes, message):
    with pytest.raises(ValueError, match=message):
        graph(*nodes)


@pytest.mark.parametrize("value", [False, -1, 0, "1", [True], ["1"], [2, 2], None])
def test_wrong_column_types_and_duplicate_references_are_rejected(value):
    with pytest.raises(ValueError, match="任务 7"):
        quests([{"IPJDCPIGMJG": 7, "KEMIMKKOEPA": value}])


def test_versioned_fields_and_unknown_edges():
    items = quests({"IAEFFFFLKNB": [{"ODCODEPMLGG": 2, "ANCOBODLNIK": "QuestName_2"}]})
    old = QuestGraph(items)
    assert items[2].name_key == "QuestName_2"
    assert next(old.records(TextMap({}, "CHS")))["next"] is None
    assert old.summary(TextMap({}, "CHS"))["isolated"] == 0
    with pytest.raises(ValueError, match="重复任务 ID"):
        quests([{"ODCODEPMLGG": 2}, {"IPJDCPIGMJG": 2}])
    with pytest.raises(ValueError, match="字段映射"):
        quests([{"unknown": 2}])
    assert quests(
        {
            "LKBLDNAAJBB": [
                {
                    "IPJDCPIGMJG": 2,
                    "GDBJBIOGFDH": "n2",
                    "DLCLJGNHEOJ": "d2",
                    "IJAPIGKKCDG": "t2",
                    "IHKAPDPHPBK": 5,
                    "JEPIKPOANLD": [],
                    "KEMIMKKOEPA": [],
                }
            ]
        }
    ) == {2: node(2)}


def test_shared_archive_scene_does_not_select_an_arbitrary_quest():
    a = {"HIEFBLJIGBM": 101, "CHBNHJFKHCG": 101}
    b = {"HIEFBLJIGBM": 201, "CHBNHJFKHCG": 101}
    assert not replays([a, b])
    assert not replays([b, a])


@pytest.mark.parametrize("payload", [{"new_wrapper": []}, {"LKBLDNAAJBB": "wrong"}, [1], [None]])
def test_core_adapters_reject_unreadable_tables(payload):
    for parse in (quests, replays):
        with pytest.raises(ValueError, match="FileCfg"):
            parse(payload)


def test_unique_description_in_both_languages_required():
    rows = [Replay(0, 42, "9", "archive")]
    zh = {"n1": "任务甲", "n2": "任务乙", "d1": "相同", "d2": "别的", "archive": "相同"}
    en = {"n1": "A", "n2": "B", "d1": "same", "d2": "other", "archive": "same"}
    steps = graph(node(1), node(2))

    def candidates(chs, english):
        return description_matches(steps, rows, TextMap(chs, "CHS"), english)

    assert candidates(zh, en) == {"9": 1}
    assert candidates(zh, {}) == {}
    assert candidates(zh, {**en, "archive": "other"}) == {}
    assert candidates({**zh, "d2": "相同"}, en) == {}
    assert candidates(zh, {**en, "d2": "same"}) == {}
    assert candidates(zh, {**en, "n1": ""}) == {}
    assert candidates(zh, {**en, "archive": "same "}) == {}
    assert candidates(zh, {**en, "d1": " ", "archive": " "}) == {}
