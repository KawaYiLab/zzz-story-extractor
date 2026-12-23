"""Optional first-season city facts independent of chat scripts and playback calls."""

from __future__ import annotations

import hashlib
import json
import math
import re
import struct
from collections import defaultdict

from flatbuffers import flexbuffers

from .legacy_tables import _table

_CORE = {"MainCityQuest", "MainCityObject", "NPCSub", "MainCityGraphConfig"}
_OPTIONAL = {
    "NPCTransformSplit",
    "InteractData",
    "PhotoData",
    "PhotoQuest",
    "PsTask",
    "AvatarBase",
    "QuestConfig",
    "MainCityObjectState",
    "ClueConfig",
    "ConditionConfig",
    "TransitionConfig",
}
_POINT = re.compile(r"Main_(Chapter\d+)_[A-Za-z0-9]+_PlayerPos_\w+")
_NAMED_POINT = re.compile(r"[A-Za-z0-9]+_(?:NPCPos|PlayerPos)_(?:Main_)?([1-9]\d{6,9})_[1-9]\d*")


def _location(transforms, key):
    # A named FlexBuffer map, not a vector. Some unrelated keys are non-ASCII.
    if not transforms or not key:
        return None
    try:
        row = transforms[key].Value
        xyz = [row[f"Position{axis}"] for axis in "XYZ"]
        if row["ID"] != key or not all(type(v) in (int, float) and math.isfinite(v) for v in xyz):
            return None
        if all(type(row[k]) is int and row[k] > 0 for k in ("AreaID", "Selection")):
            return {"area": row["AreaID"], "section": row["Selection"], "xyz": xyz}
    except (ValueError, TypeError, KeyError, IndexError, AttributeError, struct.error):
        return None


_QUEST_TRANSFORM = re.compile(
    r"[A-Za-z0-9_]+_(?:Player|NPC)Pos_(?:Quest_?|(?:Chapter\d+|Main)_)([1-9]\d{6,9})(?:_\d+)?"
)


def _transition_settings(index, members, transitions, pages, transforms, text):
    """Keep a named destination separate from the request that may use it.

    Disabled spawn fields are still valuable for version comparisons. Only
    enabled fields may have a resolved destination. Loading text is a separate
    switch, so a disabled spawn may still have an active loading page.
    """
    requested = {
        value for item in getattr(index, "media", {}).values()
        if item.get("kind") == "Chat" and (
            item.get("catalog_chapter") or any(
                re.fullmatch(r"Chapter(?:0[01345]0?|02|025|060|070)", scene.get("chapter", ""))
                for scene in item.get("scenes", ())
            )
        )
        for script in item.get("dialogue", {}).values()
        for _, _, op, value in script.get("city_marks", ()) if op == "exit"
    }
    for key, row in sorted(transitions.items()):
        name = row.text(7)
        match = _QUEST_TRANSFORM.fullmatch(name)
        step = int(match[1]) if match else None
        if step not in members and key not in requested:
            continue
        setting = dict(id=key, enabled=row.flag(6), position=name)
        if step in members:
            setting["named_step"] = step
        if setting["enabled"] and (point := _location(transforms, name)):
            setting["location"] = point
        if row.number(4) == 2 and (page := pages.get(row.number(5))) and page.number(3) == 4:
            source = page.text(5)
            if source and (raw := text.get(source)) and raw.strip():
                setting["loading"] = dict(tip=row.number(5), source_key=source, text=raw)
        yield setting


def _check_settings(settings, members, sources):
    seen = set()
    for entry in settings:
        name = entry["position"]
        match = _QUEST_TRANSFORM.fullmatch(name)
        step = int(match[1]) if match else None
        if (
            type(entry["id"]) is not int or entry["id"] <= 0 or entry["id"] in seen
            or "TransitionConfig" not in sources or type(entry["enabled"]) is not bool
            or entry.get("named_step") != (step if step in members else None)
            or ("location" in entry and (not entry["enabled"] or not name or "NPCTransformSplit" not in sources))
            or ("loading" in entry and "LoadingPageTips" not in sources)
        ):
            raise ValueError("主城转场的任务标记、站位或来源不符")
        seen.add(entry["id"])


def _subjects(data):
    """An object belongs to a photo group. This does not require a 3088 completion rule."""
    groups = _table(data, "PhotoQuest")
    result = defaultdict(list)
    for record, row in _table(data, "PhotoData").items():
        ids = row.numbers(13)
        if row.number(2) != 1 or len(ids) != 1 or not (group := groups.get(ids[0])):
            continue
        if group.number(1) == group.number(3) == 1 and (point := row.text(4)):
            result[row.number(3)].append(dict(record=record, group=ids[0], point=point))
    return result


def _object(tag, row, npcs, avatars, interactions, photos, transforms, text, states):
    npc, position = row.number(1), row.text(2)
    value = dict(tag=tag, npc=npc, position=position)
    if location := _location(transforms, position):
        value["location"] = location
    alternate = row.text(35)
    if position.endswith("_StoreNPC_BedMale") and alternate == position.removesuffix("Male") + "Female":
        if point := _location(transforms, alternate):
            value["alternate"] = dict(position=alternate, location=point)
    # This is the object's initial animator configuration, NOT a quest state.
    if (pose := row.number(24)) and (state := states.get(pose)):
        parameters = [
            dict(key=state.text(i), kind=state.text(i + 1), value=state.text(i + 2))
            for i in (3, 6, 9)
            if state.text(i)
        ]
        value["pose"] = dict(id=pose, parameters=parameters)
    base = npcs[npc].text(1) if npc in npcs else ""
    label = row.text(4) or base
    if label and (name := text.get(label).strip()):
        value.update(name_key=label, name=name)
        if label == base == f"NPCName_{npc}" and len(avatars[name]) == 1:
            value["avatar"], value["avatar_key"] = avatars[name][0]
    # Never join by tag == InteractData.ID. IDs in the two spaces overlap.
    options = []
    for key in row.numbers(41):
        action = interactions.get(key)
        if action and (label := action.text(2)) and (name := text.get(label).strip()):
            options.append(dict(id=key, key=label, name=name))
    if options:
        value["interactions"] = options
    if tag in photos:
        value["subjects"] = photos[tag]
    return value


def _clue_conditions(data, members, text):
    """Only atomic 3014 conditions, including an explicitly bound commission."""
    if not {"ClueConfig", "ConditionConfig"} <= data.tables.keys():
        return []
    states = _table(data, "ConditionConfig")
    result = []
    missions = {
        r["mission"]
        for step in members.values()
        for r in step.get("legacy", ())
        if "mission" in r and "condition" in r
    }
    for number, row in _table(data, "ClueConfig").items():
        expression = row.text(7)
        if not re.fullmatch(r"[1-9]\d{0,9}", expression) or not (rule := states.get(int(expression))):
            continue
        match = re.fullmatch(r"ID:([1-9]\d*)\|State:3", rule.text(1))
        if rule.number(4) != 3014 or rule.number(5) != 1 or not match:
            continue
        target = int(match[1])
        if target not in members and target not in missions:
            continue
        name, description = row.text(1), row.text(9)
        if not (name and description and text.get(name) and text.get(description)):
            continue
        result.append(
            dict(
                id=number,
                name_key=name,
                name=text.get(name),
                description_key=description,
                description=text.get(description),
                condition=int(expression),
                quest=target,
                state=3,
                scope="step" if target in members else "mission",
            )
        )
    return result


def _read(index, data, text, members):
    quests, objects, npcs = (_table(data, k) for k in ("MainCityQuest", "MainCityObject", "NPCSub"))
    descriptions = _table(data, "QuestConfig")
    states = _table(data, "MainCityObjectState")
    interactions, photos = _table(data, "InteractData"), _subjects(data)
    avatars = defaultdict(list)
    for avatar, row in _table(data, "AvatarBase").items():
        if (key := row.text(2)).startswith("Avatar_") and (name := text.get(key)):
            avatars[name].append((avatar, key))
    raw = data.tables.get("NPCTransformSplit")
    transforms = flexbuffers.GetRoot(raw.data).AsMap if raw else None

    def object_for(tag):
        return _object(tag, objects[tag], npcs, avatars, interactions, photos, transforms, text, states)

    targets = {}
    chapters = set()
    for key, step in members.items():
        tags = step.get("city_targets")
        if not tags:
            continue
        if key not in quests:
            raise ValueError("缺少主城任务目标配置")
        row = quests[key]
        if (
            row.number(11) != step["parent"]
            or row.numbers(38) != tuple(tags)
            or any(t not in objects for t in tags)
        ):
            raise ValueError("主城任务目标与原配置不符")
        items = [object_for(t) for t in tags]
        for item in items:
            if match := re.match(r"Main_(Chapter\d+)_", item["position"]):
                chapters.add(match[1])
        targets[key] = dict(
            kind=row.number(2),
            section=row.number(10),
            sections=list(row.numbers(36)),
            objects=items,
        )
        if quest := descriptions.get(key):
            for slot, field in ((3, "description"), (4, "target")):
                label = quest.text(slot)
                if label and (value := text.get(label)):
                    targets[key][field] = value
                    targets[key][field + "_key"] = label
    points, actors = {}, {}
    stage_actors, stage_points = {}, {}
    for item in index.media.values():
        for proof in item.get("dialogue", {}).values():
            for _, _, action, value in proof.get("city_marks", ()):
                # Early scenes sometimes name the task on a departing NPC, not the
                # objective. Keep these names separate from actual target owners.
                if item.get("registry_only") and action in ("position", "hide", "show"):
                    name = value if action == "position" else objects[value].text(2) if value in objects else ""
                    if (tagged := _NAMED_POINT.fullmatch(name)) and int(tagged[1]) in quests:
                        task = int(tagged[1])
                        step = index.steps.get(task, {})
                        if (
                            step.get("parent") == quests[task].number(11)
                            and step.get("city_targets") == list(quests[task].numbers(38))
                            and (point := _location(transforms, name))
                        ):
                            if action == "position":
                                stage_points[name] = point
                            else:
                                stage_actors[value] = object_for(value)
                if action in ("look", "show", "hide") and value not in actors and value in objects:
                    actor = objects[value]
                    match = re.fullmatch(rf"Main_(Chapter\d+)_[A-Za-z0-9]+_NPCPos_{value}", actor.text(2))
                    if match and match[1] in chapters:
                        actors[value] = object_for(value)
                if action != "position" or value in points or not (match := _POINT.fullmatch(value)):
                    continue
                if match[1] in chapters and (location := _location(transforms, value)):
                    points[value] = location
    transitions = _table(data, "TransitionConfig")
    # Only retain enabled transition destinations referenced by the scripts.
    for key, row in transitions.items():
        transition = getattr(index, "legacy", {}).get(f"transition:{key}")
        if not transition or not row.flag(6) or row.text(7) != transition.get("position"):
            continue
        name = row.text(7)
        match = _POINT.fullmatch(name)
        if match and match[1] in chapters and (point := _location(transforms, name)):
            points[name] = point
    graphs = []
    for graph, row in _table(data, "MainCityGraphConfig").items():
        for task in row.numbers(3):
            if task in members:
                graphs.append(
                    dict(
                        id=graph,
                        task=task,
                        script=row.text(6) or row.text(1),
                        override=row.text(2),
                    )
                )
    lists = []
    for number, row in _table(data, "PsTask").items():
        ids = row.numbers(5)
        if ids and set(ids) <= members.keys() and row.number(3) == 1 and len(set(ids)) == len(ids):
            lists.append(dict(id=number, key=row.text(2), steps=list(ids)))
    # A parameter alone is not a spawn. Actual pin use is verified separately.
    graph_actors = {}
    for flow in getattr(index, "flows", {}).values():
        if not set(flow.get("city", {}).get("quests", ())) & members.keys():
            continue
        program = flow.get("city_navigation", {}).get("program", {})
        for value in program.get("defaults", {}).values():
            if type(value) is not int or value not in objects or value in graph_actors:
                continue
            point = objects[value].text(2)
            if re.fullmatch(rf"Main_Chapter\d+_\w+_NPCPos_{value}", point):
                graph_actors[value] = object_for(value)
    facts = dict(
        points=points,
        actors=list(actors.values()),
        graphs=graphs,
        checkpoints=lists,
        graph_actors=list(graph_actors.values()),
        clues=_clue_conditions(data, members, text),
    )
    if transitions and "LoadingPageTips" in data.tables:
        facts["transitions"] = list(_transition_settings(
            index, members, transitions, _table(data, "LoadingPageTips"), transforms, text,
        ))
    if stage_points or stage_actors:
        facts["staging"] = dict(points=stage_points, actors=list(stage_actors.values()))
    return targets, facts


def _members(index):
    season = index.diagnostics.get("season_one", {})
    parents = set(season.get("entries", ())) if season.get("status") == "checked" else set()
    return {key: step for key, step in index.steps.items() if step.get("parent") in parents}


def _digest(targets, facts):
    payload = json.dumps(
        [targets, facts],
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )
    return hashlib.sha256(payload.encode()).hexdigest()


def connect_objectives(index, data, text):
    if not _CORE.issubset(data.tables) or not (members := _members(index)):
        return
    try:
        targets, facts = _read(index, data, text, members)
    except (
        ValueError,
        TypeError,
        KeyError,
        IndexError,
        AttributeError,
        struct.error,
    ) as exc:
        index.diagnostics["city_objectives"] = {
            "status": "unavailable",
            "reason": type(exc).__name__,
        }
        return
    sources = sorted((_CORE | _OPTIONAL) & data.tables.keys())
    if "transitions" in facts:
        sources = sorted([*sources, "LoadingPageTips"])
    report = dict(steps=len(targets), tables=sources, **facts)
    index.diagnostics["city_objectives"] = dict(**report, sha256=_digest(targets, report))
    for key, objective in targets.items():
        index.steps[key]["city_objective"] = objective


def check_objectives(index):
    report = index.diagnostics.get("city_objectives", {})
    targets = {k: s["city_objective"] for k, s in index.steps.items() if "city_objective" in s}
    if not targets and (not report or report.get("status") == "unavailable"):
        return
    members = _members(index)
    tables = index.diagnostics.get("data", {}).get("tables", {})
    sources = sorted((_CORE | _OPTIONAL) & tables.keys())
    if "transitions" in report and "LoadingPageTips" in tables:
        sources = sorted([*sources, "LoadingPageTips"])
    if (
        not _CORE.issubset(sources)
        or report.get("tables") != sources
        or any(not re.fullmatch(r"[a-f0-9]{64}", tables[k].get("sha256", "")) for k in sources)
        or report.get("steps") != len(targets)
        or set(targets) != {k for k, s in members.items() if s.get("city_targets")}
        or _digest(targets, {k: v for k, v in report.items() if k != "sha256"}) != report.get("sha256")
    ):
        raise ValueError("主城目标清单或来源不符")
    _check_settings(report.get("transitions", ()), members, sources)
    seen = {}
    for key, objective in targets.items():
        objects = objective["objects"]
        if ("target" in objective or "description" in objective) and "QuestConfig" not in sources:
            raise ValueError("主城目标文字缺少来源")
        if [obj["tag"] for obj in objects] != members[key]["city_targets"]:
            raise ValueError("主城目标顺序或归属不符")
        for obj in objects:
            if seen.setdefault(obj["tag"], obj) != obj:
                raise ValueError("重复的主城目标配置不一致")
            if obj.get("interactions") and "InteractData" not in sources:
                raise ValueError("主城交互缺少来源")
            if obj.get("subjects") and not {"PhotoData", "PhotoQuest"}.issubset(sources):
                raise ValueError("主城拍摄对象缺少来源")
            if "location" in obj and "NPCTransformSplit" not in sources:
                raise ValueError("主城目标坐标缺少来源")
    staging = report.get("staging", {})
    if staging:
        positions = [*staging["points"], *(a["position"] for a in staging["actors"])]
        tags = [a["tag"] for a in staging["actors"]]
        if (
            "NPCTransformSplit" not in sources or not positions or len(tags) != len(set(tags))
            or any("_PlayerPos_" not in p for p in staging["points"])
            or any("_NPCPos_" not in a["position"] or not a.get("location") for a in staging["actors"])
            or any(not (m := _NAMED_POINT.fullmatch(p)) or int(m[1]) not in index.steps for p in positions)
        ):
            raise ValueError("主城切场站位配置不符")
    for actor in [*report["actors"], *report.get("graph_actors", ()), *staging.get("actors", ())]:
        if seen.setdefault(actor["tag"], actor) != actor:
            raise ValueError("主城对白和任务目标中的同一对象配置不一致")
    if any("pose" in obj for obj in seen.values()) and "MainCityObjectState" not in sources:
        raise ValueError("主城对象初始状态缺少来源")
    if report.get("clues") and not {"ClueConfig", "ConditionConfig"}.issubset(sources):
        raise ValueError("剧情物品缺少配置或解锁条件")
    if any(v["task"] not in members for v in report["graphs"]):
        raise ValueError("主城运行图引用了范围外的任务")
    if report["checkpoints"] and (
        "PsTask" not in sources or any(not set(row["steps"]) <= members.keys() for row in report["checkpoints"])
    ):
        raise ValueError("主城进度表引用了范围外的任务")
