from copy import deepcopy
from dataclasses import replace
from types import SimpleNamespace

import pytest
from flatbuffers import flexbuffers

from scripts.audit_playback import _condition_gap_evidence, _condition_gap_reason
from zzz_story.playback.condition_sources import (
    check_condition_sources,
    condition_sources,
)
from zzz_story.playback.flow import trace_graph
from zzz_story.playback.parallel import parallel_writer
from zzz_story.playback.relations import Transitions, path_calls
from zzz_story.playback.script import Action, Binding, Graph, Pin
from zzz_story.playback.suite_defaults import bind_suite_defaults
from zzz_story.playback.verification import _check_flow
from zzz_story.sources.gameplay import Asset, DataAssets, Suite, group_suites
from zzz_story.sources.playback_tables import scene_binding


def local(case="valid"):
    suite = Suite(7, 1, "g", (), (), empty_init=True, member_ids=(302,))
    graph = Graph(
        "g",
        {
            1: Action(
                1,
                "OnEventCallBack",
                (Pin(11, "ConfigIDIn", 41), Pin(12, "EventName", value="InteractStart")),
                (Pin(13, "Out", 31),),
            ),
            2: Action(2, "GetVariableNode", (Pin(21, "Name", value="NextSuite"),), (Pin(22, "Value"),)),
            3: Action(3, "SwitchToSuite", (Pin(31, "In"), Pin(32, "SuiteIndex", 22, 8))),
            4: Action(4, "GetVariableNode", (Pin(42, "Name", value="NPC_301_ConfigID"),), (Pin(41, "Value"),)),
        },
        {"NextSuite": 2, "NPC_301_ConfigID": 302},
        editor_ints={"NextSuite", "NPC_301_ConfigID"},
    )
    if case == "override":
        suite = replace(suite, parameters=(("Other", 3),))
    if case == "unspecified":
        suite = replace(suite, empty_init=False)
    if case == "wrong_member":
        suite = replace(suite, member_ids=(301,))
    if case == "setter":
        graph.nodes[5] = Action(5, "SetVariableNode", (Pin(51, "Name", value="NextSuite"),))
    if case == "unknown_setter":
        graph.nodes[5] = Action(5, "SetVariableNode", (Pin(51, "Name", 41),))
    if case == "wrong_output":
        graph.nodes[2] = replace(graph.nodes[2], outputs=(Pin(22, "Other"),))
    if case == "untyped":
        graph.editor_ints.clear()
    if case == "extensions":
        graph.has_extensions = True
    if case == "disconnected":
        graph.nodes[1] = replace(graph.nodes[1], outputs=())
    if case == "same":
        graph.defaults["NextSuite"] = 1
    flow = trace_graph(graph, suite)
    flow.update(id="7:1:g", declared_suites=[1] if case == "undeclared" else [1, 2], member_bindings=[])
    bind_suite_defaults(flow, graph, suite)
    return flow


def test_verified_local_suite_requires_read_only_input_and_rechecks_member_and_original_wires():
    flow = local()
    assert flow["nodes"][0]["local_member"]["value"] == 302
    assert "local_member" not in local("wrong_member")["nodes"][0]
    assert flow["nodes"][-1]["to_suite"] == 2
    assert Transitions.build([flow], {(7, 2)}).incoming[7, 2] == [{"flow": flow["id"], "path": 0}]
    _check_flow(flow)
    for key, value in (("init", [1]), ("members", [301]), ("editor_ints", []), ("scope", [7, 2, "g"])):
        changed = deepcopy(flow)
        changed["suite_defaults"][key] = value
        with pytest.raises(ValueError):
            _check_flow(changed)
    flow["suite_defaults"]["program"]["nodes"][1][3][0][1] = "NotAValue"
    with pytest.raises(ValueError):
        _check_flow(flow)


@pytest.mark.parametrize(
    "case",
    [
        "override",
        "unspecified",
        "setter",
        "unknown_setter",
        "wrong_output",
        "untyped",
        "extensions",
        "disconnected",
        "same",
        "undeclared",
    ],
)
def test_weak_default_or_detached_switch_cannot_satisfy_a_predicate(case):
    flow = local(case)
    assert "suite_defaults" not in flow
    assert not Transitions.build([flow], {(7, 1), (7, 2)}).incoming
    _check_flow(flow)


def parallel(monkeypatch, case="valid"):
    trait = {
        "$type": "ConfigDFScriptTrait",
        "DFScriptName": "root",
        "isDisable": False,
        "InitParam": [],
        "OverrideParamOnSuiteSwitch": case == "overridden",
    }
    if case == "absent_init":
        del trait["InitParam"]
    if case == "init":
        trait["InitParam"] = [{"Key": "unknown"}]
    trigger = {"NameKey": "zone", "Data": {"ColliderConfig": {"Type": "box"}}}
    if case == "no_collider":
        trigger["Data"] = {}
    group = {
        "GroupId": 7,
        "SuiteVersion": "V1",
        "GroupViewObjectTrait": [trait],
        "GameplayExternalData": {"TriggerMap": {"zone": trigger}},
    }
    asset = Asset(flexbuffers.Dumps({"Group": group}), "a", "b")
    source = Asset(b"parent", "a", "b")
    (suite,) = group_suites(asset.data, 7)
    args = ((1, 2),) if case == "argument_mapping" else ()
    parent = Graph(
        "root",
        {
            1: Action(1, "OnGroupReady", (), (Pin(11, "Out", 21),)),
            2: Action(
                2,
                "StartParallelGraph",
                (
                    Pin(21, "FlowIn"),
                    Pin(22, "StoryTrigger", value="zone"),
                    Pin(23, "StoryTriggerList", value=["different" if case == "list" else "zone"]),
                    Pin(24, "StoryOngoing", value=71),
                    Pin(25, "StartOngoing", value=70),
                ),
                (Pin(26, "FlowOut"),),
            ),
        },
        has_extensions=True,
        bindings={2: Binding("child", 21, 31, 26, 61, args)},
    )

    def getter(key, name):
        return Action(
            key, "GetVariableNode", (Pin(key * 10 + 1, "Name", value=name),), (Pin(key * 10 + 2, "Value"),)
        )

    child = Graph(
        "child",
        {
            3: Action(3, "ParallelGraphInput", (), (Pin(31, "FlowOut", 41),)),
            4: Action(
                4,
                "ShowOngoing",
                (Pin(41, "In"), Pin(42, "OngoingId", 102)),
                (Pin(43, "FlowOut", 61 if case == "no_listener" else 51),),
            ),
            5: Action(
                5,
                "StartTriggerListen",
                (
                    Pin(51, "In"),
                    Pin(52, "TriggerNameFlag", 112),
                    Pin(53, "TriggerNameKeyList", 122),
                ),
                (Pin(54, "Out", 61),),
            ),
            6: Action(6, "ParallelGraphOutput", (Pin(61, "FlowIn"),)),
            7: Action(
                7,
                "Group_OnTriggerEnter",
                (Pin(71, "TriggerNameFlag", 112),),
                (Pin(72, "Other" if case == "other" else "Out", 81),),
            ),
            8: Action(8, "ShowOngoing", (Pin(81, "In"), Pin(82, "OngoingId", 132)), (Pin(83, "OnFinish", 91),)),
            9: Action(
                9,
                "WriteGroupStateNode",
                (
                    Pin(91, "In"),
                    Pin(92, "Key", value="PowerOn" if case == "key" else "Quest_DefaultVar"),
                    Pin(93, "Value", value=1),
                ),
            ),
            10: getter(10, "StartOngoing"),
            11: getter(11, "StoryTrigger"),
            12: getter(12, "StoryTriggerList"),
            13: getter(13, "StoryOngoing"),
        },
        {"StartOngoing": 0, "StoryOngoing": 0, "StoryTrigger": None, "StoryTriggerList": None},
    )
    if case == "bypass":
        child.nodes[14] = Action(14, "OnGroupReady", (), (Pin(141, "Out", 91),))
    if case == "setter":
        child.nodes[14] = Action(14, "SetVariableNode", (Pin(141, "Name", value="StoryOngoing"),))
    if case == "wrong_pin":
        child.nodes[7] = replace(child.nodes[7], inputs=(Pin(71, "TriggerNameFlag", 122),))
    if case == "wrong_launch":
        parent.nodes[1] = replace(parent.nodes[1], kind="OnSuiteReady")
    if case == "wired":
        parent.nodes[2] = replace(parent.nodes[2], inputs=(*parent.nodes[2].inputs, Pin(27, "Arg", 11)))
    scripts = {} if case == "missing" else {"child": Asset(b"Quest_DefaultVar", "a", "c")}
    monkeypatch.setattr("zzz_story.playback.parallel.read_graph", lambda *args: child)
    return parallel_writer(DataAssets("r", "h", scripts=scripts), suite, parent, asset, source)


def test_parallel_startup_and_registered_callback_are_independent_events(monkeypatch):
    flow = parallel(monkeypatch)
    assert flow["id"] == "7:0:root:2:child"
    assert flow["setup"]["nodes"] == [3, 4, 5, 6] and flow["listener"] == 5
    assert [path_calls(flow, p) for p in flow["paths"]] == [["ongoing:70"], ["ongoing:71"]]
    assert Transitions.build([flow], set()).writes[7, 1] == [{"flow": flow["id"], "path": 1}]
    _check_flow(flow)
    for change in ({"listener": 4}, {"paths": flow["paths"][:1]}, {"city": {"id": 1}}, {"trigger_keys": []}):
        with pytest.raises(ValueError):
            _check_flow({**flow, **change})
    flow["parallel"]["caller"]["nodes"][1][2][-1][-1] = 99
    with pytest.raises(ValueError):
        _check_flow(flow)


@pytest.mark.parametrize(
    "case",
    [
        "missing",
        "argument_mapping",
        "wrong_launch",
        "overridden",
        "absent_init",
        "init",
        "no_listener",
        "bypass",
        "setter",
        "wrong_pin",
        "other",
        "key",
        "wired",
        "list",
        "no_collider",
    ],
)
def test_unknown_parallel_bindings_are_not_promoted(monkeypatch, case):
    assert parallel(monkeypatch, case) is None


def test_unbound_script_is_diagnostic_only_even_when_its_event_reaches_the_target(monkeypatch):
    graph = Graph(
        "GroupGraph_7_1",
        {
            1: Action(1, "Group_OnTriggerEnter", (), (Pin(11, "Out", 21),)),
            2: Action(2, "SwitchToSuite", (Pin(21, "In"), Pin(22, "SuiteIndex", value=2))),
        },
    )
    monkeypatch.setattr("zzz_story.playback.condition_sources.read_graph", lambda *args: graph)
    scripts = {key: Asset(b"", "a", "b") for key in (graph.name, "GroupGraph_71_1", "GroupGraph_7_notes")}
    term = {"id": 81, "group": 7, "suite": 2, "incoming": []}
    index = SimpleNamespace(flows={}, steps={1: {"completion": {"terms": [term]}}}, diagnostics={})
    sources = condition_sources(index, DataAssets("r", "h", scripts=scripts))
    index.diagnostics["condition_sources"] = sources
    check_condition_sources(index)
    assert _condition_gap_reason(index, term) == "unbound_group_script"
    (candidate,) = _condition_gap_evidence(index, term)["group_observation"]["unbound"]
    assert candidate["local_switches"][0]["target"] == 2
    assert not index.flows and not term["incoming"]
    sources["7"]["unbound"][0]["suite"] = 1
    with pytest.raises(ValueError):
        check_condition_sources(index)


def test_scene_markers_are_not_required_to_match_group_list_and_zero_is_not_a_member():
    row = SimpleNamespace(text=lambda _: "17:0|23:401", numbers=lambda _: (18, 23))
    assert scene_binding(row) == {"groups": [18, 23], "markers": [[17, 0], [23, 401]]}
    row.text = lambda _: "23:401|?"
    assert scene_binding(row)["markers"] == []
