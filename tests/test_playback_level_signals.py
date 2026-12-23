"""A signal carrying IDs is not a playback request without a verified receiving graph."""

from __future__ import annotations

import json
import struct

import pytest

from zzz_story.sources.gameplay import Asset
from zzz_story.sources.level_signals import (
    _MACRO,
    _SIGNAL,
    _pair,
    bind_stage,
    check_stage,
)

FLOW = "FlowCanvas.BinderConnection"
NODES = "FlowCanvas.Nodes."
GAME = "MoleMole.FlowCanvas.Nodes."
INT = "System.Int32"
BOOL = "System.Boolean"
IDS = "System.Collections.Generic.List`1[[System.Int32, test]]"
CAB = "CAB-" + "a" * 32
MAC_CAB = "CAB-" + "b" * 32


def _string(s):
    raw = s.encode("utf8")
    return struct.pack("<I", len(raw)) + raw + bytes(-len(raw) % 4)


def _wire(a, p, b, t="In", kind=None):
    return {
        "_sourceNode": {"$ref": str(a)},
        "_targetNode": {"$ref": str(b)},
        "_sourcePortName": p,
        "_targetPortName": t,
        "$type": FLOW + ("`1[[" + kind + ", test]]" if kind else ""),
    }


def _receiver():
    variables = {}
    nodes = []
    edges = []

    def add(k, kind, **fields):
        nodes.append({"$id": str(k), "$type": kind, **fields})

    def variable(key, verb, name, kind, **fields):
        variables[name] = {"_id": name, "$type": "NodeCanvas.Framework.Variable`1[[" + kind + ", test]]"}
        fields["value" if verb == "Get" else "targetVariable"] = {"_name": name, "_targetVariableID": name}
        add(key, NODES + verb + "Variable`1[[" + kind + ", test]]", **fields)

    def bind(path):
        edges.extend(_wire(a, p, b) for (a, p), (b, _) in zip(path, path[1:]))

    add(0, NODES + "SignalCallback", _signalDefinition={"_value": 1})
    add(1, NODES + "SwitchIntCustom", intCases=[0, 1, 2, 99])
    variable(2, "Set", "SwitchType", INT, _inputPortValues={"Value": {"$type": INT, "$content": 2}})
    variable(3, "Set", "PerformList", IDS)
    bind([(0, "Received"), (1, "2"), (2, "Out"), (3, None)])
    edges.extend([_wire(0, "mode", 1, "Index", INT), _wire(0, "list", 3, "Value", IDS)])
    add(4, "FlowCanvas.Macros.MacroInputNode")
    variable(5, "Set", "IsFirstSection", BOOL)
    variable(6, "Set", "IsSwitchStage", BOOL)
    variable(7, "Set", "StageName", "System.String")
    variable(8, "Set", "SubAreaID", INT)
    add(9, NODES + "SwitchBool")
    add(10, NODES + "SwitchBool")
    add(11, NODES + "SwitchIntCustom", intCases=[0, 1, 2, 99])
    add(
        12,
        GAME + "LDPerformNode",
        _inputPortValues={"PerformType": {"$type": GAME + "PerformType", "$content": 2}},
    )
    add(13, GAME + "LDEnableBlackCurtainLate")
    add(14, NODES + "CustomFunctionCall", _sourceOutputUID="finish")
    add(15, NODES + "CustomFunctionEvent", _UID="finish")
    add(16, NODES + "SimplexNodeWrapper`1[[" + GAME + "LDOpenLoadingBuddyNode, test]]")
    add(17, GAME + "LDSwitchStageObject", IsSetBySubArea=True)
    bind(
        [
            (4, "start"),
            (5, "Out"),
            (6, "Out"),
            (7, "Out"),
            (8, "Out"),
            (9, "False"),
            (10, "True"),
            (11, "2"),
            (12, "Finish"),
            (13, "Finish"),
            (14, None),
        ]
    )
    bind([(15, " "), (16, "Done"), (17, None)])
    edges.extend([_wire(4, "first", 5, "Value", BOOL), _wire(4, "change", 6, "Value", BOOL)])
    for key, name, kind, dest, port in (
        (18, "IsFirstSection", BOOL, 9, "Condition"),
        (19, "IsSwitchStage", BOOL, 10, "Condition"),
        (20, "SwitchType", INT, 11, "Index"),
        (21, "PerformList", IDS, 12, "PerformIDList"),
    ):
        variable(key, "Get", name, kind)
        edges.append(_wire(key, "Value", dest, port, kind))
    inputs = [
        {"_name": name, "_ID": port}
        for name, port in (("Start", "start"), ("IsFirstSection", "first"), ("IsSwitchStage", "change"))
    ]
    return {
        "type": "FlowCanvas.Macros.Macro",
        "nodes": nodes,
        "connections": edges,
        "localBlackboard": {"_variables": variables},
        "derivedData": {
            "inputDefinitions": inputs,
            "outputDefinitions": [{"_name": "NotFirstSection", "_ID": "next"}],
        },
    }


def _assets(doc, pointer=39, target=CAB):
    signal = bytes(28) + _string(_SIGNAL) + struct.pack("<I", 4)
    for port, name, kind in [
        ("anchor", "Anchor", "System.String"),
        ("v", "Vector", "UnityEngine.Vector3"),
        ("mode", "SwitchType", INT),
        ("list", "PerformList", IDS),
    ]:
        signal += _string(port) + _string(name) + _string(kind)
    raw = bytes(28) + _string(_MACRO) + _string(json.dumps(doc)) + _string("") + bytes(16)
    raw += struct.pack("<I", 2) + bytes(12) + struct.pack("<iq", 1, pointer)
    return {
        _SIGNAL: (Asset(signal, "Blocks/1.blk", CAB), 39, []),
        _MACRO: (Asset(raw, "Blocks/2.blk", MAC_CAB), 47, [f"archive:/{target}/{target}"]),
    }


def _sender():
    return {
        "nodes": [
            {
                "$id": "3",
                "$type": NODES + "InvokeSignal",
                "global": True,
                "_signalDefinition": {"_value": 8},
                "_inputPortValues": {
                    "mode": {"$type": INT, "$content": 2},
                    "list": {"$type": IDS, "$content": [31, 12]},
                },
            }
        ],
        "connections": [],
    }


def test_both_pointer_coordinates_and_only_the_enabled_branch_are_authoritative():
    resources = _pair(_assets(_receiver()))
    assert resources["branches"]["receive"] == [0, 1, 2, 3]
    assert resources["branches"]["play"][-1] == 12
    assert resources["branches"]["finish"] == [13, 14, 15, 16, 17]
    result = {}
    bind_stage(result, _sender(), {8: (CAB, 39)}, resources)
    assert result["stage"]["ids"] == [31, 12]
    check_stage(result, {"stage": dict(result["stage"])})
    with pytest.raises(ValueError):
        check_stage(result, {})
    for wrong in ({"pointer": 38}, {"target": MAC_CAB}):
        with pytest.raises(ValueError):
            _pair(_assets(_receiver(), **wrong))


@pytest.mark.parametrize(
    "issue", ["port", "call", "overwrite", "branch", "disabled", "target", "type", "function", "finish", "switch"]
)
def test_unrelated_or_ambiguous_receivers_are_rejected(issue):
    doc = _receiver()
    n, e = doc["nodes"], doc["connections"]
    if issue == "port":
        e[-1]["_targetPortName"] = "PerformID"
    elif issue == "call":
        n[12]["$type"] = "Other.LDPerformNode"
    elif issue == "overwrite":
        n.append({**n[3], "$id": "33"})
    elif issue == "branch":
        n[11]["intCases"] = [0, 2, 1, 99]
    elif issue == "disabled":
        e[0]["_isDisabled"] = True
    elif issue == "target":
        n[21]["value"]["_targetVariableID"] = "other"
    elif issue == "type":
        e[-1]["$type"] = FLOW
    elif issue == "function":
        n[15]["_UID"] = "unrelated"
    elif issue == "finish":
        next(v for v in e if v["_sourceNode"]["$ref"] == "12")["_sourcePortName"] = "Out"
    elif issue == "switch":
        n[17]["IsSetBySubArea"] = False
    with pytest.raises((ValueError, KeyError)):
        _pair(_assets(doc))


@pytest.mark.parametrize(
    "issue",
    [
        "wrong_object",
        "wrong_file",
        "dynamic",
        "disabled",
        "local",
        "mode",
        "list",
        "bool",
        "zero",
        "untyped",
        "ambiguous",
    ],
)
def test_a_bare_signal_literal_cannot_create_an_event(issue):
    lib = _pair(_assets(_receiver()))
    doc = _sender()
    n = doc["nodes"][0]
    refs = {8: (CAB, 39)}
    if issue == "wrong_object":
        refs[8] = (CAB, 31)
    elif issue == "wrong_file":
        refs[8] = (MAC_CAB, 39)
    elif issue == "dynamic":
        doc["connections"].append(_wire(4, "Value", 3, "list", IDS))
    elif issue == "disabled":
        del n["$id"]
    elif issue == "local":
        n["global"] = False
    elif issue == "mode":
        n["_inputPortValues"]["mode"]["$content"] = 1
    elif issue == "list":
        n["_inputPortValues"]["list"]["$type"] = "unknown"
    elif issue == "bool":
        n["_inputPortValues"]["list"]["$content"] = [True]
    elif issue == "zero":
        n["_inputPortValues"]["list"]["$content"] = [0]
    elif issue == "untyped":
        n["$type"] = "Other.InvokeSignal"
    elif issue == "ambiguous":
        doc["nodes"].append({**n, "$id": "4"})
    result = {}
    bind_stage(result, doc, refs, lib)
    assert not result
