"""Resolve a group-owned parallel graph with a separately armed trigger callback.

The setup path registers the trigger. The later event is a separate entry, not
a synchronous call or a guaranteed continuation of the opening dialogue.
"""

from __future__ import annotations

from ..sources.gameplay import Suite, group_triggers
from .flow import (
    _EVENTS,
    _OPAQUE,
    _SWITCHES,
    MAX_DEPTH,
    MAX_WALK,
    _edges,
    _variable_write,
    trace_graph,
)
from .relations import flow_id
from .script import read_graph
from .subgraphs import _entry
from .wiring import Pins, restore_graph, wiring


def _other_entry(graph, callback, writer):
    """The registration is not evidence for writes reachable via a different event."""
    edges, _ = _edges(graph)
    todo = [
        n.id
        for n in graph.nodes.values()
        if n.id != callback and (_EVENTS.fullmatch(n.kind) or n.kind == "ParallelGraphInput")
    ]
    visited = set()
    while todo:
        key = todo.pop()
        if key in visited:
            continue
        if key in (writer, callback):
            return True
        visited.add(key)
        todo.extend(e.target for e in edges.get(key, ()))
    return False


def _setup(graph, start, link):
    """Use a unique control path from the bound input to the matching output."""
    edges, _ = _edges(graph)
    found = None
    stack = [(start, (), ())]
    count = 0
    while stack:
        key, before, ports = stack.pop()
        count += 1
        if count > MAX_WALK or len(before) >= MAX_DEPTH or key in before:
            return None
        chain = (*before, key)
        for e in edges.get(key, ()):
            if key == start and e.port != link.entry:
                continue
            end = (*ports, [e.port, e.name, e.input_pin, e.input_name])
            if e.input_pin == link.leave:
                if found is not None:
                    return None
                found = {"nodes": [*chain, e.target], "edges": list(end)}
            else:
                stack.append((e.target, chain, end))
    return found


def _resolve(group, proof):
    parent = restore_graph(proof["caller"])
    graph = restore_graph(proof["child"])
    node = proof["node"]
    caller = parent.nodes[node]
    binding = parent.bindings[node]
    if (
        type(group) is not int
        or group <= 0
        or not parent.has_extensions
        or len(parent.nodes) != 2
        or proof["scope"] != [group, 0, parent.name]
        or proof["init"] != []
        or proof["override"] is not False
        or len(parent.bindings) != 1
        or caller.kind != "StartParallelGraph"
        or graph.has_extensions
        or graph.bindings
        or graph.name != binding.name
        or not any(p.id == binding.input_pin and p.name in ("In", "FlowIn") for p in caller.inputs)
        or not any(p.id == binding.output_pin and p.name == "FlowOut" for p in caller.outputs)
        or any(p.link for p in (*caller.inputs, *caller.outputs))
        or len({p.name for p in caller.inputs}) != len(caller.inputs)
        or any(n.kind in _OPAQUE | _SWITCHES for n in graph.nodes.values())
        or sum(n.kind == "ParallelGraphInput" for n in graph.nodes.values()) != 1
        or sum(n.kind == "ParallelGraphOutput" for n in graph.nodes.values()) != 1
    ):
        return None
    Pins(proof["caller"])
    ready = next(n for n in parent.nodes.values() if n.id != node)
    if ready.kind != "OnGroupReady" or [(p.name, p.link) for p in ready.outputs if p.link] != [
        ("Out", binding.input_pin)
    ]:
        return None
    start = _entry(graph, binding, True)
    if start is None or not (setup := _setup(graph, start, binding)):
        return None
    pins = Pins(proof["child"])
    flag = caller.literal("StoryTrigger")
    if (
        not isinstance(flag, str)
        or not flag
        or proof["triggers"].count(flag) != 1
        or caller.literal("StoryTriggerList") != [flag]
        or not {"StoryTrigger", "StoryTriggerList"} <= graph.defaults.keys()
    ):
        return None
    listeners = [
        n
        for n in setup["nodes"]
        if pins.kinds[n] == "StartTriggerListen"
        and pins.read(n, "TriggerNameFlag") == "StoryTrigger"
        and pins.read(n, "TriggerNameKeyList") == "StoryTriggerList"
    ]
    callbacks = [
        n
        for n, kind in pins.kinds.items()
        if kind == "Group_OnTriggerEnter" and pins.read(n, "TriggerNameFlag") == "StoryTrigger"
    ]
    if len(listeners) != 1 or len(callbacks) != 1:
        return None
    args = tuple((p.name, p.value) for p in caller.inputs if type(p.value) is int)
    instance = Suite(group, 0, graph.name, (flag,), (), args)
    flow = trace_graph(graph, instance, entries=(start, callbacks[0]))
    if flow["cycles"] or flow["truncated"]:
        return None
    nodes = {n["id"]: n for n in flow["nodes"]}
    writers = [n.id for n in graph.nodes.values() if _variable_write(n)]
    if len(writers) != 1 or _other_entry(graph, callbacks[0], writers[0]):
        return None
    paths = [p for p in flow["paths"] if p["nodes"][-1] == writers[0]]
    if (
        not paths
        or "to_variable" not in nodes[writers[0]]
        or not all(p["nodes"][0] == callbacks[0] and p["edges"][0][1] == "Out" for p in paths)
    ):
        return None
    for path in flow["paths"]:
        if path["nodes"][0] == start and path["nodes"] != setup["nodes"][: len(path["nodes"])]:
            return None
    if any("calls" in n and not n["calls"] for n in nodes.values()):
        return None
    flow.update(parallel=proof, setup=setup, listener=listeners[0], member_bindings=[], declared_suites=[])
    flow["id"] = flow_id(flow)
    return flow


def parallel_writer(data, suite, graph, asset, source):
    """Only a direct group-ready launch is supported. Ignore arbitrary nested calls."""
    if (
        not suite.empty_init
        or suite.index
        or suite.parameters
        or len(graph.nodes) != 2
        or len(graph.bindings) != 1
    ):
        return None
    key, binding = next(iter(graph.bindings.items()))
    node = graph.nodes[key]
    if node.kind != "StartParallelGraph" or binding.arguments or not node.literal("StoryTrigger"):
        return None
    child = data.scripts.get(binding.name)
    if not child or b"Quest_DefaultVar" not in child.data:
        return None
    try:
        program = read_graph(child.data, binding.name)
        proof = dict(
            scope=[suite.group, suite.index, suite.script],
            init=[],
            override=False,
            node=key,
            caller=wiring(graph),
            child=wiring(program),
            triggers=group_triggers(asset.data, suite.group),
            source=source.reference(),
        )
        if flow := _resolve(suite.group, proof):
            flow.update(group_source=asset.reference(), script_source=child.reference())
            return flow
    except (ValueError, KeyError, TypeError):
        return None
    return None


def check_parallel(flow):
    expected = _resolve(flow["group"], flow["parallel"])
    metadata = {"group_source", "script_source", "floors", "signal_links"}
    if not expected or {key: value for key, value in flow.items() if key not in metadata} != expected:
        raise ValueError("并行图的启动、触发区或任务变量写入无法复现")
