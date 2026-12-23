"""Non-trigger evidence for city chats and the earlier mention of a commission."""

from __future__ import annotations

import re
from collections import Counter, defaultdict

from ..sources.city_npcs import bind_contacts, bind_npcs, check_contacts, check_npcs
from ..sources.city_positions import check_profiles, load_locations, sibling_profiles
from ..sources.city_travel import bind_travel
from ..sources.gal_city import bind_gal_objects
from .archive import chapter_aliases
from .city_cast import (
    contact_cast,
    contact_scenes,
    paired_cast,
    tagged_family,
    unique_pairs,
)
from .city_effects import interface_candidates
from .city_focus import focused_cast, unique_looks
from .city_travel import travel_links
from .dialogue_graph import control_graph, reverse_order
from .gal_city import gal_links
from .older_catalog import city_chapter, source_chapters
from .plan import chapter_plan
from .special_contacts import special_links

_POSITION = re.compile(r"[A-Za-z0-9_]+_PlayerPos_(?:(?:(Chapter\d+)|Main)_|Quest)([1-9]\d{6,8})(?:_\d+)?")
_OBJECT_QUEST = re.compile(r"(?:^|_)(?:Quest|(?:Chapter\d+|Main)_)([1-9]\d{6,8})(?:_|$)")
_CITY_POINT = re.compile(
    r"(Main_(?:S[1-9]\d*-CH\d+|Chapter\d+)_[A-Za-z0-9]+)_PlayerPos_([1-9]\d{6,9})_(?:InDialog_\d+|_\d+|_chat)"
)
_OPERATIONS = {"position", "exit", "show", "hide", "enter", "look", "speaker"}


def _reachable(proof: dict, side: str) -> tuple[dict, set]:
    """All reachable actions and their intersection across exits, including unbound choices."""
    marks = proof.get("city_marks", ())
    if not marks:
        return {}, set()
    nodes, edges = control_graph(proof["sections"], side)
    at = defaultdict(set)
    for section, n, op, value in marks:
        addr = section, n
        valid = isinstance(value, str) and bool(value) if op == "position" else type(value) is int and value > 0
        if (
            type(section) is not int
            or type(n) is not int
            or min(addr) < 0
            or addr not in nodes
            or "say" not in nodes[addr]
            or op not in _OPERATIONS
            or not valid
            or (
                op == "exit"
                and (
                    nodes[addr]["say"]
                    or any(edges[v] or not (nodes[v].keys() & {"set", "sync"}) for v in edges[addr])
                )
            )
            or (op == "speaker" and not nodes[addr]["say"])
            or (op, value) in at[addr]
        ):
            raise ValueError("主城动作的节点或参数无效")
        at[addr].add((op, value))
    paths = {}
    for addr in reverse_order(edges):
        children = edges[addr]
        common = set.intersection(*(paths[c] for c in children)) if children else set()
        paths[addr] = common | at.get(addr, set())
    where = defaultdict(list)
    for addr in sorted(paths):
        for action in at.get(addr, ()):
            where[action].append(list(addr))
    return dict(where), paths[0, 0]


def _resolve(legacy: dict, op: str, value, chapter: str) -> tuple[int, str] | None:
    if op in ("position", "exit"):
        pos = value if op == "position" else legacy.get(f"transition:{value}", {}).get("position")
        if pos and (match := _POSITION.fullmatch(pos)) and (not match[1] or match[1] in chapter_aliases(chapter)):
            return int(match[2]), pos
    elif (obj := legacy.get(f"object:{value}")) and len(obj["owners"]) == 1:
        key = obj["owners"][0]
        position = obj["position"]
        # Object names can describe an older quest than the one
        # targeting them now. Reject a positive contradiction.
        if any(int(n) != key for n in _OBJECT_QUEST.findall(position)):
            return None
        return key, position
    return None


def _eligible(item: dict) -> bool:
    return (
        item["kind"] == "Chat"
        and "special_tape" not in item
        and item.get("registry_only") is True
        and "dialogue" in item
        and len({chapter_aliases(c) for c in source_chapters(item)}) == 1
    )


def _paths(item):
    return {s: _reachable(item["dialogue"][item["assets"][s]], s) for s in ("M", "F")}


def chat_candidates(item: dict, legacy: dict, *, sides=None) -> dict[int, list]:
    """Only record independent physical context. Never generate a playback event."""
    if not _eligible(item):
        return {}
    chapter = city_chapter(item)
    sides = sides or _paths(item)
    common = sides["M"][0].keys() & sides["F"][0].keys()
    always = sides["M"][1] & sides["F"][1]
    result = defaultdict(list)
    for op, value in sorted(common):
        # A single actor ID alone can refer to a generic protagonist model.
        # Both the actor action and speech must occur on all paths.
        actor = op in {"enter", "look"}
        if op == "speaker" or actor and not {(op, value), ("speaker", value)} <= always:
            continue
        if op == "look" and ("enter", value) in always:
            continue
        match = _resolve(legacy, op, value, chapter)
        if not match:
            continue
        key, position = match
        proof = {
            "action": op,
            "value": value,
            "position": position,
            "nodes": {s: marks[op, value] for s, (marks, _) in sides.items()},
            "conditional": [s for s, (_, required) in sides.items() if (op, value) not in required],
        }
        if actor:
            proof["speakers"] = {s: marks["speaker", value] for s, (marks, _) in sides.items()}
        result[key].append(proof)
    return dict(result)


def _staged_targets(index, tracks, sides, candidates):
    """A named player transform and a quest object must change at the same mandatory node."""
    if len(candidates) != 1:
        return None
    (key,) = candidates
    step = index.steps.get(key, {})
    if (
        tracks[key] != 1 or not step.get("parent")
        or step.get("city_path", {}).get("label_key") != f"QuestTarget_{key}"
    ):
        return None
    targets = set(step.get("city_targets", ()))
    objects = set()
    points = {}
    for marks, _ in sides.values():
        for op, value in marks:
            if op == "position":
                match = _CITY_POINT.fullmatch(value)
                if not match or int(match[2]) != key:
                    return None
                points[value] = match[1]
            elif op in {"show", "hide", "look", "enter"} and (obj := index.legacy.get(f"object:{value}")):
                if value not in targets or obj["owners"] != [key]:
                    return None
                objects.add(value)
    if not objects or len(set(points.values())) != 1:
        return None
    # Two uncounted targets can be mutually exclusive protagonist versions.
    if targets != objects and set(index.legacy.get(f"objective:{key}", {}).get("targets", ())) != targets:
        return None
    actions = []
    for point, area in sorted(points.items()):
        at = {}
        for side, (marks, required) in sides.items():
            if ("position", point) not in required or len(nodes := marks["position", point]) != 1:
                break
            at[side] = nodes
        if len(at) != 2:
            continue
        changes = [
            {**m, "nodes": at} for m in candidates[key]
            if m["action"] in {"show", "hide"} and not m["conditional"]
            and m["position"] == f"{area}_NPCPos_{m['value']}"
            and all(nodes[0] in m["nodes"][side] for side, nodes in at.items())
        ]
        if len({m["value"] for m in changes}) != len(changes):
            return None
        if changes:
            actions.append(dict(action="position", value=point, position=point, nodes=at, conditional=[]))
            actions.extend(changes)
    if {m["value"] for m in actions if m["action"] != "position"} == objects:
        return key, actions
    return None


def _opening(proof: dict):
    if not (actor := proof.get("city_actor")):
        return None
    first = proof["sections"][0]
    look, speech = actor["look"], actor["speech"]
    tag = actor["object"]
    if (
        not all(type(actor[f]) is int and actor[f] >= 0 for f in ("slot", "object", "look", "speech", "speaker"))
        or actor["slot"] != 0
        or not 0 < look < speech < len(first)
        or not isinstance(actor["name_key"], str)
        or not actor["name_key"]
        or not all(n == {"say": []} for n in first[:speech])
        or first[speech] != {"say": [actor["source_key"]]}
        or tag
        and (
            [0, 0, "enter", tag] not in proof.get("city_marks", ())
            or [0, look, "look", tag] not in proof.get("city_marks", ())
        )
    ):
        raise ValueError("主城对话的首位角色、视线或发言地址不符")
    return actor


def actor_candidate(item: dict, legacy: dict, names: dict) -> tuple[int, dict] | None:
    actors = {s: _opening(item["dialogue"][item["assets"][s]]) for s in ("M", "F")}
    if not all(actors.values()) or len({(a["object"], a["speaker"], a["name_key"]) for a in actors.values()}) != 1:
        return None
    actor = actors["M"]
    chapter = city_chapter(item)
    if not (tag := actor["object"]):
        # Zero is not an object tag. A unique actor key must also refer
        # to this exact dialogue and a multi-target objective in the chapter.
        uid = item["id"].removeprefix("perform:")
        if not actor["name_key"].startswith(f"Main_Chat_{chapter}_{uid}_Name_"):
            return None
        if not (tag := names.get(actor["name_key"])):
            return None
    if not (resolved := _resolve(legacy, "enter", tag, chapter)):
        return None
    key, pos = resolved
    objective = legacy.get(f"objective:{key}")
    if not actor["object"] and (not objective or tag not in objective["targets"]):
        return None
    alias = {}
    if any("speech_name_key" in a for a in actors.values()):
        if (
            not item.get("catalog_chapter")
            or not objective
            or tag not in objective["targets"]
            or not pos.endswith(f"_{key}")
            or actors["M"] != actors["F"]
            or not actor.get("display_name")
            or actor.get("speaker") != 0
            or not re.fullmatch(rf"Chat_{chapter}_\d+_Name\d+", actor["name_key"])
            or not re.fullmatch(rf"Chat_{chapter}_\d+_Name\d+", actor["speech_name_key"])
            or actor["name_key"] == actor["speech_name_key"]
        ):
            return None
        alias = {"speech_name_key": actor["speech_name_key"], "display_name": actor["display_name"]}
    return key, {
        "action": "actor" if actor["object"] else "named_actor",
        "value": tag,
        "position": pos,
        "name_key": actor["name_key"],
        "speaker": actor["speaker"],
        **alias,
        "nodes": {s: [[0, 0], [0, a["look"]], [0, a["speech"]]] for s, a in actors.items()},
        "conditional": [],
    }


def sibling_candidate(item, index, profiles):
    """Both distinct targets must refer exclusively to this one scene and step."""
    if not profiles or item["assets"]["M"] == item["assets"]["F"]:
        return None
    hits = {}
    targets = {}
    for side in ("M", "F"):
        actor = _opening(item["dialogue"][item["assets"][side]])
        profile = profiles[side]
        if (
            not actor
            or actor["speaker"] != profile["id"]
            or actor["name_key"] != profile["key"]
            or not actor["object"]
            or "speech_name_key" in actor
        ):
            return None
        if not (resolved := _resolve(index.legacy, "enter", actor["object"], city_chapter(item))):
            return None
        hits[side] = resolved
        targets[side] = actor
    if hits["M"] != hits["F"]:
        return None
    step, position = hits["M"]
    ids = {a["object"] for a in targets.values()}
    row = index.steps.get(step, {})
    if (
        len(ids) != 2
        or len(row.get("city_targets", ())) != 2
        or ids != set(row["city_targets"])
        or not row.get("parent")
        or f"objective:{step}" in index.legacy
        or targets["M"]["source_key"] == targets["F"]["source_key"]
    ):
        return None
    return step, {
        "action": "sibling",
        "value": {s: a["object"] for s, a in targets.items()},
        "position": position,
        "roles": profiles,
        "nodes": {s: [[0, 0], [0, a["look"]], [0, a["speech"]]] for s, a in targets.items()},
        "conditional": [],
    }


def _sibling_profiles(index):
    data = getattr(index, "diagnostics", {})
    profiles = data.get("legacy", {}).get("locations", {}).get("siblings")
    if profiles is not None:
        check_profiles(profiles)
        if "AvatarBase" not in data.get("data", {}).get("tables", {}):
            raise ValueError("双视角角色缺少角色表依据")
    return profiles


def location_links(index, rows=None, *, staging=False) -> dict[int, list]:
    """The chapter must already contain the step without the help of this clue."""
    result = defaultdict(list)
    active = {}
    names = {}
    profiles = _sibling_profiles(index)
    npcs = check_npcs(index)
    contacts = check_contacts(index)
    scenes = contact_scenes(rows, contacts)
    looks = unique_looks(m for m in index.media.values() if _eligible(m)) if npcs else set()
    pairs = unique_pairs(m for m in index.media.values() if _eligible(m)) if rows else set()
    for token, record in index.legacy.items():
        if token.startswith("object:") and (name := record.get("name_key")):
            if name in names:
                raise ValueError("主城对象名称键不唯一")
            names[name] = int(token.split(":")[1])
    for token, item in index.media.items():
        if not _eligible(item):
            if any(p.get("city_marks") or p.get("city_actor") for p in item.get("dialogue", {}).values()):
                raise ValueError(f"主城位置证据缺少单章对话 {token}")
            continue
        sides = _paths(item)
        candidates = chat_candidates(item, index.legacy, sides=sides)
        if actor := actor_candidate(item, index.legacy, names):
            key, mark = actor
            if not any(
                a["action"] in {"enter", "look"} and a["value"] == mark["value"] for a in candidates.get(key, ())
            ):
                candidates.setdefault(key, []).append(mark)
        elif paired := sibling_candidate(item, index, profiles):
            key, mark = paired
            candidates.setdefault(key, []).append(mark)
        elif rows and not candidates:
            cast = tagged_family(index, item, profiles, pairs, rows)
            if not cast:
                actors = {s: _opening(item["dialogue"][item["assets"][s]]) for s in ("M", "F")}
                cast = paired_cast(index, item, actors, rows) or contact_cast(
                    index, item, actors, rows, contacts, scenes
                )
            if cast:
                key, mark = cast
                tag = mark["value"]["M"] if mark["action"] == "tagged_family" else mark["value"]
                if _resolve(index.legacy, "enter", tag, city_chapter(item)) == (key, mark["position"]):
                    candidates[key] = [mark]
            elif focus := focused_cast(index, item, npcs, looks, profiles, rows):
                key, mark = focus
                candidates[key] = [mark]
        if not candidates and not any(p.get("city_ui") for p in item["dialogue"].values()):
            continue
        chapter = city_chapter(item)
        if chapter not in active:
            plan = chapter_plan(index, chapter)
            keys = set(plan.keys(index))
            old = keys if any(index.steps[k].get("legacy") for k in keys) else set()
            active[chapter] = old, plan.reward, Counter(k for track in plan.tracks for k in track)
        keys, reward, tracks = active[chapter]
        if not keys:
            if staging and item.get("binding") == "perform_asset" and len(item.get("scenes", ())) == 1:
                if staged := _staged_targets(index, tracks, sides, candidates):
                    key, marks = staged
                    result[key].append(dict(media=token, actions=marks, context_only=True, trigger_verified=False))
            continue
        for key, marks in interface_candidates(index, item, reward, keys).items():
            candidates.setdefault(key, []).extend(marks)
        for key, evidence in candidates.items():
            if key in keys:
                result[key].append({"media": token, "actions": evidence})
    for key, links in list(result.items()):
        if not (group := index.legacy.get(f"objective:{key}")):
            continue
        found = {
            m["value"]
            for link in links
            for m in link["actions"]
            if m["action"] in ("actor", "named_actor", "objective_alias", "enter", "look")
        }
        if set(group["targets"]) != found:
            # A generic zero-ID actor cannot establish an incomplete group.
            for link in links:
                link["actions"] = [
                    m for m in link["actions"] if m["action"] not in ("named_actor", "objective_alias")
                ]
            result[key] = [link for link in links if link["actions"]]
            if not result[key]:
                del result[key]
    for key, link in special_links(index, rows):
        result[key].append(link)
    return dict(result)


def commission_references(index) -> dict[int, list]:
    """Require the next step on a verified chain to carry the identical commission ID."""
    if not any(k.startswith("mention:") for k in index.legacy):
        return {}
    successors = {(step["chain"], step["offset"]): key for key, step in index.steps.items()}
    result = defaultdict(list)
    for key, step in index.steps.items():
        row = index.legacy.get(f"mention:{key}")
        if not row:
            continue
        later = successors.get((step["chain"], step["offset"] + 1))
        if later is None or index.steps[later]["parent"] != step["parent"]:
            continue
        for slot, target in row["fields"]:
            matches = [v for v in index.steps[later].get("legacy", ()) if v.get("mission") == target]
            if len(matches) != 1:
                continue
            result[key].append({"mission": target, "slot": slot, "step": later})
    return dict(result)


def _fields(index, story=(), extra=()):
    meta = getattr(index, "diagnostics", {}).get("legacy", {}).get("locations", {})
    rows = None
    if "cast_version" in meta:
        if type(meta["cast_version"]) is not int or meta["cast_version"] not in (1, 2):
            raise ValueError("主城对白的双视角证据版本无效")
        rows = {r["line_id"]: r for source in (story, extra) for r in source}
    links = location_links(index, rows, staging=meta.get("cast_version") == 2)
    commissions = commission_references(index)
    scope = {}

    def keys(chapter):
        if chapter not in scope:
            scope[chapter] = set(chapter_plan(index, chapter).keys(index))
        return scope[chapter]

    if "travel" in meta:
        routes, arrivals = travel_links(
            index,
            rows,
            _sibling_profiles(index),
            check_npcs(index),
            commissions,
            links,
            (m for m in index.media.values() if _eligible(m)),
            keys,
        )
        links.update(arrivals)
    else:
        routes = {}
    if "gal_guests" in meta:
        staged = gal_links(
            index, rows, _sibling_profiles(index), check_npcs(index), meta["gal_guests"], links, keys
        )
        for key, scenes in staged.items():
            links[key] = scenes + links.get(key, [])
    yield "city_departure", routes
    yield "city_clues", links
    yield "commission_refs", commissions


def connect_locations(index, data, text=None, *, story=(), extra=()) -> None:
    for item in index.media.values():
        if not index.legacy or not _eligible(item):
            for path, proof in item.get("dialogue", {}).items():
                if "city_marks" in proof or "city_actor" in proof:
                    item["dialogue"][path] = {
                        k: v for k, v in proof.items() if k not in ("city_marks", "city_actor")
                    }
    if not index.legacy:
        return
    load_locations(data, index)
    if profiles := sibling_profiles(data, text):
        index.diagnostics["legacy"]["locations"]["siblings"] = profiles
    if story or extra:
        index.diagnostics["legacy"]["locations"]["cast_version"] = 2
        bind_travel(index, data)
        bind_gal_objects(index, data, text)
        bind_npcs(index, data, text)
        bind_contacts(index, data, text)
    for field, values in _fields(index, story, extra):
        for key, links in values.items():
            index.steps[key][field] = links


def verify_locations(index, story=(), extra=()) -> None:
    for field, expected in _fields(index, story, extra):
        if expected != {k: v[field] for k, v in index.steps.items() if field in v}:
            raise ValueError(f"旧版主城对白或后继委托证据不符 {field}")


def location_counts(index) -> dict:
    if "locations" not in index.diagnostics.get("legacy", {}):
        return {}
    return {"city_context": context_stats(index, list(index.steps))}


def context_stats(index, keys: list[int]) -> dict:
    links = [ref for key in keys for ref in index.steps[key].get("city_clues", ())]
    tokens = {ref["media"] for ref in links}
    return {
        "steps": sum("city_clues" in index.steps[k] for k in keys),
        "media": len(tokens),
        "lines": len({line for t in tokens for line in index.media[t]["lines"]}),
        "actions": dict(Counter(mark["action"] for link in links for mark in link["actions"])),
        "conditional": sum(bool(m["conditional"]) for link in links for m in link["actions"]),
        "commission_refs": sum(len(index.steps[k].get("commission_refs", ())) for k in keys),
    }
