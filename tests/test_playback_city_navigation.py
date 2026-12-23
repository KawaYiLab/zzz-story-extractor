from copy import deepcopy

import pytest

from zzz_story.playback.city_cue_view import cue_text
from zzz_story.playback.city_navigation import annotate_city
from zzz_story.playback.city_timeline import city_cues
from zzz_story.playback.flow import trace_graph
from zzz_story.playback.plan import Event
from zzz_story.playback.relations import flow_id
from zzz_story.playback.script import Action, Binding, Graph, Pin
from zzz_story.playback.subgraphs import _resolve
from zzz_story.playback.verification import _check_flow
from zzz_story.sources.gameplay import Suite
from zzz_story.sources.playback_tables import GameplayTables

SCOPE = Suite(0, 0, "test", (), ())


def city(graph, *, child=None, registry=True):
    nested = {}
    children = {}
    if child:
        caller = graph.nodes[2]
        arg = graph.bindings[2]
        call = _resolve(child, arg, caller, SCOPE)
        assert call
        nested[2] = {**call, "pins": [arg.input_pin, arg.entry, arg.output_pin, arg.leave], "script": child.name}
        children[child.name] = child
    flow = trace_graph(graph, SCOPE, nested)
    tables = GameplayTables()
    if registry:
        tables.ongoing[72] = True
        tables.perform[45] = True
    annotate_city(flow, graph, children, tables)
    flow.update(city={"id": 3, "quests": [10]}, declared_suites=[], floors=[], member_bindings=[])
    flow["id"] = flow_id(flow)
    _check_flow(flow)
    return flow


def local_graph():
    return Graph(
        "test",
        {
            1: Action(1, "OnStartNode", (), (Pin(1, "FlowOut", 20),)),
            2: Action(2, "ShowOngoing", (Pin(20, "FlowIn"), Pin(21, "OngoingId", 31)), (Pin(22, "OnFinish", 40),)),
            3: Action(3, "GetVariableNode", (Pin(30, "Name", value="intro"),), (Pin(31, "Value"),)),
            4: Action(4, "ShowOngoing", (Pin(40, "FlowIn"), Pin(41, "OngoingId", value=77))),
        },
        {"intro": 72},
    )


def test_bound_local_is_rechecked_and_callback_bypass_cancels_order():
    graph = local_graph()
    flow = city(graph)
    assert city_cues(flow)[4]["after"] == {"node": 2, "port": "OnFinish", "calls": ["ongoing:72"]}
    assert Event("city", flow, flow["paths"][0], 0).calls == ["ongoing:72", "ongoing:77"]
    changed = deepcopy(flow)
    changed["city_navigation"]["program"]["defaults"]["intro"] = 81
    with pytest.raises(ValueError, match="主城触发"):
        _check_flow(changed)
    changed = deepcopy(flow)
    changed["city"]["quests"].append(11)
    with pytest.raises(ValueError, match="主城触发"):
        _check_flow(changed)
    graph.nodes[5] = Action(5, "OnEventCallBack", (), (Pin(51, "FlowOut", 40),))
    assert "after" not in city_cues(city(graph))[4]


def staged_graph():
    return Graph(
        "test",
        {
            1: Action(1, "OnStartNode", (), (Pin(11, "FlowOut", 20),)),
            2: Action(
                2,
                "CreateMainCityNpc",
                (Pin(20, "FlowIn"), Pin(21, "NpcTag", value=42)),
                (Pin(22, "OnEntityReady", 30),),
            ),
            3: Action(3, "ChangeToFocusAroundCamera", (Pin(30, "FlowIn"),), (Pin(31, "FlowOut", 40),)),
            4: Action(
                4, "ShowOngoing", (Pin(40, "FlowIn"), Pin(41, "OngoingId", value=72)), (Pin(42, "OnFinish", 50),)
            ),
            5: Action(5, "ResumeCamera", (Pin(50, "FlowIn"),), (Pin(51, "FlowOut", 60),)),
            6: Action(
                6,
                "WaitNode",
                (Pin(60, "FlowIn"), Pin(61, "Time", value=2.0), Pin(62, "Reset")),
                (Pin(63, "OnFinish", 70),),
            ),
            7: Action(7, "ShowOngoing", (Pin(70, "FlowIn"), Pin(71, "OngoingId", value=73))),
        },
        {},
    )


def test_staging_is_local_to_the_interval_between_calls():
    cues = city_cues(city(staged_graph()))
    assert cues[4]["staging"] == [
        dict(node=2, kind="CreateMainCityNpc", port="OnEntityReady", npc=42),
        dict(node=3, kind="ChangeToFocusAroundCamera", port="FlowOut"),
    ]
    assert cues[7]["staging"] == [
        dict(node=5, kind="ResumeCamera", port="FlowOut"),
        dict(node=6, kind="WaitNode", port="OnFinish", seconds=2.0),
    ]
    assert cues[7]["after"]["node"] == 4
    assert cue_text(cues[7]) == ["先等前一段对白结束", "恢复镜头，再等待 2 秒"]
    assert "2.CreateMainCityNpc.OnEntityReady" in " ".join(cue_text(cues[4], True))
    assert "OnEntityReady" not in " ".join(cue_text(cues[4]))


@pytest.mark.parametrize("change", ["bypass", "cancel", "instant", "linked", "extension", "nan", "negative"])
def test_do_not_require_a_skippable_or_unverified_delay(change):
    g = staged_graph()
    if change == "bypass":
        g.nodes[8] = Action(8, "OnEventCallBack", (), (Pin(81, "FlowOut", 70),))
    elif change == "cancel":
        g.nodes[8] = Action(8, "OnEventCallBack", (), (Pin(81, "FlowOut", 62),))
    elif change == "instant":
        g.nodes[6] = Action(6, "WaitNode", g.nodes[6].inputs, (Pin(63, "FlowOut", 70),))
    elif change == "extension":
        g.has_extensions = True
    else:
        value = {"linked": 2.0, "nan": float("nan"), "negative": -1.0}[change]
        if change == "linked":
            g.nodes[8] = Action(8, "GetVariableNode", (Pin(80, "Name", value="dynamic"),), (Pin(81, "Value"),))
        g.nodes[6] = Action(
            6,
            "WaitNode",
            (Pin(60, "FlowIn"), Pin(61, "Time", 81 if change == "linked" else 0, value)),
            g.nodes[6].outputs,
        )
    cue = city_cues(city(g))[7]
    assert not any(e["kind"] == "WaitNode" for e in cue.get("staging", ()))
    if change == "bypass":
        assert "staging" not in cue and "after" not in cue


@pytest.mark.parametrize("mode", ["set", "wired", "extension", "wrong_port", "unknown", "invalid"])
def test_do_not_guess_dynamic_or_unregistered_media(mode):
    graph = local_graph()
    if mode in ("set", "wired"):
        graph.nodes[7] = Action(7, "SetVariableNode", (Pin(70, "Name", 31 if mode == "wired" else 0, "intro"),))
    elif mode == "extension":
        graph.has_extensions = True
    elif mode == "wrong_port":
        graph.nodes[3] = Action(3, "GetVariableNode", graph.nodes[3].inputs, (Pin(31, "Other"),))
    elif mode == "invalid":
        graph.defaults["intro"] = True
    flow = city(graph, registry=mode != "unknown")
    assert "city_navigation" not in flow
    assert not next(n for n in flow["nodes"] if n["id"] == 2)["calls"]


def interaction_graph():
    params = {"line": 45, "tag": 12, "interact": 16, "start": 72}
    binding = Binding("child", 21, 1, 29, 90, ())
    parent = Graph(
        "test",
        {
            1: Action(1, "OnStartNode", (), (Pin(1, "FlowOut", 21),)),
            2: Action(
                2,
                "SubGraphNode",
                (Pin(21, "FlowIn"), *(Pin(22 + i, k, value=v) for i, (k, v) in enumerate(params.items()))),
                (Pin(29, "FlowOut"),),
            ),
        },
        {},
        True,
        {2: binding},
    )
    sub = Graph(
        "child",
        {
            1: Action(1, "SubGraphInputNode", (), (Pin(1, "FlowOut", 20),)),
            2: Action(
                2,
                "CreateMainCityNpc",
                (Pin(20, "FlowIn"), Pin(21, "NpcTag", 101)),
                (Pin(22, "OnEntityReady", 30),),
            ),
            3: Action(3, "SequenceNode", (Pin(30, "FlowIn"),), (Pin(31, "Then_0", 40), Pin(32, "Then_1", 70))),
            4: Action(4, "IfNode", (Pin(40, "FlowIn"), Pin(41, "Condition", 53)), (Pin(42, "OnTrue", 60),)),
            5: Action(
                5, "NotEqual_Int", (Pin(51, "Param1", 131), Pin(52, "Param2", value=0)), (Pin(53, "Result"),)
            ),
            6: Action(6, "ShowOngoing", (Pin(60, "FlowIn"), Pin(61, "OngoingId", 131))),
            7: Action(
                7,
                "AddInteract",
                (Pin(70, "FlowIn"), Pin(71, "Entity", 141), Pin(72, "InteractId", 111), Pin(73, "Remove")),
                (Pin(74, "OnInteract", 80),),
            ),
            8: Action(
                8,
                "PerformChat",
                (Pin(80, "FlowIn"), Pin(81, "NpcTag", 101), Pin(82, "PerformId", 121)),
                (Pin(83, "OnFinishChat", 90),),
            ),
            9: Action(9, "SubGraphOutputNode", (Pin(90, "FlowIn"),)),
            14: Action(14, "FindEntityByTag", (Pin(140, "NpcTag", 101),), (Pin(141, "Entity"),)),
        },
        dict.fromkeys(params),
    )
    for n, key in enumerate(("tag", "interact", "line", "start"), 10):
        sub.nodes[n] = Action(n, "GetVariableNode", (Pin(10 * n, "Name", value=key),), (Pin(10 * n + 1, "Value"),))
    return parent, sub


def test_subgraph_uses_the_bound_actor_and_preserves_independent_opening():
    graph, child = interaction_graph()
    flow = city(graph, child=child)
    event = Event("city", flow, flow["paths"][0], 0)
    assert event.calls == ["perform:45"]
    assert event.conditional_calls == ["ongoing:72"]
    proof = city_cues(flow)[2]["interaction"]
    assert proof["npc"] == 12 and proof["interact"] == 16
    assert proof["opening"]["path"]["nodes"] == [1, 2, 3, 4, 6]
    for field in ("npc", "interact", "register"):
        bad = deepcopy(flow)
        bad["nodes"][-1]["navigation"]["interaction"][field] += 1
        with pytest.raises(ValueError, match="主城触发"):
            _check_flow(bad)
    child.nodes[5] = Action(
        5, "NotEqual_Int", (Pin(51, "Param1", 131), Pin(52, "Param2", value=72)), (Pin(53, "Result"),)
    )
    assert "opening" not in city_cues(city(graph, child=child))[2]["interaction"]


@pytest.mark.parametrize("mistake", ["bypass", "other_npc", "remove", "different_callback"])
def test_subgraph_rejects_interaction_if_actor_or_control_pins_disagree(mistake):
    graph, child = interaction_graph()
    if mistake == "bypass":
        child.nodes[3] = Action(
            3, "SequenceNode", (Pin(30, "FlowIn"),), (*child.nodes[3].outputs, Pin(33, "Then_2", 80))
        )
    elif mistake == "other_npc":
        child.nodes[14] = Action(14, "FindEntityByTag", (Pin(140, "NpcTag", 111),), (Pin(141, "Entity"),))
    elif mistake == "remove":
        child.nodes[7] = Action(
            7, "AddInteract", (*child.nodes[7].inputs[:-1], Pin(73, "Remove", value=True)), child.nodes[7].outputs
        )
    else:
        child.nodes[7] = Action(7, "AddInteract", child.nodes[7].inputs, (Pin(74, "OnCancel", 80),))
    flow = city(graph, child=child)
    assert "city_navigation" not in flow
    assert city_cues(flow)[2]["calls"] == ["perform:45"]
