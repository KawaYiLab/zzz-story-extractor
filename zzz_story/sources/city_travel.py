"""Supporting records for sibling conversations before a change of area.

An unused transform field can disambiguate two named locations. It can never
act as an active transform or enter the normal transition lookup.
"""

from __future__ import annotations

import re
import struct
from collections import defaultdict

from .city_npcs import scene_prefix
from .legacy_tables import _table

_EXIT = re.compile(r"(Main_Chapter[0-9]+_[A-Za-z0-9]+)_PlayerPos_(B[0-9]+)_AfterDialog_[0-9]+")
_ROSTER = {"TransitionConfig", "MainCityObject", "MainCityQuest", "NPCSub", "AvatarBase"}


def exit_area(label):
    if match := _EXIT.fullmatch(label):
        return match[1]
    return ""


def _exits(index):
    for item in index.media.values():
        for proof in item.get("dialogue", {}).values():
            marks = proof.get("city_marks", ())
            if (
                len(marks) == 1
                and marks[0][2] == "exit"
                and any(
                    node.get("set", {}).get("EnterMainQuest") == 1 for part in proof["sections"] for node in part
                )
            ):
                yield marks[0][3]


def _groups(index):
    """Read both shown actors directly from the meeting, without any exit hint."""
    for item in index.media.values():
        for proof in item.get("dialogue", {}).values():
            marks = proof.get("city_marks", ())
            if (
                len(marks) != 3
                or [v[2] for v in marks] != ["position", "show", "show"]
                or any(v[:2] != [0, 0] for v in marks)
                or not any(n.get("set", {}).get("EnterHollowQuest") == 1 for g in proof["sections"] for n in g)
            ):
                continue
            if match := re.fullmatch(
                r"(Main_Chapter[0-9]+_[A-Za-z0-9]+)_PlayerPos_B[0-9]+_InDialog_[0-9]+", marks[0][3]
            ):
                for _, _, _, tag in marks[1:]:
                    yield tag, match[1]


def _travel(index, data):
    transitions = _table(data, "TransitionConfig")
    labels = []
    groups = set(_groups(index))
    zones = {area for _, area in groups}
    for key in sorted(set(_exits(index))):
        if key not in transitions or transitions[key].flag(6):
            continue
        label = transitions[key].text(7)
        if zone := exit_area(label):
            labels.append(dict(id=key, label=label, enabled=False))
            zones.add(zone)
    if not zones:
        return {}, {}
    objects = _table(data, "MainCityObject")
    quests = _table(data, "MainCityQuest")
    requested = set()
    for k, step in index.steps.items():
        path = step.get("city_path", {}).get("next", ())
        pair = step.get("city_targets", ())
        if len(pair) != 2 or len(path) != 1 or k not in quests or path[0] not in quests:
            continue
        targets = index.steps.get(path[0], {}).get("city_targets", ())
        if len(targets) != 1 or targets[0] not in objects:
            continue
        tag = targets[0]
        area = scene_prefix(objects[tag].text(2), tag)
        if area in zones and list(quests[k].numbers(38)) == pair and list(quests[path[0]].numbers(38)) == targets:
            requested.update((*pair, tag))
    owners = defaultdict(set)
    for k, row in quests.items():
        for tag in requested.intersection(row.numbers(38)):
            owners[tag].add(k)
    result = {}
    for tag in sorted(requested):
        if tag not in objects or not owners[tag] or not scene_prefix(pos := objects[tag].text(2), tag):
            continue
        token = f"object:{tag}"
        if token not in index.legacy:
            result[token] = dict(id=token, position=pos, owners=sorted(owners[tag]))
    # A destination may instantiate a fresh copy of each protagonist. Retain
    # NPCSub IDs to compare with the two *different* objects at the origin.
    visible = {}
    for tag, area in groups:
        if tag not in objects:
            continue
        obj = objects[tag]
        pos = obj.text(2)
        if scene_prefix(pos, tag) == area and not obj.text(4) and obj.number(1) > 0:
            visible[tag] = dict(tag=tag, position=pos, npc=obj.number(1))
    return result, dict(labels=labels, visible=[visible[t] for t in sorted(visible)])


def bind_travel(index, data):
    meta = index.diagnostics["legacy"]["locations"]
    if not meta.get("siblings") or not _ROSTER <= data.tables.keys() or "records" not in meta:
        return
    try:
        added, travel = _travel(index, data)
    except (ValueError, TypeError, KeyError, IndexError, struct.error):
        return
    if travel:
        index.legacy.update(added)
        meta["records"] += len(added)
        meta["travel"] = travel


def travel_sources(index):
    diag = getattr(index, "diagnostics", {})
    doc = diag.get("legacy", {}).get("locations", {}).get("travel")
    if doc is None:
        return {}, {}
    if not _ROSTER <= diag.get("data", {}).get("tables", {}).keys():
        raise ValueError("主城出发对照缺少配置表")
    exits = set(_exits(index))
    labels = {}
    for row in doc["labels"]:
        key = row["id"]
        if (
            type(key) is not int
            or key not in exits
            or key in labels
            or row["enabled"] is not False
            or f"transition:{key}" in index.legacy
            or not exit_area(row["label"])
        ):
            raise ValueError("主城转场名称与可用站位混淆")
        labels[key] = row
    visible = {}
    groups = set(_groups(index))
    for obj in doc["visible"]:
        tag = obj["tag"]
        if (
            type(tag) is not int
            or tag <= 0
            or tag in visible
            or type(obj["npc"]) is not int
            or obj["npc"] <= 0
            or (tag, scene_prefix(obj["position"], tag)) not in groups
        ):
            raise ValueError("主城出发对照的显示对象无效")
        visible[tag] = obj
    return labels, visible
