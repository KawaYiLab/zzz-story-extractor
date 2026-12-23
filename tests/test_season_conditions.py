"""A posted story, letter and tutorial can share a number but never a completion rule."""

from copy import deepcopy
from types import SimpleNamespace

import pytest

from zzz_story.playback.branch_access import object_progress
from zzz_story.playback.branch_progress import branch_checks, interface_checks
from zzz_story.playback.city_goals import objective_context
from zzz_story.playback.preview import View
from zzz_story.playback.relations import condition
from zzz_story.sources import season_conditions as season
from zzz_story.sources import season_time
from zzz_story.sources.playback_tables import Condition, GameplayTables
from zzz_story.sources.season_conditions import GATES, _digest, check_season_conditions


def _sample():
    tables = GameplayTables(conditions={
        1: Condition(3014, "ID:15|State:3"), 2: Condition(3007, ""),
        3: Condition(3061, "LetterGroupID:44|Status:2"), 4: Condition(3106, "PostID:44"),
        5: Condition(3080, "GroupID:44"), 6: Condition(3014, "ID:99|State:3"),
    })

    def rule(expr):
        return condition(expr, tables)

    steps = {
        k: dict(id=k, parent=7, activation=rule("1&2"), completion=rule(str(k)))
        for k in (3, 4, 5)
    }
    for offset, key in enumerate((15, 11, 10)):
        before = [15, 11][offset - 1:offset] if offset else []
        steps[key] = dict(id=key, parent=8, chain=15, offset=offset,
                          city_path=dict(previous=before, next=[11, 10][offset:offset+1]),
                          completion=rule("6" if key == 10 else "2"))
    records = {
        "gates": [
            dict(source=source, slot=slot, reader=44, rule=rule("1&2" if slot == 2 else "1|2"))
            for source, slot in GATES.items()
        ],
        "references": [dict(step=15, mentioned=99, listed=[]), dict(step=10, mentioned=None, listed=[99])],
        "operands": [
            dict(id=1, kind=3014, arguments="ID:15|State:3", value=1, mode=2),
            dict(id=2, kind=3007, arguments="", value=999, mode=2),
        ],
    }
    sources = {name: "f" * 64 for name in (*GATES, "ConditionConfig", "MainCityQuest")}
    diagnostics = {
        "season_one": dict(status="checked", entries=[8]),
        "data": {"tables": {k: {"sha256": v} for k, v in sources.items()}},
        "season_conditions": {**records, "sha256": _digest(records, sources)},
    }
    return SimpleNamespace(steps=steps, journey={}, diagnostics=diagnostics), sources


def test_same_number_in_multiple_ui_tables_does_not_cross_link():
    index, _ = _sample()
    check_season_conditions(index)
    report = index.diagnostics["season_conditions"]
    found = interface_checks(index, {15}, report["gates"])
    by_type = {v["source"]: v for v in found[15]}
    assert by_type["NewbieGroup"]["completion_checks"] == [dict(step=5, condition=5, same_activation=True)]
    assert by_type["InterknotConfig"]["completion_checks"] == [dict(step=4, condition=4, same_activation=True)]
    assert by_type["MessageGroupConfig"]["completion_checks"] == [dict(step=3, condition=3, same_activation=False)]
    assert by_type["MessageGroupConfig"]["rule"]["logic"] == "any"
    index.steps[3]["completion"]["terms"][0]["arguments"] = "LetterGroupID:44|Status:1"
    found = interface_checks(index, {15}, report["gates"])
    assert not next(v["completion_checks"] for v in found[15] if v["source"] == "MessageGroupConfig")


def _object_sample():
    index, sources = _sample()
    quests = {8: dict(id=8, kind=4, name_key="QuestName_8", name="哨站")}
    for k in (15, 11, 10):
        step = index.steps[k]
        path = step["city_path"]
        path["label_key"] = f"MainCityQuestDescText_{k}"
        step.update(parent_name="哨站", resource_groups=[42], city_targets=[55 if k == 11 else 66])
        quests[k] = dict(id=k, kind=5, target_key=f"QuestTarget_{k}", target=f"目标{k}",
                         previous=path["previous"].copy(), next=path["next"].copy())
    tables = GameplayTables(conditions={1: Condition(3014, "ID:15|State:3")})
    obj = dict(tag=55, name_key="desk", name="桌子", actions=[dict(id=77, key="talk", name="交谈")],
               checks=[dict(slots=[1, 2], rule=condition("1", tables))])
    index.diagnostics["season_conditions"]["defaults"] = [obj]
    for name in season._DEFAULTS:
        sources[name] = "a" * 64
        index.diagnostics["data"]["tables"][name] = dict(sha256=sources[name])
    return index, quests, obj, sources


def test_default_actions_follow_slot_seven_and_preserve_both_identical_checks(monkeypatch):
    index, _, obj, _ = _object_sample()
    tables = GameplayTables(conditions={1: Condition(3014, "ID:15|State:3")})
    data = dict(
        MainCityDefaultObject={55: SimpleNamespace(text={1: "1", 2: "1"}.get, numbers=lambda j: (77,) if j == 7 else ())},
        MainCityObject={55: SimpleNamespace(number=lambda _: 9, text=lambda _: "desk")},
        NPCSub={}, InteractData={55: SimpleNamespace(text=lambda _: "collision"), 77: SimpleNamespace(text=lambda _: "talk")},
    )
    monkeypatch.setattr(season, "_table", lambda db, key: db[key])
    text = {"desk": "桌子", "talk": "交谈", "collision": "不应读取"}
    assert list(season._defaults(tables, data, {15}, set(), text)) == [obj]
    data["InteractData"].pop(77)
    assert not list(season._defaults(tables, data, {15}, set(), text))


@pytest.mark.parametrize("damage", ["slot", "action", "mismatch", "expression", "source", "missing"])
def test_default_objects_are_rechecked_independently_of_the_digest(damage):
    index, _, obj, sources = _object_sample()
    report = index.diagnostics["season_conditions"]
    if damage == "slot":
        obj["checks"][0]["slots"] = [1, 1]
    elif damage == "action":
        obj["actions"].append(obj["actions"][0])
    elif damage == "mismatch":
        index.steps[11]["city_objective"] = {"objects": [dict(tag=55, name_key="shop", name="杂货店")]}
    elif damage == "expression":
        obj["checks"][0]["rule"]["expression"] += "|2"
    elif damage == "source":
        index.diagnostics["data"]["tables"].pop("MainCityDefaultObject")
    else:
        del report["defaults"]
    report["sha256"] = _digest({k: v for k, v in report.items() if k != "sha256"}, sources)
    with pytest.raises(ValueError):
        check_season_conditions(index)


def test_adjacent_target_requires_complete_edges_and_a_finished_state_without_an_extra_conjunct():
    index, quests, obj, sources = _object_sample()
    report = index.diagnostics["season_conditions"]
    report["sha256"] = _digest({k: v for k, v in report.items() if k != "sha256"}, sources)
    check_season_conditions(index)
    view = View(index, quests, "M", False, True, None)
    assert "目标15 → **目标11** → 目标10" in "".join(objective_context(view, 11))

    def link():
        return object_progress(index, quests, {15})[15][0].get("next_target")

    assert link() == 11
    index.steps[11]["city_targets"] = [55, 77]
    assert not link()
    index.steps[11]["city_targets"] = [55]
    quests[11]["previous"] = [15, 10]
    assert not link() and not objective_context(view, 11)
    quests[11]["previous"] = [15]
    index.steps[11]["resource_groups"] = [43]
    assert not link()
    index.steps[11]["resource_groups"] = [42]
    obj["checks"][0]["rule"] = index.steps[3]["activation"]
    assert not link()


def test_junction_requires_matching_edges_on_all_branches():
    index, quests, _, _ = _object_sample()
    view = View(index, quests, "F", False, True, None)
    index.steps[12] = deepcopy(index.steps[10])
    index.steps[12].update(id=12, parent=None, resource_groups=[])
    quests[12] = dict(quests[10], id=12, target="孤立目标")
    index.steps[11]["city_path"]["next"].append(12)
    quests[11]["next"].append(12)
    for key in (11, 10, 12):
        assert "孤立目标”（父任务未标明）" in "".join(objective_context(view, key))
    quests[12]["previous"] = []
    assert "孤立目标" not in "".join(objective_context(view, 11))
    assert not objective_context(view, 10)


def test_separate_track_requires_an_exact_start_end_and_unshared_target():
    index, quests, obj, _ = _object_sample()
    tables = GameplayTables(conditions={7: Condition(3014, "ID:8|State:3")})
    obj.update(tag=66, checks=[dict(slots=[1], rule=index.steps[3]["activation"]),
                               dict(slots=[2], rule=condition("7", tables))])
    index.steps[15]["activation"] = index.steps[3]["activation"]
    for k in (15, 11, 10):
        step = index.steps[k]
        step.update(open_start=k == 15, open_end=k == 10, subquests=[])
        step["city_path"]["label_key"] = quests[k]["target_key"]

    def track():
        return object_progress(index, quests, {10})[10][0].get("related_track")

    assert track() == [15, 11, 10]
    index.steps[15]["activation"] = index.steps[11]["completion"]
    assert not track()
    index.steps[15]["activation"] = index.steps[3]["activation"]
    index.steps[3]["subquests"] = [dict(id=11)]
    assert not track()
    index.steps[3]["subquests"] = []
    index.steps[10]["city_targets"].append(77)
    assert not track()
    index.steps[10]["city_targets"].pop()
    obj["checks"][1]["rule"]["expression"] = "7|2"
    assert not track()


def test_time_event_requires_both_achievement_conditions_and_an_actual_interaction(monkeypatch):
    def row(**values):
        return SimpleNamespace(text=lambda i: values.get(f"s{i}", ""), number=lambda i: values.get(f"n{i}", 0),
                               numbers=lambda i: values.get(f"v{i}", ()))

    tables = GameplayTables(conditions={1: Condition(3014, "ID:15|State:3"), 2: Condition(3024, "InteractID:77")})
    data = dict(TimeEvent={6: row(s2="1", s10="2", n4=444)}, TimeEventGroup={8: row()},
                TimeRandom={32: row(n1=8, v16=(6,))}, InteractData={77: row()},
                Achievement={9: row(s1="AchievementName_9", s2="AchievementDes_9", s5="2", s12="1")})
    monkeypatch.setattr(season_time, "_table", lambda data, key: data[key])
    text = {"AchievementName_9": "成就", "AchievementDes_9": "一段独立交互"}

    def project():
        event, = season_time.time_events(tables, data, {15}, text)
        return event

    event = project()
    assert event["achievement"]["action"] == 77 and event["pools"] == [dict(pool=32, group=8, slot=16)]
    season_time.check_time_events(SimpleNamespace(steps={15: {}}), {15}, [event], tables)
    data["Achievement"][10] = row(s5="2", s12="1")
    assert "achievement" not in project()
    data["Achievement"].pop(10)
    data["InteractData"].clear()
    assert "achievement" not in project()
    data["InteractData"][77] = row()
    data["Achievement"][9] = row(s1="AchievementName_9", s2="AchievementDes_9", s5="2", s12="1|2")
    assert "achievement" not in project()
    data["TimeEventGroup"].clear()
    assert not project()["pools"]
    for change in ({"achievement": dict(event["achievement"], action=444)}, {"unassigned": [15]},
                   {"checks": event["checks"][::-1]}, {"pools": event["pools"] * 2}):
        with pytest.raises(ValueError):
            season_time.check_time_events(SimpleNamespace(steps={15: {}}), {15}, [{**event, **change}], tables)


def test_shared_operand_does_not_imply_order_or_consume_a_listed_mission():
    index, _ = _sample()
    quests = {99: dict(kind=3)}
    found = branch_checks(index, quests, {15, 11, 10})
    assert found[15]["completion_operand"]["value"] == 999
    assert found[15]["commission_path"]["steps"] == [15, 11, 10]
    assert found[15]["commission_path"]["mission"] == 99
    other = deepcopy(index)
    other.steps[10]["completion"] = other.steps[11]["completion"]
    assert "commission_path" not in branch_checks(other, quests, {15, 11, 10})[15]
    other = deepcopy(index)
    other.steps[11]["city_path"]["next"].append(99)
    assert "commission_path" not in branch_checks(other, quests, {15, 11, 10})[15]
    assert "commission_path" not in branch_checks(index, quests, {15, 10})[15]


@pytest.mark.parametrize("case", ["slot", "state", "logic", "mode", "member", "id", "source"])
def test_serialized_ui_rule_cannot_change_scope_or_hide_a_conjunct(case):
    index, sources = _sample()
    report = index.diagnostics["season_conditions"]
    if case == "slot":
        report["gates"][0]["slot"] = 3
    if case == "state":
        report["gates"][0]["rule"]["terms"][0]["state"] = 1
    if case == "logic":
        report["gates"][0]["rule"]["logic"] = "any"
    if case == "mode":
        report["operands"][0]["mode"] = 1
    if case == "member":
        report["references"][0]["step"] = 5
    if case == "id":
        report["operands"][0]["id"] = True
    if case == "source":
        index.diagnostics["data"]["tables"]["InterknotConfig"]["sha256"] = "0" * 64
    report["sha256"] = _digest({k: v for k, v in report.items() if k != "sha256"}, sources)
    with pytest.raises(ValueError):
        check_season_conditions(index)
