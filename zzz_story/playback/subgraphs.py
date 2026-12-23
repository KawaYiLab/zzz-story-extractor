"""Verify nested calls using the parent binding and the invoked graph's actual pins."""

from __future__ import annotations

from dataclasses import dataclass, field

from ..sources.gameplay import DataAssets, Suite
from .flow import _EVENTS, MAX_DEPTH, MAX_WALK, _constant_params, _describe, _edges
from .script import Action, Binding, Graph, ScriptError, read_graph
from .targets import CALL_FIELDS


def _entry(graph: Graph, link: Binding, parallel: bool) -> int | None:
    initial, final = (
        ("ParallelGraphInput", "ParallelGraphOutput") if parallel else ("SubGraphInputNode", "SubGraphOutputNode")
    )
    valid_exit = any(
        n.kind == final and any(pin.id == link.leave for pin in n.inputs) for n in graph.nodes.values()
    )
    if valid_exit:
        for node in graph.nodes.values():
            if node.kind == initial and any(pin.id == link.entry for pin in node.outputs):
                return node.id
    return None


def _resolve(graph: Graph, link: Binding, caller: Action, suite: Suite) -> dict | None:
    parallel = caller.kind == "StartParallelGraph"
    start = _entry(graph, link, parallel)
    if start is None or graph.has_extensions or link.arguments:
        return None
    # Named graph arguments are copied to local variables. Wired callers,
    # expressions and mutable variables never provide verified values.
    args = tuple((p.name, p.value) for p in caller.inputs if not p.link and type(p.value) is int)
    params = _constant_params(graph, Suite(suite.group, suite.index, link.name, (), (), args))
    if not params:
        return None
    if parallel:
        if params.get("SwitchSuite", 0) <= 0:
            return None
    elif not any(node.kind in CALL_FIELDS for node in graph.nodes.values()):
        return None
    outgoing, _ = _edges(graph)
    outputs = {p.id: n for n in graph.nodes.values() for p in n.outputs}
    # Parallel graphs may install their own callbacks. A switch in one is
    # only a potential transition, never a synchronous return to the caller.
    roots = [start]
    if parallel:
        roots.extend(n.id for n in graph.nodes.values() if _EVENTS.fullmatch(n.kind))
    stack = [(key, (), (), ()) for key in roots]
    returns = {}
    descriptors = {}
    explored = 0
    while stack:
        key, before, edges, calls = stack.pop()
        explored += 1
        if explored > MAX_WALK or len(before) >= MAX_DEPTH or key in before:
            return None
        node = graph.nodes[key]
        chain = (*before, key)
        if node.kind in CALL_FIELDS or node.kind in {"SwitchToSuite", "SetSuiteIndex"}:
            if key not in descriptors:
                descriptors[key] = _describe(node, graph, outputs, params)
            detail = descriptors[key]
            if parallel and detail.get("to_suite") == params["SwitchSuite"]:
                ref = detail.get("inputs", {}).get("SuiteIndex")
                if isinstance(ref, dict) and ref.get("variable") == "SwitchSuite":
                    return {
                        "parallel_target": params["SwitchSuite"],
                        "switch": detail,
                        "witness": {
                            "nodes": list(chain),
                            "edges": list(edges),
                            "event": graph.nodes[chain[0]].kind,
                        },
                    }
            if not parallel and node.kind in CALL_FIELDS:
                if not detail["calls"]:
                    return None
                calls += tuple(detail["calls"])
        if edges and edges[-1][2] == link.leave:
            if not parallel:
                returns.setdefault(calls, {"nodes": list(chain), "edges": list(edges)})
            continue
        for edge in outgoing.get(key, ()):
            if key == start and edge.port != link.entry:
                continue
            current = [edge.port, edge.name, edge.input_pin, edge.input_name]
            stack.append((edge.target, chain, (*edges, current), calls))
    if len(returns) == 1 and (ordered := next(iter(returns))):
        return {
            "calls": list(ordered),
            "witness": returns[ordered],
            "actions": [n for n in descriptors.values() if "calls" in n],
        }
    return None


@dataclass(slots=True)
class NestedGraphs:
    assets: DataAssets
    graphs: dict[str, Graph] = field(default_factory=dict)

    def resolve(self, graph: Graph, suite: Suite) -> dict[int, dict]:
        result = {}
        for nid, link in graph.bindings.items():
            caller = graph.nodes[nid]
            if any(p.link and p.id != link.output_pin for p in caller.outputs):
                continue
            if caller.kind == "StartParallelGraph" and not caller.literal("SwitchSuite"):
                continue
            source = self.assets.scripts.get(link.name)
            if not source:
                continue
            try:
                if link.name not in self.graphs:
                    self.graphs[link.name] = read_graph(source.data, link.name)
                item = _resolve(self.graphs[link.name], link, caller, suite)
            except ScriptError:
                continue
            if item:
                result[nid] = {
                    "script": link.name,
                    "source": source.reference(),
                    "pins": [link.input_pin, link.entry, link.output_pin, link.leave],
                    **item,
                }
        return result
