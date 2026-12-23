"""Outgoing quest tracking from a city chat, independently of how that chat started."""

from __future__ import annotations

from .dialogue_graph import control_graph, reverse_order
from .loading import tip_positions


def tracked_ids(node: dict, children: list, nodes: dict) -> list[int]:
    """Only a direct write of the listed ID on every branch proves the menu mapping."""
    branches = node.get("track", ())
    if not branches or len(children) != len(branches):
        return []
    result = []
    for (key, target), child in zip(branches, children):
        if tuple(target) != child or nodes.get(child) != {"set": {"TrackQuest": key}}:
            return []
        result.append(key)
    return result


def tracking_branches(proof, addr, nodes, edges, exits):
    """Stop at the write, a literal jump, or an actual terminal. Never infer fall-through."""
    children = edges[addr]
    result = []
    ids = tracked_ids(nodes[addr], children, nodes)
    if not ids:
        return result
    tips = tip_positions(proof)
    for key, write in zip(ids, children):
        entry = {"quest": key, "write_at": list(write)}
        result.append(entry)
        if not edges[write]:
            entry["after"] = "end"
            continue
        node = edges[write][0]
        if "jump" in nodes[node]:
            entry["jump_at"] = list(node)
            node = edges[node][0]
        if "boundary" in nodes[node]:
            entry["after"] = "boundary"
        elif node in exits and nodes[node] == {"say": []} and not edges[node]:
            entry.update(after="exit", exit_at=list(node), transition=exits[node])
            tip = tips.get(node)
            if tip and tip["original"] is None and tip["transition"] == exits[node]:
                entry["tip"] = tip["source_key"]
    return result


def quest_name(quests: dict, key: int) -> str:
    row = quests.get(key)
    if (
        not row
        or row.get("id") != key
        or row.get("kind") != 4
        or row.get("name_key") != f"QuestName_{key}"
        or not isinstance(row.get("name"), str)
    ):
        return ""
    return row["name"].strip()


def tracking_target(index, quests: dict, key: int) -> dict:
    """The initial objective is a reference only. The player may already be farther along."""
    target = {"quest": key}
    if not (name := quest_name(quests, key)):
        return target
    target["name"] = name
    children = [v for v in index.steps.values() if v.get("parent") == key]
    roots = [v for v in children if v.get("offset") == 0]
    if len(roots) != 1:
        return target
    start = roots[0]
    step = start["id"]
    row = quests.get(step, {})
    if (
        start.get("parent_name") == name
        and start.get("open_start") is True
        and start.get("city_path", {}).get("previous") == []
        and all(v.get("chain") == step for v in children)
        and row.get("id") == step
        and row.get("previous") == []
        and row.get("target_key") == f"QuestTarget_{step}"
        and isinstance(row.get("target"), str)
        and row["target"].strip()
    ):
        target.update(first_step=step, objective=row["target"])
    return target


def tracking_sources(index, key: int, side: str | None) -> list[str]:
    """Find an actual menu arm, never an arbitrary occurrence of a quest ID or variable."""
    result = []
    for token, item in index.media.items():
        if item.get("kind") != "Chat" or not item.get("dialogue"):
            continue
        for route in (side,) if side else ("F", "M"):
            proof = item["dialogue"][item["assets"][route]]
            sections = proof["sections"]
            if not any(k == key for group in sections for node in group for k, _ in node.get("track", ())):
                continue
            nodes, edges = control_graph(sections, route)
            if any(
                key in tracked_ids(nodes[addr], edges[addr], nodes)
                for addr in reverse_order(edges)
                if "track" in nodes[addr]
            ):
                result.append(token)
                break
    return result
