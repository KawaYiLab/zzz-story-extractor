"""Resolve a FlowScript's serialized object references and typed NPC dialogue arguments.

The numeric identifier on a MacroNodeWrapper is an index into that script's
reference array. A port GUID alone is insufficient: several different assets
ship with the same GUID and different invocation semantics.
"""

from __future__ import annotations

import json
import re
import struct
from collections import defaultdict

from .gameplay import Asset

_CHAT = "MoleMole.FlowCanvas.Nodes."
_FLOW = "FlowCanvas.BinderConnection"
_INPUT = "FlowCanvas.Macros.MacroInputNode"
_WRAPPER = "FlowCanvas.Macros.MacroNodeWrapper"
_CAB = r"CAB-[0-9a-f]{32}"
_INTERACT = {
    "MC_InteractEmptySceneMonster",
    "MC_NPCQuest_NPCChat",
    "MC_NPCQuest_NPCMultiChat",
}
_SUPPORTED = _INTERACT | {
    "MC_NPCQuest_EndFollowQuestWithChat",
    "MC_NPCQuest_EndFollowQuestWithMultiChat",
    "MC_CompeletNPCChat_Perform",
}
_FIELDS = {
    "LD_InLevelChat": "overriddenChatID",
    "LD_InLevelMultiChat": "overriddenChatID",
    "LDPerformNode": "PerformID",
}
_RESULT_TYPE = re.compile(
    r"System\.Collections\.Generic\.Dictionary`2\[\[System\.String, mscorlib[^\]]*\],"
    r"\[System\.Int32, mscorlib[^\]]*\]\]"
)


def result_switches(nodes, wires):
    """Match the typed dictionary from one dialogue to TryGetValue's integer out parameter."""
    for switch, node in nodes.items():
        if _kind(node) != "FlowCanvas.Nodes.SwitchInt":
            continue
        sources = wires.get((switch, "Index"), ())
        if len(sources) != 1:
            continue
        key, port, typ = sources[0]
        lookup = nodes[key]
        method = lookup.get("_method")
        signature = method.get("_baseInfo") if isinstance(method, dict) else None
        suffix = "|TryGetValue|System.Boolean"
        if not isinstance(signature, str) or not signature.endswith(suffix):
            continue
        owner = signature.removesuffix(suffix)
        if (
            port != "value" or not typ.startswith(_FLOW + "`1[[System.Int32,")
            or _kind(lookup) != "FlowCanvas.Nodes.ReflectedMethodNodeWrapper"
            or method.get("_paramsInfo") != "System.String|System.Int32&"
            or not _RESULT_TYPE.fullmatch(owner)
        ):
            continue
        data = wires.get((key, "Dictionary (String, Integer)"), ())
        if len(data) != 1:
            continue
        call, output, binding = data[0]
        kind = _kind(nodes[call]).removeprefix(_CHAT)
        if (_kind(nodes[call]) != _CHAT + kind or kind not in _FIELDS
                or output != ("PerformOutputParam" if kind == "LDPerformNode" else "UIOutputData")
                or not binding.startswith(_FLOW + "`1[[" + owner + ",")):
            continue
        yield {"call": call, "lookup": key, "switch": switch}


def string(buf: bytes, start: int) -> tuple[bytes, int]:
    if start + 4 > len(buf):
        raise ValueError("关卡脚本字符串不完整")
    size = struct.unpack_from("<I", buf, start)[0]
    end = start + 4 + size
    if end > len(buf):
        raise ValueError("关卡脚本字符串不完整")
    return buf[start + 4 : end], (end + 3) & ~3


def references(buf: bytes, offset: int, externals: list[str]) -> dict[int, tuple[str, int]]:
    """3.4.0 FlowScript contains a second length-prefixed payload and a PPtr array."""
    _, pos = string(buf, offset)
    if pos + 20 > len(buf) or buf[pos : pos + 16] != bytes(16):
        return {}
    count = struct.unpack_from("<I", buf, pos + 16)[0]
    pos += 20
    if pos + count * 12 + 20 != len(buf):
        return {}
    result = {}
    for j in range(count):
        file, oid = struct.unpack_from("<iq", buf, pos + j * 12)
        if oid and 0 < file <= len(externals):
            if match := re.fullmatch(rf"archive:/({_CAB})/\1", externals[file - 1]):
                result[j] = (match[1], oid)
    return result


def _kind(node: dict) -> str:
    typ = node["$type"]
    if typ.startswith("FlowCanvas.Nodes.SimplexNodeWrapper`1[["):
        return typ.split("[[", 1)[1].split(",", 1)[0]
    return typ


def _variables(nodes: dict, doc: dict):
    """Only a single local writer to the same typed, private variable is supported."""
    registered = doc.get("localBlackboard", {}).get("_variables", {})
    writes = defaultdict(list)
    reads = {}
    for key, node in nodes.items():
        match = re.match(r"FlowCanvas\.Nodes\.(Get|Set)Variable\x601\[\[System\.(Boolean|Int32|String),", node["$type"])
        if not match:
            continue
        setter = match[1] == "Set"
        pointer = node.get("targetVariable" if setter else "value", {})
        uid = pointer.get("_targetVariableID")
        var = registered.get(pointer.get("_name"), {})
        valid = (uid and var.get("_id") == uid and not var.get("_isPublic")
                 and var.get("$type", "").startswith("NodeCanvas.Framework.Variable`1[[System." + match[2] + ","))
        if setter and uid:
            writes[uid].append(key if valid else None)
        elif valid:
            reads[key] = uid
    return {k: writes[v][0] for k, v in reads.items() if len(writes[v]) == 1 and writes[v][0] is not None}


def _program(doc: dict, name: str) -> dict | None:
    if doc.get("type") != "FlowCanvas.Macros.Macro" or name not in _SUPPORTED:
        return None
    defs = doc["derivedData"]["inputDefinitions"]
    ports = {v["_ID"]: v for v in defs}
    flow = [uid for uid, v in ports.items() if v["_type"] == "FlowCanvas.Flow"]
    if len(ports) != len(defs) or len(flow) != 1 or ports[flow[0]]["_name"] != "In":
        return None
    nodes = {int(n["$id"]): n for n in doc["nodes"] if "$id" in n}
    roots = [k for k, n in nodes.items() if n["$type"] == _INPUT]
    if len(roots) != 1 or len(nodes) != sum("$id" in n for n in doc["nodes"]):
        return None
    root = roots[0]
    definitions = doc["derivedData"].get("outputDefinitions", [])
    outputs = {v["_ID"]: v["_name"] for v in definitions if v["_type"] == "FlowCanvas.Flow"}
    if len({v["_ID"] for v in definitions}) != len(definitions):
        return None
    returns = []
    edges = []
    wires = defaultdict(list)
    for e in doc["connections"]:
        if e.get("_isDisabled"):
            continue
        s, t = (int(e[k]["$ref"]) for k in ("_sourceNode", "_targetNode"))
        src, dst = e["_sourcePortName"], e["_targetPortName"]
        if s not in nodes or t not in nodes:
            return None
        if e["$type"] == _FLOW:
            if s == root and src != flow[0]:
                return None
            if nodes[t]["$type"] == "FlowCanvas.Macros.MacroOutputNode" and dst in outputs:
                returns.append([s, src, dst, outputs[dst]])
            edges.append([s, src, t])
        else:
            wires[t, dst].append((s, src, e["$type"]))

    variables = _variables(nodes, doc)

    def parameter(key, field, typ):
        def input_of(node, socket):
            candidates = wires[node, socket]
            if len(candidates) == 1 and candidates[0][2].startswith(_FLOW + "`1[[" + typ + ","):
                return candidates[0][:2]
            return None, None

        source, port = input_of(key, field)
        via = []
        if source in variables and port == "Value":
            via = [variables[source], source]
            source, port = input_of(via[0], "Value")
        if source == root and port in ports and ports[port]["_type"] == typ:
            return {"port": port, "name": ports[port]["_name"], "via": via}
        return None

    switches = []
    targets = []
    interactions = []
    games = []
    for key, n in nodes.items():
        kind = _kind(n)
        if kind == "FlowCanvas.Nodes.SwitchBool":
            if arg := parameter(key, "Condition", "System.Boolean"):
                switches.append({"node": key, **arg})
        elif kind == _CHAT + "LDAddInteract":
            interactions.append(key)
        elif kind in (_CHAT + "LDShowUIHollowMiniGame", _CHAT + "LDShowUIMiniGame"):
            field = "ChessboardID" if kind.endswith("HollowMiniGame") else "GameID"
            if (arg := parameter(key, field, "System.Int32")) and arg["name"] == "MiniGameID":
                games.append({"node": key, "field": field, **arg})
        elif kind.startswith(_CHAT) and (field := _FIELDS.get(kind.removeprefix(_CHAT))):
            arg = parameter(key, field, "System.Int32")
            if not arg or arg["name"] not in ("Perform ID", "PerformID"):
                continue
            if field == "PerformID":
                values = n.get("_inputPortValues", {})
                if (
                    wires[key, "PerformType"]
                    or wires[key, "PerformIDList"]
                    or values.get("PerformIDList", {}).get("$content")
                    or values.get("PerformType") != {"$content": 2, "$type": _CHAT + "PerformType"}
                ):
                    continue
            targets.append({"node": key, "kind": kind.removeprefix(_CHAT), "field": field, **arg})
    if not targets or len({t["port"] for t in targets}) != 1:
        return None
    program = {
        "name": name,
        "root": root,
        "entry": flow[0],
        "edges": edges,
        "returns": returns,
        "switches": switches,
        "targets": targets,
        "interactions": interactions,
        "requires_interaction": name in _INTERACT,
    }
    if name == "MC_InteractEmptySceneMonster" and len({g["port"] for g in games}) == 1:
        tests = []
        for test in result_switches(nodes, wires):
            arg = parameter(test["lookup"], "key", "System.String")
            if arg and arg["name"] == "OptionValueKey":
                tests.append({**test, "key": arg})
        if len({t["key"]["port"] for t in tests}) == 1:
            program["choice"] = {"tests": tests, "games": games}
    return program


def macro_asset(asset: Asset, oid: int) -> dict | None:
    name, pos = string(asset.data, 28)
    if name.decode("utf8") not in _SUPPORTED:
        return None
    doc, _ = string(asset.data, pos)
    if program := _program(json.loads(doc), name.decode("utf8")):
        return {**program, "source": {**asset.reference(), "object": oid}}
    return None


def _literal(values, port, typ):
    value = values.get(port, {})
    if value.get("$type") == typ:
        return value.get("$content")
    return None


def bind_macros(graph: dict, doc: dict, pointers: dict, templates: dict) -> None:
    """Resolve only a matching asset, In port, and unwired typed argument."""
    if not pointers:
        return
    wires = defaultdict(set)
    for e in doc["connections"]:
        if e["$type"] != _FLOW and not e.get("_isDisabled"):
            wires[int(e["_targetNode"]["$ref"])].add(e["_targetPortName"])
    inputs = defaultdict(set)
    for _, _, target, port in graph["edges"]:
        inputs[target].add(port)
    nodes = {n["id"]: n for n in graph["nodes"]}
    for n in doc["nodes"]:
        if n["$type"] != _WRAPPER or "$id" not in n or type(ref := n.get("_macro")) is not int:
            continue
        key = int(n["$id"])
        program = templates.get(pointers.get(ref))
        if not program or inputs[key] != {program["entry"]}:
            continue
        port = program["targets"][0]["port"]
        values = n.get("_inputPortValues", {})
        value = _literal(values, port, "System.Int32")
        if port in wires[key] or type(value) is not int or value <= 0:
            continue
        flags = {}
        dynamic = False
        for test in program["switches"]:
            uid = test["port"]
            if uid in wires[key]:
                dynamic = True
            if uid in values:
                flags[uid] = _literal(values, uid, "System.Boolean")
        if dynamic or not all(type(v) is bool for v in flags.values()):
            continue
        graph.setdefault("templates", {})[str(ref)] = program
        binding = {"ref": ref, "port": port, "value": value, "flags": flags}
        if test := program.get("choice"):
            name, game = test["tests"][0]["key"]["port"], test["games"][0]["port"]
            option = _literal(values, name, "System.String")
            number = _literal(values, game, "System.Int32")
            if (not wires[key].intersection({name, game}) and isinstance(option, str) and option
                    and type(number) is int and number > 0):
                binding["choice"] = {"key": option, "game": number}
        nodes[key]["macro"] = binding


def template_sources(graph: dict) -> dict:
    return {k: v["source"] for k, v in graph.get("templates", {}).items()}


def verify_templates(graph: dict, source: dict) -> None:
    if template_sources(graph) != source.get("macros", {}):
        raise ValueError("关卡交互引用与宏资源不符")
    for template in graph.get("templates", {}).values():
        ref = template["source"]
        if (
            template["name"] not in _SUPPORTED
            or template["requires_interaction"] != (template["name"] in _INTERACT)
            or not re.fullmatch(_CAB, ref["cab"])
            or not re.fullmatch(r"Blocks/\d+\.blk", ref["block"])
            or type(ref["object"]) is not int
            or not ref["object"]
            or not re.fullmatch("[0-9a-f]{64}", ref["sha256"])
        ):
            raise ValueError("关卡交互宏缺少资源出处")
