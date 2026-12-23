"""Whole replay tapes unlocked by alternative city paths, outside the chapter reading."""

from __future__ import annotations

from .archive import entry_kind, tape_groups
from .branch_progress import _state, _terms, paired_check
from .city_travel import _adjacent
from .reading_sources import source_scene


def alternate_gates(step):
    """An OR on completion alone cannot prove the opening condition of a recording."""
    rule = step.get("activation", {})
    if rule.get("logic") != "any" or rule != step.get("completion"):
        return ()
    result = []
    for term in _terms(rule):
        gate = _state(term)
        if not gate or gate["kind"] != 3014 or gate["state"] != 3:
            return ()
        result.append(gate["step"])
    return tuple(result) if len(result) >= 2 and len(set(result)) == len(result) else ()


def _return_points(index, checks, owners, key):
    previous = index.steps[key].get("city_path", {}).get("previous", ())
    if len(previous) != 1 or previous[0] not in index.steps or _adjacent(index.steps, previous[0]) != key:
        return None
    pair = paired_check(index, previous[0])
    if not pair or pair["kind"] != "quest":
        return None
    peers = {
        p["peer"] for p in checks.get(key, {}).get("parallel_tasks", ())
        if p["same_targets"] and p["same_completion"]
    }
    if not set(owners) - {key} <= peers:
        return None
    paths = []
    for other in pair["alternatives"]:
        step = _adjacent(index.steps, other["next"])
        if step not in owners:
            return None
        paths.append(dict(
            parent=index.steps[step]["parent"], start=other["gate"]["step"],
            check=other["next"], after=step, condition=other["condition"],
        ))
    if len(paths) != len(owners) or {p["after"] for p in paths} != set(owners):
        return None
    if len({p["parent"] for p in paths}) != len(paths):
        return None
    return dict(quest=pair["quest"], activation=pair["activation"], paths=paths)


def branch_tapes(index, checks, keys, routes, *, excluded=()):
    """Do not splice a tape between two steps or count chapter replays a second time."""
    for tid, episodes in tape_groups(index).items():
        if not set(episodes).isdisjoint(excluded):
            continue
        first = index.steps.get(episodes[0], {})
        owners = alternate_gates(first)
        if len(selected := keys.intersection(owners)) != 1:
            continue
        if any(
            index.steps.get(eid, {}).get(side) != first["activation"]
            for eid in episodes for side in ("activation", "completion")
        ):
            continue
        key, = selected
        if not (paths := _return_points(index, checks, owners, key)):
            continue
        entries = []
        for eid in episodes:
            episode = index.episodes[eid]
            positions = []
            for pos, entry in enumerate(episode["entries"]):
                point = dict(tape=tid, episode=eid, position=pos, entry=entry, kind=entry_kind(index, entry))
                row = dict(**point, trigger_verified=False)
                if token := entry["media"]:
                    row["scene"] = source_scene(index, token, routes, {"replay": point})
                positions.append(row)
            entries.append(dict(episode=eid, name=episode["name"], entries=positions))
        yield key, dict(
            tape=index.episodes[episodes[0]]["tape"], episodes=entries, scope="replay_only",
            rule=first["activation"], alternatives=list(owners), return_points=paths, trigger_verified=False,
        )
