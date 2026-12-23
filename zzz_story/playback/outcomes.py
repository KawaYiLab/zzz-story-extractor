"""Relate a player's choices to a later script branch, without scoring options by their wording."""

from __future__ import annotations

from ..sources.city_ui import ui_positions
from .city_games import game_labels
from .dialogue import script_reading
from .dialogue_graph import control_graph, reverse_order
from .result_pins import accepts

# A solution is a list of alternative sequences of (address, branch index).
# () accepts no paths, ((),) accepts every path. None means insufficient proof.
_ALL = ((),)
_FINISH = {"OnUIClose", "OnFinish", "OnEndFinish"}


def _combine(address, arms):
    if any(v is None for v in arms):
        return None
    if all(v == arms[0] for v in arms):
        return arms[0]
    if sum(map(len, arms)) > 32:
        return None
    return tuple(((address, number), *rest) for number, arm in enumerate(arms) for rest in arm)


def choices_for_exit(item: dict, side: str, test: dict, port: str) -> tuple | None:
    """Keep the final write to the requested name along each path.

    Propagating over the DAG in reverse avoids enumerating the product of
    unrelated choices. Identical outcomes collapse at each decision.
    """
    if "dialogue" not in item:
        return None
    script = item["dialogue"][item["assets"][side]]
    nodes, links = control_graph(script["sections"], side)
    name = test["dialogue_result"]["key"]
    values = {n["set"][name] for n in nodes.values() if name in n.get("set", {})}
    if not values or len(values) > 32:
        return None
    values.add(None)
    result = {}
    for address in reverse_order(links):
        exits = links[address]
        writes = nodes[address].get("set", {})
        for previous in values:
            value = writes.get(name, previous)
            if exits:
                answer = _combine(address, [result[child, value] for child in exits])
            elif value is None or address[0] < 0:
                answer = None
            else:
                allowed = accepts(test, port, value)
                answer = None if allowed is None else _ALL if allowed else ()
            result[address, previous] = answer
    return result[(0, 0), None]


def path_tests(nodes: dict, path: dict):
    """Match a test only to the earlier call on this exact event path."""
    visited = {}
    for key, edge in zip(path["nodes"], path["edges"]):
        node = nodes[key]
        if proof := node.get("dialogue_result"):
            source = proof["source"]
            if source in visited and visited[source] in _FINISH and len(nodes[source]["calls"]) == 1:
                yield source, node, edge[1]
        visited[key] = edge[1]


def choices_for_nodes(proof: dict, side: str, addresses: list, *, avoid: bool = False) -> tuple | None:
    """Choices reaching any listed action, or avoiding them within the known script."""
    targets = {tuple(address) for address in addresses}
    nodes, edges = control_graph(proof["sections"], side)
    if any("return" in n for n in nodes.values()):
        return None
    result = {}
    for address in reverse_order(edges):
        if address in targets:
            result[address] = () if avoid else _ALL
        elif edges[address]:
            result[address] = _combine(address, [result[child] for child in edges[address]])
        else:
            result[address] = _ALL if avoid else ()
    return result[0, 0]


def choice_text(item: dict, rows: dict, side: str, answer: tuple) -> str:
    proof = item["dialogue"][item["assets"][side]]
    section = proof["sections"]
    interfaces = ui_positions(proof)
    labels = {
        (r["_address"], r["_choice"] - 1): r["text"] for r in script_reading(item, rows, side) if r["_choice"]
    }
    alternatives = []
    for solution in answer:
        steps = []
        for (s, n), pos in solution:
            node = section[s][n]
            if "options" in node:
                steps.append(f"选「{labels[(s, n), pos]}」")
            elif "confirm" in node:
                steps.append(("确认", "取消")[pos])
            elif "ui" in node or "message" in node:
                outcomes = game_labels(proof, interfaces.get((s, n)))
                steps.append(outcomes[pos] if outcomes else f"界面分支 {pos + 1}")
            elif "track" in node:
                steps.append(f"任务追踪分支 {pos + 1}")
        alternatives.append(" → ".join(steps))
    return " 或 ".join(alternatives)


def continuation_notes(section, media: dict, rows: dict | None, side: str | None) -> dict[int, str]:
    """A displayed path can have multiple proofs. All must require the same choice."""
    if not rows or not side or not section.nodes:
        return {}
    nodes = {n["id"]: n for n in section.first.flow["nodes"]}
    options = []
    for event in section.events:
        notes = {}
        for source, test, port in path_tests(nodes, event.path):
            item = media[nodes[source]["calls"][0]]
            answer = choices_for_exit(item, side, test, port)
            if answer and answer != _ALL:
                notes.setdefault(source, []).append(choice_text(item, rows, side, answer))
        options.append({key: " 且 ".join(dict.fromkeys(parts)) for key, parts in notes.items()})
    return {key: value for key, value in options[0].items() if all(v.get(key) == value for v in options)}


def outcome_counts(index) -> dict:
    tests = set()
    linked = set()
    for fid, flow in index.flows.items():
        if not any("dialogue_result" in n for n in flow["nodes"]):
            continue
        nodes = {n["id"]: n for n in flow["nodes"]}
        for path in flow["paths"]:
            for source, test, port in path_tests(nodes, path):
                item = index.media[nodes[source]["calls"][0]]
                key = fid, test["id"]
                tests.add(key)
                sides = (path["route"],) if path.get("route") else ("F", "M")
                if all(choices_for_exit(item, side, test, port) not in (None, (), _ALL) for side in sides):
                    linked.add(key)
    return {"dialogue_result_tests": len(tests), "dialogue_result_choices": len(linked)}
