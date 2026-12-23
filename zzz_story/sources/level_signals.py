"""Read the shared stage-switch signal and its conditional performance receiver."""

from __future__ import annotations

import json
import re
import struct
from collections import defaultdict

from ..perform_graph import perform_objects
from .gameplay import Asset
from .level_macros import string
from .playback_resources import unity_scripts

# AssetBundle container keys, not block numbers. The same CAB can also occur
# inside unrelated packages. Only use the copy selected by the active catalog.
_SIGNAL = "SG_Level_SuccessiveLevelSwitchStage"
_MACRO = "MC_Section_Process_SuccessiveLevel"
_CONTAINERS = {"16469668518240549013": _SIGNAL, "2496482651685630682": _MACRO}
_LIST = "System.Collections.Generic.List`1[[System.Int32,"
_FLOW = "FlowCanvas.BinderConnection"
_NODES = "FlowCanvas.Nodes."
_GAME = "MoleMole.FlowCanvas.Nodes."
_BOOL = "System.Boolean"
_INT = "System.Int32"
_INVALID = (ValueError, KeyError, TypeError, IndexError, AttributeError, struct.error, RecursionError)


def _require(condition):
    if not condition:
        raise ValueError("关卡换场信号或接收宏不匹配")


def _fields(raw, offset):
    size = struct.unpack_from("<I", raw, offset)[0]
    _require(size == 4)
    offset += 4
    fields = {}
    for _ in range(size):
        key, offset = string(raw, offset)
        name, offset = string(raw, offset)
        kind, offset = string(raw, offset)
        _require(key and name and name not in fields)
        fields[name] = (key.decode(), kind.decode())
    _require(offset == len(raw) and len({k for k, _ in fields.values()}) == size)
    mode, kind = fields[b"SwitchType"]
    _require(kind == _INT)
    calls, kind = fields[b"PerformList"]
    _require(kind.startswith(_LIST))
    return {"mode": mode, "calls": calls}


def _ports(doc, direction):
    definitions = doc["derivedData"][direction + "Definitions"]
    ports = {p["_name"]: p["_ID"] for p in definitions}
    _require(len(ports) == len(definitions) == len(set(ports.values())))
    return ports


def _nodes(doc):
    nodes = [n for n in doc["nodes"] if "$id" in n]
    index = {int(n["$id"]): n for n in nodes}
    _require(len(index) == len(nodes))
    return index


class _Wires:
    def __init__(self, doc):
        self.nodes = _nodes(doc)
        self.control = defaultdict(list)
        self.inputs = defaultdict(list)
        self.kinds = defaultdict(list)
        for k, n in self.nodes.items():
            self.kinds[n["$type"]].append(k)
        for edge in doc["connections"]:
            if edge.get("_isDisabled"):
                continue
            a, b = (int(edge[name]["$ref"]) for name in ("_sourceNode", "_targetNode"))
            port, socket, kind = edge["_sourcePortName"], edge["_targetPortName"], edge["$type"]
            if kind == _FLOW:
                self.control[a, port].append((b, socket))
            else:
                self.inputs[b, socket].append((a, port, kind))

    def only(self, kind):
        (key,) = self.kinds[kind]
        return key

    def follow(self, src, port, kind):
        ((target, _),) = self.control[src, port]
        typ = self.nodes[target]["$type"]
        if kind.endswith("SetVariable"):
            _require(typ.startswith(kind + "`1[["))
        elif kind.endswith(","):
            _require(typ.startswith(kind))
        else:
            _require(typ == kind)
        return target

    def value(self, dest, field, expected, output):
        ((node, port, kind),) = self.inputs[dest, field]
        _require(port == output and kind.startswith(_FLOW + "`1[[" + expected))
        return node

    def local(self, target, field, kind, source, variables, name):
        reader = self.value(target, field, kind, "Value")
        var = variables[name]
        _require(not var.get("_isPublic") and var["$type"].startswith("NodeCanvas.Framework.Variable`1[[" + kind))
        for verb, key, prop in (("Get", reader, "value"), ("Set", source, "targetVariable")):
            node = self.nodes[key]
            _require(node["$type"].startswith(_NODES + verb + "Variable`1[[" + kind))
            _require(node[prop]["_targetVariableID"] == var["_id"] and node[prop]["_name"] == name)
        return reader


def _receiver(doc, fields):
    """Verify both halves: reception writes a list, a later switch reads and plays it."""
    _require(doc["type"] == "FlowCanvas.Macros.Macro")
    inputs = _ports(doc, "input")
    w = _Wires(doc)
    vars_ = doc["localBlackboard"]["_variables"]
    cb = w.only(_NODES + "SignalCallback")
    gate = w.follow(cb, "Received", _NODES + "SwitchIntCustom")
    _require(w.nodes[gate]["intCases"] == [0, 1, 2, 99] and w.value(gate, "Index", _INT, fields["mode"]) == cb)
    mode = w.follow(gate, "2", _NODES + "SetVariable")
    _require(
        not w.inputs[mode, "Value"]
        and w.nodes[mode]["_inputPortValues"]["Value"] == {"$type": _INT, "$content": 2}
    )
    store = w.follow(mode, "Out", _NODES + "SetVariable")
    _require(w.value(store, "Value", _LIST, fields["calls"]) == cb)
    entry = w.only("FlowCanvas.Macros.MacroInputNode")
    first = w.follow(entry, inputs["Start"], _NODES + "SetVariable")
    switch = w.follow(first, "Out", _NODES + "SetVariable")
    _require(w.value(first, "Value", _BOOL, inputs["IsFirstSection"]) == entry)
    _require(w.value(switch, "Value", _BOOL, inputs["IsSwitchStage"]) == entry)
    stage = w.follow(switch, "Out", _NODES + "SetVariable")
    area = w.follow(stage, "Out", _NODES + "SetVariable")
    intro = w.follow(area, "Out", _NODES + "SwitchBool")
    change = w.follow(intro, "False", _NODES + "SwitchBool")
    select = w.follow(change, "True", _NODES + "SwitchIntCustom")
    _require(w.nodes[select]["intCases"] == [0, 1, 2, 99])
    w.local(intro, "Condition", _BOOL, first, vars_, "IsFirstSection")
    w.local(change, "Condition", _BOOL, switch, vars_, "IsSwitchStage")
    w.local(select, "Index", _INT, mode, vars_, "SwitchType")
    play = w.follow(select, "2", _GAME + "LDPerformNode")
    read = w.local(play, "PerformIDList", _LIST, store, vars_, "PerformList")
    _require(not any(w.inputs[play, p] for p in ("PerformID", "PerformType")))
    values = w.nodes[play]["_inputPortValues"]
    _require(
        not values.get("PerformID") and values["PerformType"] == {"$type": _GAME + "PerformType", "$content": 2}
    )
    writers = [
        k
        for k, n in w.nodes.items()
        if n.get("targetVariable", {}).get("_targetVariableID") == vars_["PerformList"]["_id"]
    ]
    _require(writers == [store])
    # This callback requests the actual stage switch only after the performance.
    black = w.follow(play, "Finish", _GAME + "LDEnableBlackCurtainLate")
    call = w.follow(black, "Finish", _NODES + "CustomFunctionCall")
    uid = w.nodes[call]["_sourceOutputUID"]
    (fn,) = [n for n in w.kinds[_NODES + "CustomFunctionEvent"] if w.nodes[n].get("_UID") == uid and uid]
    load = w.follow(fn, " ", "FlowCanvas.Nodes.SimplexNodeWrapper`1[[" + _GAME + "LDOpenLoadingBuddyNode,")
    target = w.follow(load, "Done", _GAME + "LDSwitchStageObject")
    _require(w.nodes[target].get("IsSetBySubArea") is True)
    return {
        "ref": w.nodes[cb]["_signalDefinition"]["_value"],
        "start": inputs["Start"],
        "first": inputs["IsFirstSection"],
        "change": inputs["IsSwitchStage"],
        "exit": _ports(doc, "output")["NotFirstSection"],
        "receive": [cb, gate, mode, store],
        "read": read,
        "play": [entry, first, switch, stage, area, intro, change, select, play],
        "finish": [black, call, fn, load, target],
    }


def _matches(source, link):
    return link == (source["cab"], source["object"])


def _pair(assets):
    """Cross-check the callback's serialized object pointer against the definition."""
    signal, oid, _ = assets[_SIGNAL]
    macro, mid, externals = assets[_MACRO]
    name, pos = string(signal.data, 28)
    _require(name.decode() == _SIGNAL)
    fields = _fields(signal.data, pos)
    name, pos = string(macro.data, 28)
    _require(name.decode() == _MACRO)
    payload, end = string(macro.data, pos)
    receiver = _receiver(json.loads(payload), fields)
    _, p = string(macro.data, end)
    # The active 3.4 macro has a second payload, a 16-byte header, and
    # its own object array. Prefab copies may use a different layout.
    _require(macro.data[p : p + 16] == bytes(16))
    count = struct.unpack_from("<I", macro.data, p + 16)[0]
    slot = receiver["ref"]
    _require(type(slot) is int and 0 < slot < count and p + 20 + 12 * count <= len(macro.data))
    file, target = struct.unpack_from("<iq", macro.data, p + 20 + 12 * slot)
    _require(target == oid and 0 < file <= len(externals))
    _require(externals[file - 1] == f"archive:/{signal.cab}/{signal.cab}")
    return {
        "definition": {**signal.reference(), "object": oid},
        "receiver": {**macro.reference(), "object": mid},
        "fields": fields,
        "branches": receiver,
    }


def stage_assets(resources):
    if not getattr(resources, "catalog", None):
        return None
    try:
        assets = {}
        classes = {_SIGNAL: "SignalDefinition", _MACRO: "Macro"}
        for key, name in _CONTAINERS.items():
            blocks, found = resources.catalog.block_for_asset_hash({int(key)})
            _require(len(blocks) == found == 1)
            block = next(iter(blocks))
            for cab, raw in resources.cabs(block):
                if key.encode() not in raw or name.encode() not in raw:
                    continue
                for _, oid, payload in perform_objects(raw, {key: name}):
                    externals = []
                    _, names = unity_scripts(raw, externals=externals)
                    _require(name not in assets and names.get(oid) == classes[name])
                    assets[name] = Asset(payload, f"Blocks/{block}.blk", cab), oid, externals
        return _pair(assets)
    except _INVALID:
        return None


def _endpoint(doc, refs, programs):
    nodes = _nodes(doc)
    senders = [
        (k, n)
        for k, n in nodes.items()
        if n["$type"] == _NODES + "InvokeSignal"
        and type(n.get("_signalDefinition", {}).get("_value")) is int
        and _matches(programs["definition"], refs.get(n.get("_signalDefinition", {}).get("_value")))
    ]
    receivers = [
        k
        for k, n in nodes.items()
        if n["$type"] == "FlowCanvas.Macros.MacroNodeWrapper"
        and type(n.get("_macro")) is int
        and _matches(programs["receiver"], refs.get(n.get("_macro")))
    ]
    if len(senders) + len(receivers) != 1:
        return None
    wires = _Wires(doc)
    if senders:
        key, node = senders[0]
        _require(node["_signalDefinition"]["_value"] > 0)
        fields = programs["fields"]
        _require(node.get("global") is True and not any(wires.inputs[key, p] for p in fields.values()))
        args = node["_inputPortValues"]
        _require(args[fields["mode"]] == {"$type": _INT, "$content": 2})
        calls = args[fields["calls"]]
        ids = calls["$content"]
        _require(
            calls["$type"].startswith(_LIST)
            and isinstance(ids, list)
            and ids
            and all(type(t) is int and t > 0 for t in ids)
        )
        return {
            "sender": key,
            "ref": node["_signalDefinition"]["_value"],
            "ids": ids,
            "definition": programs["definition"],
        }
    key = receivers[0]
    _require(nodes[key]["_macro"] > 0)
    branch = programs["branches"]
    read = wires.value(key, branch["change"], _BOOL, "isSwitchStage")
    _require(nodes[read]["$type"] == _GAME + "LDReadBlockConfig")
    subarea = wires.value(read, "subAreaId", _INT, "Value")
    first = wires.value(key, branch["first"], _BOOL, "Value")
    _require(nodes[subarea]["$type"].startswith(_NODES + "GetVariable`1[[" + _INT + ","))
    _require(nodes[first]["$type"].startswith(_NODES + "GetVariable`1[[" + _BOOL + ","))
    return {
        "handler": key,
        "ref": nodes[key]["_macro"],
        "config": read,
        "subarea": subarea,
        "initial": first,
        **programs,
    }


def bind_stage(graph, doc, refs, programs):
    try:
        if result := _endpoint(doc, refs, programs):
            graph["stage"] = result
    except _INVALID:
        # An unrecognized optional library must not suppress a direct call.
        return


def check_stage(graph, source):
    info = graph.get("stage")
    if info != source.get("stage"):
        raise ValueError("换场演出与资源引用不符")
    if not info:
        return
    for asset in ("definition", "receiver"):
        if asset == "receiver" and "sender" in info:
            continue
        ref = info[asset]
        _require(
            type(ref["object"]) is int
            and ref["object"] != 0
            and re.fullmatch("CAB-[0-9a-f]{32}", ref["cab"])
            and re.fullmatch(r"Blocks/\d+\.blk", ref["block"])
            and re.fullmatch("[a-f0-9]{64}", ref["sha256"])
        )
    _require(type(info["ref"]) is int and info["ref"] > 0)
    if "sender" in info:
        _require(info["ids"] and all(type(n) is int and n > 0 for n in info["ids"]))
    else:
        branches = info["branches"]
        _require(all(type(k) is int and k >= 0 for key in ("receive", "play", "finish") for k in branches[key]))
        _require([len(branches[key]) for key in ("receive", "play", "finish")] == [4, 9, 5])
