"""Small FlowCanvas fixtures keep checkpoints, input wires and callbacks independent."""

import json
import struct
from copy import deepcopy
from types import SimpleNamespace

import pytest

from zzz_story.perform_graph import asset_hash
from zzz_story.playback.branch_levels import checkpoint_order, level_routes
from zzz_story.playback.legacy import battle
from zzz_story.playback.legacy_order import (
    Anchor,
    ordered_layers,
    ordered_subset,
    replay_trigger,
)
from zzz_story.playback.level_dialogue import (
    battle_dialogue,
    requested_dialogue,
    task_dialogue,
)
from zzz_story.playback.level_triggers import cue_condition, trigger_text
from zzz_story.playback.levels import mission_traces, trace_level, verify_level
from zzz_story.sources.level_flows import _decode, project, read_level_flows

ASSET = "Level/FC_Main/FC_Test.asset"
SOURCE = {
    "block": "Blocks/192.blk",
    "cab": "CAB-demo",
    "object": 19,
    "sha256": "a" * 64,
    "container": asset_hash("LevelProcess/" + ASSET),
}


def node(number, kind, **kwargs):
    return {"id": number, "kind": kind, **kwargs}


def cue(number, *ids):
    return node(number, "LDPerformNode", inputs={"PerformIDList": list(ids), "PerformType": 2})


def graph(nodes, edges, constants=None):
    return {"nodes": nodes, "edges": [[a, port, b, "In"] for a, port, b in edges], "constants": constants or {}}


def run(g, mission=None):
    return trace_level([{"area": 0, "graph": g}], [], mission)


def test_level_trigger_requires_the_exact_output_on_all_entry_paths():
    g = graph(
        [
            node(0, "CustomEvent", event="LevelEnter"),
            node(1, "CustomEvent", event="LevelEnter"),
            node(2, "LDListenJointTriggerCount", inputs={"SpawnPoint": ["zone"]}),
            node(3, "LDMonsterLeftCheckNode", inputs={"LeftCount": 2}),
            node(4, "LDWaveMonster"),
            cue(5, 17),
            cue(6, 18),
            node(7, "LDListenMonsterHpChangeNode", inputs={"LowToValuePercent": 0.5}),
            node(8, "LDOngoingTips", inputs={"GroupID": 27}),
        ],
        [
            (0, "Received", 2),
            (1, "Received", 3),
            (2, "TriggerEnter", 3),
            (3, "ConditionReached", 4),
            (4, "Out", 5),
            (4, "Finish", 5),
            (5, "Finish", 7),
            (7, "OnLowToValue", 6),
            (7, "OnLowToValue", 8),
        ],
    )
    trace = run(g)
    stage = trace["stages"][0]
    a, b = stage["calls"]
    assert a["triggers"] == [{"node": 3, "kind": "LDMonsterLeftCheckNode", "port": "ConditionReached", "value": 2}]
    assert (
        b["triggers"]
        == stage["ongoing"][0]["triggers"]
        == [{"node": 7, "kind": "LDListenMonsterHpChangeNode", "port": "OnLowToValue", "value": 0.5}]
    )
    assert "50%" in trigger_text(b["triggers"], False)
    assert "LeftCount=2" in trigger_text(a["triggers"], True)
    assert stage["ongoing"][0]["after"] == [5]
    legacy = {"level:2": {"trace": trace}, "battle:8": {"level": 2, "before": [], "after": []}}
    idx = SimpleNamespace(legacy=legacy)
    ref = Anchor(battle(legacy, 8, mission=3), "during", 4, 3, "condition")
    assert replay_trigger(idx, [ref], "perform:17")["triggers"] == a["triggers"]
    assert not replay_trigger(idx, [ref, ref], "perform:17")
    assert not replay_trigger(idx, [Anchor(ref.battle, "during", 4, 3, "listed")], "perform:17")
    g["edges"] = [e for e in g["edges"] if e[0] != 1 and e[1] != "Out"]
    ordered = run(g)["stages"][0]["calls"][0]["triggers"]
    assert [v["node"] for v in ordered] == [2, 3, 4] and ordered[0]["value"] == ["zone"]
    assert trigger_text(ordered, False) == "敌人波次脚本发出完成信号"


def test_interaction_requires_the_typed_callback_and_no_bypass():
    g = graph(
        [node(0, "CustomEvent", event="LevelEnter"), node(1, "LDAddInteract"), cue(2, 17)],
        [(0, "Received", 1), (1, "OnInteract", 2)],
    )
    call = run(g)["stages"][0]["calls"][0]
    assert trigger_text(call["triggers"], False) == "与场景对象交互后"
    assert "LDAddInteract.OnInteract" in trigger_text(call["triggers"], True)
    g["edges"].append([1, "Out", 2, "In"])
    assert "triggers" not in run(g)["stages"][0]["calls"][0]
    g["edges"].pop()
    g["nodes"][1]["kind"] = "via:LDAddInteract"
    assert "triggers" not in run(g)["stages"][0]["calls"][0]


def test_untyped_trigger_and_dynamic_threshold_cannot_supply_an_invented_value():
    graph_data = graph(
        [
            node(0, "CustomEvent", event="LevelEnter"),
            node(1, "via:LDListenGameEventNode", inputs={"Event": "abc"}),
            node(2, "LDListenMonsterHpChangeNode", inputs={"LowToValuePercent": {"dynamic": True}}),
            cue(3, 18),
        ],
        [(0, "Received", 1), (1, "ConditionReached", 2), (2, "OnLowToValue", 3)],
    )
    for value in (True, 0, 1.2, -1, {"dynamic": True}):
        graph_data["nodes"][2]["inputs"]["LowToValuePercent"] = value
        (trigger,) = run(graph_data)["stages"][0]["calls"][0]["triggers"]
        assert trigger["node"] == 2 and "value" not in trigger
    graph_data["edges"][2][1] = "Out"
    assert "triggers" not in run(graph_data)["stages"][0]["calls"][0]


def test_health_thresholds_only_group_same_entity_sibling_listeners_with_one_writer():
    g = graph(
        [
            node(0, "CustomEvent", event="LevelEnter"),
            node(1, "LDWaveMonster", inputs={"CreateList": {"one": 7}}),
            node(2, "SetEntity", variable="same", inputs={"Value": {"wave": 1}}),
            node(3, "Split"),
            node(4, "GetEntity", variable="same"),
            node(5, "GetEntity", variable="same"),
            node(6, "LDListenMonsterHpChangeNode", inputs={"LowToValuePercent": 0.5, "Entity": {"entity_get": 4}}),
            node(
                7, "LDListenMonsterHpChangeNode", inputs={"LowToValuePercent": 0.75, "Entity": {"entity_get": 5}}
            ),
            node(8, "LDOngoingTips", inputs={"GroupID": 500}),
            node(9, "LDOngoingTips", inputs={"GroupID": 750}),
            node(10, "LDOngoingTips", inputs={"GroupID": 1}),
        ],
        [
            (0, "Received", 1),
            (1, "Do", 2),
            (1, "Finish", 3),
            (3, "1", 10),
            (3, "2", 6),
            (3, "3", 7),
            (6, "OnLowToValue", 8),
            (7, "OnLowToValue", 9),
        ],
    )
    trace = run(g)
    assert trace["stages"][0]["thresholds"] == [
        {"split": 3, "wave": 1, "writer": 2, "variable": "same", "nodes": [9, 8]}
    ]
    legacy = {"level:1": {"trace": trace}, "battle:8": {"level": 1, "before": [], "after": []}}
    result = list(battle_dialogue(SimpleNamespace(legacy=legacy), battle(legacy, 8)))
    assert [r["media"] for r in result] == ["ongoing:1", "ongoing:750", "ongoing:500"]
    assert "threshold_group" not in result[0]
    assert all(not r["after"] for r in result)
    for change in (
        "source",
        "second_writer",
        "duplicate_threshold",
        "extra_entry",
        "multiple_spawns",
        "disconnected",
    ):
        other = deepcopy(g)
        if change == "source":
            other["nodes"][5]["variable"] = "other"
        elif change == "second_writer":
            other["nodes"].append(node(11, "SetEntity", variable="same", inputs={}))
        elif change == "duplicate_threshold":
            other["nodes"][7]["inputs"]["LowToValuePercent"] = 0.5
        elif change == "extra_entry":
            other["edges"].append([0, "Received", 6, "In"])
        elif change == "multiple_spawns":
            other["nodes"][1]["inputs"]["CreateList"] = {"dynamic": True}
        else:
            other["edges"].remove([1, "Do", 2, "In"])
        assert "thresholds" not in run(other)["stages"][0]


def test_ongoing_calls_are_optional_and_only_unavoidable_completion_ports_imply_order():
    g = graph(
        [
            node(0, "CustomEvent", event="LevelEnter"),
            cue(8, 400),
            node(4, "LDOngoingTips", inputs={"GroupID": 500}),
            node(1, "LDOngoingTips", inputs={"GroupID": 400}),
            node(3, "LDOngoingTips", inputs={"GroupID": 600}),
            node(7, "LDOngoingTips", inputs={"GroupID": True}),
            node(6, "LDOngoingTips", inputs={"GroupID": 700}),
        ],
        [(0, "Received", 8), (8, "Finish", 1), (1, "Finish", 4), (4, "Finish", 3), (8, "Out", 3), (1, "Out", 7)],
    )
    trace = run(g)
    area = trace["stages"][0]
    assert [v["ids"] for v in area["calls"]] == [[400]]
    assert trace["gaps"] == {"no_entry_path": 1, "dynamic_or_invalid_input": 1}
    assert {v["group"]: v["after"] for v in area["ongoing"]} == {400: [8], 500: [8, 1], 600: []}
    legacy = {
        "level:2": {"trace": trace},
        "battle:3": {"level": 2, "before": [], "after": []},
        "mission:10": {"groups": [{"id": 1, "stage": 1, "event": 3}]},
    }
    current = battle(legacy, 3)
    assert current.tokens == ("perform:400",)
    assert set(current.context) == {"ongoing:400", "ongoing:500", "ongoing:600"}
    link = {"mission": 10, "condition": 33}
    index = SimpleNamespace(legacy=legacy, steps={5: {"legacy": [link]}})
    cues = list(task_dialogue(index, [5, 5]))
    assert len(cues) == 3 and all(x["mission"] == 10 and x["step"] == 5 for x in cues)
    assert cues[-1]["after"] == [
        {"node": 8, "callback": "Finish", "tokens": ["perform:400"]},
        {"node": 1, "callback": "Finish", "tokens": ["ongoing:400"]},
    ]
    assert list(requested_dialogue(index, [5])) == [(10, 3)]
    assert list(requested_dialogue(index, [], mission=10)) == [(10, 3)]
    assert list(requested_dialogue(index, [], event=3)) == [(None, 3)]
    link["other_steps"] = [9]
    assert not list(task_dialogue(index, [5]))
    assert not requested_dialogue(index, [5])
    link.clear()
    link.update(mission=10, listed=True)
    assert not requested_dialogue(index, [5])
    area["ongoing"][0]["after"].clear()
    assert list(battle_dialogue(index, current))
    with pytest.raises(ValueError, match="触发路径"):
        verify_level(
            {
                "scripts": [{"area": 0, "asset": ASSET, "graph": g}],
                "variables": [],
                "trace": trace,
                "variants": [],
            },
            ASSET,
            {ASSET: SOURCE},
            {},
        )


def test_custom_function_uses_uid_and_finish_order_not_node_or_canvas_order():
    g = graph(
        [
            cue(2, 91),
            node(0, "CustomEvent", event="LevelEnter"),
            node(4, "CustomFunctionCall", uid="f"),
            node(11, "CustomFunctionEvent", uid="f"),
            cue(13, 9, 5, 9),
            node(5, "via:KeyboardEvents"),
            cue(1, 98),
            node(3, "LDBubbleNode", inputs={"PerformID": 7}),
        ],
        [(0, "Received", 4), (11, " ", 13), (13, "Finish", 2), (5, "Down", 1), (13, "Out", 3)],
    )
    trace = run(g)
    stage = trace["stages"][0]
    assert stage["ordered"]
    assert [item["ids"] for item in stage["calls"]] == [[9, 5, 9], [91]]
    assert stage["calls"][0]["path"] == [0, 4, 11, 13]
    assert stage["calls"][1]["ports"][-1] == "Finish"
    assert stage["bubbles"][0]["ids"] == [7]
    assert trace["gaps"] == {"no_entry_path": 1}
    g["nodes"].append(node(12, "CustomFunctionEvent", uid="f"))
    assert not run(g)["stages"][0]["calls"]


def test_out_parallel_and_bypass_paths_do_not_imply_precedence():
    g = graph(
        [node(0, "CustomEvent", event="LevelEnter"), cue(1, 9), cue(2, 5)], [(0, "Received", 1), (1, "Out", 2)]
    )
    assert not run(g)["stages"][0]["ordered"]
    g["edges"][1][1] = "Finish"
    assert run(g)["stages"][0]["ordered"]
    g["edges"].append([0, "Received", 2, "In"])
    assert not run(g)["stages"][0]["ordered"]


def test_same_global_updated_after_finish_identifies_a_conditional_intro():
    g = graph(
        [
            node(0, "CustomEvent", event="LevelEnter"),
            node(1, "LD_GetGlobalVariable", inputs={"key": "alreadyPlayed"}),
            node(2, "SwitchInt", inputs={"Index": {"global": 1}}),
            cue(3, 11, 27),
            cue(4, 27),
            node(5, "LD_UpdateGlobalVariable", inputs={"key": "alreadyPlayed", "value": 1}),
            node(6, "via:Shared"),
        ],
        [(0, "Received", 2), (2, "1", 4), (2, "0", 3), (3, "Finish", 5), (5, " ", 6), (4, "Finish", 6)],
    )
    stage = run(g)["stages"][0]
    assert stage["switch"]["prefix"] == [11] and stage["switch"]["alternate"]["ids"] == [27]
    assert stage["ordered"] and [c["ids"] for c in stage["calls"]] == [[11, 27]]
    g["nodes"][5]["inputs"]["key"] = "other"
    assert "switch" not in run(g)["stages"][0]
    g["nodes"][5]["inputs"]["key"] = "alreadyPlayed"
    g["edges"][3][1] = "Out"
    assert "switch" not in run(g)["stages"][0]


def test_level_chat_overrides_and_closing_callback():
    g = graph(
        [
            node(0, "CustomEvent", event="LevelEnter"),
            node(1, "LD_InLevelMultiChat", inputs={"ChatID": 32, "overriddenChatID": {"get": 2}}),
            node(2, "GetInt", literal=71),
            cue(3, 84),
        ],
        [(0, "Received", 1), (1, "onChatUIClosed", 3)],
    )
    stage = run(g)["stages"][0]
    assert stage["ordered"] and [c["ids"] for c in stage["calls"]] == [[71], [84]]
    g["nodes"][1]["inputs"]["overriddenChatID"] = {"dynamic": True}
    assert run(g)["gaps"] == {"dynamic_or_invalid_input": 1}


def test_shared_level_evaluates_current_quest_only_for_bound_missions():
    g = graph(
        [
            node(0, "CustomEvent", event="LevelEnter"),
            node(1, "SwitchBool", inputs={"Condition": {"equals": 8}}),
            cue(2, 15),
            cue(4, 19),
            node(7, "LDQueryQuestFinalState"),
            node(8, "IntegerEqual", inputs={"a": {"current_quest": 7}, "b": {"get": 9}}),
            node(9, "GetInt", variable="quest"),
        ],
        [(0, "Received", 1), (1, "False", 2), (1, "True", 4), (2, "Finish", 4)],
        {"quest": 42},
    )
    scripts = [{"area": 0, "asset": ASSET, "graph": g}]
    row = {"scripts": scripts, "variables": [], "trace": run(g)}
    owners = {42: {4}, 33: {3}}
    row["variants"] = mission_traces(row, owners)
    legacy = {"level:7": row, **{f"battle:{k}": {"level": 7, "before": [], "after": []} for k in (3, 4, 5)}}
    assert battle(legacy, 3).during == ("perform:15", "perform:19")
    assert battle(legacy, 4).during == ("perform:19",)
    assert not battle(legacy, 5).trace(legacy)["stages"][0]["ordered"]
    verify_level(row, ASSET, {ASSET: SOURCE}, owners)
    row["variants"][0]["mission"] = 123
    with pytest.raises(ValueError, match="关卡区域"):
        verify_level(row, ASSET, {ASSET: SOURCE}, owners)


def _main(mapping):
    nodes = [
        node(0, "CustomEvent", event="LevelEnter"),
        node(1, "LDActiveCheckPoint"),
        node(2, "SwitchInt", inputs={"Index": {"get": 3}}),
        node(3, "GetInt", variable="which"),
        node(4, "GetInt", variable="area"),
    ]
    edges = [(0, "Received", 1)]
    constants = {}
    for number, area in mapping.items():
        k = number * 10
        const = f"id_{number}"
        constants[const] = area
        nodes.extend(
            [
                node(k, "LDCheckPoint", expression=f"AreaSelect={number}"),
                node(k + 1, "SetInt", variable="area", inputs={"Value": {"get": k + 4}}),
                node(k + 2, "SetInt", variable="which", inputs={"Value": number}),
                node(k + 3, "LDActiveAreaBlockWithParam", inputs={"areaId": {"get": 4}}),
                node(k + 4, "GetInt", variable=const),
            ]
        )
        edges.extend(
            [
                (k, "OnAsFirstSection", k + 1),
                (k, "Trigger", k + 1),
                (k + 1, "Out", k + 2),
                (k + 2, "Out", 2),
                (2, str(number), k + 3),
            ]
        )
    return {"area": 0, "graph": graph(nodes, edges, constants)}


def _area(area, *targets):
    nodes = [node(0, "CustomEvent", event="BlockLoadFinished"), cue(1, area)]
    edges = [(0, "Received", 1)]
    for number in targets:
        k = number * 2
        nodes.extend(
            [
                node(k, "LDPublicVariableSetInt", inputs={"Key": "AreaSelect", "Val": number}),
                node(k + 1, "LDActiveCheckPoint"),
            ]
        )
        edges.extend([(1, "Finish", k), (k, "Out", k + 1)])
    return {"area": area, "graph": graph(nodes, edges)}


def _branch_fixture():
    scripts = [_main({1: 300, 2: 100}), _area(300, 2), _area(100), _area(150)]
    variables = [{"id": 101, "name": "AreaSelect", "initial": 1}]
    level = dict(id="level:9", scripts=scripts, variables=variables, trace=trace_level(scripts, variables))
    legacy = {
        "level:9": level,
        "city:50": dict(missions=[20]),
        "mission:20": dict(groups=[dict(stage=1, event=30, id=76)]),
        "battle:30": dict(level=9, before=[], after=[]),
    }
    step = dict(legacy=[dict(listed=True, mission=20, completed_by=[])])
    return SimpleNamespace(legacy=legacy, steps={50: step})


def test_level_paths_are_independent_of_task_completion():
    index = _branch_fixture()
    [route] = level_routes(index, 50)
    assert route["scope"] == "level_only" and route["completion"] is None
    assert [p["area"] for p in route["path"]] == [300, 100] and route["separate"] == [150]
    assert route["path"][1]["activation"]["write"] == 4
    assert route["path"][1]["activation"]["path"][-1] == 5
    assert not route["city_trigger_verified"]
    step = index.steps[50]
    step["legacy"] = [dict(listed=True, mission=20, condition=56)]
    term = dict(id=56, kind=3014, arguments="ID:20|State:3", quest=20, state=3)
    step["completion"] = dict(logic="single", expression="56", terms=[term])
    assert next(level_routes(index, 50))["completion"] == term
    term["state"] = 2
    assert not list(level_routes(index, 50))


def test_checkpoint_trace_rejects_stale_writes_and_unresolved_arms():
    index = _branch_fixture()
    legacy = index.legacy
    level = legacy["level:9"]
    b = battle(legacy, 30, mission=20)
    level["scripts"][1]["graph"]["edges"].pop()
    with pytest.raises(ValueError, match="检查点路径"):
        checkpoint_order(level, b, legacy)
    level["trace"] = trace_level(level["scripts"], level["variables"])
    assert not checkpoint_order(level, b, legacy)
    level["trace"]["gaps"] = {"dynamic_checkpoint": 1}
    assert not checkpoint_order(level, b, legacy)


def _transfer_scripts():
    main, area, incoming = _main({1: 100, 2: 200}), _area(100, 2), _area(200)
    incoming["stage_change"] = "SecondStage"
    g = main["graph"]
    g["stage"] = dict(
        handler=40,
        config=41,
        initial=42,
        subarea=4,
        definition={"object": 93},
        branches={"start": "enter", "exit": "next", "receive": [1, 2, 3, 4], "play": [5], "finish": [6]},
    )
    g["nodes"].extend(
        [
            node(40, "via:MacroNodeWrapper"),
            node(41, "via:LDReadBlockConfig"),
            node(42, "GetBool", name="IsFirstSection"),
        ]
    )
    g["edges"].remove([22, "Out", 2, "In"])
    g["edges"].extend([[22, "Out", 41, "In"], [41, "Out", 40, "enter"], [40, "next", 2, "In"]])
    s = area["graph"]
    s["nodes"].append(node(9, "via:InvokeSignal"))
    s["stage"] = dict(sender=9, ids=[12, 11], definition={"object": 93})
    s["edges"].remove([1, "Finish", 4, "In"])
    s["edges"].extend([[1, "Finish", 9, "In"], [9, " ", 4, "In"]])
    return [main, area, incoming]


def test_switch_requires_the_same_signal_previous_completion_and_incoming_checkpoint():
    scripts = _transfer_scripts()
    trace = trace_level(scripts, [{"name": "AreaSelect", "initial": 1}])
    a, b = trace["stages"][1]["calls"]
    assert b["node"] in a["before"] and b["ids"] == [12, 11]
    assert b["transfer"]["target"] == 200 and b["transfer"]["checkpoint"] == 2
    assert b["path"] == [0, 1, 9] and b["ports"] == ["Received", "Finish"]
    assert "从当前区域切换场景" in cue_condition(b, False)
    assert "SwitchType=2" in cue_condition(b, True)


@pytest.mark.parametrize(
    "issue", ["bypass", "no_finish", "wire", "wrong_asset", "wrong_area", "no_switch", "missing_receiver", "first"]
)
def test_switch_does_not_invent_a_call_on_an_ambiguous_transfer(issue):
    main, area, incoming = scripts = _transfer_scripts()
    g = main["graph"]
    s = area["graph"]
    if issue == "bypass":
        s["edges"].append([0, "Received", 4, "In"])
    elif issue == "no_finish":
        s["edges"].append([1, "Out", 9, "In"])
    elif issue == "wire":
        g["edges"][-1][1] = "wrong"
    elif issue == "wrong_asset":
        s["stage"]["definition"]["object"] = 94
    elif issue == "wrong_area":
        g["stage"]["subarea"] = 3
    elif issue == "no_switch":
        incoming.pop("stage_change")
    elif issue == "missing_receiver":
        g.pop("stage")
    elif issue == "first":
        g["stage"]["initial"] = 4
    trace = trace_level(scripts, [{"name": "AreaSelect", "initial": 1}])
    assert [v["ids"] for v in trace["stages"][1]["calls"]] == [[100]]


def test_only_the_projected_subset_has_a_total_callback_order():
    stage = {
        "ordered": False,
        "calls": [
            {"node": 2, "before": [5]},
            {"node": 7, "before": []},
            {"node": 3, "before": [2, 5]},
            {"node": 5, "before": []},
        ],
    }
    assert ordered_subset(stage, stage["calls"]) is None
    visible = [{"node": n} for n in (5, 3, 2)]
    assert [v["node"] for v in ordered_subset(stage, visible)] == [3, 2, 5]
    stage["calls"][0]["before"] = []
    assert ordered_subset(stage, visible) is None


def test_visible_battle_layers_preserve_shared_prefix_but_do_not_compare_siblings():
    # 21 has to close before either interaction. 38 and 53 need not both play.
    calls = [dict(node=38, before=[]), dict(node=21, before=[38, 53]), dict(node=53, before=[])]
    stage = dict(calls=calls, ordered=False)
    layers = ordered_layers(stage, calls)
    assert [[node["node"] for node in layer] for layer in layers] == [[21], [38, 53]]
    assert ordered_subset(stage, calls) is None
    # An independent call invalidates the cut, even though the depth differs.
    other = [*calls, dict(node=78, before=[])]
    assert len(ordered_layers(dict(calls=other, ordered=False), other)) == 1
    calls[2]["before"] = [21]
    assert ordered_layers(stage, calls) == [calls]


def test_split_requires_every_cross_pair_even_with_a_common_sink():
    calls = [dict(node=1, before=[2, 4]), dict(node=2, before=[4]), dict(node=3, before=[4]), dict(node=4)]
    stage = dict(calls=calls, ordered=False)
    assert ordered_layers(stage, calls) == [calls[:3], [calls[3]]]
    calls[0]["before"] = [2, 3, 4]
    assert ordered_layers(stage, calls) == [[calls[0]], calls[1:3], [calls[3]]]


def test_checkpoint_order_uses_variable_writes_and_real_sub_area_ids():
    scripts = [_main({1: 300, 2: 100, 3: 200}), _area(100, 1), _area(200, 2), _area(300)]
    variables = [{"name": "AreaSelect", "initial": 3}]
    trace = trace_level(scripts, variables)
    assert [r["value"] for r in trace["routes"][0]] == [3, 2, 1]
    assert [s["area"] for s in trace["stages"]] == [0, 200, 100, 300]
    assert trace["routes"][0][1]["activation"]["write"] == 4
    assert not trace_level(scripts, [])["routes"]
    scripts[2]["graph"]["edges"].pop()
    assert [s["area"] for s in trace_level(scripts, variables)["separate"]] == [100, 300]
    scripts[2] = _area(200, 3)
    assert trace_level(scripts, variables)["gaps"] == {"missing_or_cyclic_checkpoint": 1}


def test_fork_rejoins_without_making_the_detour_mandatory():
    scripts = [_main({1: 120, 2: 400, 3: 230}), _area(120, 2, 3), _area(400, 3), _area(230)]
    trace = trace_level(scripts, [{"name": "AreaSelect", "initial": 1}])
    assert [[r["value"] for r in path] for path in trace["routes"]] == [[1, 2, 3], [1, 3]]
    assert [s["area"] for s in trace["stages"]] == [0, 120, 230]
    assert [s["area"] for s in trace["separate"]] == [400]


def _wire(src, dst, out, name, kind=""):
    return {
        "_sourceNode": {"$ref": str(src)},
        "_targetNode": {"$ref": str(dst)},
        "_sourcePortName": out,
        "_targetPortName": name,
        "$type": "FlowCanvas.BinderConnection" + (f"`1[[System.{kind}, example]]" if kind else ""),
    }


def test_ongoing_group_is_a_typed_argument_and_a_wired_input_supersedes_its_default():
    doc = _document()
    doc["nodes"][1] = {
        "$id": "1",
        "$type": "MoleMole.FlowCanvas.Nodes.LDOngoingTips",
        "_inputPortValues": {"GroupID": {"$type": "System.Int32", "$content": 42}},
    }
    doc["connections"] = [_wire(0, 1, "Received", "In")]

    def ids():
        return [v["group"] for v in run(project(doc))["stages"][0].get("ongoing", ())]

    assert ids() == [42]
    doc["connections"].append(_wire(2, 1, "Value", "GroupID", "Int32"))
    assert ids() == [71]
    doc["connections"].append(_wire(2, 1, "Value", "GroupID", "String"))
    assert ids() == []
    doc["connections"][0]["_isDisabled"] = True
    doc["connections"] = doc["connections"][:1]
    assert ids() == []


def _document():
    return {
        "type": "FlowCanvas.FlowScript",
        "nodes": [
            {"$id": "0", "$type": "FlowCanvas.Nodes.CustomEvent", "eventName": {"_value": "LevelEnter"}},
            {
                "$id": "1",
                "$type": "MoleMole.FlowCanvas.Nodes.LDPerformNode",
                "_inputPortValues": {
                    "PerformID": {"$type": "System.Int32", "$content": 99},
                    "PerformType": {"$type": "MoleMole.FlowCanvas.Nodes.PerformType", "$content": 2},
                },
            },
            {
                "$id": "2",
                "$type": "FlowCanvas.Nodes.GetVariable`1[[System.Int32, example]]",
                "value": {"_name": "clip", "_targetVariableID": "abc"},
            },
        ],
        "localBlackboard": {
            "_variables": {
                "clip": {
                    "_id": "abc",
                    "_value": 71,
                    "$type": "NodeCanvas.Framework.Variable`1[[System.Int32, example]]",
                }
            }
        },
        "connections": [_wire(0, 1, "Received", " "), _wire(2, 1, "Value", "PerformID", "Int32")],
    }


def test_wired_inputs_shadow_literals_and_require_typed_immutable_variables():
    doc = _document()
    assert run(project(doc))["stages"][0]["calls"][0]["ids"] == [71]
    doc["nodes"][2]["value"]["_targetVariableID"] = "other"
    assert run(project(doc))["gaps"] == {"dynamic_or_invalid_input": 1}
    doc["connections"][1]["_isDisabled"] = True
    assert run(project(doc))["stages"][0]["calls"][0]["ids"] == [99]
    doc["connections"][0]["_isDisabled"] = True
    assert run(project(doc))["gaps"] == {"no_entry_path": 1}
    doc = _document()
    doc["nodes"].append(
        {
            "$id": "3",
            "$type": "FlowCanvas.Nodes.SetVariable`1[[System.Int32, example]]",
            "targetVariable": doc["nodes"][2]["value"],
        }
    )
    assert run(project(doc))["gaps"] == {"dynamic_or_invalid_input": 1}


@pytest.mark.parametrize(
    "other,reason",
    [([1, 4], "conflicting_ids"), ([0], "dynamic_or_invalid_input"), ([True], "dynamic_or_invalid_input")],
)
def test_never_append_singleton_id_to_list(other, reason):
    c = cue(1, *other)
    c["inputs"]["PerformID"] = 4
    g = graph([node(0, "CustomEvent", event="LevelEnter"), c], [(0, "Received", 1)])
    assert run(g)["gaps"] == {reason: 1}
    c["inputs"]["PerformIDList"] = [4]
    assert run(g)["stages"][0]["calls"][0]["ids"] == [4]


def _buf(value):
    return struct.pack("<I", len(value)) + value + b"\0" * (-len(value) % 4)


def test_resource_binding_requires_exact_name_enabled_class_and_unique_container(monkeypatch):
    from zzz_story.sources import level_flows

    path = "LevelProcess/" + ASSET
    raw = bytes(28) + _buf(b"FC_Test") + _buf(json.dumps(_document()).encode())
    assert _decode(raw, path) == project(_document())
    with pytest.raises(ValueError):
        _decode(raw, "Other.asset")
    with pytest.raises(ValueError):
        _decode(raw[:-9], path)

    class Resources:
        def locate(self, paths):
            assert paths == {path}
            return {192: paths}

        def cabs(self, block):
            yield "CAB-demo", b"FlowScript"

    names = {19: "FlowScript"}
    found = [(path, 19, raw)]

    def objects(cab, wanted, errors):
        assert wanted == {asset_hash(path): path}
        return iter(found)

    monkeypatch.setattr(level_flows, "perform_objects", objects)
    monkeypatch.setattr(level_flows, "unity_scripts", lambda _: ({}, names))
    scripts, diagnostics = read_level_flows(Resources(), {ASSET})
    row = {
        "scripts": [{"area": 0, "asset": ASSET, "graph": scripts[ASSET]}],
        "variables": [],
        "trace": run(scripts[ASSET]),
        "variants": [],
    }
    verify_level(row, ASSET, diagnostics["sources"], {})
    corrupt = deepcopy(row)
    corrupt["trace"]["stages"][0]["calls"][0]["ids"][0] = 99
    with pytest.raises(ValueError):
        verify_level(corrupt, ASSET, diagnostics["sources"], {})
    with pytest.raises(ValueError):
        verify_level(row, ASSET, {ASSET: {**SOURCE, "container": "0"}}, {})
    found.append(found[0])
    assert not read_level_flows(Resources(), {ASSET})[0]
    found.pop()
    names.clear()
    assert not read_level_flows(Resources(), {ASSET})[0]
