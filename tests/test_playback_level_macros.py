"""The same input GUID may drive a shop, interactive NPC, or follow-up scene."""

import struct
from copy import deepcopy

import pytest

from zzz_story.playback.legacy_order import ordered_subset
from zzz_story.playback.level_macros import macro_call, macro_cues
from zzz_story.playback.levels import trace_level
from zzz_story.sources.level_flows import project
from zzz_story.sources.level_macros import (
    _program,
    bind_macros,
    references,
    template_sources,
    verify_templates,
)

CAB = "CAB-" + "9" * 32
REF = (CAB, -15)
FLOW = "FlowCanvas.BinderConnection"
INT = FLOW + "`1[[System.Int32, mscorlib]]"


def node(n, kind, **attrs):
    return {"$id": str(n), "$type": kind, **attrs}


def edge(a, src, b, dst, kind=FLOW):
    return {
        "_sourceNode": {"$ref": str(a)},
        "_targetNode": {"$ref": str(b)},
        "_sourcePortName": src,
        "_targetPortName": dst,
        "$type": kind,
    }


def template():
    return {
        "type": "FlowCanvas.Macros.Macro",
        "derivedData": {
            "inputDefinitions": [
                {"_ID": "enter", "_name": "In", "_type": "FlowCanvas.Flow"},
                {"_ID": "id", "_name": "Perform ID", "_type": "System.Int32"},
            ],
            "outputDefinitions": [
                {"_ID": "done", "_name": "ChatEnd", "_type": "FlowCanvas.Flow"},
                {"_ID": "early", "_name": "ChatStart", "_type": "FlowCanvas.Flow"},
            ],
        },
        "nodes": [
            node(0, "FlowCanvas.Macros.MacroInputNode"),
            node(1, "MoleMole.FlowCanvas.Nodes.LDAddInteract"),
            node(2, "MoleMole.FlowCanvas.Nodes.LD_InLevelChat"),
            node(3, "FlowCanvas.Macros.MacroOutputNode"),
        ],
        "connections": [
            edge(0, "enter", 1, "In"),
            edge(1, "OnInteract", 2, "In"),
            edge(0, "id", 2, "overriddenChatID", INT),
            edge(2, "onChatUIClosed", 3, "done"),
            edge(2, "out", 3, "early"),
        ],
    }


def compiled():
    program = _program(template(), "MC_NPCQuest_NPCChat")
    program["source"] = {"object": -15, "cab": CAB, "block": "Blocks/77.blk", "sha256": "f" * 64}
    return program


def outer():
    return {
        "nodes": [
            node(0, "FlowCanvas.Nodes.CustomEvent", eventName={"_value": "LevelEnter"}),
            node(
                1,
                "FlowCanvas.Macros.MacroNodeWrapper",
                _macro=3,
                _inputPortValues={"id": {"$content": 421, "$type": "System.Int32"}},
            ),
            node(2, "MoleMole.FlowCanvas.Nodes.LD_InLevelChat", ChatID=301),
            node(3, "MoleMole.FlowCanvas.Nodes.LD_InLevelChat", ChatID=302),
        ],
        "connections": [edge(0, "Received", 1, "enter"), edge(1, "done", 2, "In"), edge(1, "early", 3, "In")],
    }


def link(doc, program=None, pointers=None):
    graph = project(doc)
    bind_macros(graph, doc, {3: REF} if pointers is None else pointers, {REF: program or compiled()})
    return graph


def run(graph):
    return trace_level([{"area": 0, "graph": graph}], [])["stages"][0]


def test_refs_use_file_and_object_not_just_an_array_index():
    data = (
        bytes(20)
        + struct.pack("<I", 4)
        + b"".join(struct.pack("<iq", a, b) for a, b in [(0, 1), (1, -15), (2, 44), (1, 0)])
        + bytes(20)
    )
    ext = [f"archive:/{CAB}/{CAB}"]
    assert references(data, 0, ext) == {1: REF}
    for payload in (data[:-1], data + bytes(1), data[:4] + b"x" + data[5:]):
        assert not references(payload, 0, ext)
    assert not references(data, 0, [f"archive:/{CAB}/other"])
    assert not macro_cues(link(outer(), pointers={3: (CAB, 15)}))


def test_actual_interaction_and_completed_output_are_distinct():
    graph = link(outer())
    stage = run(graph)
    cue = stage["interactions"][0]
    assert cue["path"] == [0, 1] and cue["ids"] == [421]
    assert cue["macro"]["witnesses"][0]["interact"] == [1]
    assert cue["macro"]["completed"] == {"done": "ChatEnd"}
    assert next(c for c in stage["calls"] if c["node"] == 2)["after"] == [1]
    assert "after" not in next(c for c in stage["calls"] if c["node"] == 3)
    source = {"macros": deepcopy(template_sources(graph))}
    verify_templates(graph, source)
    source["macros"]["3"]["object"] = 42
    with pytest.raises(ValueError, match="资源"):
        verify_templates(graph, source)


def test_finish_evidence_is_removed_when_another_path_bypasses_it():
    doc = template()
    doc["connections"].append(edge(1, "Out", 3, "done"))
    graph = link(outer(), _program(doc, "MC_NPCQuest_NPCChat"))
    assert not run(graph)["interactions"][0]["macro"]["completed"]
    doc = outer()
    doc["connections"].append(edge(0, "Received", 2, "In"))
    assert not next(c for c in run(link(doc))["calls"] if c["node"] == 2).get("after")


def test_interaction_needs_enabled_wire_typed_argument_and_no_bypass():
    for change in ("disabled", "wire", "wrong_port", "invalid_scalar", "dynamic", "bypass"):
        doc = template()
        parent = outer()
        if change == "disabled":
            doc["connections"][1]["_isDisabled"] = True
        elif change == "wire":
            doc["connections"][2]["_targetPortName"] = "Other"
            assert _program(doc, "MC_NPCQuest_NPCChat") is None
            continue
        elif change == "wrong_port":
            parent["connections"][0]["_targetPortName"] = "Other"
        elif change == "invalid_scalar":
            parent["nodes"][1]["_inputPortValues"]["id"]["$content"] = True
        elif change == "dynamic":
            parent["connections"].append(edge(0, "Value", 1, "id", INT))
        else:
            doc["connections"].append(edge(0, "enter", 2, "In"))
        assert not macro_cues(link(parent, _program(doc, "MC_NPCQuest_NPCChat")))


def test_scene_object_needs_play_flag_and_a_dominating_variable_write():
    p = compiled()
    p.update(
        name="MC_InteractEmptySceneMonster",
        switches=[{"node": 6, "name": "PlayPerform", "port": "enabled", "via": []}],
    )
    p["edges"] = [[0, "enter", 4], [4, "Out", 1], [1, "OnInteract", 6], [6, "True", 2], [2, "onChatUIClosed", 3]]
    p["targets"][0]["via"] = [4, 5]
    b = {"ref": 1, "port": "id", "value": 12, "flags": {}}
    assert not macro_call(p, b)
    b["flags"]["enabled"] = False
    assert not macro_call(p, b)
    b["flags"]["enabled"] = True
    assert macro_call(p, b)["witnesses"][0]["via"] == [4, 5]
    p["edges"].append([0, "enter", 1])
    assert not macro_call(p, b)


def test_game_success_uses_correct_finish_data_and_no_bypass():
    graph = {
        "nodes": [
            {"id": 0, "kind": "CustomEvent", "event": "LevelEnter"},
            {"id": 1, "kind": "LDShowUIHollowMiniGame", "inputs": {"ChessboardID": 17}},
            {"id": 2, "kind": "SwitchBool", "inputs": {"Condition": {"game_success": 1}}},
            {"id": 3, "kind": "LD_InLevelChat", "inputs": {"ChatID": 6}},
        ],
        "constants": {},
        "edges": [[0, "Received", 1, "In"], [1, "OnFinish", 2, "In"], [2, "True", 3, "In"]],
    }
    assert run(graph)["calls"][0]["triggers"][0]["success"] is True
    graph["edges"][-1][1] = "False"
    assert run(graph)["calls"][0]["triggers"][0]["success"] is False
    graph["edges"].append([0, "Received", 2, "In"])
    assert not run(graph)["calls"][0].get("triggers")


def _parallel_waits():
    nodes = [
        {"id": 0, "kind": "CustomEvent", "event": "LevelEnter"},
        {"id": 1, "kind": "Split"},
        {"id": 2, "kind": "MergeBoth"},
        {"id": 3, "kind": "LD_InLevelChat", "inputs": {"ChatID": 30}},
    ]
    edges = [[0, "Received", 1, "In"], [2, "Out", 3, "In"]]
    for j in (10, 20):
        var = {"name": f"clue_{j}", "variable": f"uid-{j}"}
        nodes.extend(
            [
                {"id": j, "kind": "LD_InLevelChat", "inputs": {"ChatID": j}},
                {"id": j + 1, "kind": "SetBool", "inputs": {"Value": True}, **var},
                {"id": j + 2, "kind": "GetBool", **var},
                {"id": j + 3, "kind": "WaitUntil", "inputs": {"Condition": {"bool_get": j + 2}}},
            ]
        )
        edges.extend(
            [
                [1, str(j), j, "In"],
                [j, "onChatUIClosed", j + 1, "In"],
                [1, str(j + 1), j + 3, "In"],
                [j + 3, "Done", 2, str(j // 10 - 1)],
            ]
        )
    return {"nodes": nodes, "edges": edges, "constants": {}}


def test_waits_identify_independent_callbacks_without_ordering_their_branches():
    stage = run(_parallel_waits())
    joined = next(c for c in stage["calls"] if c["node"] == 3)
    assert {e["after"]["node"] for e in joined["waits"][0]["inputs"]} == {10, 20}
    assert not joined.get("after") and not stage["ordered"]
    assert not any(c.get("before") for c in stage["calls"])


@pytest.mark.parametrize("case", ["extra_write", "pre_set", "early", "bypass", "wrong_flag", "same_slot"])
def test_merge_cannot_claim_a_missing_or_ambiguous_wait(case):
    graph = _parallel_waits()
    if case == "extra_write":
        graph["nodes"].append({**graph["nodes"][5], "id": 44})
    elif case == "pre_set":
        graph["nodes"][5]["initial"] = True
    elif case == "early":
        graph["edges"][3][1] = "out"
    elif case == "bypass":
        graph["edges"].append([0, "Received", 3, "In"])
    elif case == "wrong_flag":
        graph["nodes"][6]["variable"] = "unbound"
    else:
        graph["edges"][-1][-1] = "0"
    assert all("waits" not in c for c in run(graph)["calls"])


def test_silent_collection_and_dialogue_join_before_the_generator():
    graph = _parallel_waits()
    graph["nodes"][2]["slots"] = 2
    graph["nodes"][4] = {"id": 10, "kind": "LDAddInteract"}
    graph["edges"][3][1] = "OnInteract"
    graph["nodes"] += [{"id": 40, "kind": "LDAddInteract"}, {"id": 41, "kind": "LD_Wait"}]
    graph["edges"][6][2] = 40
    graph["edges"][7][2] = 41
    graph["edges"] += [[40, "OnInteract", 20, "In"], [41, "Done", 21, "In"]]
    stage = run(graph)
    calls = stage["calls"]
    assert [c["node"] for c in ordered_subset(stage, calls)] == [20, 3]
    assert [v["interact"] for v in calls[0]["waits"][0]["inputs"]] == [10, 40]
    assert not calls[1].get("before")
    for edit in ("slots", "skip", "early", "missing"):
        copy = deepcopy(graph)
        if edit == "slots":
            copy["nodes"][2]["slots"] = 3
        elif edit == "skip":
            copy["edges"].append([0, "Received", 21, "In"])
        elif edit == "early":
            copy["edges"][-1][1] = "Out"
        else:
            copy["edges"][7][1] = "out"
        stage = run(copy)
        assert not any(c.get("waits") for c in stage["calls"])
        assert ordered_subset(stage, stage["calls"]) is None


def test_game_requires_the_typed_dialogue_result_and_the_same_interaction_on_retry():
    ld = "MoleMole.FlowCanvas.Nodes."
    pair = "System.Collections.Generic.Dictionary`2[[System.String, mscorlib],[System.Int32, mscorlib]]"
    lookup = {"_baseInfo": pair + "|TryGetValue|System.Boolean", "_paramsInfo": "System.String|System.Int32&"}
    doc = {
        "nodes": [
            node(0, "FlowCanvas.Nodes.CustomEvent", eventName={"_value": "LevelEnter"}),
            node(1, ld + "LDAddInteract"), node(2, ld + "LD_InLevelChat", ChatID=41),
            node(3, "FlowCanvas.Nodes.ReflectedMethodNodeWrapper", _method=lookup,
                 _inputPortValues={"key": {"$type": "System.String", "$content": "IsAccept"}}),
            node(4, "FlowCanvas.Nodes.SwitchInt"),
            node(5, ld + "LDShowUIHollowMiniGame",
                 _inputPortValues={"ChessboardID": {"$type": "System.Int32", "$content": 70}}),
            node(6, "FlowCanvas.Nodes.SwitchBool"), node(7, ld + "LD_InLevelChat", ChatID=42),
        ],
        "connections": [
            edge(0, "Received", 1, "In"), edge(1, "OnInteract", 2, "In"),
            edge(2, "UIOutputData", 3, "Dictionary (String, Integer)", FLOW + "`1[[" + pair + ", mscorlib]]"),
            edge(3, "value", 4, "Index", INT), edge(2, "onChatUIClosed", 4, "In"),
            edge(4, "0", 1, "In"), edge(4, "1", 5, "In"), edge(5, "OnFinish", 6, "In"),
            edge(5, "IsPlayerSucceeded", 6, "Condition", FLOW + "`1[[System.Boolean, mscorlib]]"),
            edge(6, "False", 1, "In"), edge(6, "True", 7, "In"),
        ],
    }
    def checked(src):
        return next(v for v in run(project(src))["calls"] if v["node"] == 2).get("choice")

    test = checked(doc)
    assert test["game"] == 70 and test["failure_retry"] == test["retry"] == [1]
    assert test["on_success"] == {"media": "perform:42", "node": 7}
    for extra in [edge(0, "Received", 5, "In"), edge(0, "Received", 4, "In"),
                  edge(0, "Value", 3, "key", INT), edge(7, "Value", 4, "Index", INT)]:
        assert not checked(dict(doc, connections=[*doc["connections"], extra]))
    for i in (2, 3, 4, 5, 7, 8, 9):
        broken = deepcopy(doc)
        broken["connections"][i]["_sourcePortName"] = "out"
        assert not checked(broken)
    lookup["_paramsInfo"] = "System.String|System.Int64&"
    assert not checked(doc)
    lookup["_baseInfo"] = None
    assert not checked(doc)
