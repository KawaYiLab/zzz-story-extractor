"""Keep Journey jumps, progress checks and the actual mission gates distinct."""

from __future__ import annotations

from collections import defaultdict

from ..sources.season_tasks import _state
from .city_route import commission


def _rule(rule, step, mission, tasks):
    """A condition points at the tested quest, which may differ from the jump."""
    for state in (0, 1, 3):
        if not (pair := _state(rule, state)):
            continue
        target, condition = pair
        if target == mission:
            scope = "mission"
        elif target in tasks and (
            target == step
            or tasks[target].get("parent") == tasks[step].get("parent") is not None
        ):
            scope = "step"
        else:
            return None
        return dict(quest=target, scope=scope, condition=condition, state=state)
    return None


def _point(node, tasks, names):
    mark = node["milestone"]
    step, mission = mark["step"], mark["mission"]
    task = tasks[step]
    jumps = node.get("quests", ())
    links = [r for r in task["commissions"] if r.get("mission") == mission]
    if len(links) != 1 or len(jumps) != 1 or jumps[0] not in (step, task.get("parent")):
        return None
    finish = _rule(node["completion"], step, mission, tasks)
    if (
        not finish
        or finish["condition"] != mark["condition"]
        or finish["state"] != 3
        or finish["quest"] not in (mission, step)
    ):
        return None
    return {
        "journey": node["id"],
        "step": step,
        "mission": mission,
        "name": names.get(mission, {}).get("name", ""),
        "jump": {"scope": "step" if jumps[0] == step else "parent", "id": jumps[0]},
        "activation": _rule(node["activation"], step, mission, tasks),
        "completion": finish,
        "battles": links[0]["battles"],
        "by_completion": links[0]["by_completion"],
        "next": node["next"],
    }


def attach_journey(index, rows, names):
    """Project independently verified Journey milestones onto the exported task index.

    A stricter match also proves adjacency, the earlier commission reference,
    the same condition ID in both tables, and one unique battle. Older maps
    often test the city step instead, or jump to its parent.
    """
    tasks = {r["step"]: r for r in rows}
    _progress_evidence(index.diagnostics.get("city_objectives", {}), tasks)
    points = defaultdict(list)
    for node in index.journey.values():
        step = node.get("milestone", {}).get("step")
        if step in tasks and (point := _point(node, tasks, names)):
            points[step].append(point)
    for step, items in points.items():
        task = tasks[step]
        task["journey_milestones"] = items
        previous = task.get("city_path", {}).get("previous", ())
        if len(items) != 1 or len(previous) != 1 or not items[0]["activation"]:
            continue
        point = items[0]
        if (
            point["activation"]["quest"] != previous[0]
            or point["completion"]["scope"] != "mission"
        ):
            continue
        try:
            verified = commission(index, previous[0], step)
        except ValueError:
            # A weaker Journey link is still useful on its own.
            continue
        if verified["journey"] == point["journey"]:
            task["journey_commission"] = verified


def _progress_evidence(report, tasks):
    """PsTask lists are independent witnesses. Clue availability is not playback."""
    for group in report.get("checkpoints", ()):
        steps = group["steps"]
        if not steps or len(set(steps)) != len(steps) or not set(steps) <= tasks.keys():
            continue
        for n, key in enumerate(steps, 1):
            tasks[key].setdefault("checkpoints", []).append(
                dict(id=group["id"], key=group["key"], position=n, total=len(steps))
            )
    missions = defaultdict(list)
    for task in tasks.values():
        for link in task["commissions"]:
            if link.get("by_completion") and link.get("mission"):
                missions[link["mission"], link["condition"]].append(task["step"])
    for clue in report.get("clues", ()):
        if clue.get("state") != 3:
            continue
        if clue["scope"] == "mission":
            matches = missions[clue["quest"], clue["condition"]]
            if len(matches) != 1:
                continue
            key = matches[0]
        elif clue["scope"] == "step" and clue["quest"] in tasks:
            key = clue["quest"]
        else:
            continue
        tasks[key].setdefault("clue_gates", []).append(clue)
