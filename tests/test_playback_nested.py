from zzz_story.playback.flow import trace_graph
from zzz_story.playback.relations import Transitions, path_calls
from zzz_story.playback.script import Action, Binding, Graph, Pin
from zzz_story.playback.subgraphs import _resolve
from zzz_story.sources.gameplay import Suite

SCOPE = Suite(10, 20, "parent", (), ())
REF = Binding("child", 31, 1, 33, 9, ())


def child(*, branch_argument: str = "ChatID") -> Graph:
    return Graph(
        "child",
        {
            1: Action(1, "SubGraphInputNode", (), (Pin(1, "FlowOut", 11),)),
            2: Action(2, "IfNode", (Pin(11, "FlowIn"),), (Pin(12, "OnTrue", 21), Pin(13, "OnFalse", 41))),
            3: Action(3, "GetVariableNode", (Pin(14, "Name", value="ChatID"),), (Pin(15, "Value"),)),
            4: Action(4, "GetVariableNode", (Pin(16, "Name", value=branch_argument),), (Pin(17, "Value"),)),
            5: Action(5, "StartChatNew", (Pin(21, "In"), Pin(22, "ChatId", 15)), (Pin(23, "OnFinish", 9),)),
            6: Action(6, "StartChatNew", (Pin(41, "In"), Pin(42, "ChatId", 17)), (Pin(43, "OnUIClose", 9),)),
            7: Action(7, "SubGraphOutputNode", (Pin(9, "FlowIn"),)),
        },
        {"ChatID": None, "Other": None},
    )


def test_nested_call_agreement_required_on_all_returning_branches():
    node = Action(
        3,
        "SubGraphNode",
        (Pin(31, "In"), Pin(32, "ChatID", value=90), Pin(34, "Other", value=80)),
        (Pin(33, "FlowOut", 71),),
    )
    resolved = _resolve(child(), REF, node, SCOPE)
    assert resolved["calls"] == ["perform:90"]
    assert _resolve(child(branch_argument="Other"), REF, node, SCOPE) is None
    other_exit = Binding("child", 31, 1, 33, 999, ())
    assert _resolve(child(), other_exit, node, SCOPE) is None
    graph = Graph(
        "parent",
        {
            1: Action(1, "OnSuiteReady", (), (Pin(11, "Out", 31),)),
            3: node,
            7: Action(7, "ReloadSuite", (Pin(71, "FlowIn"), Pin(72, "SuiteIndex", value=5))),
        },
    )
    flow = trace_graph(graph, SCOPE, {3: resolved})
    (first,) = flow["paths"]
    assert path_calls(flow, first) == ["perform:90"]
    assert first["opaque"] == [3]
    assert Transitions.build([flow], {(10, 5)}).incoming[10, 5]


def test_parallel_target_requires_reachable_variable_read_and_switch():
    caller = Action(
        3, "StartParallelGraph", (Pin(31, "FlowIn"), Pin(32, "SwitchSuite", value=9)), (Pin(33, "FlowOut"),)
    )
    graph = Graph(
        "child",
        {
            1: Action(1, "ParallelGraphInput", (), (Pin(1, "FlowOut", 61),)),
            2: Action(2, "GetVariableNode", (Pin(10, "Name", value="SwitchSuite"),), (Pin(11, "Value"),)),
            3: Action(3, "SwitchToSuite", (Pin(61, "In"), Pin(62, "SuiteIndex", 11))),
            4: Action(4, "ParallelGraphOutput", (Pin(9, "In"),)),
        },
        {"SwitchSuite": 1},
    )
    hit = _resolve(graph, REF, caller, SCOPE)
    assert hit["parallel_target"] == 9
    assert hit["witness"]["nodes"] == [1, 3]
    graph.nodes[1] = Action(1, "ParallelGraphInput", (), (Pin(1, "FlowOut", 9),))
    assert _resolve(graph, REF, caller, SCOPE) is None
