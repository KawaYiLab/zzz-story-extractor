"""Prove local calls and player interactions in a single, non-overridden city quest.

A nested graph has its own namespace. Only a path into the bound output
can supply the returning call. Ongoing speech on another sequence output
remains a conditional side action, even when its numeric argument is known.
"""

from __future__ import annotations

import math

from .script import Graph
from .wiring import Pins, wiring

_CALLS = {"ShowOngoing": ("OngoingId", "ongoing"), "PerformChat": ("PerformId", "perform")}
_STAGING = {"ChangeToFocusAroundCamera", "ResumeCamera", "WaitNode", "CreateMainCityNpc"}


def _side(p: Pins, caller: dict, nested: dict, actions: dict):
    """The first sequence arm reads an optional opening line; it never rejoins the caller."""
    witness = nested["witness"]
    for pos, edge in enumerate(witness["edges"]):
        fork = witness["nodes"][pos]
        if edge[1] != "Then_1" or p.kinds[fork] != "SequenceNode":
            continue
        test = p.target(fork, "Then_0")
        dest = p.target(test, "OnTrue")
        if p.kinds.get(test) != "IfNode" or p.kinds.get(dest) != "ShowOngoing" or dest in witness["nodes"]:
            continue
        cond = p.source(test, "Condition", "NotEqual_Int", "Result")
        name = p.read(dest, "OngoingId")
        value = caller.get(name)
        action = actions.get(dest, {})
        source = action.get("inputs", {}).get("OngoingId")
        if (
            not name
            or name != p.read(cond, "Param1")
            or type(value) is not int
            or value <= 0
            or action.get("calls") != [f"ongoing:{value}"]
            or not isinstance(source, dict)
            or source.get("parameter") != value
            or source.get("variable") != name
            or source.get("from_pin") != p.port(dest, "OngoingId")[0]
        ):
            continue
        second = p.port(cond, "Param2")
        if second[0] != 0 or second[1] is not None and type(second[1]) is not int:
            continue
        if second[1] == value:
            continue
        return {
            "node": dest,
            "fork": fork,
            "guard": test,
            "compare": cond,
            "right": second[1],
            "variable": name,
            "calls": action["calls"],
            "path": {
                "nodes": [*witness["nodes"][: pos + 1], test, dest],
                "edges": [*witness["edges"][:pos], p.links[fork, "Then_0"][1], p.links[test, "OnTrue"][1]],
            },
        }
    return None


def _interaction(p: Pins, node: dict, parent: Pins):
    nested = node["nested"]
    path = nested["witness"]
    keys = path["nodes"]
    if (
        not p.follows(path)
        or len(keys) < 3
        or p.kinds[keys[0]] != "SubGraphInputNode"
        or p.kinds[keys[-1]] != "SubGraphOutputNode"
        or path["edges"][0][0] != nested["pins"][1]
        or path["edges"][-1][2] != nested["pins"][3]
        or [node["id"], nested["script"], *nested["pins"]] not in parent.program["bindings"]
        or parent.inputs.get(nested["pins"][0], ())[:2] != (node["id"], "FlowIn")
        or parent.outputs.get(nested["pins"][2], ())[:2] != (node["id"], "FlowOut")
    ):
        return None
    register, play = keys[-3:-1]
    if (
        p.kinds[register] != "AddInteract"
        or p.kinds[play] != "PerformChat"
        or [e[1] for e in path["edges"][-2:]] != ["OnInteract", "OnFinishChat"]
        or p.port(register, "Remove") not in ((0, None), (0, False))
        or not p.required(path, len(keys) - 3)
    ):
        return None
    caller = node["inputs"]
    if any(parent.port(node["id"], name) != (0, value) for name, value in caller.items()):
        return None
    find = p.source(register, "Entity", "FindEntityByTag", "Entity")
    npc = p.read(find, "NpcTag")
    interact = p.read(register, "InteractId")
    perform = p.read(play, "PerformId")
    actions = {a["id"]: a for a in nested["actions"]}
    if (
        not npc
        or p.read(play, "NpcTag") != npc
        or not all(type(caller.get(name)) is int and caller[name] > 0 for name in (npc, interact, perform))
        or actions.get(play, {}).get("calls") != [f"perform:{caller[perform]}"]
    ):
        return None
    spawns = [n for n in keys[:-3] if p.kinds[n] == "CreateMainCityNpc" and p.read(n, "NpcTag") == npc]
    if (
        len(spawns) != 1
        or path["edges"][keys.index(spawns[0])][1] != "OnEntityReady"
        or not p.required(path, keys.index(spawns[0]))
    ):
        return None
    result = {
        "spawn": spawns[0],
        "register": register,
        "call": play,
        "npc": caller[npc],
        "interact": caller[interact],
        "perform": caller[perform],
        "variable": perform,
    }
    if patrol := _patrol(p, caller, path):
        result["patrol"] = patrol
    if side := _side(p, caller, nested, actions):
        result["opening"] = side
    return result


def _patrol(p: Pins, caller: dict, path: dict):
    """Follow the route assigned to the guide. The distance check is on that NPC, not the player."""
    keys = path["nodes"]

    def unique(kind, port):
        hits = [k for k, e in zip(keys, path["edges"]) if p.kinds[k] == kind and e[1] == port]
        return hits[0] if len(hits) == 1 else None

    loop = unique("ForEachWithNextNode", "OnLoop")
    write = unique("SetVariableNode", "FlowOut")
    check = unique("ConditionTrigger", "OnTrigger")
    branch = unique("IfNode", "OnTrue")
    move = unique("MoveTo", "OnFinish")
    stages = (loop, write, check, branch, move, keys[-3])
    if (
        None in stages
        or list(stages) != sorted(stages, key=keys.index)
        or any(not p.required(path, keys.index(k)) for k in stages)
    ):
        return None
    points = caller.get(p.read(loop, "ObjectList"))
    variable = p.literal(write, "Name")
    if (
        not isinstance(points, list)
        or not points
        or not all(isinstance(x, str) and x for x in points)
        or not isinstance(variable, str)
        or p.writes[variable] != 1
        or p.source(write, "Value", "ForEachWithNextNode", "Object") != loop
    ):
        return None
    test = p.source(check, "Condition", "Less_Float", "Result")
    distance = p.source(test, "Param1", "GetDistance", "XZDistance")
    threshold = p.read(test, "Param2")
    radius = caller.get(threshold, p.value(test, "Param2"))
    pos = p.source(distance, "Pos1", "GetEntityPosition", "Position")
    point = p.source(distance, "Pos2", "GetNpcTransform", "Position")
    tag = p.read(p.source(pos, "Entity", "FindEntityByTag", "Entity"), "NpcTag")
    guide = caller.get(tag)
    target = p.source(move, "TargetPos", "GetNpcTransform", "Position")
    mark = caller.get(p.read(target, "NpcTransformKey"))
    if (
        not threshold
        or type(radius) not in (float, int)
        or not math.isfinite(radius)
        or radius <= 0
        or p.reference(point, "NpcTransformKey") != variable
        or type(guide) is not int
        or guide <= 0
        or not isinstance(mark, str)
        or not mark
        or p.read(p.source(move, "Entity", "FindEntityByTag", "Entity"), "NpcTag") != tag
        or not any(
            p.kinds[k] == "CreateMainCityNpc" and p.read(k, "NpcTag") == tag and e[1] == "OnEntityReady"
            for k, e in zip(keys[: keys.index(loop)], path["edges"])
        )
    ):
        return None
    final = p.reference(branch, "Condition")
    done = p.target(loop, "OnFinish")
    next_pin = next((w for s, label, w in p.outputs.values() if s == branch and label == "OnFalse"), None)
    if (
        not final
        or p.writes[final] != 1
        or final in caller
        or p.program["defaults"][final] not in (False, None)
        or p.kinds.get(done) != "SetVariableNode"
        or p.literal(done, "Name") != final
        or p.literal(done, "Value") is not True
        or p.inputs.get(next_pin, ())[:2] != (loop, "Next")
    ):
        return None
    return {
        "loop": loop,
        "assign": write,
        "check": check,
        "branch": branch,
        "done": done,
        "move": move,
        "guide": guide,
        "points": points,
        "radius": radius,
        "mark": mark,
        "condition": final,
    }


def _distance(p: Pins, node: int):
    axis = "XZDistance"
    source = p.source(node, "Param1", "GetDistance", axis)
    if source is None:
        axis = "HeightDistance"
        source = p.source(node, "Param1", "GetDistance", axis)
    pos = p.source(source, "Pos1", "GetEntityPosition", "Position")
    target = p.source(source, "Pos2", "GetNpcTransform", "Position")
    point = p.value(target, "NpcTransformKey")
    radius = p.value(node, "Param2")
    if (
        p.source(pos, "Entity", "GetLocalAvatar", "Entity") is not None
        and isinstance(point, str)
        and point
        and type(radius) in (int, float)
        and math.isfinite(radius)
        and radius > 0
    ):
        return {"node": node, "point": point, "radius": radius, "axis": axis}
    return None


def _gate(p: Pins, key: int):
    if p.kinds[key] == "CheckPointRange":
        npc = p.source(key, "Entity2", "FindEntityByTag", "Entity")
        tag = p.value(npc, "NpcTag")
        point = p.value(key, "CenterPos")
        radius = p.literal(key, "Range")
        if (
            p.source(key, "Entity1", "GetLocalAvatar", "Entity") is not None
            and type(tag) is int
            and tag > 0
            and isinstance(point, str)
            and point
            and type(radius) in (int, float)
            and math.isfinite(radius)
            and radius > 0
        ):
            return {"type": "range", "npc": tag, "point": point, "radius": radius}
    if p.kinds[key] not in ("IfNode", "ConditionTrigger"):
        return None
    for kind, op in (("Less_Float", "lt"), ("Great_Float", "gt")):
        test = p.source(key, "Condition", kind, "Result")
        if test is not None and (distance := _distance(p, test)):
            return {"type": "distance", "op": op, "tests": [distance]}
    both = p.source(key, "Condition", "Relation_And", "Result")
    if both is not None:
        fields = [field for n, field, _, _ in p.inputs.values() if n == both]
        values = [_distance(p, p.source(both, f, "Less_Float", "Result")) for f in fields]
        if len(values) == 2 and all(values):
            return {"type": "distance", "op": "lt", "tests": values}
    return None


def _resolve(flow: dict, program: dict, children: dict):
    p = Pins(program)
    if (
        program["name"] != flow["script"]
        or len(p.kinds) != flow["node_count"]
        or program["extended"] != flow["has_extensions"]
    ):
        raise ValueError("主城根图与脚本不符")
    if not all(p.follows(path) for path in flow["paths"]):
        raise ValueError("主城控制连线无法复现")
    result = {}
    for node in flow["nodes"]:
        k, kind = node["id"], node["kind"]
        if p.kinds[k] != kind:
            raise ValueError("主城脚本节点类型不符")
        if kind == "SubGraphNode" and (nested := node.get("nested")) and nested["script"] in children:
            child = children[nested["script"]]
            if (
                child["name"] == nested["script"]
                and not child["extended"]
                and (hit := _interaction(Pins(child), node, p))
            ):
                result[k] = {"interaction": hit}
        elif not program["extended"]:
            if gate := _gate(p, k):
                result[k] = {"gate": gate}
            if kind not in _CALLS:
                continue
            field, prefix = _CALLS[kind]
            variable = p.read(k, field)
            value = p.value(k, field)
            if not variable or type(value) is not int or value <= 0:
                continue
            ref = node["inputs"].get(field)
            if ref != {"from_pin": p.port(k, field)[0], "variable": variable, "default": value}:
                continue
            result[k] = {
                "local": {"field": field, "variable": variable, "value": value, "media": f"{prefix}:{value}"}
            }
    return result


def annotate_city(flow: dict, graph: Graph, children: dict, tables):
    # Keep the underlying control pins even if all calls already have literal
    # IDs. The view must distinguish a request from a completion callback.
    staged = (
        not graph.has_extensions
        and not flow["cycles"]
        and any(n["kind"] in _STAGING for n in flow["nodes"])
        and any(n.get("calls") for n in flow["nodes"])
    )
    if (
        flow["truncated"]
        or not flow["paths"]
        or not staged
        and not any(
            n["kind"] in ("CheckPointRange", "ConditionTrigger", "IfNode", "SubGraphNode")
            or n.get("unresolved") == "dynamic_input"
            for n in flow["nodes"]
        )
    ):
        return
    program = wiring(graph)
    subs = {
        n["nested"]["script"]: wiring(children[n["nested"]["script"]])
        for n in flow["nodes"]
        if "nested" in n and n["nested"]["script"] in children and n["kind"] == "SubGraphNode"
    }
    try:
        effects = _resolve(flow, program, subs)
    except ValueError:
        # Ambiguous ports cannot supply the additional proof. Keep independently verified calls.
        return
    if not effects and not staged:
        return
    for node in flow["nodes"]:
        if action := effects.get(node["id"]):
            if any(
                int(t.split(":")[1]) not in tables.ongoing
                for t in action.get("interaction", {}).get("opening", {}).get("calls", ())
            ):
                return
            if local := action.get("local"):
                registry = tables.perform if node["kind"] == "PerformChat" else tables.ongoing
                if local["value"] not in registry:
                    return
    flow["city_navigation"] = {"program": program, "children": subs, "overrides": "", "references": 1}
    for node in flow["nodes"]:
        if effect := effects.get(node["id"]):
            node["navigation"] = effect
            if local := effect.get("local"):
                node["calls"] = [local["media"]]
                node.pop("unresolved", None)


def opening(node: dict) -> tuple | list:
    return node.get("navigation", {}).get("interaction", {}).get("opening", {}).get("calls", ())


def check_navigation(flow: dict):
    stored = {n["id"]: n["navigation"] for n in flow["nodes"] if "navigation" in n}
    if "city_navigation" not in flow:
        if stored:
            raise ValueError("主城触发缺少来源")
        return
    data = flow["city_navigation"]
    if (
        "city" not in flow
        or len(flow["city"]["quests"]) != 1
        or data["overrides"] != ""
        or data["references"] != 1
        or flow["truncated"]
        or _resolve(flow, data["program"], data["children"]) != stored
    ):
        raise ValueError("主城触发条件无法复现")
