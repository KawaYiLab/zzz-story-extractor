"""Prove a switch wired to an immutable QuestEditor integer on a specific suite."""

from __future__ import annotations

from .wiring import Pins, wiring


def _targets(flow, proof):
    program = proof["program"]
    if (
        proof["init"] != []
        or proof["scope"] != [flow["group"], flow["suite"], flow["script"]]
        or not flow["group"]
        or not flow["suite"]
        or "city" in flow
        or flow["truncated"]
        or flow["cycles"]
        or flow["has_extensions"]
        or program["extended"]
        or program["bindings"]
        or program["name"] != flow["script"]
    ):
        return {}
    pins = Pins(program)
    if (
        len(pins.kinds) != flow["node_count"]
        or any(pins.kinds.get(n["id"]) != n["kind"] for n in flow["nodes"])
        or not all(pins.follows(path) for path in flow["paths"])
    ):
        return {}
    endpoints = {path["nodes"][-1] for path in flow["paths"] if not path["opaque"]}
    result = {}
    for node in flow["nodes"]:
        key = node["id"]
        member = node["kind"] == "OnEventCallBack" and "GroupIDIn" not in node.get("inputs", {})
        if not member and (key not in endpoints or node["kind"] != "SwitchToSuite"):
            continue
        field = "ConfigIDIn" if member else "SuiteIndex"
        name = pins.read(key, field)
        if name not in proof["editor_ints"] or (not member and name != "NextSuite"):
            continue
        value = pins.value(key, field)
        wire = pins.wire(key, field)
        if (
            type(value) is not int
            or value <= 0
            or (member and proof["members"].count(value) != 1)
            or (not member and (value == flow["suite"] or value not in flow["declared_suites"]))
            or node["inputs"].get(field) != {"from_pin": wire, "variable": name, "default": value}
        ):
            continue
        result[key] = {"field": field, "variable": name, "value": value}
    return result


def bind_suite_defaults(flow, graph, suite):
    if (
        not suite.empty_init
        or suite.parameters
        or "NextSuite" not in graph.editor_ints
        or graph.has_extensions
        or not any(n.get("unresolved") == "dynamic_suite" for n in flow["nodes"])
    ):
        return
    proof = dict(
        init=[],
        scope=[suite.group, suite.index, suite.script],
        editor_ints=sorted(graph.editor_ints),
        members=list(suite.member_ids),
        program=wiring(graph),
    )
    targets = _targets(flow, proof)
    if any(t["field"] == "SuiteIndex" for t in targets.values()):
        flow["suite_defaults"] = proof
        for node in flow["nodes"]:
            if local := targets.get(node["id"]):
                if local["field"] == "ConfigIDIn":
                    node["local_member"] = local
                    continue
                node["local_suite"] = local
                node["to_suite"] = local["value"]
                node.pop("unresolved", None)


def check_suite_defaults(flow):
    stored = {n["id"]: n["local_suite"] for n in flow["nodes"] if "local_suite" in n}
    members = {n["id"]: n["local_member"] for n in flow["nodes"] if "local_member" in n}
    if "suite_defaults" not in flow:
        if stored or members:
            raise ValueError("局部状态切换缺少原图")
        return
    if (
        not stored
        or stored.keys() & members.keys()
        or _targets(flow, flow["suite_defaults"]) != stored | members
        or any(
            type(n.get("to_suite")) is not int or n["to_suite"] != stored[n["id"]]["value"] or "unresolved" in n
            for n in flow["nodes"]
            if n["id"] in stored
        )
    ):
        raise ValueError("局部状态切换无法复现")
