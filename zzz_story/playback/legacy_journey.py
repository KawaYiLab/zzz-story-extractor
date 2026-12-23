"""Locate early commissions on the Journey map without bridging disconnected task chains."""

from __future__ import annotations

from collections import defaultdict

from ..sources.playback_tables import Condition, GameplayTables
from ..story.quests import QuestGraph
from .relations import condition


def journey_details(tables: GameplayTables, key: int) -> dict:
    if not (data := tables.journey_details.get(key)):
        return {}
    return {**data, **{field: condition(data[field], tables) for field in ("activation", "completion")}}


def check_journey(index, tables: GameplayTables) -> None:
    for row in index.journey.values():
        if "kind" not in row:
            continue
        for field in ("activation", "completion"):
            proof = row[field]
            for term in proof["terms"]:
                if "kind" not in term:
                    continue
                value = Condition(term["kind"], term["arguments"])
                if tables.conditions.setdefault(term["id"], value) != value:
                    raise ValueError("旅程条件与任务配置不符")
            if condition(proof["expression"], tables) != proof:
                raise ValueError("旅程条件无法重现")


def milestones(index, graph: QuestGraph) -> dict[int, dict]:
    """A journey link needs a quest jump, both label keys and an explicit completion test."""
    candidates = defaultdict(list)
    for key, step in index.steps.items():
        for link in step.get("legacy", ()):
            if mission := link.get("mission"):
                quest = graph.nodes[mission]
                if quest.name_key and quest.description_key:
                    candidates[quest.name_key, quest.description_key].append((key, mission))
    result = {}
    for jid, row in index.journey.items():
        if row.get("kind") != 2 or not row["chapter"] or row["completion"]["logic"] != "single":
            continue
        term = row["completion"]["terms"][0]
        if term.get("kind") != 3014 or term.get("state") != 3:
            continue
        matches = []
        for key, mission in candidates[row["name_key"], row["description_key"]]:
            parent = index.steps[key]["parent"]
            if term["quest"] not in (key, mission) or not (key in row["quests"] or parent in row["quests"]):
                continue
            matches.append({"step": key, "mission": mission, "condition": term["id"]})
        if len(matches) == 1:
            result[jid] = matches[0]
    return result


def chapter_milestones(index, episodes: list[int], keys: list[int]) -> list[dict]:
    """Read the unique forward chain within the same journey chapter and resource group."""
    if not index.legacy or not episodes:
        return []
    packs = {g for e in episodes for g in index.episodes[e].get("tape", {}).get("resource_groups", ())}
    if not packs:
        return []
    primary = {index.steps[k]["chain"] for k in keys}
    selected = []
    for node in index.journey.values():
        if node.get("kind") != 1 or not node.get("chapter"):
            continue
        visited = set()
        order = []
        current = node
        while current and current.get("chapter") == node["chapter"]:
            if current["id"] in visited or len(current["next"]) > 1:
                order = []
                break
            visited.add(current["id"])
            if point := current.get("milestone"):
                step = index.steps[point["step"]]
                if packs.intersection(step.get("resource_groups", ())):
                    order.append({"node": current["id"], **point})
            current = index.journey.get(current["next"][0]) if current["next"] else None
        if any(index.steps[v["step"]]["chain"] in primary for v in order):
            selected.append(order)
    return selected[0] if len(selected) == 1 else []


def chapter_reward(index, points: list[dict]) -> dict | None:
    """Find a unique Journey chapter start and a reward right after the final commission.

    A reward may require a specific step or an entire parent. Preserve this
    distinction even if the last step of the parent is known.
    """
    if not points:
        return None
    last = points[-1]
    marker = index.journey[last["node"]]
    if len(marker["next"]) != 1 or not (end := index.journey.get(marker["next"][0])):
        return None
    chapter = marker["chapter"]
    if end.get("kind") != 4 or end.get("chapter") != chapter or end.get("name_key") != "Journey_ChapterReward":
        return None
    test = end["completion"]
    if test["logic"] != "single" or len(test["terms"]) != 1:
        return None
    term = test["terms"][0]
    if term.get("kind") != 3014 or term.get("state") != 3 or not term.get("quest"):
        return None
    starts = [n for n in index.journey.values() if n.get("chapter") == chapter and n.get("kind") == 1]
    if len(starts) != 1:
        return None
    node = starts[0]
    visited = set()
    while node["id"] != marker["id"]:
        if node["id"] in visited or len(node["next"]) != 1 or node.get("kind") == 4:
            return None
        visited.add(node["id"])
        node = index.journey.get(node["next"][0])
        if not node or node.get("chapter") != chapter:
            return None
    if visited.intersection(end["next"]) or end["id"] in end["next"] or marker["id"] in end["next"]:
        return None
    return {
        "start": starts[0]["id"],
        "end": end["id"],
        "via": last["step"],
        "quest": term["quest"],
        "condition": term["id"],
    }


def reward_step(index, reward: dict) -> int | None:
    """Allow a separate task chain in the same pack. Never invent a handoff."""
    point = index.steps[reward["via"]]
    step = index.steps.get(reward["quest"])
    if step and step["parent"] and set(point["resource_groups"]).intersection(step["resource_groups"]):
        return step["id"]
    return None


def arrange_tracks(tracks: list[list[int]], points: list[dict]) -> list[list[int]]:
    """Reorder entire chains only for a complete monotone set of independent markers."""
    if len(tracks) < 2 or not points:
        return tracks
    positions = {k: (t, j) for t, chain in enumerate(tracks) for j, k in enumerate(chain)}
    seen = []
    last = None
    for marker in points:
        if marker["step"] not in positions:
            continue
        t, j = positions[marker["step"]]
        if not seen or seen[-1] != t:
            if t in seen:
                return tracks
            seen.append(t)
        elif last is not None and j <= last:
            return tracks
        last = j
    return [tracks[t] for t in seen] if len(seen) == len(tracks) else tracks
