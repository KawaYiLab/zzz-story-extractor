"""Reconcile alternate outpost tasks, battle playlists and archive unlocks."""

from __future__ import annotations

from scripts.branch_assets import token_for
from scripts.branch_history import BASELINE
from scripts.branch_level_checks import _hooks
from scripts.branch_older import required_lines
from scripts.branch_state_history import state_reads
from zzz_story.playback.city_route import require

_REPLAY = {12215101: 10021109, 12215102: 10021113, 12215103: 10021113}
_EARLY = ["1.1", "1.2", "1.3"]
_BEFORE = [5019006, 10090005]


def assessment_links(key, groups):
    if key in _REPLAY.values():
        early = groups["replays"][0]
        for eid, owner in _REPLAY.items():
            if owner != key:
                continue
            row = early["data"][str(eid)]
            require(early["versions"] == _EARLY and row["checks"] == [[int(row["expression"]), key, 3]]
                    and row["tape"] == 4, "早期回放的检查位置不符")
            for pos, (archive, n) in enumerate(row["entries"]):
                yield token_for(n), "historical_replay", dict(
                    episode=eid, position=pos, archive=archive, condition=row["expression"],
                    configuration_versions=early["versions"], scope="replay_unlock",
                )
    if key == 10021112:
        early = groups["level_events"][0]
        row = early["data"]["30111255"]
        require(early["versions"] == _EARLY and row["before"] == _BEFORE and not row["after"],
                "早期外围战斗前后演出不同")
        for pos, n in enumerate(row["before"]):
            yield token_for(n), "battle_playlist", dict(
                event=30111255, mission=122810101, phase="before", ordinal=pos,
                configuration_versions=early["versions"], scope="battle_configuration",
            )
    if key == 10021210:
        yield token_for(30100185), "shared_goal", dict(peer=10021160, scope="same_target_and_position")


def _pair(index, quests, snapshots, tasks, old, new, objects):
    fields = ("target", "description")
    require(all(quests[old][f] == quests[new][f] for f in fields)
            and index.steps[old]["city_targets"] == index.steps[new]["city_targets"] == objects,
            "前后两套目标的说明或对象不同")
    versions = [v for v, s in snapshots.items() if new in s["tasks"]]
    for v in versions:
        require(all(v in tasks[k]["playback"]["matching_goals"]
                    and v in tasks[k]["playback"]["matching_objects"] for k in (old, new)),
                "旧目标和新目标不在同版")
    return dict(original=old, alternative=new, targets=objects, versions=versions,
                trigger_verified=False, repeated_playback_verified=False)


def _outpost(index, quests, tasks, source, snapshots, rules, missions, assets):
    detour = next(r for r in source["detours"] if r["root"] == 225040101)
    path = detour["steps"]
    tail = path[4:]
    ordinary = list(range(10021200, 10021210))
    require([r["step"] for r in tail] == list(range(225040106, 225040116)), "独立考核路径变化")
    aligned = []
    for key, alt in zip(ordinary, tail, strict=True):
        other = alt["step"]
        ref = snapshots[BASELINE]["tasks"][key]
        require(all(quests[key][f] == quests[other][f] for f in ("target", "description"))
                and index.steps[key]["city_path"]["label_key"] == alt["label_key"]
                and index.steps[key]["city_targets"] == [t["tag"] for t in alt["objects"]]
                and ref[2:] == [alt[f] for f in ("activation", "completion", "missions", "mentioned")],
                "独立考核的文字、对象、条件或委托不能对应到原目标")
        aligned.append(dict(step=key, alternative=other, trigger_verified=False))
        tasks[key]["playback"]["assessment_peer"] = other
    for v, state in snapshots.items():
        rows = state["tasks"]
        if v in _EARLY:
            require(10021200 not in rows and rows[10021160][1] == [10020045]
                    and rows[10020045][0] == [10021160], "旧版接人后去改装店的前后关系有变")
            continue
        chain = [10021160, *ordinary, 10021210]
        require(all(rows[a][1] == [b] and rows[b][0] == [a] for a, b in zip(chain, chain[1:]))
                and rows[10021210][1] == [10020045] and 10021210 in rows[10020045][0]
                and all(rows[k][3] == "30070001" for k in (10021112, 10021123, 10021113, 10021114, 10021160)),
                "新旧考核交接处的条件或路径变化")
        require(rows[10021200][5] == 122811101 and rows[10021201][3:5] == ["1040140580", [122811101]]
                and rows[10021204][3:5] == ["1100140339", [122811201]]
                and state["guides"][202] == ["", "AbyssS2EntrancePage" if v in ("1.4", "1.7") else "AbyssS3EntrancePage"],
                "考核完成条件和战线肃清教学出现变化")
    for n, kind, args in ((1071040040, 3107, "QuestID:122810101"), (1130100018, 3080, "GroupID:30"),
                          (1040140580, 3014, "ID:122811101|State:3"), (1100140339, 3080, "GroupID:202")):
        require(rules[n] == dict(id=n, kind=kind, arguments=args, value=1, mode=2), "考核或教学条件含义有变")
    entries = []
    for key, owner, peer in ((122811101, 10021200, 225040106), (122811201, 10021203, 225040109)):
        variants = {}
        for v, row in missions.items():
            if v in _EARLY:
                require(key not in row, "早期样本已有另一套考核")
                continue
            cfg = row[key]
            expr = cfg["activation"]
            reads = state_reads(expr, {int(n): c for n, c in cfg["gates"].items()})
            targets = [owner, peer] if tuple(map(int, v.split("."))) >= (2, 5) else [owner]
            require(expr == "|".join(str(c[0]) for c in reads) and [c[1:] for c in reads] == [[i, 3] for i in targets]
                    and not cfg["completion"] and cfg["dungeon"] == [], "考核入口缺少任选路径或混入其他要求")
            variants.setdefault((expr, tuple(targets)), []).append(v)
            stage, = cfg["stages"]
            require(stage["event"] == cfg["group"] == (19900190 if key == 122811101 else 19900200)
                    and assets[v][19900171] is None, "新考核另有关卡可供核对")
        entries.append(dict(mission=key, level=19900171, level_asset=None, event=stage["event"],
                            variants=[dict(expression=e, steps=list(ids), versions=vs) for (e, ids), vs in variants.items()],
                            trigger_verified=False))
    exits = detour["progress"]["assessment"]
    current = tasks[10021210]["playback"]["quest_consumers"]
    require(exits["pairs"] == [(r["alternative"], r["step"]) for r in aligned]
            and exits["after_main"] == 10021210 and exits["after_detour"] is None
            and len(exits["alternatives"]) == 5
            and all(any(r["reader"] == item["reader"] and r["expression"] == item["expression"]
                        and r["field"] == "activation" and r["versions"][0] == BASELINE and r["same_current_read"]
                        for r in current) for item in exits["alternatives"] + exits["mixed"]),
            "独立委托的结束位置或后续读取与历史任务不符")
    return dict(pairs=aligned, entries=entries, after_main=10021210, after_detour=None, guide=202,
                trigger_verified=False)


def _episode_order(tasks, index):
    refs = [r for r in tasks[10021202]["playback"]["references"] if r["category"] == "linked_replay"]
    old = [r for k in (10021109, 10021113) for r in tasks[k]["playback"]["references"]
           if r["category"] == "historical_replay"]
    require(len(refs) == len(old) == 8 and [r["episode"] for r in refs] == [12215101] * 2 + [12215102] * 3
            + [12215103] * 3, "零号空洞三节回放有缺失")
    for left, right in zip(old, refs, strict=True):
        pos = left["position"]
        require(all(left[f] == right[f] for f in ("episode", "position", "media", "title"))
                and left["archive"] == index.episodes[left["episode"]]["entries"][pos]["archive_id"]
                and left["matching_samples"] == ["1.1", "1.3"], "早期回放的原文或顺序不一致")
    require([r["media"] for r in refs[-3:]] == list(map(token_for, [*_BEFORE, 10090006])),
            "末节回放与战前演出未能对应")
    return [dict(episode=r["episode"], position=r["position"], title=r["title"], media=r["media"]) for r in refs]


def _battle_lists(index, tasks, missions, events, assets, routes):
    before, typed, after, listed = [], [], [], []
    for v, table in events.items():
        old = missions[v][122810101]
        battle = table[30111255]
        require(old["dungeon"] == [30111251, 30111255] and old["map"] == 122810101
                and old["floors"] == [dict(floor=1, entries=[1228010001]), dict(floor=2, entries=[1228010002])]
                and battle["level"] == 30111255 and not battle["after"]
                and not table[30111251]["before"] and not table[30111251]["after"]
                and assets[v][30111255]["assets"]["0"] == "Level/FC_Main/FC_Zero/FC_30111255.asset",
                "外围考核的地图、战斗或演出位置变化")
        if battle["before"]:
            require(battle["before"] == _BEFORE and _hooks(battle) == [199003009], "考核战前演出顺序或事件类型不符")
            before.append(v)
        for n in (19900190, 19900200):
            if v not in _EARLY:
                require(table[n]["level"] == 19900171 and not table[n]["before"] and not table[n]["after"],
                        "新版考核战斗定义发生变化")
        agent, other = table[10102041], table[11019801]
        require(agent["level"] == other["level"] == 10102041 and not agent["before"] and agent["after"] == [1511025]
                and not other["before"] and not other["after"], "同关卡的两个战斗事件前后台词有变化")
        after.append(v)
        if 10102041 in missions[v][10019801].get("board", ()):
            listed.append(v)
            if _hooks(agent):
                require(_hooks(agent) == [1020906, 1980120], "秘闻战斗事件还有其他入口")
                typed.append(v)
    require(before == _EARLY and listed and listed[0] == "1.7" and typed and typed[-1] == BASELINE,
            "战前与战后样本范围不同")
    story = tasks[10020146]["playback"]
    entry, = [r for r in story["references"] if r["category"] == "agent_replay" and r["position"] == 5]
    require(entry["media"] == token_for(1511025) and story["agent_story"]["mission"] == 10019801
            and 10025216 in story["agent_story"]["main"], "《以真乱假》任务与回放位置不符")
    story["post_battle"] = dict(
        mission=10019801, step=10025216, event=10102041, level=10102041, other_event=11019801,
        media=entry["media"], position=5, event_versions=after, board_versions=listed, typed_versions=typed,
        hooks=[1020906, 1980120], routes=required_lines(index, 1511025, routes, (
            (0, "「11号」", ("解决了",)), (-1, "「11号」", ("离开空洞",)),
        )), scope="battle_configuration", trigger_verified=False,
    )
    return dict(
        mission=122810101, condition=1071040040, reward_guide=30, event=30111255, hook=199003009,
        before=list(map(token_for, _BEFORE)), after=[], versions=before, scope="battle_configuration",
        order_verified=False, trigger_verified=False,
    )


def attach_assessment(index, quests, tasks, source, snapshots, rules, routes, levels):
    missions, events, assets = levels
    items = _outpost(index, quests, tasks, source, snapshots, rules, missions, assets)
    items["replays"] = _episode_order(tasks, index)
    items["battle"] = _battle_lists(index, tasks, missions, events, assets, routes)
    items["shared_goals"] = [
        _pair(index, quests, snapshots, tasks, 10021113, 10021202, [201051]),
        _pair(index, quests, snapshots, tasks, 10021160, 10021210, [201093, 201094]),
    ]
    items["lines"] = {
        token_for(10090005): required_lines(index, 10090005, routes, ((-1, "雅", ("迎敌准备",)),)),
        token_for(10090006): required_lines(index, 10090006, routes, (
            (0, "柳", ("告一段落",)), (1, "柳", ("归还", "领航邦布")), (-1, "柳", ("告辞",)),
        )),
        token_for(30100185): required_lines(index, 30100185, routes, (
            (0, None, ("我来接你",)), (27, None, ("伊埃斯",)), (30, None, ("以太溶液",)),
            (31, None, ("涡轮", "恩佐", "调整", "邦布")),
        )),
    }
    require(all("涡轮" in quests[k]["description"] and "恩佐" in quests[k]["description"]
                for k in (10020045, 10021182)), "接人后改装店目标变化")
    source["assessment"] = items
