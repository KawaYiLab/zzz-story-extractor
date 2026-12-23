"""Match unplaced staged conversations to a visit or an identifiable crowd.

An actor, one backdrop or a matching title alone can never place a scene.
All matches remain city context, outside the task call graph.
"""

from __future__ import annotations

import re
from collections import defaultdict

from ..sources.city_npcs import scene_prefix
from ..sources.gal_city import candidate
from ..sources.gal_staging import backdrop_area
from .voice import reading


def _speech(row, path):
    if (
        not row.get("speaker")
        or row.get("speaker_status") != "resolved"
        or row.get("speaker_source") != "perform"
        or row.get("_choice")
        or row.get("_depth")
    ):
        return None
    hits = [
        v
        for v in (row.get("perform") or {}).get("occurrences", ())
        if v["asset"] == path and (v["section"], v["node"]) == row["_address"]
    ]
    if len(hits) != 1:
        return None
    hit = hits[0]
    if (
        hit.get("node_type") != "GalPlayStoryNode"
        or hit.get("text_field") != "dialogueKey"
        or any(hit.get(k) is not False for k in ("hide_name", "is_option", "is_narration"))
        or type(hit.get("actor_id")) is not int
        or hit["actor_id"] <= 0
    ):
        return None
    return hit


def _speaker(row, path, npc):
    hit = _speech(row, path)
    return bool(hit and hit["actor_id"] == npc.get("avatar") and row["speaker"] == npc["name"])


def _visit(index, key, tag, area, lines, path, npc, profiles, links):
    """A unique visitor moves from the street backdrop to the family studio."""
    if not area.endswith("_Street") or not (next_step := index.steps[key].get("city_path", {}).get("next")):
        return None
    if len(next_step) != 1:
        return None
    other = index.steps.get(next_step[0], {})
    targets = other.get("city_targets", ())
    step = index.steps[key]
    if (
        len(targets) != 1
        or other.get("parent") != step["parent"]
        or other.get("chain") != step["chain"]
        or other.get("offset") != step["offset"] + 1
        or other.get("city_path", {}).get("previous") != [key]
    ):
        return None
    second = targets[0]
    obj = index.legacy.get(f"object:{second}", {})
    workshop = area.removesuffix("_Street") + "_Workshop"
    if (
        second == tag
        or obj.get("owners") != next_step
        or obj.get("npc") != npc
        or scene_prefix(obj["position"], second) != workshop
        or not any(
            m["action"] == "hide" and m["value"] == second and not m["conditional"]
            for c in links.get(next_step[0], ())
            for m in c["actions"]
        )
    ):
        return None
    anchors = {}
    for side, route in lines.items():
        cues = [r for r in route if "_stage" in r]
        if len(cues) != 2 or cues[0] is not route[0] or not all(_speaker(r, path, npc) for r in cues):
            return None
        start, end = [r["_stage"] for r in cues]
        family = {v["id"] for v in profiles.values()}
        if (
            backdrop_area(end["background"]) != "Studio"
            or {a["id"] for a in start["actors"]} != {npc["avatar"], profiles["M" if side == "F" else "F"]["id"]}
            or {a["id"] for a in end["actors"]} != {npc["avatar"], *family}
        ):
            return None
        anchors[side] = [start["at"], end["at"]]
    return dict(action="gal_visit", nodes=anchors, following=next_step[0], second=second)


def _crowd(index, key, tag, area, lines, path, npc, guests, links, chapter):
    """Require at least two distinct named extras, each hidden with the task target."""
    matches = []
    for ref in links.get(key, ()):
        other = index.media[ref["media"]]
        if other.get("kind") != "Chat" or not any(
            a["action"] == "hide"
            and a["value"] == tag
            and not a["conditional"]
            and all([0, 0] in a["nodes"][s] for s in ("M", "F"))
            for a in ref["actions"]
        ):
            continue
        hidden = set.intersection(
            *[
                {t for s, n, op, t in p.get("city_marks", ()) if (s, n, op) == (0, 0, "hide")}
                for p in other["dialogue"].values()
            ]
        )
        people = [o for o in guests if o["tag"] in hidden and scene_prefix(o["position"], o["tag"]) == area]
        if len(people) < 2 or len({v["name"] for v in people}) != len(people):
            continue
        evidence = {}
        for side, route in lines.items():
            first = route[0]
            cast = {v["id"] for v in first["_stage"]["actors"]}
            opening = _speech(first, path)
            if (
                not opening
                or opening["actor_id"] not in cast
                or npc["avatar"] not in cast
                or first["speaker"] not in {o["name"] for o in people}
                or not any(_speaker(r, path, npc) for r in route)
            ):
                break
            found = {}
            for person in people:
                alias = re.escape(person["gal"].removeprefix("GalNPC"))
                actors = {
                    occ["actor_id"]
                    for r in route
                    if r.get("speaker") == person["name"]
                    and (occ := _speech(r, path))
                    and any(
                        re.fullmatch(rf"GalGame_{chapter}_{alias}_[0-9]+_[0-9]+", v)
                        for v in occ.get("voice_keys", ())
                    )
                }
                if len(actors) == 1:
                    found[person["name"]] = actors.pop()
            if len(set(found.values())) != len(people) or npc["avatar"] in found.values():
                break
            evidence[side] = found
        if len(evidence) == 2 and evidence["F"] == evidence["M"]:
            matches.append(
                dict(
                    action="gal_crowd",
                    related=ref["media"],
                    nodes={s: [r[0]["_stage"]["at"]] for s, r in lines.items()},
                    guests=[dict(**o, actor=evidence["M"][o["name"]]) for o in people],
                )
            )
    return matches[0] if len(matches) == 1 else None


def gal_links(index, rows, profiles, npcs, guests, links, scope):
    if not profiles or not rows:
        return {}
    seen = set()
    for guest in guests:
        tag = guest["tag"]
        if (
            type(tag) is not int
            or tag <= 0
            or tag in seen
            or guest["name_key"] != f"NPCName_{tag}"
            or not scene_prefix(guest["position"], tag)
            or not guest["name"].strip()
            or not re.fullmatch(r"GalNPC[A-Za-z0-9_]+", guest["gal"])
        ):
            raise ValueError("剧情对话的主城市民资料无效")
        seen.add(tag)
    result = defaultdict(list)
    for token, item in index.media.items():
        if not (chapter := candidate(item)):
            continue
        path = item["assets"]["M"]
        lines = {s: reading(item, rows, s) for s in ("F", "M")}
        if any(not route or not route[0].get("_stage", {}).get("city_time") for route in lines.values()):
            continue
        first = lines["F"][0]
        if (
            first["source_key"] != lines["M"][0]["source_key"]
            or first["_stage"]["background"] != lines["M"][0]["_stage"]["background"]
        ):
            continue
        area = f"Main_{chapter}_" + backdrop_area(first["_stage"]["background"])
        found = []
        for key in scope(chapter):
            step = index.steps[key]
            targets = step.get("city_targets", ())
            if len(targets) != 1 or targets[0] not in npcs:
                continue
            tag = targets[0]
            npc = npcs[tag]
            obj = index.legacy[f"object:{tag}"]
            if not npc.get("avatar") or obj["owners"] != [key] or scene_prefix(obj["position"], tag) != area:
                continue
            mark = _visit(index, key, tag, area, lines, path, npc, profiles, links)
            if mark and mark["following"] not in scope(chapter):
                continue
            if not mark:
                mark = _crowd(index, key, tag, area, lines, path, npc, guests, links, chapter)
            if mark:
                mark.update(value=tag, position=obj["position"], npc=npc, conditional=[])
                found.append((key, mark))
        if len(found) == 1:
            key, mark = found[0]
            result[key].append(dict(media=token, actions=[mark]))
    return result
