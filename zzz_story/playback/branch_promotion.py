"""First promotion in the intermission. The two guide gates bracket a separate commission."""

from __future__ import annotations

from .branch_progress import _single, _state, paired_check
from .branch_staging import _speech
from .city_goals import linear_objectives, matches_objective
from .city_route import sibling_targets
from .dialogue_graph import control_graph, reunions
from .legacy import linked_battles
from .voice import reading

# Reviewed scenes, in reading order only. The earlier conversation about
# collecting observation data (30100110) shares the UI label, not this task.
STEPS = (10021193, 10021192, 10021184, 10020243, 10021173, 10021174)
MISSION = 19900101
MEDIA = ("perform:30100301", "perform:30100141", "perform:30100302", "perform:30100187")
_POSITION = "Workshop_PlayerPos_Quest10020243"


def sources(index, quest, token):
    if quest not in (*STEPS, MISSION) and token not in MEDIA:
        return ()
    season = index.diagnostics.get("season_one", {})
    if (season.get("status") != "checked" or 100301001 not in season.get("entries", ())
            or any(k not in index.steps for k in STEPS) or linear_objectives(index, STEPS) != list(STEPS)):
        return ()
    for t in MEDIA:
        item = index.media.get(t, {})
        assets = item.get("assets", {})
        if (item.get("id") != t or item.get("kind") != "Chat" or item.get("status") != "linked"
                or item.get("binding") != "perform_asset" or item.get("registry_only") is not True
                or len(item.get("scenes", ())) != 1 or item["scenes"][0]["chapter"] != "Chapter01"
                or assets.keys() != {"F", "M"} or (assets["F"] != assets["M"]) != (t == MEDIA[-1])
                or not set(assets.values()) <= item.get("dialogue", {}).keys()):
            return ()
    return MEDIA


def _scenes(index, side, rows, before, after):
    """Check each voice at its actual node, including both gender-specific exits."""
    sibling = before["name"]
    samples = (
        (before, "nn", {0: "声望晋升试炼", 1: "回家和" + ("哥哥" if side == "F" else sibling)}, {}),
        (before, "nddod", {0: "告诉了" + sibling, 2: "传奇绳匠", 4: "绳网的账号信息页面"}, {}),
        (before, "dood", {0: "声望晋升的细节", 3: "参加晋升考核"}, {(1, 2): (2, 1)}),
        (after, "dddooddd", {0: "完成了晋升", 5: "音擎驱动盘", 7: "试装"}, {(0, 5): (1, 0)}),
    )
    scenes = []
    for token, (actor, kinds, words, joins) in zip(MEDIA, samples, strict=True):
        item = index.media[token]
        proof = item["dialogue"][item["assets"][side]]
        lines = reading(item, rows, side)
        if (len(lines) != len(kinds) or any(term not in lines[n]["text"] for n, term in words.items())
                or reunions(*control_graph(proof["sections"], side))[0] != joins):
            return None
        for kind, line in zip(kinds, lines, strict=True):
            if (line.get("_depth") or line.get("line_type") != {"d": "dialogue", "n": "narration", "o": "option"}[kind]
                    or bool(line.get("_choice")) != (kind == "o")
                    or kind == "d" and not _speech(item, rows, side, line, actor, sibling=True)):
                return None
        scene = dict(first=lines[0]["line_id"], last=lines[-1]["line_id"], lines=len(lines))
        if joins:
            scene["join"] = list(next(iter(joins.values())))
        scenes.append(scene)
    return dict(name=sibling, tags=[before["tag"], after["tag"]], avatar=before["avatar"], scenes=scenes)


def _guide(index, key, number, terms):
    """Only cite instructions shared, in order, across every registered layout."""
    check = paired_check(index, key)
    if not check or check.get("group") != number:
        return None
    groups = index.steps[key].get("city_tutorial", {}).get("groups", ())
    if len(groups) == 1 and all(groups[0].get(k) == v for k, v in index.steps[key]["city_guide"].items()):
        layouts = {}
        for script in groups[0]["scripts"]:
            selected = [c for c in script["cues"] if c["tip"] in terms]
            if ([c["tip"] for c in selected] != list(terms)
                    or any(terms[c["tip"]] not in c["text"] for c in selected)):
                return check
            layouts[script["id"]] = [c["at"] for c in selected]
        if layouts:
            check.update(tips=list(terms), layouts=layouts)
    return check


def promotion_order(index, quests, routes):
    if not sources(index, STEPS[0], None):
        return None
    steps = index.steps
    if any(steps[k].get("parent") != 100301001 or steps[k].get("city_events")
           or not matches_objective(index, quests, k, legacy=True) for k in STEPS):
        return None
    level, chat, account, trial, reward, disc = STEPS
    guides = [_guide(index, account, 80, {20008006: "个人信息", 20008002: "绳匠档案"}),
              _guide(index, disc, 54, {20005404: "音擎装备", 20005406: "驱动盘插槽", 20005409: "装配驱动盘"})]
    check = _state(_single(steps[trial]))
    if (_single(steps[level]) != dict(id=30070020, kind=3007, arguments="")
            or not all(guides)
            or check != dict(step=MISSION, state=3, kind=3014, id=1040140212)
            or quests.get(MISSION, {}).get("name") != "绳之道Ⅰ"
            or steps[trial].get("legacy") != [dict(mission=MISSION, condition=check["id"], listed=True)]
            or steps[trial].get("city_targets") != [1002]):
        return None
    battles = list(linked_battles(index, steps[trial]["legacy"][0]))
    if len(battles) != 1 or battles[0].event != 5000001 or battles[0].visible(True):
        return None
    before, after = (sibling_targets(index, steps[k].get("city_objective", {}).get("objects", ()))
                     for k in (chat, reward))
    item = index.media[MEDIA[2]]
    proof = item["dialogue"][item["assets"]["F"]]
    marks = [[0, 0, "position", _POSITION], [0, 0, "show", 201010], [0, 0, "show", 201011]]
    if (not before or not after or proof.get("city_marks") != marks
            or sorted(steps[chat]["city_targets"]) != [201010, 201011]
            or sorted(steps[reward]["city_targets"]) != [201042, 201043]
            or [c["media"] for c in steps[trial].get("city_clues", ())] != [MEDIA[2]]):
        return None
    roles = {}
    for side in ("F", "M"):
        a, b = before[side], after[side]
        if (not a.get("npc") or a["npc"] != b.get("npc") or a["avatar"] != b["avatar"]
                or a.get("position") != "Workshop_NPCPos_ARole36" or b.get("position") != "Workshop_NPCPos_ARole39"
                or a["tag"] not in steps[chat]["city_targets"] or b["tag"] not in steps[reward]["city_targets"]):
            return None
        roles[side] = _scenes(index, side, routes[side], a, b)
        if not roles[side]:
            return None
    return dict(steps=list(STEPS), media=list(MEDIA), roles=roles, position=_POSITION, guides=guides,
                mission=check, battle=battles[0].event, trigger_verified=False, runtime_order_verified=False)
