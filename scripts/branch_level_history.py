"""Project the older hollow, board and battle table joins independently of city playback."""

from __future__ import annotations

import re
from collections import defaultdict

from scripts.branch_history import condition_ids
from zzz_story.playback.city_route import require

# Historical mission IDs. The first column of BattleGroupConfig is a row
# number that moved in 1.5. Join the group field of HollowQuest instead.
MISSIONS = (10010201, 10010302, 10019801, 10019810, 10019811, 12240101, 19900101, 19900102,
            122810101, 122811101, 122811201)
VARIANTS = {
    11010201: 10010201, 11019801: 10019801, 11019810: 10019810, 11019811: 10019811,
    12010201: 10010201, 12019810: 10019810, 12019811: 10019811,
    19900111: 19900101, 19900112: 19900102,
    11010302: 10010302, 12010302: 10010302,
}
# These three independent current events have asymmetric before/after lists.
CONTROLS = (5030101, 5030121, 5030131)


def _board_numbers(value):
    if not value:
        return []
    require(isinstance(value, str) and re.fullmatch(r"[1-9]\d*(?:\|[1-9]\d*)*", value),
            "空洞战斗候选列表格式有变")
    result = list(map(int, value.split("|")))
    require(len(set(result)) == len(result), "空洞战斗候选编号重复")
    return result


def _maps(records, get, early, release, later):
    floor, entries = (2, 1) if early else (1, 6 if later else 14 if release >= (1, 7) else 18)
    # Two different floors can have the same map ID. Do not lose the first
    # floor by indexing them solely by map ID.
    columns = [entries] if later else [entries, 23 if early else entries - 1]
    maps = records(get("HollowMap"), columns, primary=(0, floor))
    last = None if later else maps[10002, 1][1]
    return {key: row[:1] for key, row in maps.items()}, last


def _cargo_history(records, get, early, later, quests, rules, hollow, maps, last, events, battles):
    """The earlier board quest survives both versions of the city introduction."""
    mission, first, second = 10010002, 1001000201, 1001000202
    starts = records(get("QuestConfig"), [8 if early else 12 if later else 17])
    require(starts[mission] == [[first]] and [k for k, (ids,) in starts.items() if first in ids] == [mission]
            and quests[mission][1] == 3 and hollow[mission][:2] == [10002, "HollowClient_10010002"]
            and [k for k in maps if k[0] == 10002] == [(10002, 1)], "苏茜委托的空洞入口不同")
    for key, previous, following, args in (
        (first, [], [second], "EventID:1000223|EventID:1000224"),
        (second, [first], [], "EventID:1000209"),
    ):
        require(quests[key] == [f"InHollowTarget_{key}", 2, "", "", previous, following, "", str(key)]
                and rules[key] == [3003, args, 1, 2], "苏茜委托的空洞目标或完成条件不同")
    for key, kind, arg in ((1000223, "Event", "OnceRewardID:103170001"), (1000224, "Event", ""),
                           (1000209, "Event", "BattleID:10101007"), (1000225, "Battle", "BattleID:10101007")):
        require(events[key] == ([arg] if later else [kind, arg]), "货箱事件、奖励或战斗有变化")
    require(last == (None if later else 1000225) and battles[10101007] == [10101007, [], []],
            "离开空洞的地图战斗或前后演出有变化")
    return dict(mission=mission, goals=[first, second], map=10002, typed=not later, battle_event=last)


def _mission(key, quests, rules, hollow, groups, maps, events, dungeon, board):
    title, kind, _, _, _, _, activation, completion = quests[key]
    require(kind == 3 and title, f"空洞委托缺少任务名称或类型不同 {key}")
    gates = {n: rules[n] for expr in (activation, completion) for n in condition_ids(expr)}
    chart, client, owner = hollow[key]
    require(type(owner) is int and type(chart) is int and client.startswith("HollowClient_"),
            f"委托入口字段有变 {key}")
    stages = []
    for row, (group, stage, mode, event) in groups.items():
        if owner and group == owner:
            require(mode == "Specific" and type(stage) is int and type(event) is int, f"委托战斗组不固定 {key}")
            stages.append(dict(id=row, stage=stage, event=event))
        elif group == key:
            raise ValueError(f"委托存在另一套同号战斗组 {key}")
    stages.sort(key=lambda x: x["stage"])
    require(bool(owner) == bool(stages) and [s["stage"] for s in stages] == list(range(1, len(stages) + 1)),
            "委托的战斗组未登记或阶段不连续")
    floors = []
    if chart:
        for (number, floor), (entries,) in sorted(maps.items()):
            if number == chart:
                require(entries and all(i in events for i in entries), "空洞地图缺少对应事件")
                floors.append(dict(floor=floor, entries=entries))
        require(floors and [f["floor"] for f in floors] == list(range(1, len(floors) + 1)), "空洞地图层数不连续")
    result = dict(name_key=title, activation=activation, completion=completion, gates=gates,
                  client=client, map=chart, floors=floors, group=owner, stages=stages)
    if key in dungeon:
        result["dungeon"] = _board_numbers(dungeon[key][0])
    if key in board:
        result["board"] = _board_numbers(board[key][0])
    return result


def _level(number, levels, areas, variables):
    if number not in levels:
        return None
    path, = levels[number]
    require(re.fullmatch(r"Level/[\w/-]+\.asset", path), f"关卡资源路径有变 {number}")
    paths = {0: path}
    changes = {}
    for key, (parent, asset, scene, enabled) in areas.items():
        if number != parent:
            continue
        require(key > 0 and type(enabled) is bool and re.fullmatch(r"Level/[\w/-]+\.asset", asset),
                f"子区域入口或切换字段有变 {key}")
        paths[key] = asset
        if enabled:
            require(scene, f"缺少切换场景 {key}")
            changes[key] = scene
    integers = [
        dict(id=key, name=name, initial=int(value))
        for key, (parent, name, kind, value) in variables.items()
        if parent == number and kind == "int"
    ]
    return dict(assets=paths, variables=integers, changes=changes)


def _events(available, events, battles, typed):
    # The 2.6+ table still has BattleID strings but no longer exposes the
    # event type. "Event" rows can carry the very same ID as "Battle" rows.
    mentions = defaultdict(list)
    for key, row in events.items():
        if match := re.fullmatch(r"BattleID:([1-9]\d*)", row[-1] or ""):
            mentions[int(match[1])].append([key, row[0] if typed else None])
    result = {}
    for number in sorted(available):
        level, before, after = battles[number]
        require(type(level) is int and level > 0 and all(
            isinstance(ids, list) and all(type(i) is int and i > 0 for i in ids) for ids in (before, after)
        ), f"关卡或战斗前后演出格式有变 {number}")
        result[number] = dict(level=level, before=before, after=after, mentions=sorted(mentions[number]))
    return result


def level_history(records, get, version, ref, quests, rules):
    release = tuple(map(int, version.split(".")))
    early, later = release <= (1, 2), release >= (2, 6)
    owner = 39 if early else 34 if release < (1, 7) else 29 if later else 32
    hollow = records(get("HollowQuest"), [2, 11 if early else 8, owner])
    groups = records(get("BattleGroupConfig"), [1, 2, 3, 8 if early else 7])
    dungeon = records(get("AbyssDungeon"), [14 if early else 6 if later else 12])
    maps, last = _maps(records, get, early, release, later)
    events = records(get("HollowEvent"), [5, 9] if early else [5] if later else [4, 8])
    board = (records(get("ChessboardLastBattleInfo"), [1])
             if "ChessboardLastBattleInfo" in ref["sha256"] else {})
    mappings = (records(get("HollowQuestMappingConfig"), [1])
                if "HollowQuestMappingConfig" in ref["sha256"] else {})
    before = 17 if early else 21 if later else 31
    battles = records(get("BattleEventConfig"), [1, before, before + 1])
    levels = records(get("LevelData"), [1 if later else 2])
    areas = records(get("SubAreaData"), [1, 2, 3, 7])
    variables = records(get("VariableData"), [1, 2, 3, 4])
    missions = {}
    chosen = set(CONTROLS)
    titles = {quests[key][0] for key in MISSIONS if key in quests}
    require(all(key in MISSIONS or key in VARIANTS for key, row in quests.items()
                if row[1] == 3 and row[0] in titles), "存在尚未核对的同名委托")
    for key in (*MISSIONS, *VARIANTS):
        require((key in hollow) == (key in quests), f"委托登记与任务表不同步 {key}")
        if key not in quests:
            continue
        row = _mission(key, quests, rules, hollow, groups, maps, events, dungeon, board)
        if key in VARIANTS:
            main = VARIANTS[key]
            require(quests[key][:4] == quests[main][:4] and row["client"] == missions[main]["client"],
                    f"同名委托的名称、目标、说明键或委托人不同 {key}")
            row["same_text_as"] = main
        if key in mappings:
            require(mappings[key] == [VARIANTS.get(key)] and not row["stages"], f"同名委托映射冲突 {key}")
            row["mapping"] = mappings[key][0]
        missions[key] = row
        chosen.update(s["event"] for s in row["stages"])
        chosen.update(row.get("dungeon", ()))
        chosen.update(row.get("board", ()))
    # Check the battle definition even in early releases without a board
    # catalog. Only a catalog row can associate this event with a commission.
    chosen.update((10102041, 10104000, 10104001))
    selected = _events(chosen, events, battles, not later)
    paths = {i: _level(i, levels, areas, variables) for i in sorted({r["level"] for r in selected.values()})}
    cargo = _cargo_history(records, get, early, later, quests, rules, hollow, maps, last, events, battles)
    return dict(level_missions=missions, level_events=selected, level_assets=paths, cargo=cargo)
