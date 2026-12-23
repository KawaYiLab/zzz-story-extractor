"""Bind LevelData/SubAreaData to the exact live FlowCanvas asset and read its ports."""

from __future__ import annotations

import json
import re
import struct
from collections import defaultdict
from pathlib import PurePosixPath

from ..perform_graph import asset_hash, perform_objects
from .gameplay import Asset
from .level_macros import (
    bind_macros,
    macro_asset,
    references,
    result_switches,
    template_sources,
)
from .level_macros import string as _string
from .level_signals import bind_stage, stage_assets
from .playback_resources import Resources, unity_scripts

_FIELDS = {
    "LDPerformNode": ("PerformID", "PerformIDList", "PerformType"),
    "LD_InLevelChat": ("overriddenChatID",),
    "LD_InLevelMultiChat": ("overriddenChatID",),
    "LDBubbleNode": ("PerformID",),
    "LDOngoingTips": ("GroupID",),
    "LDAddInteract": (),
    "LDListenJointTriggerCount": ("SpawnPoint",),
    "LDMonsterLeftCheckNode": ("LeftCount",),
    "LDListenMonsterHpChangeNode": ("LowToValuePercent", "Entity"),
    "LDListenGameEventNode": ("Event",),
    "LDWaveMonster": ("CreateList",),
    "LDShowUIHollowMiniGame": ("ChessboardID",),
    "SetEntity": ("Value",),
    "LDPublicVariableSetInt": ("Key", "Val"),
    "LD_GetGlobalVariable": ("key",),
    "LD_UpdateGlobalVariable": ("key", "value"),
    "LDActiveAreaBlockWithParam": ("areaId",),
    "SetInt": ("Value",),
    "SetBool": ("Value",),
    "WaitUntil": ("Condition",),
    "SwitchInt": ("Index",),
    "SwitchBool": ("Condition",),
    "IntegerEqual": ("a", "b"),
}
_TYPES = {
    **{
        "MoleMole.FlowCanvas.Nodes." + k: k
        for k in (
            *_FIELDS, "LDCheckPoint", "LDActiveCheckPoint", "LDQueryQuestFinalState", "LD_ClearInLevelChat",
            "LD_Wait", "LDRemoveInteract", "LDDestroyTargetAreaUI", "LD_SwitchSceneFindWayDisplay",
            "LDEnableBlackCurtainLate", "LDDisableBlackCurtain", "LDTransferEntityNode",
        )
        if k.startswith("LD")
    },
    "MoleMole.FlowCanvas.LDDestroyEntity": "LDDestroyEntity",
    **{
        "FlowCanvas.Nodes." + k: k
        for k in (
            "CustomEvent",
            "CustomFunctionCall",
            "CustomFunctionEvent",
            "SwitchInt",
            "SwitchBool",
            "Split",
            "MergeBoth",
            "ReflectedMethodNodeWrapper",
            "WaitUntil",
            "IntegerEqual",
        )
    },
}


def _decode(raw: bytes, path: str, externals=(), templates=None, stage_library=None) -> dict:
    name, pos = _string(raw, 28)
    if name.decode("utf8") != PurePosixPath(path).stem:
        raise ValueError("关卡脚本名称不符")
    data, end = _string(raw, pos)
    document = json.loads(data)
    if not isinstance(document, dict) or document.get("type") != "FlowCanvas.FlowScript":
        raise ValueError("关卡资源不是 FlowScript")
    graph = project(document)
    if (templates or stage_library) and externals:
        try:
            pointers = references(raw, end, externals)
            if templates:
                bind_macros(graph, document, pointers, templates)
            if stage_library:
                bind_stage(graph, document, pointers, stage_library)
        except (ValueError, KeyError, TypeError, AttributeError, IndexError, struct.error):
            # A bad optional reference must not invalidate regular level calls.
            return project(document)
    return graph


def _kind(typ: str) -> str:
    if typ.startswith("FlowCanvas.Nodes.SimplexNodeWrapper`1[["):
        typ = typ.split("[[", 1)[1].split(",", 1)[0]
    for verb in ("Get", "Set"):
        if typ.startswith(f"FlowCanvas.Nodes.{verb}Variable`1[[System.Int32,"):
            return verb + "Int"
        if typ.startswith(f"FlowCanvas.Nodes.{verb}Variable`1[[System.Boolean,"):
            return verb + "Bool"
        if typ.startswith(f"FlowCanvas.Nodes.{verb}Variable`1[[MoleMole.Battle.Entity,"):
            return verb + "Entity"
    head = typ.split("`", 1)[0]
    # Only named types can drive the interpreter. Retain labels on the
    # remaining nodes so a partial witness is still inspectable.
    return _TYPES.get(head, "via:" + head.rsplit(".", 1)[-1])


def _literal(port: str, value: dict):
    typ = value.get("$type", "")
    if port == "CreateList":
        items = value.get("$content")
        if (
            typ.startswith("System.Collections.Generic.List`1[[MoleMole.FlowCanvas.Nodes.MonsterCreateData,")
            and isinstance(items, list)
            and len(items) == 1
            and isinstance(items[0], dict)
            and type(items[0].get("monsterId")) is int
            and items[0]["monsterId"] > 0
        ):
            return {"one": items[0]["monsterId"]}
        return {"dynamic": True}
    if port == "PerformIDList":
        if not typ.startswith("System.Collections.Generic.List`1[[System.Int32,"):
            return {"dynamic": True}
    elif port == "SpawnPoint":
        if not typ.startswith("System.Collections.Generic.List`1[[System.String,"):
            return {"dynamic": True}
    elif typ != {
        "Key": "System.String",
        "key": "System.String",
        "PerformType": "MoleMole.FlowCanvas.Nodes.PerformType",
        "Condition": "System.Boolean",
        "Event": "System.String",
        "LowToValuePercent": "System.Single",
    }.get(port, "System.Int32"):
        return {"dynamic": True}
    return value.get("$content")


def _node(raw: dict, variables: dict) -> dict:
    kind = _kind(raw["$type"])
    node = {"id": int(raw["$id"]), "kind": kind}
    values = raw.get("_inputPortValues", {})
    fields = _FIELDS.get(kind, ())
    if fields:
        node["inputs"] = {port: _literal(port, values[port]) for port in fields if port in values}
    if kind in ("SetBool", "GetBool"):
        pointer = raw.get("targetVariable" if kind == "SetBool" else "value", {})
        var = variables.get(pointer.get("_name"), {})
        if (
            var.get("_id")
            and var["_id"] == pointer.get("_targetVariableID")
            and not var.get("_isPublic")
            and var.get("$type", "").startswith("NodeCanvas.Framework.Variable`1[[System.Boolean,")
        ):
            node.update(variable=var["_id"], name=pointer["_name"], initial=var.get("_value"))
        if kind == "SetBool" and values.get("Value") == {"$type": "System.Boolean", "$content": True}:
            node["inputs"]["Value"] = True
    if kind in ("SetInt", "GetInt"):
        pointer = raw.get("targetVariable" if kind == "SetInt" else "value", {})
        var = variables.get(pointer.get("_name"), {})
        if var.get("_id") and var["_id"] == pointer.get("_targetVariableID"):
            node["variable"] = var["_id"]
        elif kind == "GetInt" and pointer.keys() == {"_value"} and type(pointer["_value"]) is int:
            node["literal"] = pointer["_value"]
    if kind in ("SetEntity", "GetEntity"):
        pointer = raw.get("targetVariable" if kind == "SetEntity" else "value", {})
        var = variables.get(pointer.get("_name"), {})
        if (
            var.get("_id")
            and var["_id"] == pointer.get("_targetVariableID")
            and not var.get("_isPublic")
            and var.get("$type", "").startswith("NodeCanvas.Framework.Variable`1[[MoleMole.Battle.Entity,")
        ):
            node["variable"] = var["_id"]
    if kind in ("LD_InLevelChat", "LD_InLevelMultiChat") and "ChatID" in raw:
        node["inputs"]["ChatID"] = raw["ChatID"]
    if kind == "CustomEvent":
        node["event"] = raw.get("eventName", {}).get("_value")
    if kind == "CustomFunctionEvent":
        node["uid"] = raw.get("_UID")
    if kind == "CustomFunctionCall":
        node["uid"] = raw.get("_sourceOutputUID")
    if kind == "LDCheckPoint":
        node["expression"] = raw.get("ExpressionStr", "")
    if kind == "MergeBoth" and type(raw.get("_portCount")) is int:
        node["slots"] = raw["_portCount"]
    return node


def project(doc: dict) -> dict:
    """Keep enabled control edges separate from wired arguments, including input overrides."""
    variables = doc.get("localBlackboard", {}).get("_variables", {})
    nodes = {}
    for raw in doc["nodes"]:
        if "$id" not in raw:
            continue  # An isolated node cannot be the endpoint of a reference.
        node = _node(raw, variables)
        if node["id"] in nodes or str(node["id"]) != raw["$id"] or node["id"] < 0:
            raise ValueError("关卡脚本节点 ID 无效")
        nodes[node["id"]] = node
    writes = {n.get("variable") for n in nodes.values() if n["kind"] == "SetInt"}
    constants = {
        value["_id"]: value["_value"]
        for value in variables.values()
        if value.get("_id")
        and value["_id"] not in writes
        and not value.get("_isPublic")
        and type(value.get("_value")) is int
        and value.get("$type", "").startswith("NodeCanvas.Framework.Variable`1[[System.Int32,")
    }
    edges = []
    wired = set()
    arguments = defaultdict(list)
    for edge in doc["connections"]:
        if edge.get("_isDisabled"):
            continue
        src, dst = (int(edge[p]["$ref"]) for p in ("_sourceNode", "_targetNode"))
        out, port = edge["_sourcePortName"], edge["_targetPortName"]
        source, target = nodes[src], nodes[dst]
        if edge["$type"] == "FlowCanvas.BinderConnection":
            edges.append([src, out, dst, port])
            continue
        if port in ("Index", "Dictionary (String, Integer)", "key"):
            arguments[dst, port].append((src, out, edge["$type"]))
        if port in _FIELDS.get(target["kind"], ()):
            # Never use the serialized default of a connected port.
            value = {"dynamic": True}
            if (dst, port) not in wired:
                if edge["$type"].startswith("FlowCanvas.BinderConnection`1[[System.Int32,"):
                    if (
                        source["kind"] == "GetInt"
                        and (source.get("variable") or "literal" in source)
                        and out == "Value"
                    ):
                        value = {"get": src}
                    elif source["kind"] == "LDQueryQuestFinalState" and out == "CurQuestId":
                        value = {"current_quest": src}
                    elif source["kind"] == "LD_GetGlobalVariable" and out == "Value" and port == "Index":
                        value = {"global": src}
                elif edge["$type"].startswith("FlowCanvas.BinderConnection`1[[MoleMole.Battle.Entity,"):
                    if (
                        source["kind"] == "GetEntity"
                        and source.get("variable")
                        and out == "Value"
                        and port == "Entity"
                    ):
                        value = {"entity_get": src}
                    elif (
                        source["kind"] == "LDWaveMonster"
                        and out == "Entity"
                        and target["kind"] == "SetEntity"
                        and port == "Value"
                    ):
                        value = {"wave": src}
                elif edge["$type"].startswith("FlowCanvas.BinderConnection`1[[System.Boolean,"):
                    if source["kind"] == "IntegerEqual" and out == "Value":
                        value = {"equals": src}
                    elif source["kind"] == "GetBool" and source.get("variable") and out == "Value":
                        value = {"bool_get": src}
                    elif source["kind"] == "LDShowUIHollowMiniGame" and out == "IsPlayerSucceeded":
                        value = {"game_success": src}
            wired.add((dst, port))
            target["inputs"][port] = value
    if any(p == "Dictionary (String, Integer)" for _, p in arguments):
        raw = {int(n["$id"]): n for n in doc["nodes"] if "$id" in n}
        for test in result_switches(raw, arguments):
            lookup = test["lookup"]
            literal = raw[lookup].get("_inputPortValues", {}).get("key", {})
            if (not arguments[lookup, "key"] and literal.get("$type") == "System.String"
                    and isinstance(literal.get("$content"), str) and literal["$content"]):
                nodes[test["switch"]]["inputs"]["Index"] = dict(
                    result=test["call"], lookup=lookup, key=literal["$content"],
                )
    return {"nodes": list(nodes.values()), "edges": edges, "constants": constants}


def read_level_flows(resources: Resources, assets: set[str]) -> tuple[dict[str, dict], dict]:
    paths = {"LevelProcess/" + path for path in assets}
    candidates = defaultdict(list)
    sources = {}
    issues = {}
    scripts = {}
    templates = {}
    for block, matched in sorted(resources.locate(paths).items()):
        wanted = {asset_hash(p): p for p in matched}
        for cab, raw in resources.cabs(block):
            has_macro = b'FlowCanvas.Macros.Macro"' in raw
            if not has_macro and b"FlowScript" not in raw:
                continue
            try:
                if has_macro:
                    objects, names = unity_scripts(raw)
                    for oid, cls in names.items():
                        if cls != "Macro":
                            continue
                        asset = Asset(objects[oid], f"Blocks/{block}.blk", cab)
                        try:
                            program = macro_asset(asset, oid)
                        except (
                            ValueError,
                            KeyError,
                            TypeError,
                            AttributeError,
                            IndexError,
                            struct.error,
                            RecursionError,
                        ):
                            program = None
                        templates[cab, oid] = None if (cab, oid) in templates else program
                if b"FlowScript" not in raw:
                    continue
                found = list(perform_objects(raw, wanted, errors=issues))
                if not found:
                    continue
                refs = []
                uses_external = b"MacroNodeWrapper" in raw or b"InvokeSignal" in raw
                names = (unity_scripts(raw, externals=refs) if uses_external else unity_scripts(raw))[1]
                for path, oid, payload in found:
                    if names.get(oid) != "FlowScript":
                        issues[path] = "wrong_or_disabled_script"
                        continue
                    candidates[path].append((oid, Asset(payload, f"Blocks/{block}.blk", cab), refs))
            except (ValueError, KeyError, IndexError, struct.error, OSError):
                continue
    library = (
        stage_assets(resources)
        if any(b"InvokeSignal" in v.data for matches in candidates.values() for _, v, _ in matches)
        else None
    )
    for path in sorted(paths):
        if len(candidates[path]) != 1 or path in issues:
            issues.setdefault(path, "missing_or_duplicate")
            continue
        oid, obj, refs = candidates[path][0]
        try:
            script = _decode(obj.data, path, refs, templates, library)
        except (ValueError, TypeError, AttributeError, KeyError, IndexError, struct.error, RecursionError):
            issues[path] = "invalid_script"
            continue
        asset = path.removeprefix("LevelProcess/")
        scripts[asset] = script
        sources[asset] = {**obj.reference(), "object": oid, "container": asset_hash(path)}
        if "templates" in script:
            sources[asset]["macros"] = template_sources(script)
        if "stage" in script:
            sources[asset]["stage"] = script["stage"]
    return scripts, {"sources": sources, "skipped": issues}


def check_source(asset: str, source: dict) -> bool:
    return bool(
        re.fullmatch(r"Level/[\w/-]+\.asset", asset)
        and source["container"] == asset_hash("LevelProcess/" + asset)
        and re.fullmatch(r"Blocks/\d+\.blk", source["block"])
        and source["cab"]
        and type(source["object"]) is int
        and source["object"]
        and re.fullmatch("[0-9a-f]{64}", source["sha256"])
    )
