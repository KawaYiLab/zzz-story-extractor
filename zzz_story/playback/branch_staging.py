"""A named stage and a reachable scene change support context, never a quest call."""

from __future__ import annotations

import re
from math import dist

from ..sources.season_conditions import _digest
from ..story.routes import select_route
from .city_cast import _speaker
from .city_route import require, sibling_targets
from .city_travel import _adjacent
from .legacy_city import _reachable
from .voice import reading

_EXIT = re.compile(r"([A-Za-z0-9]+)_NPCPos_Main_([1-9]\d{6,9})_1")
_ENTRY = re.compile(r"([A-Za-z0-9]+)_PlayerPos_([1-9]\d{6,9})_1")


def _nearby(point, actor):
    loc = actor.get("location")
    return bool(loc and point and all(point[k] == loc[k] for k in ("area", "section")))


def _speech(item, rows, side, row, obj, *, sibling=False):
    if row.get("_choice") or row.get("_depth") or row.get("line_type") != "dialogue":
        return None
    s, n = row["_address"]
    speech = _speaker(item, rows, side, n, section=s, allow_zero=not sibling)
    if not speech or speech["name"] != obj["name"] or speech["source_key"] != row["source_key"]:
        return None
    if sibling:
        if (speech["speaker"], speech["name_key"]) != (obj["avatar"], obj["avatar_key"]):
            return None
    elif (
        speech["speaker"] != 0 or not re.fullmatch(
            re.escape(row["source_key"].rsplit("_", 1)[0]) + r"_Name_\d+", speech["name_key"]
        )
    ):
        return None
    return dict(line=row["line_id"], at=[s, n], **speech)


def _transition(item, rows, side, at):
    script = item["dialogue"][item["assets"][side]]
    locs, required = _reachable(script, side)
    if locs.keys() != required or any(v != [at] for v in locs.values()):
        return None
    lines = reading(item, rows, side)
    hits = [i for i, row in enumerate(lines) if row.get("_address") == tuple(at)]
    if len(hits) != 1 or not 0 < hits[0] < len(lines) - 1:
        return None
    pos, = hits
    row = lines[pos]
    if (
        row.get("_choice") or row.get("_depth") or row.get("line_type") != "narration"
        or row.get("selected_variant") not in (None, side)
        or script["sections"][at[0]][at[1]] != {"say": [row["source_key"]]}
    ):
        return None
    occurrences = [
        o for o in (row.get("perform") or {}).get("occurrences", ())
        if o.get("asset") == item["assets"][side] and [o.get("section"), o.get("node")] == at
    ]
    if len(occurrences) != 1 or any(occurrences[0].get(k) != v for k, v in {
        "node_type": "TransitionWithActionsCfg", "parent_node_type": "MainCityChatTransitionWithActionsNode",
        "text_field": "DialogueKey", "is_narration": True, "is_option": False,
    }.items()):
        return None
    return lines[0], lines[pos-1], row, lines[pos+1]


def _departure(index, actors, marks):
    if [m[2] for m in marks] != ["hide", "show"]:
        return None
    leave, shown = (m[3] for m in marks)
    obj = actors.get(leave)
    if not obj or not (match := _EXIT.fullmatch(obj["position"])):
        return None
    key = int(match[2])
    step = index.steps.get(key, {})
    targets = step.get("city_objective", {}).get("objects", ())
    previous = step.get("city_path", {}).get("previous", ())
    if (
        len(targets) != 1 or step.get("city_targets") != [shown] or targets[0]["tag"] != shown
        or len(previous) != 1 or _adjacent(index.steps, previous[0]) != key
        or not (following := _adjacent(index.steps, key))
        or not targets[0]["position"].startswith(match[1] + "_NPCPos_")
        or not _nearby(targets[0].get("location"), obj) or leave == shown
        or any(a.get("name_key") != f"NPCName_{a['npc']}" or not a.get("name") for a in (obj, targets[0]))
        or obj["name"] == targets[0]["name"]
        or any(leave in s.get("city_targets", ()) for s in index.steps.values())
    ):
        return None
    action = dict(
        action="actor_exit", value=shown, position=obj["position"], hidden=obj, shown=targets[0],
        distance=round(dist(obj["location"]["xyz"], targets[0]["location"]["xyz"]), 3),
        previous=previous[0], following=following,
    )
    return key, action, obj, dict.fromkeys("FM", targets[0])


def _arrival(index, actors, points, marks):
    if [m[2] for m in marks] != ["position", "show", "show", "show"]:
        return None
    position = marks[0][3]
    if not (match := _ENTRY.fullmatch(position)) or not (point := points.get(position)):
        return None
    key = int(match[2])
    step = index.steps.get(key, {})
    tags = step.get("city_targets", ())
    cast = [actors.get(m[3]) for m in marks[1:]]
    if (
        len(tags) != 1 or step.get("offset") != 0 or step.get("city_path", {}).get("previous") != []
        or not (following := _adjacent(index.steps, key))
        or not all(a and a.get("name") and _nearby(point, a) for a in cast)
        or {a["position"] for a in cast} != {f"{match[1]}_NPCPos_{key}_{n}" for n in (1, 2, 3)}
    ):
        return None
    first = actors.get(tags[0])
    others = [a for a in cast if a["tag"] != tags[0]]
    if (
        not first or not first["position"].endswith("_1") or first.get("name_key") != f"NPCName_{first['npc']}"
        or index.legacy.get(f"object:{tags[0]}", {}).get("owners") != [key]
        or not (siblings := sibling_targets(index, others)) or others[0]["location"] != others[1]["location"]
    ):
        return None
    action = dict(
        action="family_arrival", value=tags[0], position=position, point=point, shown=cast, following=following,
    )
    return key, action, first, siblings


def _candidates(index):
    stage = index.diagnostics.get("city_objectives", {}).get("staging")
    if not stage:
        return
    actors = {a["tag"]: a for a in stage["actors"]}
    for item in index.media.values():
        assets = item.get("assets", {})
        if (
            item.get("kind") != "Chat" or item.get("registry_only") is not True or item.get("status") != "linked"
            or item.get("binding") != "perform_asset" or len(item.get("scenes", ())) != 1
            or assets.keys() != {"F", "M"} or assets["F"] != assets["M"]
            or item.get("id") != "perform:" + item["scenes"][0]["scene"] or item["scenes"][0]["family"] != "Chat"
        ):
            continue
        script = item.get("dialogue", {}).get(assets["F"], {})
        marks = script.get("city_marks", ())
        if not marks or not all(m[:2] == marks[0][:2] for m in marks):
            continue
        scope = _departure(index, actors, marks) or _arrival(index, actors, stage["points"], marks)
        if scope:
            yield item, marks[0][:2], scope


def _project(index, routes, candidates):
    records = []
    for item, at, (key, action, first, replies) in candidates:
        roles = {}
        family = action["action"] == "family_arrival"
        for side, target in replies.items():
            rows = routes[side]
            if not (found := _transition(item, rows, side, at)):
                break
            opening, before, transition, after = found
            start = _speech(item, rows, side, opening, first)
            reply = _speech(item, rows, side, after, target, sibling=family)
            if not start or not reply:
                break
            proof = dict(first=start, narration=transition["line_id"], reply=reply)
            if not family:
                last = _speech(item, rows, side, before, first)
                if (
                    not last or last["name_key"] != start["name_key"]
                    or last["at"] != [at[0], at[1]-1] or reply["at"] != [at[0], at[1]+1]
                ):
                    break
                proof["before"] = last
            roles[side] = proof
        if roles.keys() == {"M", "F"} and (family or roles["M"] == roles["F"]):
            records.append(dict(
                step=key, media=item["id"], context_only=True, trigger_verified=False,
                action=dict(**action, at=at, roles=roles),
            ))
    return records


def _facts(index, story):
    candidates = list(_candidates(index))
    if not candidates:
        return []
    wanted = {line for item, _, _ in candidates for line in item["lines"]}
    lines = [r for r in story if r["line_id"] in wanted]
    routes = {s: {r["line_id"]: r for r in select_route(lines, s)} for s in "FM"}
    return _project(index, routes, candidates)


def _sources(index, records):
    sources = index.diagnostics["data"]["tables"]
    return dict(
        objectives=index.diagnostics["city_objectives"]["sha256"],
        tables={k: sources[k]["sha256"] for k in ("NPCSub", "MainCityObject", "MainCityQuest", "NPCTransformSplit")},
        scripts={r["media"]: index.media[r["media"]]["dialogue"] for r in records},
    )


def connect_staging(index, story):
    if records := _facts(index, story):
        index.diagnostics["season_staging"] = dict(records=records, sha256=_digest(records, _sources(index, records)))


def check_staging(index, *, story=None, routes=None):
    report = index.diagnostics.get("season_staging")
    if not report and not index.diagnostics.get("city_objectives", {}).get("staging"):
        return []
    records = (report or {}).get("records", [])
    if report:
        require(records and report["sha256"] == _digest(records, _sources(index, records)), "主城切场证据或来源不符")
    if story is not None or routes is not None:
        expected = _facts(index, story) if routes is None else _project(index, routes, _candidates(index))
        require(expected == records, "主城切场和双视角原文不符")
    return records


def stage_notes(index, token, title, detail):
    for record in getattr(index, "diagnostics", {}).get("season_staging", {}).get("records", ()):
        if record["media"] != token:
            continue
        action, key = record["action"], record["step"]
        yield f"**场景对照**　{title(key)}。尚未确认任务发起对白的方式。"
        yield ""
        if action["action"] == "actor_exit":
            yield (
                f"{action['hidden']['name']}离场，切场时隐藏该角色并显示{action['shown']['name']}，"
                f"随后由{action['shown']['name']}接话。"
            )
        else:
            name = action["roles"]["F"]["first"]["name"]
            yield f"{name}先发言，切场时设置玩家位置并显示三名角色。两个视角分别由家人接话。"
        yield ""
        if detail:
            yield f"站位 `{action['position']}` 指向步骤 `{key}`，切场节点 `{action['at']}`。"
            yield ""
