"""Audit shared objects in city scripts. A matching tag is not a caller."""

from __future__ import annotations

from collections import defaultdict

from .archive import chapter_aliases
from .city_cast import _speaker
from .city_route import sibling_targets
from .legacy_city import _OBJECT_QUEST, _eligible, _reachable
from .older_catalog import city_chapter

_SIDES = ("F", "M")


def _registry(index, chapters):
    """Index reachable actor marks once, keeping the asset used on each route."""
    by_tag = defaultdict(set)
    marks = {}
    for token, item in index.media.items():
        if (
            item.get("kind") != "Chat" or not item.get("registry_only")
            or not item.get("scenes") or not _eligible(item)
            or city_chapter(item) not in chapters
        ):
            continue
        for side in _SIDES:
            proof = item["dialogue"][item["assets"][side]]
            found, required = _reachable(proof, side)
            for (op, tag), addresses in found.items():
                if op not in {"enter", "look", "speaker", "show"}:
                    continue
                by_tag[city_chapter(item), tag].add(token)
                marks.setdefault((token, side, tag), []).append(
                    {"action": op, "nodes": addresses, "required": (op, tag) in required}
                )
    return by_tag, marks


def _objects(index, key, step, keys):
    result = {}
    for obj in step.get("city_objective", {}).get("objects", ()):
        tag = obj.get("tag")
        if type(tag) is not int or tag not in step.get("city_targets", ()):
            continue
        resource = index.legacy.get(f"object:{tag}", {})
        owners = resource.get("owners", ())
        if key not in owners or not obj.get("position") or obj["position"] != resource.get("position"):
            continue
        named = sorted({int(k) for k in _OBJECT_QUEST.findall(obj["position"])})
        result[tag] = dict(
            tag=tag, name=obj.get("name"), position=obj["position"], named_steps=named,
            owners=sorted(owners), outside_owners=sorted(set(owners) & keys),
        )
    return result


def _side(item, side, obj, marks, routes):
    if not marks:
        return None
    path = item["assets"][side]
    result = dict(tag=obj["tag"], asset=path, sha256=item["dialogue"][path]["sha256"], marks=marks)
    for action in marks:
        if action["action"] == "speaker":
            for section, node in action["nodes"]:
                speech = _speaker(item, routes[side], side, node, section=section)
                if speech and (speech["speaker"], speech["name"]) == (obj["tag"], obj["name"]):
                    result.setdefault("speech", []).append({"at": [section, node], **speech})
    return result


def _reason(key, objects, sides, placements, matched):
    if placements:
        return "in_reading"
    if matched:
        return "other_scene_context"
    if any(set(o["named_steps"]) - {key} for o in objects):
        return "position_conflict"
    if any(o["owners"] != [key] for o in objects):
        return "shared_object"
    if not all(s.get("speech") for s in sides.values()):
        return "object_only"
    return "actor_only"


def attach_perform_candidates(index, branches, chapters, routes):
    """One row per task and asset pair. Never modify context, script or ordering edges."""
    lookup = {t["step"]: t for group in branches for t in group["tasks"]}
    aliases = {k: chapter_aliases(g["chapter"]) for g in branches for k in g["steps"]}
    registry, marks = _registry(index, {ch for names in aliases.values() for ch in names})
    selected, matches = defaultdict(set), defaultdict(set)
    for chapter, rows in chapters.items():
        for row in rows:
            for block in row.get("blocks", ()):
                for scene in block.get("scenes", ()):
                    selected[scene.get("media")].add(chapter)
    for key, row in lookup.items():
        for token in row.get("context_only", ()):
            matches[token].add(key)

    for key, row in lookup.items():
        step = index.steps[key]
        targets = step.get("city_objective", {}).get("objects", ())
        objects = _objects(index, key, step, lookup.keys())
        siblings = sibling_targets(index, targets)
        if not objects or (len(targets) != 1 and not siblings):
            continue
        tags = {s: (siblings[s] if siblings else targets[0])["tag"] for s in _SIDES}
        if not set(tags.values()) <= objects.keys():
            continue
        candidates = {t for ch in aliases[key] for tag in objects for t in registry[ch, tag]}
        for token in sorted(candidates - set(row.get("context_only", ()))):
            parts = {
                side: _side(index.media[token], side, objects[tag], marks.get((token, side, tag)), routes)
                for side, tag in tags.items()
            }
            if not all(parts.values()):
                continue
            owners = list(objects.values())
            row.setdefault("perform_candidates", []).append({
                "media": token, "objects": owners, "routes": parts,
                "in_reading": sorted(selected[token]), "other_context": sorted(matches[token] - {key}),
                "reason": _reason(key, owners, parts, selected[token], matches[token] - {key}),
                "trigger_verified": False, "order_verified": False,
            })
