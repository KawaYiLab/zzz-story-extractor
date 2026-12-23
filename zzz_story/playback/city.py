"""Trace the older, named-port MainCityNodeGraph format without inventing pin numbers."""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from pathlib import Path

from ..sources.city_graphs import read_city_graphs
from ..sources.playback_resources import Resources
from ..sources.playback_tables import CityFile, GameplayTables
from .flow import MAX_DEPTH, MAX_WALK
from .relations import flow_id
from .script import ScriptError

_CALLS = {
    "ShowFairy": ("fairyIdList", "ongoing"),
    "PerformChat": ("performId", "perform"),
    "ShowBubble": ("bubbleId", "perform"),
}
_CONTROL = re.compile(r"(?:on[A-Z]\w*|true|false|index\d+|output[A-Z0-9]+|bubble[A-Z]\d*)?")


def _arguments(instance: dict, overrides: str) -> dict:
    params = dict(instance.get("params", {}))
    seen = set()
    for pair in overrides.split(";"):
        if not pair:
            continue
        name, sep, value = pair.partition(",")
        if not sep or not name or name in seen:
            raise ScriptError("invalid_overrides")
        seen.add(name)
        # A packed "a|b" string may have event-specific semantics. Do
        # not interpret its pieces as separate consecutive conversations.
        params[name] = [int(value)] if re.fullmatch(r"[0-9]+", value) else None
    return params


def _fields(node: dict) -> dict:
    values = {}
    for field in node.get("param", ()):
        name = field["key"]
        if name in values:
            raise ScriptError("duplicate_argument")
        values[name] = field.get("value")
    return values


def specification(config: CityFile, documents: dict) -> dict:
    obj = documents[config.path]
    template = obj.get("template")
    if template and ("nodes" in obj or template not in documents or documents[template].get("template")):
        raise ScriptError("unsupported_template")
    graph = documents[template] if template else obj
    # Template parameters are examples. Only the actual instance and
    # MainCityGraphConfig override string can bind &variable references.
    params = _arguments(obj, config.overrides)
    nodes = []
    variables = {}
    for row in graph["nodes"]:
        kind = row["type"]
        node = {"id": row["id"], "kind": kind, "out": []}
        for link in row.get("outNodes", ()):
            node["out"].append([link.get("thisPortName", ""), link["nodeId"], link.get("nextPortName", "")])
        if kind in _CALLS:
            value = _fields(row).get(_CALLS[kind][0])
            if isinstance(value, str) and value.startswith("&"):
                name = value[1:]
                variables[name] = params.get(name)
            node["argument"] = value
        if kind == "WaitAll":
            node["wait"] = _fields(row).get("inputs", [])
        if kind in ("CheckPointRange", "MoveTo"):
            props = _fields(row)
            labels = (
                ("centerPos", "range", "needLocalAvatar", "needNpcTags")
                if kind == "CheckPointRange"
                else ("targetPos", "moveLocalAvatar", "targetNpcTag")
            )
            stage = {k: props[k] for k in labels if k in props}
            for value in stage.values():
                for v in value if isinstance(value, list) else [value]:
                    if isinstance(v, str) and v.startswith("&"):
                        variables[v[1:]] = params.get(v[1:])
            if stage:
                node["stage"] = stage
        nodes.append(node)
    return {"path": config.path, "template": template, "nodes": nodes, "variables": variables}


def _action(node: dict, parameters: dict, wired: set[str]) -> dict:
    kind = node["kind"]
    result = {"id": node["id"], "kind": kind}
    if stage := node.get("stage"):

        def resolve(value):
            return parameters.get(value[1:]) if isinstance(value, str) and value.startswith("&") else value

        def npc(value):
            return type(value) is int and value > 0

        if not wired.intersection(stage):
            if kind == "CheckPointRange" and stage.get("needLocalAvatar") is True:
                tags = stage.get("needNpcTags")
                point = resolve(stage.get("centerPos"))
                radius = resolve(stage.get("range"))
                if (
                    isinstance(tags, list)
                    and len(tags) == 1
                    and npc(tag := resolve(tags[0]))
                    and isinstance(point, str)
                    and point
                    and type(radius) in (int, float)
                    and 0 < radius < 10000
                ):
                    result["zone"] = {"type": "range", "npc": tag, "point": point, "radius": radius}
            elif kind == "MoveTo":
                target = resolve(stage.get("targetPos"))
                avatar = stage.get("moveLocalAvatar") is True
                tag = resolve(stage.get("targetNpcTag"))
                if isinstance(target, str) and target and ((avatar and tag is None) or (not avatar and npc(tag))):
                    result["move"] = {"target": target, "actor": "player" if avatar else tag}
    if kind not in _CALLS:
        return result
    field, prefix = _CALLS[kind]
    if field in wired:
        return {**result, "unresolved": "dynamic_input"}
    value = node["argument"]
    if isinstance(value, str) and value.startswith("&"):
        result["variable"] = value[1:]
        value = parameters.get(value[1:])
    if type(value) is int:
        value = [value]
    if isinstance(value, list):
        value = [int(v) if isinstance(v, str) and re.fullmatch(r"[0-9]+", v) else v for v in value]
    if not isinstance(value, list) or any(type(v) is not int or v < 0 for v in value):
        return {**result, "unresolved": "unbound_argument"}
    if not value or not any(value):
        return result
    if not all(value) or (kind != "ShowFairy" and len(value) != 1):
        return {**result, "unresolved": "ambiguous_argument"}
    result["inputs"] = {field: value}
    result["calls"] = [f"{prefix}:{v}" for v in value]
    return result


def trace_city(spec: dict, city: dict) -> dict:
    nodes = {n["id"]: n for n in spec["nodes"]}
    starts = [k for k, n in nodes.items() if n["kind"] == "GraphNodeStart"]
    if len(nodes) != len(spec["nodes"]) or len(starts) != 1 or any(type(k) is not int for k in nodes):
        raise ScriptError("invalid_city_nodes")
    outgoing = defaultdict(list)
    wired = defaultdict(set)
    connected = defaultdict(set)
    for key, node in nodes.items():
        for port, dest, field in node["out"]:
            if dest not in nodes:
                raise ScriptError("dangling_city_edge")
            if field and not (nodes[dest]["kind"] == "WaitAll" and field in nodes[dest]["wait"]):
                wired[dest].add(field)
                continue
            if not _CONTROL.fullmatch(port):
                continue
            connected[dest].add(field)
            outgoing[key].append((dest, [None, port or "out", None, field or "in"]))
    actions = {k: _action(n, spec["variables"], wired[k]) for k, n in nodes.items()}
    paths = []
    seen = set()
    cycles = walked = 0
    stack = [(starts[0], [], [])]
    while stack:
        key, prior, edges = stack.pop()
        if key in prior:
            cycles += 1
            continue
        walked += 1
        if walked > MAX_WALK or len(prior) >= MAX_DEPTH:
            raise ScriptError("city_path_limit")
        chain = [*prior, key]
        node = nodes[key]
        following = outgoing[key]
        if node["kind"] == "WaitAll" and (not node["wait"] or not set(node["wait"]).issubset(connected[key])):
            following = []
        if following and node["kind"] not in {"RequestHallGameEnd", "GraphNodeEnd"}:
            for dest, link in reversed(following):
                stack.append((dest, chain, [*edges, link]))
            continue
        if not any("calls" in actions[k] for k in chain):
            continue
        signature = tuple(chain), tuple(tuple(e) for e in edges)
        if signature in seen:
            continue
        seen.add(signature)
        paths.append(
            {
                "nodes": chain,
                "edges": edges,
                "opaque": [k for k in chain if nodes[k]["kind"] in {"WaitAll", "Split", "Foreach"}],
                "route": None,
            }
        )
    reached = {k for p in paths for k in p["nodes"]}
    flow = {
        "group": 0,
        "suite": 0,
        "script": Path(spec["path"]).stem,
        "city": city,
        "city_graph": spec,
        "nodes": [v for k, v in actions.items() if k in reached],
        "paths": paths,
        "cycles": cycles,
        "unplaced": [],
        "bubble_bindings": [],
        "member_bindings": [],
        "floors": [],
        "declared_suites": [],
    }
    flow["id"] = flow_id(flow)
    return flow


def legacy_flows(resources: Resources, tables: GameplayTables) -> tuple[list[dict], dict]:
    documents, report = read_city_graphs(resources, tables.city_files)
    result = []
    reasons = Counter()
    for key, config in tables.city_files.items():
        if config.path not in documents:
            reasons["missing_graph"] += 1
            continue
        try:
            spec = specification(config, documents)
            flow = trace_city(spec, {"id": key, "quests": list(config.quests)})
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            reasons[str(exc) if isinstance(exc, ScriptError) else "invalid_schema"] += 1
            continue
        if flow["paths"]:
            result.append(flow)
        else:
            reasons["no_static_call"] += 1
    return result, {**report, "bindings": len(tables.city_files), "linked": len(result), "reasons": dict(reasons)}
