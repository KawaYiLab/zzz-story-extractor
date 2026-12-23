"""Retain evidence for unmet predicates without turning a lead into a transition.

Ordinary playback omits scripts with no calls or quest writes. An empty V1
graph, a missing group and a similarly named but unbound script are distinct
findings. Only inspect groups with unmatched predicates, keeping these records
outside of Transitions, the media catalog and the reading order.
"""

from __future__ import annotations

import re

from flatbuffers import flexbuffers

from ..sources.gameplay import DataAssets, Suite, group_floors, group_suites
from .flow import _EVENTS, _SWITCHES, trace_graph
from .script import ScriptError, read_graph
from .wiring import Pins, restore_graph, wiring


def missing_groups(index):
    return {
        term["group"]
        for step in index.steps.values()
        for term in step["completion"]["terms"]
        if term.get("incoming") == [] and "group" in term
    }


def _binding(index, data, group, suite, name):
    source = data.scripts.get(name)
    binding = {"suite": suite, "script": name}
    if not source:
        return {**binding, "status": "missing_script"}
    binding["source"] = source.reference()
    fid = f"{group}:{suite}:{name}"
    if suite is not None and fid in index.flows:
        return {**binding, "status": "indexed", "flow": fid}
    try:
        graph = read_graph(source.data, name)
    except ScriptError:
        return {**binding, "status": "unreadable"}
    return {**binding, "status": "inspected", "program": wiring(graph)}


def condition_sources(index, data: DataAssets) -> dict:
    """Snapshot bindings and registry floors separately from target markers."""
    registry = data.views.get("ConfigGroupRegistry")
    floors = group_floors(registry.data) if registry else {}
    sources = {}
    for group in sorted(missing_groups(index)):
        obs = {"floors": floors.get(group, []), "bindings": []}
        sources[str(group)] = obs
        if asset := data.groups.get(f"Group_{group}"):
            value = flexbuffers.GetRoot(asset.data).AsMap["Group"].AsMap
            suites = group_suites(asset.data, group)
            obs.update(
                source=asset.reference(),
                version=value["SuiteVersion"].AsString,
                members=[m.AsMap["ConfigID"].AsInt for m in value["Members"].AsVector],
                states={str(s.index): list(s.member_ids) for s in suites if s.index},
                bindings=[_binding(index, data, group, s.index, s.script) for s in suites if s.script],
            )
        else:
            # A filename is a search aid only. Never infer the starting state
            # from its numeric suffix or use this script to drive a quest.
            pattern = re.compile(rf"GroupGraph_{group}(?:_[0-9]+)?")
            obs["unbound"] = [
                _binding(index, data, group, None, name)
                for name in sorted(data.scripts)
                if pattern.fullmatch(name)
            ]
    return sources


def check_condition_sources(index) -> None:
    sources = index.diagnostics.get("condition_sources")
    if sources is None:
        return  # Legacy exports did not retain missing bindings.
    if set(sources) != {str(g) for g in missing_groups(index)}:
        raise ValueError("未定位条件的组清单与任务不符")
    for name, obs in sources.items():
        group = int(name)
        bound = "source" in obs
        if bound == ("unbound" in obs) or (not bound and obs["bindings"]):
            raise ValueError("未定位条件的组与脚本绑定混淆")
        if any(type(f) is not int or f <= 0 for f in obs["floors"]):
            raise ValueError("条件组所在楼层无效")
        seen = set()
        for item in (*obs["bindings"], *obs.get("unbound", ())):
            script, suite = item["script"], item["suite"]
            if bound:
                if type(suite) is not int or (suite and str(suite) not in obs["states"]):
                    raise ValueError("条件脚本缺少对应的组状态")
            elif suite is not None or not re.fullmatch(rf"GroupGraph_{group}(?:_[0-9]+)?", script):
                raise ValueError("同名脚本不能代替组状态绑定")
            status = item["status"]
            if status == "indexed":
                fid = item["flow"]
                flow = index.flows.get(fid)
                if (
                    not bound
                    or not flow
                    or fid != f"{group}:{suite}:{script}"
                    or flow["floors"] != obs["floors"]
                    or flow["group_source"] != obs["source"]
                    or flow["script_source"] != item["source"]
                    or set(flow["declared_suites"]) != set(map(int, obs["states"]))
                ):
                    raise ValueError("未定位条件的脚本来源与索引不符")
                seen.add(fid)
            elif status == "inspected":
                if restore_graph(item["program"]).name != script:
                    raise ValueError("未定位条件的脚本名称不符")
                Pins(item["program"])
            elif status not in {"missing_script", "unreadable"}:
                raise ValueError("未知的条件脚本状态")
        indexed = {k for k, f in index.flows.items() if f["group"] == group and "parallel" not in f}
        if indexed != seen:
            raise ValueError("未定位条件的组脚本索引不完整")


def binding_observations(group, item):
    """Compact, text-free audit view. A local path does not establish a binding."""
    result = {k: v for k, v in item.items() if k != "program"}
    if item["status"] != "inspected":
        return result
    graph = restore_graph(item["program"])
    result["node_count"] = len(graph.nodes)
    result["events"] = []
    result["writes"] = []
    for node in graph.nodes.values():
        if _EVENTS.fullmatch(node.kind):
            result["events"].append({"node": node.id, "kind": node.kind})
        if node.kind == "WriteGroupStateNode":
            result["writes"].append({"node": node.id, "key": node.literal("Key"), "value": node.literal("Value")})
    if item["suite"] is None:
        # Trace *within* this file, using no suite parameters or guessed state.
        local = trace_graph(graph, Suite(group, 0, graph.name, (), ()))
        nodes = {n["id"]: n for n in local["nodes"]}
        result["local_switches"] = [
            {
                "target": nodes[p["nodes"][-1]]["to_suite"],
                "nodes": p["nodes"],
                "actions": [nodes[k]["kind"] for k in p["nodes"]],
                "ports": [e[1] for e in p["edges"]],
            }
            for p in local["paths"]
            if nodes[p["nodes"][-1]]["kind"] in _SWITCHES and "to_suite" in nodes[p["nodes"][-1]]
        ]
    return result
