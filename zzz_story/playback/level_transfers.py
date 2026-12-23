"""Conditional performances passed from an area to the next checkpoint's stage loader."""

from __future__ import annotations

from .level_triggers import RequiredPorts


def _dispatch(main, receiver, point):
    """Require the registered subarea, config read and non-initial macro output on the same path."""
    where = point["path"]
    node, config = receiver["handler"], receiver["config"]
    branch = receiver["branches"]
    if node not in where or config not in where or where.index(config) >= where.index(node):
        return False
    i = where.index(node)
    first = main.nodes[receiver["initial"]]
    area = main.nodes[receiver["subarea"]]
    if (
        first.get("name") != "IsFirstSection"
        or first["kind"] != "GetBool"
        or area["kind"] != "GetInt"
        or not area.get("variable")
        or main.nodes[node]["kind"] != "via:MacroNodeWrapper"
        or main.nodes[config]["kind"] != "via:LDReadBlockConfig"
        or point["ports"][0] != "Trigger"
        or point["ports"][i] != branch["exit"]
        or [where[i - 1], point["ports"][i - 1], node, branch["start"]] not in main.wires
    ):
        return False
    setters = [
        main.nodes[key]
        for key in where[: where.index(config)]
        if main.nodes[key].get("variable") == area["variable"] and main.nodes[key]["kind"] == "SetInt"
    ]
    return len(setters) == 1 and main.value(setters[0], "Value") == point["area"]


def _next_in_all(routes, area):
    destinations = []
    for route in routes:
        positions = [i for i, p in enumerate(route) if p["area"] == area]
        if len(positions) != 1:
            return None
        index = positions[0]
        if index + 1 == len(route):
            return None
        destinations.append(route[index + 1])
    if destinations and all(p == destinations[0] for p in destinations):
        return destinations[0]
    return None


def add_transfers(stages, routes, graphs, scripts):
    if not routes:
        return
    by_area = {s["area"]: s for s in scripts}
    receiver = by_area[0]["graph"].get("stage", {})
    if "handler" not in receiver:
        return
    for stage in stages:
        area = stage["area"]
        sender = by_area[area]["graph"].get("stage", {})
        if not area or "sender" not in sender or sender["definition"] != receiver["definition"]:
            continue
        point = _next_in_all(routes, area)
        if (
            not point
            or not by_area[point["area"]].get("stage_change")
            or not _dispatch(graphs[0], receiver, point)
        ):
            continue
        activation = point["activation"]
        key = sender["sender"]
        graph = graphs[area]
        roots = graph.roots("BlockLoadFinished")
        required = RequiredPorts(graph, roots)
        reachable = graph.walk(roots)
        activations = [n for n in reachable if graph.nodes[n]["kind"] == "LDActiveCheckPoint"]
        # The invocation must lead directly to the public checkpoint write,
        # and cutting its output must make that activation unreachable.
        if (
            len(activation["path"]) < 3
            or activation["path"][-3:-1] != [key, activation["write"]]
            or activations != [activation["path"][-1]]
            or graph.edges[key] != [(" ", activation["write"])]
            or graph.nodes[key]["kind"] != "via:InvokeSignal"
            or activation["ports"][-2:] != [" ", "Out"]
            or activation["path"][-1] in required.bypass(key, " ")
            or "switch" in stage
            or not stage["ordered"]
            or any(not required.after_finish(c["node"], key) for c in stage["calls"])
        ):
            continue
        transfer = {
            "target": point["area"],
            "checkpoint": point["value"],
            "write": activation["write"],
            "activate": activation["path"][-1],
            "handler": receiver["handler"],
            "config": receiver["config"],
            "receive": receiver["branches"]["receive"],
            "play": receiver["branches"]["play"],
            "finish": receiver["branches"]["finish"],
            "switch_type": 2,
        }
        cue = {
            "node": key,
            "ids": sender["ids"],
            "path": activation["path"][:-2],
            "ports": activation["ports"][:-2],
            "transfer": transfer,
        }
        required.annotate(cue, {c["node"] for c in stage["calls"]})
        for c in stage["calls"]:
            c.setdefault("before", []).append(key)
            c["before"].sort()
        stage["calls"].append(cue)
