"""Task coverage, text reuse and actual graph dependencies are independent."""

from copy import deepcopy
from types import SimpleNamespace

import pytest

from zzz_story.playback.city_goals import related_goals, window_comparison
from zzz_story.playback.season_progress import inventory
from zzz_story.sources import season_tasks as season


class _Row(dict):
    def number(self, slot):
        return self.get(slot, 0)

    def numbers(self, slot):
        return self.get(slot, ())

    def text(self, slot):
        return self.get(slot, "")


def _rule(number, peer, state):
    return {
        "expression": str(number),
        "logic": "single",
        "terms": [
            {"kind": 3014, "arguments": f"ID:{peer}|State:{state}", "id": number, "quest": peer, "state": state},
        ],
    }


def _case(monkeypatch):
    parents = {81: 10, 82: 10, 95: 20}
    steps = {
        k: dict(
            parent=p,
            chain=81 if p == 10 else k,
            offset=int(k == 82),
            city_path=dict(previous=[81] if k == 82 else [], next=[82] if k == 81 else []),
            open_start=k != 82,
            open_end=k != 81,
        )
        for k, p in parents.items()
    }
    steps[95].update(activation=_rule(4, 81, 3), completion=_rule(5, 82, 1))
    tasks = {k: _Row({2: 5}) for k in steps}
    tasks.update({10: _Row({2: 4}), 20: _Row({2: 4})})
    tasks[95].update({11: "4", 12: "5"})
    tables = {
        "QuestMatchVersion": {1: _Row({1: (10, 20, 10), 2: 1}), 2: _Row({1: (30,), 2: 2})},
        "MainStorySeason": {1: _Row({4: 10})},
        "MainCityQuest": {k: _Row({11: p}) for k, p in parents.items()},
        "QuestConfig": tasks,
        "ConditionConfig": {
            4: _Row({1: "ID:81|State:3", 4: 3014, 5: 1}),
            5: _Row({1: "ID:82|State:1", 4: 3014, 5: 1}),
        },
    }
    data = SimpleNamespace(tables=tables)
    index = SimpleNamespace(steps=steps, diagnostics={"data": {"tables": dict.fromkeys(tables)}})
    graph = SimpleNamespace(nodes={k: SimpleNamespace(kind=r[2]) for k, r in tasks.items()})
    monkeypatch.setattr(season, "_table", lambda d, name: d.tables[name])
    return index, graph, data


def test_independent_task_bracket_does_not_change_the_surrounding_chain(monkeypatch):
    index, graph, data = _case(monkeypatch)
    season.connect_season(index, data)
    season.check_season(index, graph)
    assert index.steps[95]["city_window"] == dict(after=81, active=82, activation=4, completion=5)
    assert index.steps[81]["city_path"]["next"] == [82]
    assert index.steps[95]["city_path"] == {"previous": [], "next": []}
    report = index.diagnostics["season_one"]
    assert report["entries"] == [10, 20, 10] and report["parents"] == 2 and report["steps"] == 3
    body = "".join(inventory(index, [{"step": k} for k in (81, 82, 17)]))
    assert "2 / 3" in body and "95" in body and "另有 1 步" in body


@pytest.mark.parametrize(
    "bad",
    ["wrong_owner", "shared_season", "start", "quest_type", "missing", "wrong_state", "table", "target", "key"],
)
def test_missing_or_contradictory_sources_do_not_attach_a_step(monkeypatch, bad):
    index, graph, data = _case(monkeypatch)
    t = data.tables
    if bad == "wrong_owner":
        t["MainCityQuest"][82][11] = 20
    elif bad == "shared_season":
        t["QuestMatchVersion"][2][1] = (20,)
    elif bad == "start":
        t["MainStorySeason"][1][4] = 30
    elif bad == "quest_type":
        t["QuestConfig"][10][2] = 5
    elif bad == "missing":
        del t["MainCityQuest"][95]
    elif bad == "wrong_state":
        t["ConditionConfig"][4][1] = "ID:81|State:1"
    elif bad == "table":
        del t["MainStorySeason"]
    elif bad == "target":
        t["ConditionConfig"][5][1] = "ID:81|State:1"
    else:
        t["QuestConfig"][95][11] = "3"
    season.connect_season(index, data)
    assert "city_window" not in index.steps[95]
    season.check_season(index, graph)


@pytest.mark.parametrize(
    "bad",
    [
        "multiple",
        "fork",
        "one_way",
        "child",
        "pack",
        "gap",
        "activation",
        "completion",
        "chain",
        "roster",
        "count",
        "condition",
    ],
)
def test_check_recomputes_all_progress_constraints(monkeypatch, bad):
    index, graph, data = _case(monkeypatch)
    season.connect_season(index, data)
    s = index.steps
    if bad == "multiple":
        s[95]["activation"]["logic"] = "any"
    elif bad == "fork":
        s[81]["city_path"]["next"].append(96)
    elif bad == "one_way":
        s[82]["city_path"]["previous"] = []
    elif bad == "child":
        s[81]["subquests"] = [{"id": 95}]
    elif bad == "pack":
        s[95]["resource_groups"] = [10]
    elif bad == "gap":
        s[82]["offset"] = 3
    elif bad == "activation":
        s[95]["activation"] = _rule(4, 81, 1)
    elif bad == "completion":
        s[95]["completion"] = _rule(5, 82, 3)
    elif bad == "chain":
        s[82]["chain"] = 17
    elif bad == "roster":
        index.diagnostics["season_one"]["entries"] = [20]
    elif bad == "count":
        index.diagnostics["season_one"]["steps"] += 1
    else:
        s[95]["city_window"]["completion"] = 6
    with pytest.raises(ValueError, match="第一季"):
        season.check_season(index, graph)


def test_text_overlap_needs_two_exact_objectives_and_a_single_replay_gate(monkeypatch):
    index, _, data = _case(monkeypatch)
    season.connect_season(index, data)
    index.episodes = {77: {}}
    index.steps[77] = {"completion": _rule(30, 82, 3)}
    quests = {
        81: dict(name="章", target="回家"),
        82: dict(name="章", description="播放音频"),
        95: dict(name="章", description="回家", target="播放音频"),
    }
    assert window_comparison(index, quests, 95) == dict(
        relation="text_overlap", steps=[81, 82], episode=77, condition=30
    )
    for field in ("name", "target", "description"):
        changed = deepcopy(quests)
        changed[95][field] += "!"
        assert window_comparison(index, changed, 95) is None
    index.episodes[78] = {}
    index.steps[78] = {"completion": _rule(31, 82, 3)}
    assert not window_comparison(index, quests, 95)


def test_same_keys_do_not_override_task_edges_or_attach_unrelated_dialogue():
    steps = {
        5: dict(
            parent=1,
            chain=3,
            open_start=False,
            open_end=True,
            city_path=dict(label_key="A", previous=[4], next=[]),
        ),
        2: dict(
            parent=1,
            chain=2,
            open_start=True,
            open_end=False,
            city_path=dict(label_key="A", previous=[], next=[6]),
        ),
    }
    before = deepcopy(steps)
    quests = {k: dict(name_key="n", description_key="d", target_key="t") for k in steps}
    pair = related_goals(steps, quests, steps)
    assert pair[2][0]["end"] == 5 and pair[5][0]["start"] == 2 and pair[2][0]["relation"] == "boundary"
    assert steps == before
    steps[5]["parent"] = 31
    assert related_goals(steps, quests, steps)[5][0]["relation"] == "other_parent"
    steps[5]["city_path"]["label_key"] = "B"
    assert related_goals(steps, quests, steps)[5][0]["relation"] == "text_only"
    quests[5]["target_key"] = "other"
    assert not related_goals(steps, quests, steps)
    steps[5]["city_path"]["label_key"] = "A"
    assert related_goals(steps, quests, steps)[5][0]["relation"] == "label_only"
    del quests[2]["description_key"]
    assert not related_goals(steps, quests, steps)
