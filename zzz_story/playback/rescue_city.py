"""Checked city script registrations on the old rescue path, without inventing callers."""

from __future__ import annotations

from collections import Counter

from ..sources.dialogue_nodes import scan_dialogues
from ..sources.legacy_tables import _table
from ..sources.rescue_chat import (
    SHEPHERD_ASSET,
    SHEPHERD_KEYS,
    SHEPHERD_NAME,
    SHEPHERD_SHA256,
    rescue_line,
    rescue_path,
    rescue_speaker,
)
from .branch_progress import paired_check
from .city_route import require
from .city_travel import _adjacent
from .dialogue import validate_dialogue
from .legacy import _listed_checks, direct
from .recovery import extend_media, recover
from .targets import LineIndex

# These reviewed positions are candidates, not a computed sequence. Rebuild
# the track from the two-way task graph, never by sorting the Perform IDs.
_CANDIDATES = {
    "perform:3019001": (10020252, 2162),
    "perform:3019005": (10020257, 2019),
    "perform:3019006": (10020259, 2164),
    "perform:3019003": (10020255, 2191),
    "perform:3019020": (10020258, 2186),
    "perform:3019011": (10020262, 2175),
    "perform:3019012": (10020265, 2177),
    "perform:3019013": (10020263, 2179),
    "perform:3019002": (10020254, 2163),
    "perform:3019007": (10020260, 1002),
}
_FIRST, _SECOND = 10020261, 10020264
_CHECKS = ((_FIRST, 10019810, 5040110), (_SECOND, 10019811, 106030808))


def missing_rescue_scenes(index):
    """Older snapshots can omit optional city scenes, never a declared registration."""
    declared = index.diagnostics.get("rescue_city", {}).get("media", [])
    require(declared == [t for t in _CANDIDATES if t in index.media], "搜救场景清单与演出索引不符")
    return _CANDIDATES.keys() - index.media.keys()


def _chain(steps, first, last):
    if first not in steps:
        return []
    path = [first]
    while path[-1] != last:
        key = _adjacent(steps, path[-1])
        if not key or key in path:
            return []
        path.append(key)
    return path


def rescue_path_checks(index):
    """Require both listed missions and their actual completion predicates on this exact track."""
    steps = index.steps
    path = _chain(steps, 10020277, 10020266)
    if not path or steps[path[0]]["parent"] != 100301001:
        return None
    roles = [10020252, 10020254, 10020257, 10020259, 10020255, 10020260, _FIRST,
             10020258, 10020262, 10020265, 10020263, _SECOND, 10020266]
    if path[-len(roles):] != roles:
        return None
    pair = paired_check(index, 10020255)
    if not pair or pair["kind"] != "letter" or pair["group"] != 10902:
        return None
    anchors = []
    for key, mission, event in _CHECKS:
        step = steps[key]
        city = index.legacy.get(f"city:{key}", {})
        linked = step.get("legacy", ())
        groups = index.legacy.get(f"mission:{mission}", {}).get("groups", ())
        if (
            city.get("missions") != [mission] or city.get("incomplete")
            or len(linked) != 1 or not direct(linked[0]) or not linked[0].get("listed")
            or linked[0].get("mission") != mission or linked[0].get("condition_kind") != 3010
            or linked[0].get("state") != 3 or len(groups) != 1 or groups[0]["event"] != event
            or _listed_checks(step["completion"], [mission]) != {mission: linked[0]["condition"]}
        ):
            return None
        anchors.append(dict(step=key, mission=mission, event=event, condition=linked[0]["condition"], state=3))
    return dict(steps=path, missions=anchors, between=path[path.index(_FIRST) + 1:path.index(_SECOND)])


def other_rescue_path(index):
    """An independently configured path lists the same missions but checks state 2."""
    steps = index.steps
    path = _chain(steps, 1203670107, 1203670115)
    if (
        len(path) != 8 or steps[path[0]]["parent"] != 12036701 or path[1] != 1203670109
        or path[2] != 1203670110
        or any(steps.get(1203670108, {}).get("city_path", {}).get(field) != [] for field in ("previous", "next"))
        or steps.get(1203670108, {}).get("parent") != 12036701
    ):
        return None
    checks = []
    for key, (_, mission, _) in zip((path[2], path[-1]), _CHECKS, strict=True):
        step = steps[key]
        rule = step["completion"]
        links = step.get("legacy", ())
        if (
            len(links) != 1 or not links[0].get("listed") or links[0].get("mission") != mission
            or direct(links[0]) or rule["logic"] != "single" or len(rule["terms"]) != 1
        ):
            return None
        term = rule["terms"][0]
        if (
            term.get("kind") != 3014 or term.get("state") != 2 or term.get("quest") != mission
            or term.get("arguments") != f"ID:{mission}|State:2" or rule["expression"] != str(term.get("id"))
        ):
            return None
        checks.append(dict(step=key, mission=mission, condition=term["id"], state=2))
    return dict(parent=12036701, steps=path, missions=checks, detached=1203670108)


def _check_cast(script, rows, path):
    """Require exact agreement of all speech addresses, including unnamed slot-bound lines."""
    cast = script["rescue_cast"]
    marks = script["rescue_marks"]
    require(
        cast and [a["slot"] for a in cast] in ([0], [0, 2]) and cast[0]["actor"] > 0
        and len({a["slot"] for a in cast}) == len({a["actor"] for a in cast}) == len(cast)
        and script["sections"][0][:2] == [{"say": []}, {"say": []}],
        "搜救场景的初始演员不唯一",
    )
    entries = [[0, 0, "enter", a["actor"]] for a in cast if a["actor"]]
    first = cast[0]["actor"]
    require(marks[:len(entries) + 2] == [*entries, [0, 1, "look", first], [0, 2, "speaker", first]],
            "搜救场景的出场、视线与首句不符")
    spoken = {}
    for actor in cast:
        require(type(actor["slot"]) is int and actor["slot"] >= 0 and type(actor["actor"]) is int
                and actor["actor"] >= 0 and actor["lines"], "搜救演员槽位无效")
        for s, n, key, alias in actor["lines"]:
            require((s, n) not in spoken, "搜救发言位置重复")
            spoken[s, n] = (key, actor, alias)
    expected = {(s, n): key for s, group in enumerate(script["sections"]) for n, node in enumerate(group)
                for key in node.get("say", ())}
    require({pos: v[0] for pos, v in spoken.items()} == expected, "搜救出场记录缺少对白")
    visible = [[s, n, "speaker", actor["actor"]] for (s, n), (_, actor, _) in sorted(spoken.items()) if actor["actor"]]
    require(marks == [*entries, [0, 1, "look", first], *visible], "搜救出场记录与发言位置不一致")
    for row in rows:
        link = row["perform"]
        key = row["source_key"]
        require(link.get("assets") == [path] and len(link["occurrences"]) == 1
                and link.get("sides") in (["M", "F"], ["F", "M"])
                and not any(link.get(k) for k in ("copy_of", "paired_key", "explicit_gender")),
                "搜救原文资源不唯一")
        occ = link["occurrences"][0]
        require(occ.get("asset") == path and occ["is_narration"] is False
                and occ["is_option"] is link.get("is_option") is (row["line_type"] == "option"),
                "搜救原文位置或类型不符")
        if occ["is_option"]:
            require(occ["node_type"] == "MainCityChatTransitionDisplayItem"
                    and occ["parent_node_type"] == "MainCityChatTransitionNode" and occ["text_field"] == "textKey"
                    and not row.get("speaker"), "搜救选项节点不符")
            continue
        source, actor, alias = spoken[occ["section"], occ["node"]]
        require(
            key == source and type(occ.get("actor_id")) is int and occ["actor_id"] == actor["actor"]
            and (occ.get("avatar") or "") == alias and occ.get("hide_name") is False
            and occ["node_type"] == occ["parent_node_type"] == "MainCityChatPlayStoryNode"
            and occ["text_field"] == "dialogueKey" and row["line_type"] == "dialogue"
            and row.get("speaker") and _cast_name(script, actor, row, alias, path),
            "搜救原文与角色署名不符",
        )


def _cast_name(script, actor, row, alias, path):
    link = row["perform"]
    if not alias:
        return (
            actor["name"] == row["speaker"] == rescue_speaker(script, row["source_key"], link)
            and row.get("speaker_source") == "scene_alias" and row.get("speaker_status") == "inferred"
        )
    if link.get("avatars") != [alias] or row.get("speaker_source") != "perform" or row.get("speaker_status") != "resolved":
        return False
    # In this conversation the entrance uses an NPC name and the spoken
    # lines use distinct local labels. Preserve both of the original names.
    if path.endswith("/Chat_ChapterTGS_20.asset"):
        return (actor["slot"], actor["actor"], actor["key"], alias, row["speaker"]) in (
            (0, 2186, "NPCName_100172381", "Chat_ChapterTGS_20_Name1", "治安官"),
            (2, 0, "", "Avatar_Male_Size01_Wise", "哲"),
        )
    return actor["key"] == alias and actor["name"] == row["speaker"]


def _context(index, item, bound, actor):
    token = item["id"]
    key, expected = _CANDIDATES[token]
    asset = rescue_path(item, city=True)
    require(asset and asset.endswith(f"/Chat_ChapterTGS_{token[-2:]}.asset")
            and not item.get("scenes") and item["lines"] == item.get("legacy_lines")
            and not item.keys() & {"catalog_chapter", "special_tape", "relocated", "dialogue_gap"},
            "搜救主城场景缺少独立的旧版脚本")
    validate_dialogue(item, bound)
    script = item["dialogue"][asset]
    rows = [bound[line] for line in item["lines"]]
    for row in rows:
        source = row["source_key"]
        if row.get("recovered_from"):
            require(row["recovered_from"] == token and rescue_line(item, source, row["perform"], city=True),
                    "搜救补录行与主城脚本不符")
        else:
            require(row["chapter"] == "legacy.ChatChapterTGS" and row["family"] == "Chat"
                    and source.startswith("Chat_ChapterTGS_"), "搜救场景混入其他原文")
    _check_cast(script, rows, asset)
    primary = script["rescue_cast"][0]
    step = index.steps[key]
    objects = step.get("city_objective", {}).get("objects", ())
    require(len(objects) == 1 and step["city_targets"] == [objects[0]["tag"]], "搜救目标不唯一")
    target = objects[0]
    if asset == SHEPHERD_ASSET:
        require(
            script["sha256"] == SHEPHERD_SHA256 and len(script["rescue_cast"]) == 1
            and primary["key"] == SHEPHERD_NAME and primary["speech_slot"] == 1
            and target["position"] == "Workshop_NPCPos_Quest253_Shepherd05"
            and target["npc"] == 100180712 and target["name"] == "「牧羊人」"
            and len(rows) == len(SHEPHERD_KEYS) and {r["source_key"] for r in rows} == set(SHEPHERD_KEYS)
            and script["sections"][0][5] == {"options": [[SHEPHERD_KEYS[i], [1, 0]] for i in (3, 4)]},
            "牧羊人的出场槽位、对白或选项汇合点不符",
        )
    else:
        require(all("speech_slot" not in role for role in script["rescue_cast"]), "其他演员不得跨槽位发言")
    if key == 10020255:
        require(
            target["position"] == "Street_NPCPos_Quest10020255_Elfy"
            and index.legacy.get("object:2191", {}).get("owners") == [key]
            and [i["id"] for i in target.get("interactions", ())] == [20000002],
            "私信步骤与临街交谈对象不符",
        )
    require(
        expected == actor["tag"] == primary["actor"] and actor["position"] == target["position"]
        and actor["position"] and primary["name"] and (key == 10020260 or primary["name"] == target["name"]),
        "搜救演员、目标站位或名称变更",
    )
    if key == 10020260:
        require(
            actor["tag"] == target["tag"] and actor["npc"] == target["npc"] == 100171031
            and target["position"] == "Workshop_NPCPos_Hollow" and target["name_key"] == "NPCName1002"
            and primary["key"] == "Chat_ChapterTGS_07_Name1" and primary["name"] == "Fairy"
            and len(script["rescue_cast"]) == 1 and "搜索铃" in step["city_objective"]["description"]
            and "Fairy" in step["city_objective"]["description"]
            and script["sha256"] == "60eb5abed752c65761ffe349dd95e975c92373a9e4c0ea90322400700c7a08b8"
            and script["sections"][0][4] == {"options": [[f"Chat_ChapterTGS_07_0{i}", [1, 0]] for i in (3, 4)]}
            and all(index.steps[k]["city_targets"] == [1002] for k in (_FIRST, _SECOND)),
            "搜救行动的设备或发言者不符",
        )
        relation = "device_speaker"
    elif key == 10020258:
        # The city target is a different tag and NPC from the actor in the
        # scene. Their transform and the opening name key are the same.
        require(target["tag"] == 2199 and actor["npc"] == 100172311 and target["npc"] == 100172381
                and primary["key"] == target["name_key"], "治安官的站位或名称键不符")
        relation = "position_and_name"
    else:
        require(actor["tag"] == target["tag"] and actor["npc"] == target["npc"], "搜救目标对象不符")
        relation = "target_and_speech"
    return dict(step=key, actor=actor, target=target["tag"], relation=relation,
                context_only=True, trigger_verified=False)


def connect_rescue_city(index, resources, tables, data, text, speakers, extra):
    """Publish a scene only after full source, track and double-route validation."""
    if speakers is None or not index.legacy or not (track := rescue_path_checks(index)):
        return
    objects = _table(data, "MainCityObject")
    if not objects:
        return
    lines = LineIndex.build([], [], (r for r in extra if r["chapter"] == "legacy.ChatChapterTGS"))
    known = {r["source_key"] for r in extra}
    owners = Counter(path for p in tables.perform.values() for path in {p.wise, p.belle} if path)
    wanted = {}
    for token in _CANDIDATES:
        if token in index.media:
            continue
        item = {**lines.resolve(token, tables, text), "registry_only": True, "rescue_context": {}}
        asset = rescue_path(item, city=True)
        if asset and owners[asset] == 1:
            wanted[asset] = item
    if not wanted:
        return
    scripts, _ = scan_dialogues(resources, set(wanted), text=text, rescue_city=True)
    for path, item in wanted.items():
        if path not in scripts or "rescue_cast" not in scripts[path]:
            continue
        token = item["id"]
        _, tag = _CANDIDATES[token]
        if tag not in objects:
            continue
        obj = objects[tag]
        actor = dict(tag=tag, npc=obj.number(1), position=obj.text(2))
        script = {k: v for k, v in scripts[path].items() if k not in ("city_marks", "city_actor", "rescue_actor")}
        script["rescue_marks"] = scripts[path].get("city_marks", [])
        proof = {path: script}
        additions = recover(item, proof, known, speakers, text, len(extra), rescue=True)
        candidate = extend_media(item, additions) if additions else item
        candidate["dialogue"] = proof
        bound = {r["line_id"]: r for r in [*lines.assets[path], *additions]}
        try:
            candidate["rescue_context"] = _context(index, candidate, bound, actor)
        except (ValueError, TypeError, KeyError, IndexError):
            # Unverified material is not admitted into either the media index
            # or the append-only suffix. Other scenes have their own proof.
            continue
        index.media[token] = candidate
        extra.extend(additions)
        known.update(r["source_key"] for r in additions)
        index.diagnostics["dialogue"]["recovered"].extend(r["line_id"] for r in additions)
    admitted = [key for key in _CANDIDATES if "rescue_context" in index.media.get(key, {})]
    if admitted:
        index.diagnostics["rescue_city"] = dict(track=track, media=admitted)


def check_rescue_city(index, extra):
    """Validate the narrower catalog separately from in-level calls."""
    registered = {t: item for t, item in index.media.items() if "rescue_context" in item}
    report = index.diagnostics.get("rescue_city")
    if not registered and report is None:
        return set()
    track = rescue_path_checks(index)
    require(
        registered and registered.keys() <= _CANDIDATES.keys() and track
        and report == dict(track=track, media=[t for t in _CANDIDATES if t in registered]),
        "搜救场景关联的任务链、完成条件或清单不符",
    )
    bound = {r["line_id"]: r for r in extra if r.get("chapter") in {"legacy.ChatChapterTGS", "legacy.Perform"}}
    for token, item in registered.items():
        context = item["rescue_context"]
        require(item["id"] == token and _context(index, item, bound, context["actor"]) == context,
                "搜救主城登记与目标证据不符")
    return set(registered)


def rescue_note(index, token, title, detail=False):
    """A lookup may start from the task, the performance, or one original line."""
    item = index.media[token]
    match = item.get("rescue_context")
    if not match:
        return []
    track = rescue_path_checks(index)
    key = match["step"]
    require(
        track and key in track["steps"] and _CANDIDATES.get(token) == (key, match["actor"]["tag"])
        and rescue_path(item, city=True) and match["trigger_verified"] is False
        and match["context_only"] is True and index.steps[key]["city_targets"] == [match["target"]],
        "搜救场景与任务目标不符",
    )
    pos = track["steps"].index(key)
    context = " → ".join(title(k) for k in track["steps"][pos - 1:pos + 2])
    note = (
        "出场名称键和站位相同，任务对象与脚本对象编号不同。"
        if match["relation"] == "position_and_name"
        else "任务目标与脚本里的出场对象、视线和首句发言相符。"
    )
    if match["relation"] == "device_speaker":
        note = "出场对象是空洞深潜系统，发言的是 Fairy。两次搜救也以这台设备为目标。"
    elif key == 10020254:
        note = "牧羊人登场后用另一个槽位发言，五句对白均指向同一对象。两种回答都回到同一段叮嘱。"
    result = [
        f"**旧版搜救 · 任务对照**　{context}", "",
        f"*{note}主城交谈的发起方式待核实。两种视角共用哲寻找铃的原文。*", "",
    ]
    if key == 10020255:
        result.extend(["埃珐可以交谈。本步的完成条件检查私信进度，无法确认对话与阅读私信的先后。", ""])
    if key in track["between"]:
        result.extend(["这项目标在两次搜救的委托完成检查之间。", ""])
    if detail:
        actor = match["actor"]
        result.extend([
            f"步骤 `{key}`，目标 `{match['target']}`，出场对象 `{actor['tag']}`，站位 `{actor['position']}`。", "",
        ])
    return result
