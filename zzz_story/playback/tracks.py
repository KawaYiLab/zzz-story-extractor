"""Order task segments using completion gates, independently of the replay catalog."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass

from .evidence import Evidence


def threshold(condition: dict) -> int | None:
    if condition["logic"] == "single":
        (term,) = condition["terms"]
        if term.get("state") == 3:
            return term.get("quest")
    return None


def _journey_path(index: Evidence, before: int, after: int) -> list[int]:
    """Walk through intervening non-quest nodes, stopping at a branch or another jump."""
    path = [before]
    while True:
        current = index.journey.get(path[-1])
        if not current or len(current["next"]) != 1:
            return []
        target = current["next"][0]
        if target in path:
            return []
        path.append(target)
        if target == after:
            return path
        if target not in index.journey or index.journey[target]["quests"]:
            return []


def _journey_edge(index: Evidence, previous: dict, head: dict) -> list[int]:
    """Return the journey node(s) containing this pair of consecutive parents."""
    parent = previous["parent"]
    for node in head["journey_nodes"]:
        row = index.journey.get(node)
        if not row or head["parent"] not in row["quests"]:
            continue
        pos = row["quests"].index(head["parent"])
        if pos:
            if row["quests"][pos - 1] == parent:
                return [node]
            continue
        for before in previous["journey_nodes"]:
            other = index.journey.get(before)
            if other and other["quests"] and other["quests"][-1] == parent:
                if path := _journey_path(index, before, node):
                    return path
    return []


def _handoff(index: Evidence, previous: dict, head: dict, packs: set[int]) -> dict | None:
    if not previous.get("open_end") or not head.get("open_start"):
        return None
    if not previous["parent"] or not head["parent"] or head["parent"] == previous["parent"]:
        return None
    journey = _journey_edge(index, previous, head)
    shared = packs.intersection(previous.get("resource_groups", ()), head.get("resource_groups", ()))
    if not journey:
        # Membership identifies the chapter, never the order. With two
        # explicit journey positions, do not bypass a conflicting jump list.
        if not shared or (previous["journey_nodes"] and head["journey_nodes"]):
            return None
    return {
        "previous": previous["id"],
        "next": head["id"],
        "requires": threshold(head["activation"]),
        "condition": head["activation"]["terms"][0]["id"],
        "journey": journey,
        "resource_groups": sorted(shared),
    }


@dataclass(slots=True)
class OrderedTracks:
    tracks: list[list[int]]
    independent: list[int]
    handoffs: list[dict]
    related: list[int]


def ordered_tracks(
    index: Evidence,
    by_chain: dict[int, list[int]],
    anchors: set[int],
    children: set[int],
    episodes: list[int],
) -> OrderedTracks:
    """Extend a chapter only along exact gates, respecting real branch boundaries."""
    packs = {group for eid in episodes for group in index.episodes[eid].get("tape", {}).get("resource_groups", ())}
    gates = {threshold(index.steps[e]["completion"]) for e in episodes if e in index.steps} - {None}
    wanted = {index.steps[q]["chain"] for q in anchors}
    related = []
    # The same asset can be reused in a test, an event or a later chapter.
    # When a tape has a known resource group, text reuse alone is insufficient.
    # A gate or journey may still explicitly include a parent without a pack.
    if packs:
        for start in sorted(wanted):
            steps = [index.steps[k] for k in by_chain[start]]
            if any(
                step["id"] in gates
                or step["parent"] in gates
                or packs.intersection(step.get("resource_groups", ()))
                or (not step.get("resource_groups") and step["journey_nodes"])
                for step in steps
            ):
                continue
            wanted.remove(start)
            related.append(start)
    candidates = {}
    for start, keys in by_chain.items():
        if start not in wanted and (
            start in children or packs.isdisjoint(index.steps[start].get("resource_groups", ()))
        ):
            continue
        candidates[start] = sorted(keys, key=lambda key: index.steps[key]["offset"])

    parents = defaultdict(list)
    ends = {}
    for start, keys in candidates.items():
        tail = index.steps[keys[-1]]
        if tail["parent"]:
            parents[tail["parent"]].append(start)
        ends[keys[-1]] = start
    # An isolated objective of an otherwise linked parent has no determined
    # position within that parent. Never insert it between two other steps.
    primary = {}
    for parent, starts in parents.items():
        linked = [start for start in starts if len(candidates[start]) > 1]
        if len(linked or starts) == 1:
            primary[parent] = (linked or starts)[0]
    for gate in gates:
        if gate in primary:
            wanted.add(primary[gate])

    edges = defaultdict(list)
    neighbours = defaultdict(set)
    for start, keys in candidates.items():
        head = index.steps[start]
        required = threshold(head["activation"])
        if required is None:
            continue
        source = ends.get(required, primary.get(required))
        if source is None or start == source:
            continue
        previous = index.steps[candidates[source][-1]]
        proof = _handoff(index, previous, head, packs)
        if proof:
            edges[source].append((start, proof))
            neighbours[source].add(start)
            neighbours[start].add(source)

    pending = list(wanted)
    while pending:
        for peer in neighbours[pending.pop()]:
            if peer not in wanted:
                wanted.add(peer)
                pending.append(peer)
    known = {index.steps[k]["parent"] for start in wanted for k in candidates[start] if index.steps[k]["parent"]}
    following = {k: edges[k][0] for k in wanted if len(edges[k]) == 1}
    roots = wanted - {peer for peer, _ in following.values()}
    visited = set()
    tracks = []
    separate = []
    handoffs = []
    for start in by_chain:
        if start not in roots:
            continue
        track = []
        current = start
        while current not in visited:
            visited.add(current)
            track.extend(candidates[current])
            if current not in following:
                break
            current, proof = following[current]
            handoffs.append(proof)
        if len(track) > 1:
            tracks.append(track)
        else:
            separate.append(start)
    # A cycle or an unanchored singleton cannot be used as a bridge.
    for start, keys in by_chain.items():
        if start in visited or start in children:
            continue
        if len(keys) == 1 and index.steps[start]["parent"] in known:
            separate.append(start)
        elif start in wanted:
            tracks.append(candidates[start])
    return OrderedTracks(tracks, separate, handoffs, related)
