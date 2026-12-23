"""Independent requirements after the Anby visit. A condition read never creates a call edge."""

from __future__ import annotations

from scripts.branch_history import digest
from scripts.branch_state_history import state_reads
from zzz_story.playback.city_route import require
from zzz_story.sources.visit_chats import STEPS, reviewed_chats

VISIT = tuple(STEPS)
STORE = 20500211
WAIT = 10050070
PARENT = 20500212
OTHER = (10050057, 10050058, 10050043, 10050027)
CHAINS = {10050062: VISIT, PARENT: (STORE,), 10050044: OTHER}
TARGETS = {**STEPS, STORE: 900107, **dict(zip(OTHER, (900105, 900138, 900152, 900104), strict=True))}
CHECKS = {
    1090140028: (10050062, 3), 1090140049: (WAIT, 3), 1060140050: (PARENT, 3),
    1040140340: (4025209, 3), 1090140096: (4025209, 1),
}
NEW = {1040141009: (225070104, 3), 1040141010: (225070103, 3), 225080101: (225080101, 3)}
EXPRESSIONS = ("1201320001&1090140028", "1201320001&225080101")
OBJECTS = (900107, 900105, *STEPS.values())


def parent_lists(quests, city, specials):
    # A list in SpecialQuest is not always an itinerary. Require complete
    # agreement with both the owner field and the independently read edges.
    related = {*TARGETS, WAIT, 4025208, 4025209, 4025212}
    actual = {k: r[2] for k, r in specials.items() if related.intersection(r[2])}
    require(actual == {k: list(v) for k, v in CHAINS.items()}, "安比事件父任务清单不同或另有引用")
    require(specials[10050062][:2] == ["QuestNPC_10050062", "QuestLocation_10050062"]
            and specials[PARENT][:2] == ["QuestNPC_20500211", "QuestLocation_20500211"], "安比委托名称或地点键变化")
    for parent, steps in CHAINS.items():
        require(quests[parent][1] == 4 and quests[parent][4:] == [[], [], "", ""]
                and {k for k, row in city.tasks.items() if row[3] == parent} == set(steps), "安比事件子任务归属不符")
        for i, step in enumerate(steps):
            expected = [list(steps[max(i - 1, 0):i]), list(steps[i + 1:i + 2]), "1090140049" if step == STORE else "", ""]
            require(quests[step][1] == 5 and quests[step][4:] == expected, "安比事件与主城前后关系不符")
    if city.graphs is not None:
        require(not any((related | CHAINS.keys()).intersection(row[2]) for row in city.graphs.values()),
                "安比会面或杂货店出现运行图，需要核对调用")
    return actual


def objectives(city, extra):
    wanted = set(TARGETS.values())
    require({k: row[5] for k, row in city.tasks.items() if wanted.intersection(row[5])} ==
            {k: [tag] for k, tag in TARGETS.items()}, "安比事件目标重复或变更")
    require(city.tasks[WAIT] == [9, "QuestTarget_10050070", 1, 0, [], []]
            and city.tasks[STORE] == [9, "QuestTarget_20500211", 1, PARENT, [], [900107]]
            and city.tasks[4025208] == [1, "QuestTarget_4025208", 1, 0, [], []], "独立检查或打断沉思的对象变化")
    require(extra[WAIT] == ["0:1|0:2|0:3", []] and extra[STORE] == ["0:1|0:2|0:3", [900107]]
            and extra[OTHER[0]] == ["0:1|0:2", [900105]], "杂货店的时段配置或附加对象变化")
    positions = {900107: ("Street_PartnerTalk_Anbi_3_1", 101101),
                 900105: ("Street_PartnerTalk_Anbi_2_3_1_0_1", 101101)}
    for k, row in reviewed_chats()["targets"].items():
        positions[STEPS[int(k)]] = (row["position"], row["pose"])
        require(city.tasks[int(k)][:5] == [row["objective"][0], f"QuestTarget_{10050062 if int(k) == VISIT[0] else k}",
                row["objective"][2], 10050062, []] and extra[int(k)] == [row["objective"][1], []],
                "玩具店任务的委托、区域或时段变化")
    for tag, (position, pose) in positions.items():
        require(city.objects[tag] == [100172041, position, pose] + ([[]] if city.sections is not None else []),
                "安比的对象、站位、默认交互或姿态变化")
    require(city.poses[101101] == ["Int_MainCityState", "1", "0", "Int_MainCityAnimParam", "1", "0", "", "", ""],
            "杂货店初始动作变化")
    return {str(k): city.objects[k][:3] for k in OBJECTS}


def progress(quests, rules, partners, *, later):
    require(quests[WAIT][0:2] == ["QuestName_20500211", 5] and quests[STORE][:4] ==
            ["QuestName_20500211", 5, "QuestDesc_20500211", "QuestTarget_20500211"]
            and quests[WAIT][4:] == [[], [], "1090140028", "1091230015"]
            and rules[1091230015] == [3123, "", 1, 2], "杂货店独立条件或名称变化")
    require(quests[4025207][4:] == [[4025206], [4025208, 4025209], "", "1090140028"]
            and quests[4025208][4:] == [[4025207], [], "", ""]
            and quests[4025209][4:] == [[4025207], [4025210], "", ""], "会面之后的两个出口变化")
    tests = CHECKS | (NEW if later else {})
    for cid, (key, state) in tests.items():
        require(state_reads(str(cid), rules) == [[cid, key, state]], f"安比的任务状态变化 {cid}")
    require(partners[101011] == [1011, EXPRESSIONS[int(later)]] and rules[1201320001] == [3132, "AvatarID:1011", 1, 2],
            "安比的伙伴条件变化")
    result = dict(activation=quests[WAIT][6], completion=quests[WAIT][7], unresolved=rules[1091230015],
                  shop_activation=quests[STORE][6], partner=partners[101011][1])
    if later:
        require(quests[225070103][5:] == [[225070104], "", "1090140028"]
                and quests[225070104][4:] == [[225070103], [], "", ""]
                and quests[225080101][4:] == [[], [], "", "1040141010|1090140096"], "安比的拜访与伙伴条件变化")
        result["alternative"] = dict(reader=225080101, expression=quests[225080101][7],
                                     checks=state_reads(quests[225080101][7], rules))
    return result


def _windows(records, get, ver, rules, text):
    late = ver >= (2, 6)
    rows = records(get("PopupWindowConfig"), [1, 2, 3, 4, 8, 5] if late else [1, 2, 3, 4, 9, 5, 6])
    paths = {999140201: "AllroundGeneralTutorial/Tutorialinvitation.usm"}
    expected = {999140201: ["", "1040140340" if ver < (2, 5) else "1040140340|1040141009"]}
    for i in (1, 2):
        root = "HD/" if ver < (1, 3) else ""
        paths[999140000 + i] = root + f"AllroundGeneralTutorial/TrustTutorial/TrustTutorial0{i}.usm"
        expected[999140000 + i] = ["1060140050", "1060140050"]
    if ver >= (1, 2):
        paths[999141901] = "Arcade/Guide/TutorialTimeAdvance.usm"
        expr = "1040140340&30120052"
        expected[999141901] = [expr if ver < (2, 5) else "", expr]
        require(rules[30120052] == [3012, "ID:52", 1, 2], "自由推进时间的另一条件变化")
    else:
        require(999141901 not in rows, "自由推进时间出现更早的说明页")
    titles = {9991400: "信赖事件", 9991402: "代理人邀约", 9991419: "自由推进时间"}
    found = {}
    for key, path in paths.items():
        group = key // 100
        title, content = f"PopUp_Title_{group}", f"PopUp_Content_{key}"
        fields = expected[key][:1] if late else expected[key]
        # The second field is omitted after 2.5. Never substitute the first.
        require(rows[key] == [group, 2, title, content, path, *fields], "安比事件的说明页或条件变化")
        if text is not None:
            require(text.get(title) == titles[group] and text.get(content), "安比事件说明页标题或正文缺失")
        found[key] = dict(path=path, fields=fields)
    return found


def visit_history(records, get, version, city, quests, rules, text, current):
    ver = tuple(map(int, version.split(".")))
    early, late = ver <= (1, 2), ver >= (2, 6)
    slots = [8, 9, 1] if early else [7, 8, 20] if not late else [6, 7, 11] if ver < (3, 0) else [5, 6, 10]
    parents = parent_lists(quests, city, records(get("SpecialQuest"), slots))
    extra = records(get("MainCityQuest"), [7, 32] if early else [4, 17] if late else [7, 35])
    partners = records(get("PartnerConfig"), [1, 13 if early else 6 if late else 12])
    events = records(get("PartnerEventConfig"), [2 if early else 1])
    agent = 101011 if ver >= (1, 4) else 0
    require(all(events[k] == [agent] for k in (10050062, VISIT[0], STORE, 10050044))
            and events.get(PARENT) == ([101011] if ver >= (2, 0) else None), "安比事件代理人登记变化")
    facts = progress(quests, rules, partners, later=ver >= (2, 5))
    require(objectives(city, extra) == current["actors"] and {str(k): v for k, v in parents.items()} == current["parents"]
            and (ver < (2, 5) or facts == current["progress"]), "安比事件与客户端对照不符")
    # Registration does not establish the ordering of independent assets.
    for n, entry in current["registrations"].items():
        require(city.perform[int(n)] == entry, f"安比对话的双视角路径变化 {version}/{n}")
    if text is not None:
        require(text_facts(text) == current["text"] and records(get("LoadingPageTips"), [3, 5])[60004]
                == [4, "LoadingQuest_60004"], "安比杂货店台词或收尾文字变化")
    fields = [1, 2, 5] if late else [1, 2, 5, 12]
    name, description, award, *extra_check = records(get("Achievement"), fields)[1004001]
    require([name, description, award] == ["AchievementName_1004001", "AchievementDes_1004001", "1200620001"]
            and rules[int(award)] == [3062, "PartnerID:101011", 4, 2], "安比信赖四阶的成就条件变化")
    expected = (EXPRESSIONS[0] if ver < (1, 4) else "1201320001&1090140096" if ver < (2, 5)
                else "1201320001&1090140096|1201320001&1040141009")
    require(extra_check == ([] if late else [expected]), "安比成就另列的条件变化")
    return dict(progress=facts, event_agent=agent or None, parent_agent=ver >= (2, 0),
                windows=_windows(records, get, ver, rules, text), achievement=award,
                separate_check=extra_check[0] if extra_check else None)


def text_facts(text):
    from zzz_story.sources.partner_shop import words

    keys = ("QuestNPC_10050062", "QuestLocation_10050062", "QuestNPC_20500211", "QuestLocation_20500211",
            "QuestName_10050062", "QuestName_20500211", "QuestDesc_20500211", "QuestTarget_20500211",
            "AchievementName_1004001", "AchievementDes_1004001")
    titles = [text.get(k).strip() for k in keys]
    require(titles[:6] == ["安比", "「盒」玩具店附近", "安比", "「141」杂货店附近", "安比的困扰", "汉堡的究极定义"]
            and titles[-2:] == ["喜欢电影的不是坏人", "安比对绳匠的信赖达到4阶。"], "安比事件名称或地点变化")
    return dict(fields=digest(titles), lines=words(text))
