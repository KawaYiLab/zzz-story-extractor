"""Compare independent and shared scripts without using registrations as proof of a caller."""

from __future__ import annotations

from .branch_detours import ENTRIES, ROUTES, assessment_peers, detour_path
from .branch_outpost import DESK, outpost_order, outpost_sources
from .branch_scenes import shared_object_clues
from .city_cast import _speaker
from .city_effects import actions_for
from .city_games import result_writes
from .city_route import require, required_stages, verify_scene
from .legacy_city import _reachable
from .voice import reading

# The objective is a comparison point, never evidence of a caller.
SCENES = {
    30100304: (225020101, "苏茜请人帮忙", ((0, "老板"), (5, "送货"), (7, "漏掉了一箱"), (-1, "拜托你"))),
    30100305: (225020103, "苏茜收到货物", ((0, "货物带回来"), (5, "委托金"), (-1, "货箱"))),
    30100306: (225030101, "伊埃斯发现白色怪客", ((0, "白色的东西"), (-1, "店门口"))),
    30100307: (225040101, "当晚准备迎接牧羊人", ((-1, "如约而至"),)),
    30100308: (225040101, "录像带引出回忆", ((-1, "时间回到"),)),
    30100309: (225040109, "取得调查资格", ((0, "零号空洞调查"),)),
    30100310: (225050101, "蕾来电", ((4, "怀斯塔学会的蕾"), (7, "斯科特哨站"))),
    30100311: (225050102, "抵达哨站遇见苍角", ((0, "抵达了斯科特哨站"), (3, "罗兰长官"))),
    30100312: (225060101, "信箱里的花和卡片", ((0, "信箱"), (1, "鲜花"), (-1, "卡片"))),
    30100313: (225060102, "与家人谈论拉力委托", ((0, "信箱"), (3, "鲜花"), (5, "卡片"),
                                                (8, "绳网的委托页面"), (9, "「拉力委托」的中间商"),
                                                (12, "合作委托"), (-1, "拉力委托"))),
    30100314: (225070101, "伊埃斯转告安比来访", ((0, "你回来了"), (3, "刚才安比"), (6, "地铁站"), (-1, "发消息"))),
}

# These also occur in the interlude review. Require a matching run of objectives before reusing them.
_SUPPLY = {
    801013002: (225040113, 10021207, 102601, "卡斯珀说明哨站后勤",
                [(0, "卡斯珀", "想要申领"), (-1, None, "已开放「哨站后勤」物资兑换")]),
    801013003: (225040114, 10021208, 102202, "蕾确认全部权限",
                [(0, "蕾", "所有权限"), (-1, "蕾", "其他细节")]),
    801013004: (225040115, 10021209, 102202, "与蕾告别",
                [(0, "蕾", "还没有回信"), (-1, "蕾", "那时候就要拜托")]),
}
_REPAIR = ("perform:30100169", "perform:30100171", "perform:30100172", "perform:30100173")
_SHEPHERD = "perform:30100033"
_SHARED = {225030101: _REPAIR, 225040101: (_SHEPHERD,)}
_LINKS = {
    **{f"perform:{n}": (root, SCENES[n][0]) for root, (*_, scenes) in ENTRIES.items() for n in scenes},
    **{token: (225030101, step) for token, step in zip(_REPAIR, (225030102, 225030103, 225030104, 225030106), strict=True)},
    **{token: (225050101, step) for token, step in zip(DESK, (225050103, 225050104, 225050104, 225050106), strict=True)},
    **{f"perform:{n}": (225040101, step) for n, (step, *_) in _SUPPLY.items()},
    _SHEPHERD: (225040101, 225040102),
}
DETOUR_MEDIA = frozenset(_LINKS)


def _registered(item, number):
    assets = item.get("assets", {})
    return (item.get("id") == f"perform:{number}" and item.get("kind") == "Chat" and item.get("status") == "linked"
            and item.get("registry_only") is True and item.get("binding") == "perform_asset"
            and item.get("scenes") == [dict(chapter="Chapter01", family="Chat", scene=str(number))]
            and assets.keys() == {"F", "M"} and assets["F"] == assets["M"] and assets["F"] in item.get("dialogue", {}))


def detour_sources(index, path):
    if path[0] == 225050101:
        return outpost_sources(index, quest=path[0])
    numbers = ENTRIES[path[0]][3]
    if not all(_registered(index.media.get(f"perform:{n}", {}), n) for n in numbers):
        return ()
    if path[0] == 225040101 and all(_registered(index.media.get(f"perform:{n}", {}), n) for n in _SUPPLY):
        numbers += tuple(_SUPPLY)
    return tuple(f"perform:{n}" for n in numbers) + _shared_sources(index, path[0])


def comparison_sources(index, token):
    if token not in _LINKS or index.diagnostics.get("season_one", {}).get("status") != "checked":
        return ()
    root, _ = _LINKS[token]
    return detour_sources(index, [root])


def comparison_location(index, quests, token, routes):
    """Reverse only a checked comparison. Shared scenes keep their other possible owners."""
    if token not in _LINKS:
        return None
    root, key = _LINKS[token]
    path = detour_path(index, quests, ROUTES[root][0])
    if not path or key not in path:
        return None
    return checked_locations(path, detour_dialogue(index, quests, path, routes)).get(token)


def checked_locations(path, proof):
    """Project only comparisons that survived both protagonists' script checks."""
    locations = {s["media"]: s["step"] for s in proof.get("comparisons", ())}
    for section in ("shared", "outpost"):
        for token in (proof.get(section) or {}).get("media", ()):
            if token in _LINKS:
                locations[token] = _LINKS[token][1]
    return {token: key for token, key in locations.items()
            if key in path and _LINKS.get(token) == (path[0], key)}


def _arrival(index, key, proof, side, lines):
    tag, = index.steps[key]["city_targets"]
    obj = index.legacy[f"object:{tag}"]
    events, mandatory = _reachable(proof, side)
    position = f"Workshop_PlayerPos_{key}_1"
    marker = ("position", position)
    require(obj["position"] == f"Workshop_NPCPos_{key}_1" and obj["owners"] == [key] and marker in mandatory
            and ("show", tag) in mandatory and len(events[marker]) == 1
            and events[marker] == events["show", tag], "伊埃斯的开场对象与主角站位不符")
    at, = events[marker]
    reply = next((r for r in lines if r.get("speaker") == ("哲" if side == "F" else "铃")), None)
    require(reply is not None, "录像店缺少家人的应答")
    required_stages(proof, side, [[lines[0]["_address"]], [tuple(at)], [reply["_address"]], [lines[-1]["_address"]]])
    return dict(show=tag, position=position, at=events[marker])


def scene_comparison(index, quests, number, routes):
    """A mandatory node is only mandatory *inside* the script. It does not prove the caller."""
    token = f"perform:{number}"
    item = index.media[token]
    ref, title, phrases = SCENES[number]
    require(_registered(item, number), f"独立委托的对白登记不同 {number}")
    result = dict(media=token, title=title, step=ref, routes={}, scope="dialogue_context",
                  current_call_verified=False, trigger_verified=False)
    for side in ("F", "M"):
        proof = item["dialogue"][item["assets"][side]]
        lines = reading(item, routes[side], side)
        require(lines and all(-len(lines) <= i < len(lines) and text in lines[i]["text"] for i, text in phrases),
                f"核对台词发生变化 {number}/{side}")
        points = [lines[i]["_address"] for i, _ in phrases]
        required_stages(proof, side, [[at] for at in points])
        facts = dict(required=[list(at) for at in points])
        speaker = {
            30100304: "苏茜", 30100305: "苏茜", 30100306: "伊埃斯", 30100307: "伊埃斯",
            30100308: "伊埃斯", 30100313: "哲" if side == "F" else "铃", 30100314: "伊埃斯",
        }.get(number)
        if speaker:
            section, node = lines[0]["_address"]
            who = _speaker(item, routes[side], side, node, section=section, allow_zero=True)
            require(who and who["name"] == speaker, f"委托开场署名不同 {number}/{side}")
        if number in (30100306, 30100307, 30100308):
            facts.update(_arrival(index, ref, proof, side, lines))
            result["scope"] = "position_and_actor"
        if number == 30100304:
            # Either reply mentions the missing crate. Both branches then reach the call to the driver.
            replies = [lines[j] for j in (2, 4)]
            require(all("货箱数量少了一个" in row["text"] for row in replies), "苏茜的两种回答有变化")
            alternatives = [row["_address"] for row in replies]
            required_stages(proof, side, [[points[0]], alternatives, *[[at] for at in points[1:]]])
            facts["alternatives"] = [list(at) for at in alternatives]
        if number in (30100312, 30100313):
            require("唱片箱" in quests[225060101]["target"] and all("唱片箱" not in line["text"] for line in lines),
                    "信箱与唱片箱的措辞对照有变化")
            if number == 30100312:
                card, = [e for e in actions_for(item, side, routes[side]) if e["kind"] == "item"]
                require(card["item"] == 4000009 and card["at"] == [0, 5] and card["conditional"] is False
                        and card["attachment"]["title"] == "染着花香的卡片", "展示的卡片或位置不同")
                required_stages(proof, side, [[at] for at in (*points, tuple(card["at"]))])
                facts.update(item=card["item"], shown=card["at"])
            result["scope"] = "target_wording_conflict"
        result["routes"][side] = facts
    return result


def supply_comparisons(index, quests, path, routes):
    """Compare the shared assessment tail, stopping before the old greeting at home."""
    if not (pairs := assessment_peers(index, quests, path)):
        return []
    results = []
    try:
        for n, (key, peer, tag, title, picks) in _SUPPLY.items():
            token = f"perform:{n}"
            item, old, current = index.media[token], index.steps[peer], index.steps[key]
            obj, = old["city_objective"]["objects"]
            if not (_registered(item, n) and pairs.get(key) == peer and current["city_targets"] == [tag]
                    and (obj["tag"], obj["name"]) == (tag, picks[0][1])):
                return []
            lines = verify_scene(item, routes, picks)
            results.append(dict(media=token, title=title, step=key, peer=peer, scope="shared_objective",
                                routes={s: dict(lines=v) for s, v in lines.items()},
                                current_call_verified=False, trigger_verified=False))
    except (KeyError, ValueError, IndexError):
        return []
    return results


def detour_dialogue(index, quests, path, routes):
    """A missing perspective leaves the task order available without interleaving guesses."""
    tokens = detour_sources(index, path)
    if not tokens:
        return {}
    if path[0] == 225050101:
        order = outpost_order(index, quests, routes, tokens)
        return {"outpost": order} if order and order["steps"] == path else {}
    try:
        scenes = [scene_comparison(index, quests, n, routes) for n in ENTRIES[path[0]][3]]
    except (ValueError, KeyError, IndexError):
        return {}
    if any(r["step"] not in path for r in scenes):
        return {}
    scenes.extend(supply_comparisons(index, quests, path, routes))
    return dict(comparisons=scenes, shared=shared_scenes(index, quests, path, routes))


def _shared_sources(index, root):
    tokens = _SHARED.get(root, ())
    for token in tokens:
        item = index.media.get(token, {})
        assets = item.get("assets", {})
        if (item.get("id") != token or item.get("kind") != "Chat" or item.get("registry_only") is not True
                or item.get("status") != "linked" or item.get("binding") != "perform_asset"
                or len(item.get("scenes", ())) != 1 or item["scenes"][0]["family"] != "MainChat"
                or item["scenes"][0]["chapter"] != "Chapter01" or assets.keys() != {"F", "M"}
                or not set(assets.values()) <= item.get("dialogue", {}).keys()):
            return ()
    return tokens


def _repair(index, quests, path, routes):
    """The repair writes a local result. Neither result names a following conversation."""
    peers = (10021124, 10021125, 10021127, 10021128, 10021129)
    for key, old, tag in zip(path[1:], peers, (201059, 201062, 104201, 104201, 104201), strict=True):
        require(index.steps[key]["city_targets"] == index.steps[old]["city_targets"] == [tag]
                and all(quests[key][f] == quests[old][f] for f in ("target_key", "target", "description_key", "description")),
                "修理任务两条路径的对象或原文不同")
    game, note = index.media[_REPAIR[1]], index.media[_REPAIR[3]]
    results = {}
    for side in ("F", "M"):
        proof = game["dialogue"][game["assets"][side]]
        action, = actions_for(game, side, routes[side])
        writes = result_writes(proof, action)
        require(action["kind"] == "game" and action["game"] == 1001000 and action["npc"] == 201062
                and action["conditional"] is False and len(writes) == 2
                and [opt[1] for opt in proof["sections"][0][5]["options"]] == [action["at"]] * 2,
                "修理选项或小游戏结果不同")
        required_stages(proof, side, [[(0, 4)], [(0, 5)], [tuple(action["at"])], [(s, n) for s, n, _ in writes]])
        item, = actions_for(note, side, routes[side])
        require(item["kind"] == "item" and item["item"] == 4000001 and item["conditional"] is False
                and "六分街" in item["attachment"]["title"], "喵吉的笔记不同")
        required_stages(note["dialogue"][note["assets"][side]], side, [[(0, 4)], [(0, 5)], [tuple(item["at"])]])
        results[side] = dict(game=action["game"], npc=action["npc"], at=action["at"], writes=action["writes"],
                             note=item["item"], shown=item["at"])
    picks = (
        [(5, "喵吉长官", "头套"), (-1, "sibling", "找邦布就拜托")],
        [(0, "损坏的野生邦布", "……"), (1, None, "修理")],
        [(0, "喵吉长官", "修好了它"), (-1, "喵吉长官", "证据")],
        [(0, "喵吉长官", "市民奖章"), (3, "喵吉长官", "故障邦布的线索"), (4, "喵吉长官", "善举")],
    )
    anchors = {t: verify_scene(index.media[t], routes, p) for t, p in zip(_REPAIR, picks, strict=True)}
    return dict(kind="repair", media=list(_REPAIR), anchors=anchors, routes=results, trigger_verified=False)


def shared_scenes(index, quests, path, routes):
    if not _shared_sources(index, path[0]):
        return None
    try:
        if path[0] == 225030101:
            return _repair(index, quests, path, routes)
        if path[0] == 225040101:
            old = 10020173
            clues = shared_object_clues(index, {old: dict(chapter="Chapter01")}, {old}, quests, routes)
            for _, match in clues:
                action, = match["actions"]
                if (match["media"] == _SHEPHERD and action["peer"] == path[1] and action["peer_next"] == path[2]
                        and action["value"] == 2328):
                    anchors = verify_scene(index.media[_SHEPHERD], routes,
                                           [(0, "「牧羊人」", "上门打扰"), (5, "「牧羊人」", "法厄同")])
                    return dict(kind="shepherd", media=[_SHEPHERD], action=action, anchors=anchors, trigger_verified=False)
    except (KeyError, ValueError, IndexError):
        return None
    return None
