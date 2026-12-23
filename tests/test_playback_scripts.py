from dataclasses import replace

import msgpack
import pytest

from zzz_story.playback.flow import trace_graph
from zzz_story.playback.plan import Event
from zzz_story.playback.presentation import Passage, path_text, shared_endings
from zzz_story.playback.relations import Transitions, path_calls
from zzz_story.playback.script import Action, Graph, Pin, ScriptError, read_graph
from zzz_story.playback.targets import action_targets
from zzz_story.playback.verification import _check_flow
from zzz_story.sources.gameplay import Suite

STATE = Suite(42, 5, "g", (), ())


def _member_callbacks():
    def enable(n, member):
        return Action(
            n, "ActiveBackStageMember", (Pin(n * 10 + 1, "In"), Pin(n * 10 + 2, "ConfigIDList", value=[member]))
        )

    def entry(n, member):
        return Action(
            n,
            "OnEventCallBack",
            (Pin(n * 10 + 1, "EventName", value="InteractStart"), Pin(n * 10 + 2, "ConfigIDIn", value=member)),
            (Pin(n * 10 + 5, "FlowOut", 81),),
        )

    nodes = [
        Action(1, "OnSuiteReady", (), (Pin(15, "Out", 21),)),
        Action(2, "CharacterIsMale", (Pin(21, "FlowIn"),), (Pin(25, "FlowOut", 31), Pin(26, "IsMale"))),
        Action(
            3,
            "IfNode",
            (Pin(31, "FlowIn"), Pin(32, "Condition", 26)),
            (Pin(35, "OnTrue", 41), Pin(36, "OnFalse", 51)),
        ),
        enable(4, 301),
        enable(5, 302),
        entry(6, 301),
        entry(7, 302),
        Action(8, "StartGal", (Pin(81, "In"), Pin(82, "PerformId", value=77))),
        Action(9, "Group_OnTriggerEnter", (), (Pin(95, "Out", 81),)),
    ]
    return Graph("g", {n.id: n for n in nodes}), replace(STATE, backstage=(301, 302))


def test_separate_player_callbacks_use_ready_branch_but_share_unconditional_trigger():
    graph, state = _member_callbacks()
    flow = trace_graph(graph, state)
    flow.update(id="42:5:g", declared_suites=[5], member_bindings=[])
    assert [p["route"] for p in flow["paths"]] == ["M", "F", None]
    assert [path_calls(flow, p) for p in flow["paths"]] == [["perform:77"]] * 3
    assert "铃视角激活对象 302" in path_text(Event("completion", flow, flow["paths"][1], 1))
    _check_flow(flow)
    flow["member_activation"]["backstage"].remove(301)
    with pytest.raises(ValueError, match="交互对象激活"):
        _check_flow(flow)


def test_display_defers_only_an_identical_call_node_and_identical_exit_path():
    def part(entry, call, port):
        path = {
            "nodes": [entry, call, 90],
            "edges": [[entry * 100, "Out", call * 100, "In"], [port, "OnFinish", 91, "In"]],
        }
        return Passage([Event("completion", {"id": "x"}, path, 0)], [{"id": call, "calls": ["perform:7"]}])

    a = part(11, 50, 55)
    b = part(12, 50, 55)
    joined = shared_endings([a, b])
    assert joined[0].first_node == 50 and joined[0].last_passage == 1
    assert not shared_endings([a, part(12, 51, 55)])
    assert not shared_endings([a, part(12, 50, 56)])
    b.first.flow["id"] = "y"
    assert not shared_endings([a, b])


@pytest.mark.parametrize(
    "problem", ["wrong_group", "one_member", "not_hidden", "another_activation", "wrong_pin", "no_ready"]
)
def test_never_select_a_route_from_ambiguous_or_unrelated_member_ids(problem):
    graph, state = _member_callbacks()
    if problem == "wrong_group":
        callback = graph.nodes[6]
        graph.nodes[6] = replace(callback, inputs=(*callback.inputs, Pin(63, "GroupIDIn", value=101)))
    elif problem == "one_member":
        del graph.nodes[7]
    elif problem == "not_hidden":
        state = replace(state, backstage=(301,))
    elif problem == "another_activation":
        graph.nodes[10] = Action(10, "ActiveBackStageMember", (Pin(103, "ConfigIDList", value=[302]),))
    elif problem == "wrong_pin":
        graph.nodes[2] = replace(graph.nodes[2], outputs=(Pin(25, "FlowOut", 31), Pin(26, "Other")))
    else:
        graph.nodes[1] = replace(graph.nodes[1], kind="OnQuestPhaseChange")
    flow = trace_graph(graph, state)
    assert "member_activation" not in flow and not any(p["route"] for p in flow["paths"])


def pack(*items):
    """A tuple is a record list header and flattened payload, not a MessagePack array of fields."""
    p = msgpack.Packer()

    def one(item):
        if isinstance(item, tuple):
            return p.pack_array_header(item[0]) + b"".join(map(one, item[1:]))
        return p.pack(item)

    return b"".join(map(one, items))


@pytest.mark.parametrize("name", ["EShowHideMainCityUIMode", "ECreateMainCityNpcType"])
def test_old_city_enum_is_the_same_literal_with_an_empty_detail(name):
    def graph(kind, detail, value):
        pins = (1, 55, "Mode", None, 0, False, kind, detail, value)
        return read_graph(pack("g", 0, (1, "Action", 3, pins, None, None, None), None, None, None, None, 0), "g")

    assert graph(name, "", 2) == graph("Enum", name, 2)
    for fields in [(name, "other", 2), ("EUnknown", "", 2), (name, "", True)]:
        with pytest.raises(ScriptError):
            graph(*fields)


def test_read_graph_uses_explicit_pins_and_follows_callbacks():
    raw = pack(
        "g",
        0,
        (
            3,
            "SwitchToSuite",
            3,
            (2, 501, "FlowIn", None, 0, False, None, 99, "SuiteIndex", None, 0, False, "Int32", "", 6),
            None,
            None,
            None,
            "OnEventCallBack",
            9,
            None,
            (1, 4, "FlowOut", None, 44, False),
            None,
            None,
            "StartGal",
            10,
            (
                2,
                44,
                "FlowIn",
                None,
                0,
                False,
                None,
                55,
                "PerformList",
                None,
                0,
                False,
                "List",
                "Int32",
                (3, 29, 27, 29),
            ),
            (1, 45, "OnStartFadeOut", None, 501, False),
            None,
            None,
        ),
        None,
        None,
        None,
        None,
        0,
    )
    graph = read_graph(raw, "g")
    flow = trace_graph(graph, STATE)
    assert len(flow["paths"]) == 1
    path = flow["paths"][0]
    assert path["nodes"] == [9, 10, 3]
    assert path["edges"] == [[4, "FlowOut", 44, "FlowIn"], [45, "OnStartFadeOut", 501, "FlowIn"]]
    assert path_calls(flow, path) == ["perform:29", "perform:27", "perform:29"]
    assert Transitions.build([flow], {(42, 6)}).incoming[42, 6] == [{"flow": "42:5:g", "path": 0}]
    assert not Transitions.build([flow], {(43, 6)}).incoming
    for corrupted in (b"", raw[:12], raw[:-1], raw.replace(b"Int32", b"Dummy")):
        with pytest.raises(ScriptError):
            read_graph(corrupted, "g")
    with pytest.raises(ScriptError, match="different names"):
        read_graph(raw, "other")


def test_static_parameters_must_be_bound_unchanged_and_explicit():
    load = Action(2, "GetVariableNode", (Pin(21, "Name", value="NextSuite"),), (Pin(25, "Value"),))
    event = Action(1, "OnSuiteReady", (), (Pin(15, "Out", 31),))
    switch = Action(3, "SwitchToSuite", (Pin(31, "In"), Pin(32, "SuiteIndex", 25, 999)))
    graph = Graph("g", {1: event, 2: load, 3: switch}, {"NextSuite": 7})
    bound = Suite(42, 5, "g", (), (), (("NextSuite", 6),))
    assert trace_graph(graph, STATE)["nodes"][-1]["unresolved"] == "dynamic_suite"
    assert trace_graph(graph, bound)["nodes"][-1]["to_suite"] == 6
    graph.nodes[4] = Action(4, "SetVariableNode", (Pin(41, "Name", value="NextSuite"),))
    assert trace_graph(graph, bound)["nodes"][-1]["unresolved"] == "dynamic_suite"


@pytest.mark.parametrize("case", ["typed", "duplicate", "wrong_owner", "bool", "flags"])
def test_only_unique_typed_quest_editor_integers_are_candidates(case):
    record = ["NextSuite", 1, "QuestEditor", "Int32", "", "Int32", "", 6]
    if case == "flags":
        record[1] = 2
    if case == "wrong_owner":
        record[2] = None
    if case == "bool":
        record[5:] = ["Bool", "", True]
    records = (2, *record, *record) if case == "duplicate" else (1, *record)
    graph = read_graph(pack("g", 0, None, records, None, None, None, 0), "g")
    assert graph.editor_ints == ({"NextSuite"} if case == "typed" else set())


@pytest.mark.parametrize(("port", "target", "count"), [
    ("Success", 6, 1), ("FlowOut", 6, 1), ("Fail", 6, 2), ("FlowOut", 7, 1), ("Reset", 7, 0),
])
def test_set_suite_keeps_its_own_endpoint_and_does_not_require_a_later_repeat(port, target, count):
    graph = Graph("g", {
        1: Action(1, "OnSuiteReady", (), (Pin(11, "Out", 21),)),
        2: Action(2, "SetSuiteIndex", (Pin(21, "In"), Pin(22, "SuiteIndex", value=6)), (Pin(23, port, 31),)),
        3: Action(3, "StartGal", (Pin(31, "FlowIn"), Pin(32, "PerformId", value=7)), (Pin(33, "OnFinish", 41),)),
        4: Action(4, "SwitchToSuite", (Pin(41, "In"), Pin(42, "SuiteIndex", value=target))),
    })
    flow = trace_graph(graph, STATE)
    flow.update(id="42:5:g", declared_suites=[5, 6, 7], member_bindings=[])
    transitions = Transitions.build([flow], {(42, 6), (42, 7)})
    assert len(transitions.incoming[42, target]) == count
    assert flow["paths"][transitions.incoming[42, 6][0]["path"]]["nodes"] == [1, 2]
    if port != "Reset":
        assert path_calls(flow, flow["paths"][-1]) == ["perform:7"]
    _check_flow(flow)


def test_only_flow_pins_followed_cycles_bounded_and_unrelated_roots_kept_apart():
    graph = Graph(
        "g",
        {
            1: Action(1, "OnSuiteReady", (), (Pin(101, "Out", 202),)),
            2: Action(
                2, "StartOngoing", (Pin(202, "In"), Pin(203, "OngoingGroupID", value=13)), (Pin(251, "Out", 202),)
            ),
            3: Action(3, "OnEventCallBack", (), (Pin(301, "Out", 401), Pin(302, "Data", 502))),
            4: Action(4, "SwitchToSuite", (Pin(401, "FlowIn"), Pin(402, "SuiteIndex", value=6))),
            5: Action(5, "StartGal", (Pin(501, "FlowIn"), Pin(502, "Reset"), Pin(503, "PerformId", value=15))),
        },
    )
    flow = trace_graph(graph, STATE)
    assert flow["cycles"] == 1 and not flow["truncated"]
    assert flow["uninterpreted_inputs"] == 1
    assert [p["nodes"] for p in flow["paths"]] == [[3, 4]]
    assert {n["id"]: n["reason"] for n in flow["unplaced"]} == {2: "cycle_or_limit", 5: "no_event_path"}
    graph.nodes[5] = Action(5, "StartGal", (Pin(202, "FlowIn"),))
    with pytest.raises(ScriptError, match="duplicate input"):
        trace_graph(graph, STATE)


def test_variable_write_is_its_own_endpoint_and_success_continuation_is_later():
    graph = Graph(
        "g",
        {
            1: Action(1, "OnQuestPhaseChange", (Pin(10, "QuestID", value=89),), (Pin(11, "Out", 21),)),
            2: Action(
                2,
                "WriteGroupStateNode",
                (Pin(21, "In"), Pin(22, "Key", value="Quest_DefaultVar"), Pin(23, "Value", value=2)),
                (Pin(24, "Success", 31),),
            ),
            3: Action(3, "StartGal", (Pin(31, "FlowIn"), Pin(32, "PerformId", value=42))),
        },
    )
    flow = trace_graph(graph, STATE)
    edges = Transitions.build([flow], set())
    assert len(edges.phases[89]) == 2
    assert len(edges.writes[42, 2]) == 1
    assert not path_calls(flow, flow["paths"][edges.writes[42, 2][0]["path"]])
    assert path_calls(flow, flow["paths"][1]) == ["perform:42"]


@pytest.mark.parametrize(
    ("pins", "reason"),
    [
        ((Pin(1, "PerformId", value=0),), "no_static_id"),
        ((Pin(1, "PerformId", value=True),), "invalid_id"),
        ((Pin(1, "PerformList", value=[5, 0]),), "invalid_list"),
        ((Pin(1, "PerformId", 34, 56),), "dynamic_input"),
        ((Pin(1, "PerformId", value=5), Pin(2, "PerformList", value=[5, 6])), "conflicting_ids"),
    ],
)
def test_no_guessing_from_defaults_proximity_or_conflicting_lists(pins, reason):
    assert action_targets(Action(3, "StartGal", pins)) == ([], reason)


def test_bubble_group_preserves_duplicate_actions():
    node = Action(7, "PlayBubbleGroup", (Pin(1, "BubbleGroupList", value=[{"id": 9}, {"id": 9}]),))
    assert action_targets(node) == (["perform:9", "perform:9"], None)


def test_gender_filter_requires_the_real_boolean_wire_not_a_suffix():
    graph = Graph(
        "g",
        {
            1: Action(1, "OnSuiteReady", (), (Pin(11, "Out", 21),)),
            2: Action(2, "CharacterIsMale", (Pin(21, "In"),), (Pin(22, "FlowOut", 31), Pin(44, "IsMale"))),
            3: Action(
                3,
                "IfNode",
                (Pin(31, "FlowIn"), Pin(32, "Condition", 44)),
                (Pin(33, "OnTrue", 41), Pin(34, "OnFalse", 51)),
            ),
            4: Action(
                4, "PlayParallelTimeLine", (Pin(41, "FlowIn"), Pin(42, "TimelineDataKey", value="TL_C33_13B"))
            ),
            5: Action(
                5, "PlayParallelTimeLine", (Pin(51, "FlowIn"), Pin(52, "TimelineDataKey", value="TL_C33_13G"))
            ),
        },
    )
    flow = trace_graph(graph, STATE)
    assert [(p["route"], path_calls(flow, p)) for p in flow["paths"]] == [
        ("M", ["timeline:TL_C33_13B"]),
        ("F", ["timeline:TL_C33_13G"]),
    ]
    graph.nodes[2] = Action(2, "OtherPredicate", (Pin(21, "In"),), (Pin(22, "FlowOut", 31), Pin(44, "IsMale")))
    assert all(p["route"] is None for p in trace_graph(graph, STATE)["paths"])
