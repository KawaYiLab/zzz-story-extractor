"""Collect only object records needed to check unplaced GalGame visits."""

from __future__ import annotations

import re
import struct
from collections import defaultdict

from .city_npcs import scene_prefix
from .gal_staging import backdrop_area
from .legacy_tables import _table


def candidate(item):
    if (
        item.get("kind") != "GalGame"
        or not item.get("registry_only")
        or not item.get("dialogue")
        or len(item.get("scenes", ())) != 1
        or item["assets"]["F"] != item["assets"]["M"]
    ):
        return None
    scene = item["scenes"][0]
    chapter = scene["chapter"]
    if (
        scene["family"] != "GalGame"
        or not re.fullmatch(r"Chapter[0-9]+", chapter)
        or item["id"] != "perform:" + scene["scene"]
    ):
        return None
    proof = item["dialogue"][item["assets"]["M"]]
    return chapter if proof.get("gal_staging") else None


def _references(index, data, text):
    areas = set()
    for item in index.media.values():
        if chapter := candidate(item):
            for p in item["dialogue"].values():
                for mark in p["gal_staging"]:
                    if mark["city_time"]:
                        areas.add(f"Main_{chapter}_{backdrop_area(mark['background'])}")
    if not areas:
        return {}, []
    objects = _table(data, "MainCityObject")
    quests = _table(data, "MainCityQuest")
    wanted = set()
    for key, step in index.steps.items():
        targets = step.get("city_targets", ())
        if len(targets) != 1 or not step.get("parent") or key not in quests:
            continue
        tag = targets[0]
        if (
            tag in objects
            and scene_prefix(objects[tag].text(2), tag) in areas
            and list(quests[key].numbers(38)) == targets
        ):
            wanted.add(tag)
    owners = defaultdict(list)
    for key, quest in quests.items():
        for tag in wanted.intersection(quest.numbers(38)):
            owners[tag].append(key)
    added = {}
    for tag in sorted(wanted):
        token = f"object:{tag}"
        if len(owners[tag]) == 1 and token not in index.legacy:
            added[token] = dict(id=token, position=objects[tag].text(2), owners=owners[tag])

    # Only retain bystanders hidden with an actual target, with a unique
    # GalNPC name that can also be checked against a spoken voice key.
    tags = set()
    for item in index.media.values():
        if item.get("kind") != "Chat":
            continue
        for proof in item.get("dialogue", {}).values():
            hidden = {tag for s, n, op, tag in proof.get("city_marks", ()) if (s, n, op) == (0, 0, "hide")}
            if wanted & hidden:
                tags.update(hidden - wanted)
    aliases = defaultdict(list)
    for key in text.keys():
        if key.startswith("GalNPC") and text.get(key):
            aliases[text.get(key)].append(key)
    guests = []
    for tag in sorted(tags.intersection(objects)):
        row = objects[tag]
        label = row.text(4)
        name = text.get(label)
        if (
            label != f"NPCName_{tag}"
            or not name
            or len(aliases[name]) != 1
            or scene_prefix(row.text(2), tag) not in areas
        ):
            continue
        guests.append(dict(tag=tag, position=row.text(2), name_key=label, name=name, gal=aliases[name][0]))
    return added, guests


def bind_gal_objects(index, data, text):
    meta = index.diagnostics["legacy"]["locations"]
    if text is None or not meta.get("siblings") or "records" not in meta:
        return
    try:
        added, guests = _references(index, data, text)
    except (ValueError, TypeError, IndexError, KeyError, struct.error):
        return
    if added or guests:
        index.legacy.update(added)
        meta["records"] += len(added)
        meta["gal_guests"] = guests
