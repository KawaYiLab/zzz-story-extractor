"""Small fixtures for independent parents, including packages without the optional UI tables."""

import struct
from types import SimpleNamespace

import pytest

from scripts.audit_playback import _detour_counts, _detours, _runtime_evidence
from zzz_story.playback import preview as player
from zzz_story.playback.branch_detours import (
    detour_path,
    detour_progress,
    entrance_checks,
)
from zzz_story.playback.branch_levels import _optional_gate
from zzz_story.playback.evidence import Evidence
from zzz_story.playback.relations import condition
from zzz_story.sources.gameplay import SourceMismatch
from zzz_story.sources.playback_tables import Condition, GameplayTables, Row
from zzz_story.sources.season_detours import _standalone

PARENT = 2250201
# Neither numeric order nor source row order expresses the path.
PATH = [225020101, 225020109, 225020103]


@pytest.fixture
def assignment():
    tables = GameplayTables(conditions={
        1040140927: Condition(3014, "ID:10020081|State:3"),
        1040150057: Condition(3014, "ID:10020280|State:3"),
    })
    quests = {PARENT: dict(id=PARENT, name_key=f"QuestName_{PARENT}", name="遗失的玩具", kind=4, previous=[], next=[])}
    steps = {k: dict(id=k, completion=condition("", tables)) for k in (10020081, 10020280)}
    for key in steps:
        quests[key] = dict(id=key, target=f"旧目标{key}")
    for pos in (1, 2, 0):
        key = PATH[pos]
        target = f"QuestTarget_{key}"
        before, after = PATH[max(0, pos-1):pos], PATH[pos+1:pos+2]
        quests[key] = dict(id=key, kind=5, previous=before, next=after, target_key=target,
                           name="旧章名", description="", target=("接单", "进空洞", "交货")[pos])
        steps[key] = dict(
            id=key, chain=PATH[0], parent=PARENT, parent_name="遗失的玩具", offset=pos,
            open_start=pos == 0, open_end=pos == 2, subquests=[], city_events=[], city_targets=[],
            city_path=dict(label_key=target, previous=before[:], next=after[:]),
            activation=condition("1040140927&1040150057" if not pos else "", tables),
            completion=condition("", tables),
        )
    return Evidence(steps, {}, {}, {}, {}, {"season_one": dict(status="checked", entries=[123])}), quests


def test_parent_and_child_sequence_use_the_same_complete_order_without_dialogue(assignment, monkeypatch, tmp_path):
    index, quests = assignment
    assert detour_path(index, quests, PARENT) == PATH
    assert [r["step"] for r in entrance_checks(index, PATH)] == [10020081, 10020280]
    reader = SimpleNamespace(manifest={}, rows=lambda name: quests.values() if name == player._QUESTS else ())
    monkeypatch.setattr(player, "CorpusReader", lambda *_: reader)
    monkeypatch.setattr(player, "read_playback", lambda *_a, **_kw: index)
    parent = player.playback(tmp_path, quest=PARENT)
    child = player.playback(tmp_path, quest=PATH[1], sequence=True, route="F")
    for text in parent, child:
        assert "遗失的玩具 · 独立委托" in text and "旧章名" not in text
        assert text.index("01 · 接单") < text.index("02 · 进空洞") < text.index("03 · 交货")
    assert "所查目标" not in parent and "所查目标**　第 2 步 · 进空洞" in child
    assert "尚未核实" in child and "哲视角" not in child
    quests[PATH[1]]["next"] = []
    with pytest.raises(ValueError, match="任务顺序未核实"):
        player.playback(tmp_path, quest=PARENT)


def test_detour_rejects_extra_children_main_route_overlap_and_one_sided_edges(assignment, monkeypatch):
    index, quests = assignment
    first, second, last = PATH
    for row, field, broken in (
        (index.steps, 17, {"parent": PARENT}), (index.steps[first], "offset", True),
        (index.steps[last], "parent", None), (index.steps[last], "parent_name", "同名"),
        (index.steps[second]["city_path"], "previous", []), (quests[second], "next", [first]),
        (quests[second], "target", None), (quests[last], "target_key", "QuestTarget_42"),
        (quests[PARENT], "previous", [123]), (index.steps[second], "activation", index.steps[first]["activation"]),
        (index.steps[first], "city_events", ["city:17"]), (index.diagnostics["season_one"], "entries", [PARENT]),
        (index.diagnostics, "season_detours", {"parents": []}),
    ):
        with monkeypatch.context() as patch:
            patch.setitem(row, field, broken)
            assert not detour_path(index, quests, PARENT), field
    assert detour_path(index, quests, PARENT) == PATH


def test_distinct_state_types_and_level_operand_are_never_inferred_from_digits():
    root = 225050101
    tables = GameplayTables(conditions={
        1045400002: Condition(3540, "ID:10021137|State:4"),
        1040141006: Condition(3014, "ID:10020243|State:3"),
        30070035: Condition(3007, ""),
    })
    rule = condition("1045400002&1040141006&30070035", tables)
    index = SimpleNamespace(steps={root: dict(activation=rule), 10021137: {}, 10020243: {}}, diagnostics={})
    checks = entrance_checks(index, [root])
    assert checks[0]["kind"] == 3540 and checks[0]["state"] == 4 and checks[-1]["level"] is None
    index.diagnostics["season_detours"] = {"operands": [[30070035, 3007, "", 31, 2]]}
    assert entrance_checks(index, [root])[-1]["level"] == 31
    index.diagnostics.clear()
    operand = dict(id=30070035, kind=3007, arguments="", mode=2, value=31)
    index.diagnostics["season_conditions"] = {"operands": [operand]}
    assert entrance_checks(index, [root])[-1]["level"] == 31
    rule["terms"].pop()
    assert not entrance_checks(index, [root])
    index.steps[root]["activation"] = condition("1045400002&1040141006", tables)
    assert not entrance_checks(index, [root])
    index.steps[root]["activation"] = condition("1045400002|1040141006|30070035", tables)
    assert not entrance_checks(index, [root])


def test_independent_parents_have_neither_quest_edge():
    links = {}
    row = SimpleNamespace(number=lambda slot: {2: 4}[slot], text=lambda _: "",
                          numbers=lambda slot: links.get(slot, ()))
    assert _standalone(row)
    for edge in 23, 30:
        links[edge] = (123,)
        assert not _standalone(row)
        links.clear()


def test_audit_follows_only_reachable_calls_even_when_comparison_is_disabled(assignment):
    index, quests = assignment
    step = index.steps[PATH[1]]
    flow = dict(city=dict(id=91, quests=[PATH[1]]), script="sample", paths=[dict(nodes=[5], edges=[])],
                nodes=[dict(id=5, kind="PerformChat", calls=["perform:52"]),
                       dict(id=4, kind="PerformChat", calls=["perform:51"])])
    index.flows["test"] = flow
    step["city_events"] = [dict(flow="test", path=0)]
    assert not detour_path(index, quests, PARENT)

    def audit():
        return _detours(index, quests, [])[str(PARENT)]["runtime_evidence"][str(PATH[1])]

    row = audit()
    assert row["direct_script_calls"] == ["perform:52"] and row["status"] == "direct_script_call"
    assert not row["trigger_verified"] and not row["runtime_order_verified"]
    flow["truncated"] = True
    assert not audit()["call_sites"]
    flow["truncated"] = False
    flow["city"]["quests"].append(3)
    assert not audit()["direct_script_calls"]
    flow["city"]["quests"].pop()
    flow["paths"][0]["nodes"].clear()
    assert not audit()["call_sites"]


def test_only_a_sufficient_check_on_the_next_target_explains_an_interaction(assignment):
    index, quests = assignment
    index.steps[PATH[1]]["city_targets"] = [104201]
    tables = GameplayTables(conditions={
        7: Condition(3014, f"ID:{PATH[0]}|State:3"),
        8: Condition(3014, f"ID:{PATH[1]}|State:3"),
    })
    check = dict(slots=[1, 2], rule=condition("7|8", tables))
    obj = dict(tag=104201, actions=[dict(id=15001801)], checks=[check])
    index.diagnostics["season_conditions"] = dict(defaults=[obj])

    def audit():
        return _runtime_evidence(index, PATH, detour_progress(index, quests, PATH), {})

    details = audit()
    row = details[str(PATH[1])]
    assert row["interaction_checks"] == [dict(previous=PATH[0], step=PATH[1], tag=104201, slots=[1, 2],
                                               expression="7|8", source="MainCityDefaultObject", action=15001801)]
    assert not row["direct_script_calls"] and not row["trigger_verified"]
    for expr in ("7&8", "8"):
        check["rule"] = condition(expr, tables)
        assert not any("interaction_checks" in r for r in audit().values())
    check["rule"] = condition("7", tables)
    index.steps[PATH[1]]["city_targets"] = []
    index.steps[PATH[2]]["city_targets"] = [104201]
    assert not any("interaction_checks" in r for r in audit().values())
    first = dict(steps=PATH, runtime_evidence=details)
    with pytest.raises(ValueError, match="重复或缺少"):
        _detour_counts({"a": first, "b": first})
    with pytest.raises(ValueError, match="重复或缺少"):
        _detour_counts({"a": dict(first, steps=PATH[:2])})


def test_rally_disjunction_is_not_a_required_mission():
    tables = GameplayTables(conditions={
        1191750001: Condition(3175, "quest:3|sub:13"),
        1140140040: Condition(3014, "ID:12240101|State:3"),
    })
    rule = condition("1191750001|1140140040", tables)
    link = dict(mission=12240101, condition=1140140040)
    assert _optional_gate(dict(completion=rule), link) == rule
    for changed in (dict(link, mission=12240102), dict(link, condition=1191750001), dict(link, other_steps=[17])):
        assert not _optional_gate(dict(completion=rule), changed)
    rule["terms"].pop(0)
    assert not _optional_gate(dict(completion=rule), link)


def test_event_flags_are_indirect_strings_with_independent_offsets():
    first = b"CameraMoveToCenter"
    last = b"PassiveTrigger"
    payload = (struct.pack("<3H2x6I", 6, 8, 4, 8, 4, 2, 8, 28, len(first))
               + first + b"\x00\x00" + struct.pack("<I", len(last)) + last)
    assert Row(payload, 8).strings(0) == ("CameraMoveToCenter", "PassiveTrigger")
    assert not Row(payload, 8).strings(1)
    with pytest.raises(SourceMismatch):
        Row(payload[:-1], 8).strings(0)
