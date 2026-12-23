"""Keep static event paths distinct. A callback is an entry, not the next row of a script."""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, replace

from ..sources.gameplay import Suite
from .result_pins import result_binding
from .script import Action, Graph, ScriptError
from .targets import CALL_FIELDS, action_targets

_SWITCHES = {"SwitchToSuite", "SetSuiteIndex", "ReloadSuite"}
_EVENTS = re.compile(
    r"(?:On[A-Z]\w*|Group_On[A-Z]\w*|Chat_OnUIClosed|OnGoing_OnFinish|Interact_OnInteracting"
    r"|CustomEventNode|CommonEventNode)\Z"
)
_FLOW_INPUT = re.compile(r"(?:In|FlowIn|In_[0-9]+)\Z")
_OPAQUE = {"SubGraphNode", "StartParallelGraph", "MergeBothNode"}
_TRACK = {"AddTrackReplace", "RemoveTrackReplace"}
MAX_WALK = 20_000
MAX_DEPTH = 256


@dataclass(frozen=True, slots=True)
class Edge:
    port: int
    name: str
    target: int
    input_pin: int
    input_name: str


def _edges(graph: Graph) -> tuple[dict[int, list[Edge]], int]:
    pins = {}
    for node in graph.nodes.values():
        for pin in node.inputs:
            if pin.id in pins:
                raise ScriptError("duplicate input pin")
            pins[pin.id] = node.id, pin.name
    outgoing = defaultdict(list)
    unsupported = 0
    for node in graph.nodes.values():
        for pin in node.outputs:
            if not pin.link:
                continue
            if pin.link not in pins:
                raise ScriptError(f"unresolved output pin {node.id}.{pin.id}")
            target, name = pins[pin.link]
            if not _FLOW_INPUT.fullmatch(name):
                # A reset/break or data pin is not entry into the target action.
                unsupported += 1
                continue
            outgoing[node.id].append(Edge(pin.id, pin.name, target, pin.link, name))
    return outgoing, unsupported


def _config(node: Action, graph: Graph, outputs: dict[int, Action], params: dict[str, int]) -> dict:
    values = {}
    for pin in node.inputs:
        if pin.link:
            source = outputs.get(pin.link)
            ref = {"from_pin": pin.link}
            if node.kind == "IfNode" and source and source.kind == "CharacterIsMale":
                if any(p.id == pin.link and p.name == "IsMale" for p in source.outputs):
                    ref["male_node"] = source.id
            if source and source.kind == "GetVariableNode":
                name = source.literal("Name")
                if isinstance(name, str):
                    ref.update(variable=name, default=graph.defaults.get(name))
                    if name in params:
                        ref["parameter"] = params[name]
            values[pin.name] = ref
        elif pin.value is not None:
            values[pin.name] = pin.value
    return values


def _constant_params(graph: Graph, suite: Suite) -> dict[str, int]:
    """Only use explicit instance arguments with an unmodified graph-local variable."""
    if not suite.parameters or graph.has_extensions:
        return {}
    params = {name: value for name, value in suite.parameters if name in graph.defaults}
    for node in graph.nodes.values():
        if node.kind == "SetVariableNode":
            name = node.literal("Name")
            if not isinstance(name, str):
                return {}
            params.pop(name, None)
    return params


def _describe(node: Action, graph: Graph, outputs: dict[int, Action], params: dict[str, int]) -> dict:
    result = {"id": node.id, "kind": node.kind}
    if (
        _EVENTS.fullmatch(node.kind)
        or node.kind in _SWITCHES | _TRACK | _OPAQUE
        or node.kind in CALL_FIELDS
        or node.kind
        in {
            "IfNode",
            "GetQuestStatus",
            "MonsterLeftCheck",
            "SendEntityAbilityCustomEvent",
            "StartTriggerListen",
            "WriteGroupStateNode",
            "ReadGroupStateNode",
            "WaitNode",
            "StartTeleport",
            "Switch_IntNode",
            "DoNNode",
            "ActiveBackStageMember",
        }
    ):
        result["inputs"] = _config(node, graph, outputs, params)
    if node.kind in CALL_FIELDS or node.kind in _SWITCHES:
        # Retain the original wire and variable name in the proof.
        args = result["inputs"]
        node = replace(
            node,
            inputs=tuple(
                replace(pin, link=0, value=args[pin.name]["parameter"])
                if pin.link and isinstance(args.get(pin.name), dict) and "parameter" in args[pin.name]
                else pin
                for pin in node.inputs
            ),
        )
    if node.kind in CALL_FIELDS:
        calls, problem = action_targets(node)
        result["calls"] = calls
        if node.kind in {"StartChatNew", "StartGal"}:
            pins = [p.id for p in node.outputs if p.name == "Specials"]
            if len(pins) == 1:
                result["specials_pin"] = pins[0]
        if problem:
            result["unresolved"] = problem
    if node.kind in _SWITCHES:
        target = node.literal("SuiteIndex")
        if type(target) is int and target > 0:
            result["to_suite"] = target
        else:
            result["unresolved"] = "dynamic_suite"
    if node.kind == "WriteGroupStateNode" and node.literal("Key") == "Quest_DefaultVar":
        if type(target := node.literal("Value")) is int:
            result["to_variable"] = target
        else:
            result["unresolved"] = "dynamic_variable"
    if node.kind in {"Switch_IntNode", "IfNode"}:
        if proof := result_binding(node, outputs):
            result["dialogue_result"] = proof
    return result


def path_route(nodes: dict[int, dict], path: dict, callbacks: dict[int, str] | None = None) -> str | None:
    """Only a directly connected CharacterIsMale.IsMale predicate selects a route."""
    seen = set()
    routes = set()
    if callbacks and (side := callbacks.get(path["nodes"][0])):
        routes.add(side)
    for key, edge in zip(path["nodes"], path["edges"]):
        node = nodes[key]
        if node["kind"] == "IfNode" and edge[1] in ("OnTrue", "OnFalse"):
            ref = node["inputs"].get("Condition")
            if isinstance(ref, dict) and ref.get("male_node") in seen:
                if nodes[ref["male_node"]]["kind"] == "CharacterIsMale":
                    routes.add("M" if edge[1] == "OnTrue" else "F")
        seen.add(key)
    return routes.pop() if len(routes) == 1 else None


def member_routes(nodes: dict[int, dict], group: int, activation: dict) -> dict[int, str]:
    """Require complementary activations of two initially hidden members of this exact suite."""
    paths = activation["paths"]
    if len(paths) != 2 or paths[0]["nodes"][:-1] != paths[1]["nodes"][:-1]:
        return {}
    enabled = {}
    for path in paths:
        ids = path["nodes"]
        if len(ids) < 4 or path["opaque"] or nodes[ids[0]]["kind"] != "OnSuiteReady":
            return {}
        check, branch, action = [nodes[key] for key in ids[-3:]]
        cond = branch.get("inputs", {}).get("Condition")
        if (
            check["kind"] != "CharacterIsMale"
            or branch["kind"] != "IfNode"
            or not isinstance(cond, dict)
            or cond.get("male_node") != check["id"]
            or action["kind"] != "ActiveBackStageMember"
            or not path["edges"]
        ):
            return {}
        side = {"OnTrue": "M", "OnFalse": "F"}.get(path["edges"][-1][1])
        if not side or path_route(nodes, path) != side:
            return {}
        members = action["inputs"].get("ConfigIDList")
        if not isinstance(members, list) or len(members) != 1:
            return {}
        key = members[0]
        if type(key) is not int or key <= 0 or activation["backstage"].count(key) != 1:
            return {}
        enabled[key] = side
    if set(enabled.values()) != {"M", "F"}:
        return {}
    by_event = defaultdict(dict)
    for node in nodes.values():
        if node["kind"] != "OnEventCallBack":
            continue
        inputs = node["inputs"]
        key, event = inputs.get("ConfigIDIn"), inputs.get("EventName")
        if type(key) is int and key in enabled and inputs.get("GroupIDIn") in (None, 0, group):
            if event in ("InteractStart", "InteractEnd"):
                by_event[event][node["id"]] = enabled[key]
    return {k: v for events in by_event.values() if set(events.values()) == {"M", "F"} for k, v in events.items()}


def _path(chain: tuple, edges: tuple, nodes: dict) -> dict:
    path = {
        "nodes": list(chain),
        "edges": [[e.port, e.name, e.input_pin, e.input_name] for e in edges],
        "opaque": [key for key in chain if nodes[key]["kind"] in _OPAQUE],
    }
    path["route"] = path_route(nodes, path)
    return path


def _variable_write(node: Action) -> bool:
    return node.kind == "WriteGroupStateNode" and node.literal("Key") == "Quest_DefaultVar"


def trace_graph(
    graph: Graph,
    suite: Suite,
    nested: dict[int, dict] | None = None,
    *,
    entries: tuple[int, ...] | None = None,
) -> dict:
    """Trace connected flow pins to callbacks, calls and transitions, never list order.

    Paths are local to a single event invocation. Independent events, sibling
    arms, completion callbacks and parallel work must not be spliced together.
    """
    outgoing, unsupported = _edges(graph)
    nested = nested or {}
    params = _constant_params(graph, suite)
    outputs = {p.id: node for node in graph.nodes.values() for p in node.outputs}
    roots = entries if entries is not None else [n.id for n in graph.nodes.values() if _EVENTS.fullmatch(n.kind)]
    descriptions = {}
    paths = []
    activations = []
    visited = set()
    seen_paths = set()
    cycles = 0
    truncated = False
    walked = 0
    # A shared suffix can legitimately be reached from two different pins.
    # Retain both paths, stop cycles locally and keep path expansion bounded.
    for entry in roots:
        stack = [(entry, (), ())]
        while stack:
            current, prior, edges = stack.pop()
            if current in prior:
                cycles += 1
                continue
            walked += 1
            if walked > MAX_WALK or len(prior) >= MAX_DEPTH:
                truncated = True
                break
            chain = (*prior, current)
            visited.add(current)
            node = graph.nodes[current]
            if node.kind == "ActiveBackStageMember" and len(activations) < 3:
                activations.append((chain, edges))
            following = outgoing.get(current, ())
            # SetSuiteIndex also has a normal continuation. Keep its own endpoint
            # and trace the wired callbacks independently, including later switches.
            exit_node = node.kind in _SWITCHES and node.kind != "SetSuiteIndex"
            if following and not exit_node:
                for link in reversed(following):
                    if node.kind == "SetSuiteIndex" and link.name not in {"FlowOut", "Success", "Fail"}:
                        continue
                    stack.append((link.target, chain, (*edges, link)))
                if (
                    node.kind != "SetSuiteIndex"
                    and not _variable_write(node)
                    and "parallel_target" not in nested.get(current, {})
                ):
                    continue
            wanted = [
                pos
                for pos, key in enumerate(chain)
                if graph.nodes[key].kind in CALL_FIELDS
                or graph.nodes[key].kind in _SWITCHES
                or _variable_write(graph.nodes[key])
                or key in nested
            ]
            if not wanted:
                continue
            # Discard trailing administrative work after the last call.
            end = wanted[-1]
            chain = chain[: end + 1]
            edges = edges[:end]
            signature = chain, tuple(edge.port for edge in edges)
            if signature in seen_paths:
                continue
            seen_paths.add(signature)
            for key in chain:
                if key not in descriptions:
                    descriptions[key] = _describe(graph.nodes[key], graph, outputs, params)
                    if key in nested:
                        descriptions[key]["nested"] = nested[key]
                        if "calls" in nested[key]:
                            descriptions[key]["calls"] = nested[key]["calls"]
            paths.append(_path(chain, edges, descriptions))
        if truncated:
            break

    proof = {}
    if (
        len(activations) == 2
        and suite.backstage
        and not truncated
        and not graph.has_extensions
        and sum(n.kind == "ActiveBackStageMember" for n in graph.nodes.values()) == 2
    ):
        # This setup is evidence for the callback, not a new playback path.
        setup = descriptions.copy()
        for chain, _ in activations:
            for key in chain:
                if key not in setup:
                    setup[key] = _describe(graph.nodes[key], graph, outputs, params)
        activation = {
            "backstage": list(suite.backstage),
            "paths": [_path(chain, edges, setup) for chain, edges in activations],
        }
        if callbacks := member_routes(setup, suite.group, activation):
            descriptions = setup
            proof = {"member_activation": activation}
            for path in paths:
                path["route"] = path_route(descriptions, path, callbacks)

    # A loop can contain a media node before the back edge. It must remain
    # visible as unresolved rather than disappearing from coverage counts.
    for node in descriptions.values():
        if binding := node.get("dialogue_result"):
            origin = descriptions.get(binding["source"])
            if not origin or origin.get("specials_pin") != binding["operations"][0]["input"]:
                del node["dialogue_result"]
    detached = []
    for node in graph.nodes.values():
        if node.id in descriptions or (
            node.kind not in CALL_FIELDS and node.kind not in _SWITCHES and not _variable_write(node)
        ):
            continue
        value = _describe(node, graph, outputs, params)
        value["reason"] = "cycle_or_limit" if node.id in visited else "no_event_path"
        detached.append(value)
    return {
        **proof,
        "script": graph.name,
        "group": suite.group,
        "suite": suite.index,
        "nodes": sorted(descriptions.values(), key=lambda item: item["id"]),
        "paths": paths,
        "unplaced": detached,
        "bubble_bindings": [{"member": k, "media": f"perform:{v}"} for k, v in suite.bubbles],
        "trigger_keys": list(suite.trigger_keys),
        "cycles": cycles,
        "truncated": truncated,
        "uninterpreted_inputs": unsupported,
        "has_extensions": graph.has_extensions,
        "node_count": len(graph.nodes),
    }
