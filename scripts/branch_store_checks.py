"""Relate interface state, NPC dialogue and task edges without inventing client calls."""

from __future__ import annotations

from collections import Counter

from scripts.branch_assets import token_for
from scripts.branch_city_checks import _samples
from scripts.branch_history import BASELINE, condition_ids
from scripts.branch_older import required_lines
from scripts.branch_state_checks import _append_check, _versions
from scripts.branch_store_history import DESK, OTHER_DESK, WINDOWS
from zzz_story.playback.branch_outpost import roland_endings
from zzz_story.playback.city_route import require

_HADAL = "UIBattlePortal_HadalZonePageController"
_ARCADE = "UIArcadePageController"
_GROCERY = "UIGroceryPageController"
_RAMEN = "UIRamenStorePageController"
_DESK_RULE = [3012, "ID:43", 1, 2]
_MOVIES = (2, 1175, 21, 667, 1412, 1414, 1415, 1213, 1214, 1426, 1427)


def _chain(steps, path):
    for first, second in zip(path, path[1:]):
        require(steps[str(first)]["next"] == [second] and steps[str(second)]["previous"] == [first],
                f"店铺或哨站目标断开、分叉或汇合 {first}/{second}")


def _garage_path(steps, version):
    """Do not connect the old greeting to the new, separately rooted garage visit."""
    old = version < (2, 5)
    tail = [10020073, 10020102, 10020123]
    if old:
        greeting = 10021160 if version < (1, 4) else 10021210
        path = [greeting, 10020045, *tail]
        require("10021182" not in steps, "旧版改装店多出新入口")
        gates = [{"1063080003": [3080, "GroupID:8", 1, 2]}, {"1091170009": [3117, "ID:25", 1, 2]}]
    else:
        path = [10021182, *tail]
        original = steps["10020045"]
        require(not steps["10021182"]["previous"] and not original["next"]
                and original["previous"] == [10021181, 10021210]
                and all(steps[str(i)]["next"] == [10020045] for i in original["previous"]),
                "改装店新旧入口不再分开")
        gates = [{"30070001": [3007, "", 1, 2]}] * 2
    _chain(steps, path)
    require(not steps["10020123"]["next"] and all(not steps[str(i)]["activation"] for i in path)
            and [steps[str(i)]["gates"] for i in tail[:2]] == gates
            and [steps[str(i)]["completion"] for i in tail[:2]] == [next(iter(g)) for g in gates],
            "改装店前后两步的完成条件或回家目标变化")
    return dict(steps=path, completions=[steps[str(i)]["completion"] for i in tail[:2]])


def _garage_journey(row, old):
    """The two map nodes change places. Preserve both terms of each completion predicate."""
    buddy, video = row["1010311"], row["1010312"]
    first, last = (buddy, video) if old else (video, buddy)
    order = [1010311, 1010312] if old else [1010312, 1010311]
    require(first["next"] == order[1:] and last["previous"] == order[:1], "改装店与秘闻的旅程顺序变化")
    shared = [3014, "ID:10020113|State:3", 1, 2]
    expected = (
        {"1040140563": shared, "1040140192": [3014, "ID:10020102|State:3", 1, 2]} if old else
        {"30070020": [3007, "", 20, 2], "1040140212": [3014, "ID:19900101|State:3", 1, 2]},
        {"1040140563": shared, "1040140271": [3014, "ID:10021121|State:3", 1, 2]} if old else
        {"1040140563": shared, "1040150057": [3014, "ID:10020280|State:3", 1, 2]},
    )
    for node, gates in zip((buddy, video), expected, strict=True):
        require(node["node"] and not node["jump"] and node["gates"] == gates
                and node["completion"] == "&".join(gates), "邦布或秘闻旅程的完整条件变化")
    return dict(nodes=order, completion=[first["completion"], last["completion"]], scope="journey_order")


def _garage_guides(layouts, scripts):
    highlights = layouts[0]["data"]["garage"]
    require(set(highlights) == {"8", "1008"} and all(
        block["data"]["garage"] == highlights and {8, 1008}.issubset(block["data"]["same"]) for block in layouts
    ), "改装店引导的历史节点或高亮区域变化")
    paths = []
    for script in scripts:
        key, nodes = script["id"], script["nodes"]
        points = highlights[str(key)]
        detail = [i for i, row in enumerate(nodes) if row["tip"] == 20000804]
        require(len(points) == len(nodes) and detail == ([3] if key == 8 else [2, 3, 4])
                and all(["BangbooUpgradeWidget", "Right/Info/SkillIcon/1"] in points[i] for i in detail)
                and ["BangbooUpgradeWidget", "BangbooSkillDetailPanel"] in points[-1]
                and [i for i, row in enumerate(nodes) if row["end_flag"]] == [len(nodes) - 1]
                and all(row.get("highlights", target) == target for row, target in zip(nodes, points, strict=True)),
                "改装店的技能详情提示或结束位置变化")
        paths.append(dict(script=key, detail=detail, panel=len(nodes) - 1))
    return paths


def _garage_route(checks, scripts):
    samples = _samples(checks["store_history"])
    guides = _samples(checks["guide_history"])
    journeys = _samples(checks["journey"])
    paths, opening, sequence = [], [], []
    for v, sample in samples.items():
        version = tuple(map(int, v.split(".")))
        old = version < (2, 5)
        _append_check(paths, _garage_path(sample["tasks"], version), [v])
        portal = sample["portals"]["7"]
        reads = [guides[v][str(n)].get("expression") for n in (8, 18, 147)]
        expected = [portal["expression"], *(["1040140192"] * 2 if old else [portal["expression"]] * 2)]
        require(reads == (expected if version < (2, 6) else [None] * 3), "进店和邦布引导的开放条件变化")
        _append_check(opening, dict(portal=portal["expression"], maintenance=reads[0],
                                    lineup=reads[1], tuning=reads[2]), [v])
        if v in journeys:
            _append_check(sequence, _garage_journey(journeys[v], old), [v])
    return dict(paths=paths, opening=opening, journey=sequence, store=1031, target=1011, interaction=10000028,
                guide_variants=_garage_guides(checks["guide_nodes"], scripts),
                trigger_verified=False, quest_write_verified=False, repeat_entry_verified=False)


def _check_steps(data, old):
    steps = data["tasks"]
    for path in (DESK, (10020060, 10020050, 10020056), (10020073, 10020102), (10020254, 10020257, 10020259)):
        _chain(steps, path)
    require(all((str(n) in steps) != old for n in OTHER_DESK), "独立路线出现时间不符")
    if not old:
        _chain(steps, OTHER_DESK)
    for _, middle, _ in ([DESK] if old else [DESK, OTHER_DESK]):
        row = steps[str(middle)]
        require(not row["activation"] and row["completion"] == "30120042"
                and row["gates"] == {"30120042": _DESK_RULE}, "作战桌的完成条件不符")
    for key, expr in ((10020056, "1091170007"), (10020073, "1063080003"), (10020102, "1091170009")):
        row = steps[str(key)]
        require(row["completion"] == (expr if old else "30070001"), "旧进店目标已更换完成条件")
        if not old:
            require(row["gates"] == {"30070001": [3007, "", 1, 2]}, "新版进店目标没有改查等级")
    expected = {
        "30120010": ([3012, "ID:10", 1, 2], [10020257]),
        "1203012002": ([3012, "ID:10", 1, 2], []),
        "30120042": (_DESK_RULE, [10021140] if old else [10021140, 225050105]),
        "1091170007": ([3117, "ID:19", 1, 2], [10020056] if old else []),
        "1091170009": ([3117, "ID:25", 1, 2], [10020102] if old else []),
        "1091170042": ([3117, "ID:25", 1, 2], []),
    }
    require(data["readers"] == {n: dict(rule=rule, uses=[[i, "completion", n] for i in ids])
                                for n, (rule, ids) in expected.items()}, "作战桌或进店条件出现其他使用者")
    require(steps["10020257"]["gates"] == {"30120010": [3012, "ID:10", 1, 2]}
            and steps["10020257"]["completion"] == "30120010" and not steps["10020257"]["activation"]
            and data["achievements"] == {"1001020": ["AchievementName_1001020", "AchievementDes_1001020", "1203012002"]},
            "拉面店任务和杂货店成就的条件编号变化")


def _check_portals(data, version, defaults):
    old = version < (2, 5)
    portals, controllers = data["portals"], data["controllers"]
    primary = _HADAL if version < (2, 1) else "UIBattlePortal_HadalZoneV2PageController"
    require(controllers == {"1001": [_GROCERY] * 2, "1011": [_RAMEN] * 2,
                            "1031": ["UIBangbooModGaragePageController"] * 2, "1091": [_ARCADE] * 2,
                            "2002": [primary, _HADAL]}, "店铺或式舆页面配置变化")
    require(data["attendants"] == {"1001": [2016, 2017, 2018], "1011": [2019]}, "拉面店和杂货店的店员变化")
    expected = {"2": (1006, _GROCERY if version >= (1, 2) else "", 1001 if version >= (1, 4) else 0),
                "3": (2019, "", 1011 if version >= (1, 2) else 0),
                "7": (1011, "", 1031), "8": (1008, "", 0 if version < (1, 4) else 1091),
                "1025": (1008, _ARCADE, 0), "1014": (102201, _HADAL, 0)}
    if version >= (1, 2):
        expected["1040"] = (1008, _ARCADE, 1091)
    if version >= (2, 8):
        expected["101401"] = expected["1014"]
    require(set(portals) == set(expected), "哨站或店铺传送入口不完整")
    positions = {
        1006: (1, "Street_Teleport_ToGrocery", [10020070]),
        2019: (1, "Street_Teleport_ToRamenStore", [10020008]),
        1011: (1, "Street_Teleport_ToTURBOStore", [10020045] if old else [19900101]),
        1008: (1, "Street_Teleport_ToGodFinger", [10020050] if old else [10020060]),
        102201: (151, "Zero_PlayerPos_HadalEnter", [10021139] if old else [225050104, 10021139]),
    }
    for number, (tag, controller, store) in expected.items():
        row = portals[number]
        section, position, opening = positions[tag]
        require((row["tag"], row["controller"], row["store"]) == (tag, controller, store)
                and (row["section"], row["position"]) == (section, position), "传送位置或页面不符")
        require(row["expression"] == "|".join(row["gates"])
                and list(row["gates"].values()) == [[3014, f"ID:{step}|State:3", 1, 2] for step in opening],
                "传送入口不再以交谈进度为任选条件")
        if defaults is not None:
            require(all(defaults[str(tag)]["first"][k] == row[k] for k in ("expression", "gates")),
                    "对象与传送入口条件不同")
    if defaults is not None:
        require(defaults["2016"]["second"] == defaults["1006"]["first"] and defaults["2016"]["actions"] == [10000015]
                and not defaults["2019"]["actions"] and not defaults["2019"]["second"]["expression"],
                "拉面店的默认交互或杂货店的条件变化")


def _check_windows(windows, guides, version):
    rows, gates = windows["rows"], windows["gates"]
    late = version >= (2, 6)
    width = 1 if late else 2
    require({int(k) for k in rows} == set(WINDOWS)
            and all(len(row["fields"]) == width for row in rows.values()), "说明页条件列缺失或被补写")
    require({str(k) for r in rows.values() for e in r["fields"] for k in condition_ids(e)} == gates.keys(),
            "说明页条件未完全解析")
    desk, other = rows["999140501"], rows["30300001"]
    require(desk["fields"] == ["30120042"] * width and gates["30120042"] == _DESK_RULE
            and desk["path"] == "Arcade/Guide/Abyss_Intro.usm" and desk["body"] == "PopUp_Content_9991405"
            and other["fields"] == [""] * width and other["path"] == "AllroundGeneralTutorial/TutorialBattleVideo05.usm"
            and other["body"] != desk["body"], "同名式舆说明的条件、内容或影片发生变化")
    require(rows["999124201"]["fields"] == [""] * width, "改装店说明新增条件")
    require(all(rows[k]["fields"] == ["1130100017"] * width for k in ("999140601", "999140602"))
            and gates["1130100017"] == [3080, "GroupID:28", 1, 2]
            and windows["guide_pages"]["28"] == guides.get("28", {}).get("page")
            and not guides.get("28", {}).get("required"), "编队说明和任务引导的引用不符")
    for key, group in (("999125901", "71"), ("999126101", "72"), ("999126201", "73")):
        require(rows[key]["fields"] == ([""] if late else ["", guides[group]["expression"]]),
                "巡防或挑战说明条件与引导入口不一致")
    rewards = "1040140557|1040140963" if late else guides["146"]["expression"]
    require(all(rows[key]["fields"] == [rewards] * width for key in ("999140701", "999140702")),
            "零号空洞奖励说明条件变化")
    tuning = rows["999123301"]["fields"]
    if version == (2, 5):
        require(tuning[0] == "" and "|" in tuning[1] and "&" not in tuning[1]
                and [gates[n] for n in tuning[1].split("|")] ==
                [[3080, f"GroupID:{group}", 1, 2] for group in (53, 148, 286, 149, 285)]
                and windows["guide_pages"]["149"] is None
                and all(windows["guide_pages"][k] == "VideoshopPage" for k in ("53", "148", "286", "285")),
                "音像店任选引导或缺失登记变化")
    else:
        require(tuning == ([""] if late else [guides["53"]["expression"]] * width), "音像店说明条件不符")
    if not late:
        for group in ("71", "72", "73", "146", *(("53",) if version < (2, 5) else ())):
            require(all(gates[str(n)] == rule for n, *rule in guides[group]["conditions"]),
                    "引导和说明页引用不同的状态")


def _ramen(version, details):
    require(details["grocery"] == ["就是这里薯片半价？", "解锁六分街的「141」杂货店。"], "杂货店成就说明变化")
    data = details["ramen"]
    entry = [200302, 200304, 200305]
    poses = {"200301": ["Int_MainCityAnimParam", "1", "0", "Trigger_ExitStore", "3", ""]}
    for value, n in enumerate(entry):
        poses[str(n)] = ["Int_RamenEnter", "1", str(value), "Trigger_InStore", "3", ""]
    require(data["poses"] == poses, "乔普师傅的进店和离店动画变化")
    # The interaction sound named Exit belongs to Meal, while Exit
    # references Notbuy. Neither audio ID is a quest state transition.
    interactions = {
        "1001": ("Enter", 200302, 100501, "Enter"), "1002": ("Exit", 200301, 100503, "Notbuy"),
        "1003": ("Meal", 0, 100502, "Exit"), "1004": ("Order", 0, 0, None),
        "1005": ("Enter", 200304, 100501, "Enter"), "1006": ("Enter", 200305, 100501, "Enter"),
    }
    require(data["interactions"] == {
        k: ["Ramen_" + event, pose, "noodle:false" if pose else "", sound,
            "Play_NPC_Maincity_SirChop_" + name if name else None]
        for k, (event, pose, sound, name) in interactions.items()
    }, "拉面店动作和音效对应关系变化")
    events = data["actions"]
    reset = 0 if version == "1.1" else 200301
    waits = 3 if version in ("2.4", "2.5") else 1
    counts = Counter()
    for event, pose, parameter, arg, sound, name in events.values():
        require(parameter == ("noodle:false" if pose else "") and
                (sound and name.startswith("NPC_Maincity_SirChop_") or (sound, name) == (0, None)),
                "拉面店的语音或动作参数不符")
        counts[event, pose, bool(sound)] += 1
    require(counts == Counter({
        **{("OnStoreEnter", pose, True): 2 for pose in entry}, ("OnStoreExit", 200301, True): 2,
        ("Ramen_Meal", reset, True): 5, ("Ramen_Order", 0, False): 1, ("OnEnterWait", 0, True): waits,
    }), "拉面店的进店、用餐、点餐或等待事件不符")
    noon = events["101142"]
    require(noon == ["OnStoreEnter", 200305, "noodle:false", "2", 10521, "NPC_Maincity_SirChop_Greet_Noon_1"],
            "午间问候的页面事件、动作或语音变化")
    return dict(actions=len(events), voices=sum(bool(r[4]) for r in events.values()), meal_pose=reset,
                wait_options=waits)


def _check_details(version, details):
    pages = details["pages"]
    for key, movie in zip(WINDOWS, _MOVIES, strict=True):
        expected = [] if version == "1.1" and key == 999124201 else [movie]
        require(pages[str(key)]["movies"] == expected, f"说明影片路径登记变化 {version}/{key}")
    require(pages["30300001"]["title"] == pages["999140501"]["title"] == "式舆防卫战"
            and pages["30300001"]["content"] != pages["999140501"]["content"]
            and {k: label for k, (_, label) in details["zones"].items()} ==
            {"61001": "稳定节点", "61002": "纷争节点", "62001": "剧变节点"}
            and details["mentioned"] == [61001, 62001], "同名式舆说明或关联节点不符")
    events = details["interactions"]
    for key, (name, sound, call) in enumerate((
        ("Arcade_Enter", 100101, "Asha_Enter"), ("Arcade_Select", 100103, "Asha_GameSelect"),
        ("Arcade_Exit", 0, None), ("BuddyDIY_Enter", 100301, "Enzo_Enter"),
        ("BuddyDIY_BeginEditor", 100304, "Enzo_RefitStart"), ("BuddyDIY_EndEditor", 100303, "Enzo_Finish"),
        ("BuddyDIY_Exit", 0, None),
    ), 1029):
        require(events[str(key)] == [name, sound, "Play_NPC_Maincity_" + call if call else None],
                f"店铺交互与音频不同 {key}")
    require(len(events) == 7 and details["exit_sounds"] == {
        "100102": [10, "Play_NPC_Maincity_Asha_Exit"], "100302": [10, "Play_NPC_Maincity_Enzo_Exit"],
    }, "离店音频或交互数不符")
    counts = Counter()
    for store, event, _, _, voice in details["voices"].values():
        counts[store, event] += 1
        require(voice.startswith("NPC_Maincity_" + {1031: "Enzo_", 1091: "Asha_"}[store]), "店铺语音归属变化")
    wait = version in ("2.4", "2.5")
    require(counts == Counter({
        (1031, "OnStoreEnter"): 6, (1031, "OnStoreExit"): 3, (1031, "OnEnterWait"): 3 if wait else 1,
        (1031, "BuddyDIY_BeginEditor"): 3, (1031, "BuddyDIY_EndEditor"): 3,
        (1091, "OnStoreEnter"): 6, (1091, "OnStoreExit"): 3, (1091, "OnEnterWait"): 3 if wait else 0,
        (1091, "Arcade_Select"): 2,
    }), "店铺事件或语音选项数有变")
    return len(details["voices"])


def _entrances(index, quests, source, tasks):
    other, = [r for r in source["detours"] if r["root"] == 225050101]
    require([row["step"] for row in other["steps"][3:6]] == list(OTHER_DESK)
            and any(r["media"] == "perform:30100311" and r["step"] == 225050102 for r in other["comparisons"]),
            "独立委托的苍角问路或作战桌位置变化")
    for first, second, tag in zip(DESK, OTHER_DESK, (102302, 102201, 102302), strict=True):
        a, b = index.steps[first], index.steps[second]
        require(a["parent"] != b["parent"] and a["city_targets"] == b["city_targets"] == [tag]
                and all(quests[first][k] == quests[second][k] for k in ("target", "description"))
                and a["completion"] == b["completion"], "哨站两条路线的目标或判断不同")
    for k in (10021140, 225050105):
        require(index.steps[k]["completion"]["terms"] == [dict(id=30120042, kind=3012, arguments="ID:43")],
                "当前作战桌任务完成条件不符")
    for key, tag, interaction in ((10020056, 1008, 10000023), (10020073, 1011, 10000028),
                                  (10020102, 1011, 10000028), (10021140, 102201, 15001103)):
        obj, = index.steps[key]["city_objective"]["objects"]
        require(obj["tag"] == tag and [i["id"] for i in obj["interactions"]] == [interaction],
                "商店或作战桌目标交互变化")
    for key in DESK:
        tasks[key]["playback"]["interface"] = dict(topic="defense", step=key, trigger_verified=False)
    for key in (10020073, 10020102):
        tasks[key]["playback"]["interface"] = dict(topic="garage", store=1031, step=key, trigger_verified=False)
    return other["entry"]["versions"]


def _dialogue(index, source, tasks, snapshots, routes):
    for key, ids in ((10021139, (3020084, 3020094)), (10021141, (3020088, 3020089))):
        for number in ids:
            link, = [r for r in tasks[key]["playback"]["references"] if r["media"] == token_for(number)]
            require(link["matching_text_goal_and_targets"] == list(snapshots)
                    and not link["current_call_verified"] and not link["historical_call_verified"],
                    "式舆对白和原有对照不一致")
    endings = roland_endings(index.media[token_for(3020084)], routes)
    welcome = required_lines(index, 3020094, routes, (
        (0, "罗兰", ["对空六课"]), (1, "罗兰", ["式舆防卫战", "支援"]), (3, "苍角", ["食堂提前开门"]),
    ))
    front = required_lines(index, 3020088, routes, ((0, "罗兰", ["式舆柱", "前线阵地"]),))
    arrival = required_lines(index, 30100311, routes, ((1, "苍角", ["食堂"]), (2, "苍角", ["罗兰"])))
    transitions = source["transition_configurations"]
    key = "Chat_Chapter02_84_39"
    if transitions:
        tip = transitions[10232]["current"]["loading"]
        require(tip["source_key"] == key and tip["tip"] == DESK[0]
                and "打断了罗兰的话" in tip["text"] and "对空六课苍角，前来报到" in tip["text"], "苍角报到的转场文字不符")
    details = _samples(source["state_checks"]["store_details"])
    for v, state in snapshots.items():
        first, second, disabled = (state["transitions"][n] for n in (10232, 10170, 10233))
        require(first == [True, "Zero_PlayerPos_Chapter002_10021139_1", DESK[0], key, details[v]["arrival"]]
                and second == [True, "Zero_PlayerPos_Chapter002_10021141_1"] and disabled == [False, second[1]],
                "现场转场内容、位置或启用状态变化")
    return dict(
        introduction=dict(media=token_for(3020084), one_of=endings),
        reporting=dict(transition=10232, key=key, current_checked=bool(transitions), caller_verified=False),
        welcome=dict(media=token_for(3020094), required=welcome),
        front=dict(media=token_for(3020088), required=front, destinations=[10170], disabled=[10233]),
        alternate_arrival=dict(step=225050102, media=token_for(30100311), required=arrival),
        unplaced_thought=token_for(3020089), order_scope="within_each_script", trigger_verified=False,
    )


def attach_store_checks(index, quests, tasks, source, snapshots, routes):
    checks = source["state_checks"]
    versions = list(source["snapshots"])
    _versions(checks["store_history"], "作战桌和店铺入口", versions)
    _versions(checks["store_details"], "店铺语音和说明页", list(snapshots))
    guides = _samples(checks["guide_history"])
    defaults = _samples(checks["defaults"])
    openings, counts, ramen = [], [], []
    for v, data in _samples(checks["store_history"]).items():
        version = tuple(map(int, v.split(".")))
        _check_steps(data, version < (2, 5))
        _check_portals(data, version, defaults[v])
        _check_windows(data["windows"], guides[v], version)
        portal = data["portals"]["1014"]
        _append_check(openings, dict(expression=portal["expression"], gates=portal["gates"],
                                     default_available=defaults[v] is not None), [v])
    for v, data in _samples(checks["store_details"]).items():
        _append_check(counts, dict(choices=_check_details(v, data)), [v])
        _append_check(ramen, _ramen(v, data), [v])
    step = index.steps[10020257]
    obj, = step["city_objective"]["objects"]
    require(step["completion"]["terms"] == [dict(id=30120010, kind=3012, arguments="ID:10")]
            and obj["tag"] == 2019 and obj["name"] == "乔普师傅" and obj["position"] == "Street_NPCPos_RamenStore"
            and obj["pose"]["id"] == 200301 and obj["interactions"] == [
                dict(id=10000013, key="InteractDes_1018", name="拉面店")
            ], "拉面店的剧情目标或交互不符")
    tasks[10020257]["playback"]["noodle_shop"] = dict(
        actor=2019, action=10000013, store=1011, initial_pose=200301, completion=30120010,
        parameter="ID:10", achievement=1001020, achievement_condition=1203012002,
        portal=3, opening_step=10020008, grocery_portal=2, grocery_opening_step=10020070,
        actions=ramen, noon_event=101142, noon_voice=10521,
        trigger_verified=False, quest_write_verified=False, meal_required_verified=False,
    )
    alternate = _entrances(index, quests, source, tasks)
    require(alternate == versions[versions.index(BASELINE):], "另一条作战桌路线的版本不符")
    garage = _garage_route(checks, source["guide_scripts"]["groups"][8]["scripts"])
    garage["destinations"] = []
    for key, number, enabled, position in ((10020102, 10135, False, "Street_PlayerPos_Quest10020102"),
                                           (10020123, 10150, True, "Workshop_PlayerPos_Quest10020123")):
        require(all(s["transitions"][number] == [enabled, position] for s in snapshots.values()),
                "历史进店或回家落点变化")
        point = dict(transition=number, enabled=enabled, position=position, versions=list(snapshots),
                     caller_verified=False)
        current = bool(source["transition_configurations"])
        if current:
            require(tasks[key]["playback"].get("destinations") == [point], "当前进店或回家落点变化")
        garage["destinations"].append(dict(**point, step=key, current_checked=current))
    source["store_checks"] = dict(
        scope="interface_comparison", trigger_verified=False, historical_call_verified=False,
        desk=dict(steps=list(DESK), versions=versions, alternative=list(OTHER_DESK), alternative_versions=alternate,
                  openings=openings, condition=30120042, window=999140501, same_title=30300001,
                  video_playback_verified=False, dialogue=_dialogue(index, source, tasks, snapshots, routes)),
        stores=dict(garage=[10020073, 10020102], garage_route=garage, arcade=[10020050, 10020056], voices=counts,
                    quest_sound_verified=False, repeat_entry_verified=False),
    )
