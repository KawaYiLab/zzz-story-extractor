"""Describe the prerequisites of individual city calls without ordering independent paths."""

from __future__ import annotations

import math
from collections import defaultdict
from graphlib import CycleError, TopologicalSorter
from itertools import combinations

from .wiring import Pins

_FINISH = {"ShowFairy": "onFairyEnd", "ShowOngoing": "OnFinish", "PerformChat": "OnFinishChat"}


def _wait(flow: dict, nodes: dict, key: int, paths: list[dict]) -> dict | None:
    """Prove a named join from its declared slots, wires and reachable branches.

    A traversal through one input is insufficient. Distinct producers must
    actually fan out from Split, not from mutually exclusive decisions.
    """
    graph = flow.get("city_graph", {}).get("nodes", ())
    expected = next((n["wait"] for n in graph if n["id"] == key), [])
    if not expected or len(set(expected)) != len(expected):
        return None
    sources = [(n["id"], port, field) for n in graph for port, dest, field in n["out"] if dest == key]
    if len(sources) != len(expected) or {field for _, _, field in sources} != set(expected):
        return None
    prefixes = {}
    for path in paths:
        pos = path["nodes"].index(key)
        if not pos or path["edges"][pos][1] != "onAllFinish":
            return None
        edge = path["edges"][pos - 1]
        source = path["nodes"][pos - 1], edge[1], edge[3]
        # Split may fan out twice on the same named output. Keep the
        # destination so the two wires cannot collapse into a common prefix.
        prefix = tuple(
            (k, e[1], dest) for k, e, dest in zip(path["nodes"][:pos], path["edges"], path["nodes"][1:])
        )
        if prefixes.setdefault(source, prefix) != prefix:
            return None
    if set(prefixes) != set(sources):
        return None
    fanout = set()
    for left, right in combinations(prefixes.values(), 2):
        split = next(((a, b) for a, b in zip(left, right) if a != b), None)
        if not split or split[0][0] != split[1][0] or nodes[split[0][0]]["kind"] != "Split":
            return None
        if split[0][1] == split[1][1]:
            fanout.add(split[0][:2])
    inputs = []
    for k, port, field in sources:
        source = nodes[k]
        item = {"node": k, "port": port, "slot": field}
        if source["kind"] == "MoveTo" and port == "onMoveEnd" and "move" in source:
            item.update(source["move"])
        elif source.get("calls") and _FINISH.get(source["kind"]) == port:
            item["calls"] = source["calls"]
        elif (
            source["kind"] == "ShowFairy"
            and port == "onFairyEnd"
            and "unresolved" not in source
            and (variable := source.get("variable"))
            and flow["city_graph"]["variables"].get(variable) == []
        ):
            item["empty_list"] = variable
        else:
            return None
        inputs.append(item)
    result = {"node": key, "inputs": sorted(inputs, key=lambda i: expected.index(i["slot"]))}
    if fanout:
        result["shared_outputs"] = [list(x) for x in sorted(fanout)]
    return result


def _segment(nodes: dict, path: dict, key: int) -> tuple:
    """Read back to the nearest call or join, retaining each distance decision separately."""
    tests = []
    marker = None
    for pos in reversed(range(path["nodes"].index(key))):
        k = path["nodes"][pos]
        node = nodes[k]
        port = path["edges"][pos][1]
        if "calls" in node or node["kind"] == "WaitAll":
            marker = k, port
            break
        gate = node.get("zone") or node.get("navigation", {}).get("gate")
        if gate and port in ("onTrigger", "OnTrigger", "OnTrue", "OnFalse"):
            tests.append({"node": k, "port": port, **gate})
        if node["kind"] in {"SetPosition", "MoveTo"} and port in ("OnSetFinish", "OnFinish"):
            tests.append(
                {"node": k, "port": port, "type": "position" if node["kind"] == "SetPosition" else "move"}
            )
    tests.reverse()
    return marker, tests


def _siblings(nodes: dict, paths: list[dict]) -> dict:
    """Record separate script outputs, never a required wait between them."""
    forks = defaultdict(lambda: defaultdict(set))
    for path in paths:
        chain = path["nodes"]
        for pos, (k, edge) in enumerate(zip(chain, path["edges"])):
            if nodes[k]["kind"] == "SequenceNode" and edge[1].startswith("Then_"):
                forks[k][edge[1]].update(n for n in chain[pos + 1 :] if nodes[n].get("calls"))
    result = {}
    for k, arms in forks.items():
        for arm, hits in arms.items():
            others = {n for label, items in arms.items() if label != arm for n in items}
            if others - hits:
                for n in hits - others:
                    result[n] = {"fork": k, "arm": arm, "separate": sorted(others - hits)}
    return result


def _staging(pins: Pins, nodes: dict, path: dict, key: int):
    """Only inspect the segment since the last call. Camera FlowOut is not a completion signal."""
    if pins.program["extended"] or pins.kinds[path["nodes"][0]] != "OnStartNode":
        return []
    segment = []
    for pos in reversed(range(path["nodes"].index(key))):
        source = path["nodes"][pos]
        kind = pins.kinds[source]
        if nodes[source].get("calls") or kind == "WaitAll":
            break
        port = path["edges"][pos][1]
        event = {"node": source, "kind": kind, "port": port}
        if kind == "CreateMainCityNpc" and port == "OnEntityReady":
            tag = pins.literal(source, "NpcTag")
            if tag is None:
                tag = pins.value(source, "NpcTag")
            if type(tag) is not int or tag <= 0:
                continue
            event["npc"] = tag
        elif kind == "WaitNode" and port == "OnFinish":
            seconds = pins.literal(source, "Time")
            if (
                type(seconds) not in (int, float)
                or not math.isfinite(seconds)
                or seconds <= 0
                or nodes[source].get("inputs", {}).get("Time") != seconds
                or any(
                    (wire or value)
                    for n, name, wire, value in pins.inputs.values()
                    if n == source and name not in ("Time", "FlowIn")
                )
                or any(
                    pins.inputs.get(dest, (None, None))[:2]
                    in ((source, "Cancel"), (source, "Break"), (source, "Reset"))
                    for _, _, dest in pins.outputs.values()
                )
            ):
                continue
            event["seconds"] = seconds
        elif kind not in {"ChangeToFocusAroundCamera", "ResumeCamera"} or port != "FlowOut":
            continue
        if pins.target(source, port) != path["nodes"][pos + 1] or not pins.required(path, pos):
            continue
        segment.append(event)
    return list(reversed(segment))


def _common_staging(program, nodes, paths, key):
    # Do not transfer a wait, camera action or NPC from one branch to another.
    if not program:
        return []
    first = _staging(program, nodes, paths[0], key)
    return first if first and all(_staging(program, nodes, path, key) == first for path in paths[1:]) else []


def _script_exit(p: Pins, node: dict, children: dict):
    """An exit of a script does not establish that the server completed a quest."""
    key = node["id"]
    port = _FINISH.get(node["kind"])
    result = {}
    if "interaction" in node.get("navigation", {}):
        child = node["nested"]
        proof = child["witness"]
        sub = Pins(children[child["script"]])
        subject = node["navigation"]["interaction"]["call"]
        if (
            proof["nodes"][-2] != subject
            or not sub.required(proof, len(proof["edges"]) - 1)
            or proof["edges"][-1][1] != "OnFinishChat"
        ):
            return None
        result.update(child=child["script"], call=subject, callback="OnFinishChat")
        port = "FlowOut"
    if not port or p.kinds.get(target := p.target(key, port)) != "ExitNode":
        return None
    incoming = [(k, pin) for k, links in p.outgoing.items() for pin, dest in links if dest == target]
    pin = p.links[key, port][1][0]
    if incoming != [(key, pin)] or sum(t == "ExitNode" for t in p.kinds.values()) != 1:
        return None
    if result and node["nested"]["pins"][2] != pin:
        return None
    return {**result, "node": target, "port": port}


def city_cues(flow: dict) -> dict[int, dict]:
    """One record per script node, retaining all occurrences and every gate variant."""
    if "city" not in flow:
        return {}
    nodes = {n["id"]: n for n in flow["nodes"]}
    occurrences = defaultdict(list)
    for pos, path in enumerate(flow["paths"]):
        for key in path["nodes"]:
            if nodes[key].get("calls"):
                occurrences[key].append(pos)
    parallel = _siblings(nodes, flow["paths"])
    navigation = flow.get("city_navigation")
    program = Pins(navigation["program"]) if navigation else None
    result = {}
    for key, numbers in occurrences.items():
        node = nodes[key]
        cue = {"node": key, "calls": node["calls"], "paths": numbers}
        result[key] = cue
        if flow.get("cycles") or flow.get("truncated"):
            continue
        paths = [flow["paths"][i] for i in numbers]
        if staging := _common_staging(program, nodes, paths, key):
            cue["staging"] = staging
        markers = set()
        alternatives = []
        for path in paths:
            marker, tests = _segment(nodes, path, key)
            markers.add(marker)
            if tests not in alternatives:
                alternatives.append(tests)
        if any(alternatives):
            cue["approaches"] = alternatives
        if key in parallel:
            cue["parallel"] = parallel[key]
        if len(markers) == 1 and (marker := markers.pop()):
            previous, port = marker
            source = nodes[previous]
            if source["kind"] == "WaitAll":
                if wait := _wait(flow, nodes, previous, paths):
                    cue["wait"] = wait
                    if any("empty_list" in item for item in wait["inputs"]):
                        # A blank list is not a missing preceding speech. Carry
                        # only a range trigger common to all of the input paths.
                        zones = [
                            [
                                (k, nodes[k]["zone"])
                                for k, e in zip(path["nodes"][: path["nodes"].index(previous)], path["edges"])
                                if "zone" in nodes[k] and e[1] == "onTrigger"
                            ]
                            for path in paths
                        ]
                        if len(zones[0]) == 1 and all(v == zones[0] for v in zones):
                            zone, gate = zones[0][0]
                            cue["approaches"] = [[{"node": zone, "port": "onTrigger", **gate}]]
            elif source.get("calls") and _FINISH.get(source["kind"]) == port:
                cue["after"] = {"node": previous, "port": port, "calls": source["calls"]}
        if node.get("navigation"):
            cue.update(node["navigation"])
        if program and (end := _script_exit(program, node, navigation["children"])):
            cue["script_exit"] = end
        if "city_graph" in flow and (finish := _FINISH.get(node["kind"])):
            ends = {
                path["nodes"][-1]
                for path in paths
                if len(path["nodes"]) > 1
                and path["nodes"][-2] == key
                and path["edges"][-1][1] == finish
                and nodes[path["nodes"][-1]]["kind"] == "RequestHallGameEnd"
            }
            if len(ends) == 1:
                cue["requests_end"] = {"node": ends.pop(), "port": finish}
    return result


def mode_link(step: dict, graph: int) -> dict:
    """A graph ID alone is not a mode ID, even when both numbers happen to coincide."""
    link = step.get("city_mode", {})
    return link if link.get("graph") == graph else {}


def mode_evidence(step: dict, graph: int) -> str:
    label = f"`MainCityGraphConfig {graph}`"
    if link := mode_link(step, graph):
        label = f"主城玩法 `{link['mode']}` · `MainCityGameplayMode` → " + label
        if "condition" in link:
            label = f"`ConditionConfig {link['condition']}` → " + label
    return label


def call_order(cues: dict[int, dict]) -> dict:
    """Order occurrences by proven completion edges. Simultaneous readiness is not simultaneity in game."""
    parents = {}
    for node, cue in cues.items():
        required = [v for v in cue.get("wait", {}).get("inputs", ()) if v.get("calls")]
        if previous := cue.get("after"):
            required.append(previous)
        if any(cues.get(v["node"], {}).get("calls") != v["calls"] for v in required):
            raise ValueError("主城演出的前置节点与对白不符")
        parents[node] = list(dict.fromkeys(v["node"] for v in required))
    graph = TopologicalSorter(parents)
    try:
        graph.prepare()
    except CycleError as exc:
        raise ValueError("主城演出结束回调存在循环依赖") from exc
    sequence = []
    unique = True
    while graph.is_active():
        nodes = graph.get_ready()
        unique &= len(nodes) == 1
        sequence.extend(nodes)
        graph.done(*nodes)
    edges = [[p, n] for n in sequence for p in parents[n]]
    if len(sequence) <= 1:
        kind = "single" if sequence else "empty"
    elif unique:
        kind = "linear"
    elif edges:
        kind = "partial"
    else:
        kind = "unordered"
    return {"order": kind, "precedes": edges, "calls": [cues[n] for n in sequence]}


def task_city(index, key: int) -> list[dict]:
    """Preserve task-to-script links separately from completion conditions and archive unlocks."""
    step = index.steps[key]
    result = []
    for fid in dict.fromkeys(r["flow"] for r in step["city_events"]):
        flow = index.flows[fid]
        graph = flow["city"]["id"]
        link = mode_link(step, graph)
        result.append(
            {
                "flow": fid,
                "graph": graph,
                "hall": link.get("mode"),
                "script": flow["script"],
                "completion_matches": "condition" in link,
                **({"condition": link["condition"]} if "condition" in link else {}),
                **call_order(city_cues(flow)),
            }
        )
    return result
