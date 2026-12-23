"""Project the independent clocks, city objects and account progression tables.

The conditions on a time event are two separate fields. A payload number in
that table has no verified mapping to a dialogue asset or to an assignment.
"""

from __future__ import annotations

from scripts.branch_history import condition_ids, digest
from scripts.branch_state_history import state_reads
from zzz_story.playback.city_route import require

# Which field of the three-step prefix is independently referenced by the
# second event condition? The last case reaches the sofa instead of the chat.
NIGHTS = {
    3001021: (10020147, 3, 10021178, 1),
    3001022: (10020123, 3, 10021179, 1),
    3001023: (10021115, 3, 10021151, 1),
    3001024: (10020276, 1, 10021149, 1),
    3001025: (10021142, 3, 10021150, 1),
    3001028: (10020189, 3, 10021136, 1),
    3001029: (10021135, 3, 10021143, 1),
    3001030: (10021144, 3, 10021145, 2),
}
OBJECTS = (1003, 1006, 1008, 1011, 2016, 2019, 102101, 102102, 102201, 102202, 102302, 102601)
GUIDES = (8, 18, 28, 30, 53, 54, 69, 71, 72, 73, 80, 97, 141, 146, 147, 202)
SCHEDULE = (3001006, 3001007, 3001010, 3001011, 3001015)
EVENTS = (*NIGHTS, 3001026, 3001027, *SCHEDULE, 3001008, 3001009, 3001002, 3001003, 3001004, 3001005, 6010001,
          3008, 3009, 3000008, 3000013, 1020015, 1020016, 1020110, 1020111, 1020112)
FIRST = (10020141, 10020153, 10020201, 10021116)
SECOND = (10020231, 10020233, 10020239, 10020302)
EARLY = ("1.1", "1.2")


def _condition(expression, rules):
    if expression is None:
        return None
    return dict(expression=expression, gates={n: rules[n] for n in condition_ids(expression)},
                reads=state_reads(expression, rules))


def _time(records, get, version, rules, late):
    if late:
        # The event IDs remain but the old condition and payload columns do not.
        rows = records(get("TimeEvent"), [])
        require(all(k in rows for k in EVENTS), "新版时间事件登记缺失")
        return dict(fields=False, ids=list(EVENTS))
    table = records(get("TimeEvent"), [2, 10 if version in EARLY else 9, 4])
    entries = {}
    for key in EVENTS:
        left, right, value = table[key]
        require(type(value) is int and value > 0, "时间事件缺少配置号")
        entries[key] = dict(first=_condition(left, rules), second=_condition(right, rules), value=value)
    return dict(fields=True, entries=entries)


def _objects(records, get, version, rules, late):
    if late:
        require(list(get("MainCityDefaultObject").values()) == [4], "新版默认对象表出现可用数据，需重新核对")
        return None
    keys = [1, 2, 3 if version in (*EARLY, "1.3", "1.4", "1.5", "1.6") else 4]
    objects = records(get("MainCityDefaultObject"), keys)
    result = {}
    for tag in OBJECTS:
        first, second, actions = objects[tag]
        require(isinstance(actions, list) and len(set(actions)) == len(actions), "默认交互内容不符")
        result[tag] = dict(first=_condition(first, rules), second=_condition(second, rules), actions=actions)
    return result


def _guides(records, get, version, rules, late):
    fields = [2] if late else [5 if version in EARLY else 3, 2]
    result = {}
    for key, (page, *expression) in records(get("NewbieGroup"), fields).items():
        if key in GUIDES:
            result[key] = dict(page=page, condition=_condition(expression[0] if expression else None, rules))
    return result


def _world(records, get, version, quests, rules, outside, late):
    fields = [7, 10, 14, 13] if version in EARLY else [6, 8, 10 if late else 11, 11 if late else 12]
    world = records(get("WorldLevel"), [1, 2, 4, 5, *fields])
    ranks = []
    for number in (1, 2):
        title, check, level, count, parent, mission, prompt, listed = world[number]
        q = quests[check]
        activation = _condition(q[6], rules)
        require(q[1] == 5 and q[4:6] == [[], []] and quests[mission][1] == 3
                and activation["reads"] == [[int(q[6]), mission, 2]] and quests[parent][1] == 4
                and all(key in quests for key in listed), "声望晋升委托、登记或任务条件不符")
        ranks.append(dict(rank=number, title=title, check=check, level=level, observations=count,
                          parent=parent, mission=mission, prompt=prompt, listed=listed, activation=activation,
                          completion=_condition(q[7], rules)))
    multi = get("MultipleTarget")
    require(len(multi) == 1 and isinstance(next(iter(multi.values())), list), "多项目标表结构不符")
    labels = records(multi, [1]) if next(iter(multi.values())) else {}
    displays = {}
    for key, (title, style) in records(get("QuestGUIDInteract"), [1, 2]).items():
        if key not in outside:
            continue
        require(title == "QuestGuidMainQuest_WorldLevel" and style in (101, 102), "任务提示入口发生变化")
        displays[key] = style
    paired = {k for k in outside if k in quests and any(rules[n][0] == 3169 for n in condition_ids(quests[k][7]))}
    require(paired == outside.intersection(labels) == {k for k, style in displays.items() if style == 101}
            and all(labels[k] == ["3007:Text_ConditionDescription_3007|3169:Text_ConditionDescription_3169"]
                    for k in paired), "任务的多项目标、实际条件和提示入口不一致")
    rank_tasks = {}
    for key in (*FIRST, *SECOND):
        expr = quests[key][7]
        gates = [rules[n] for n in condition_ids(expr)]
        require([r[0] for r in gates] == ([3007, 3169] if key in paired else [3007])
                and all(not r[1] and r[3] == 2 for r in gates) and "|" not in expr, "等级或观测数据要求发生变化")
        gate = dict(level=gates[0][2], observations=gates[1][2] if key in paired else None)
        if key in paired:
            rank = ranks[int(key in SECOND)]
            require(all(gate[k] == rank[k] for k in gate), "多项目标的等级与观测数量不一致")
        rank_tasks[key] = dict(**gate, expression=expr)
    return dict(ranks=ranks, steps=rank_tasks, guides=displays)


def _milestones(records, get, version, quests, late):
    if late:
        require(list(get("PsTask").values()) == [4], "新版平台任务表出现未核对的字段")
        return None
    raw = records(get("PsTask"), [2, 1] if version in EARLY else [1, 4])
    points = {}
    for number in (1004, 1005, 1007):
        name, items = raw[number]
        require(name == f"Ps_Task_Name_{number}" and isinstance(items, list)
                and len(items) == len(set(items)) and all(quests[n][1] == 5 for n in items), "平台任务清单不符")
        points[number] = dict(name=name, steps=items)
    return points


def _messages(records, get, rules, late):
    fairy = {}
    for key, (group, kind, expr, flag, text, pos) in records(
        get("HollowFairyConfig"), [0, 2, 3, 4, 5, 6], primary=1,
    ).items():
        if group not in (10008, 10020):
            continue
        require(kind == 1 and flag is True and text == f"HollowFairy_{key}", "委托提示类型或原文键不符")
        fairy.setdefault(group, []).append(dict(id=key, position=pos, condition=_condition(expr, rules), key=text))
    for group, count in ((10008, 2), (10020, 3)):
        fairy[group].sort(key=lambda r: r["position"])
        require([r["position"] for r in fairy[group]] == list(range(1, count + 1))
                and all(r["condition"] == fairy[group][0]["condition"] for r in fairy[group]), "委托提示缺项或错序")
    npc, *gate = records(get("DirectoryConfig"), [1] if late else [1, 2])[101011]
    require(npc == 10001, "安比通信录联系人不符")
    return dict(fairy=fairy, anby=_condition(gate[0] if gate else None, rules))


def _news(records, get, version, rules):
    table = records(get("NewsstandConfig"), [2, 5, 6] if version in EARLY else [2, 4, 5])
    result = {}
    for key in range(2000007, 2000014):
        text, left, right = table[key]
        require(text == f"NewsDesc_{key}", "报刊亭原文键不符")
        result[key] = dict(key=text, first=_condition(left, rules), second=_condition(right, rules))
    return result


def city_state(records, get, version, quests, rules, outside, city):
    late = tuple(map(int, version.split("."))) >= (2, 6)
    require(quests[10020221] == ["QuestName_10020221", 5, "QuestDesc_10020221", "QuestTarget_10020221",
                                 [], [], "", ""]
            and city.tasks[10020221] == [12, "MainCityQuestDescText_10020221", 0, 0, [], [1002]],
            f"{version} 的查看日程任务或主城连接发生变化")
    result = dict(
        time_events=_time(records, get, version, rules, late),
        defaults=_objects(records, get, version, rules, late),
        tutorials=_guides(records, get, version, rules, late),
        world=_world(records, get, version, quests, rules, outside, late),
        milestones=_milestones(records, get, version, quests, late),
        notices=_messages(records, get, rules, late),
    )
    if not late:
        result["newspapers"] = _news(records, get, version, rules)
    return result


def city_text(records, get, text, projected, shared):
    """Keep source wording verifiable in samples that also have a text map."""
    require("两台机器送去检修" in text["QuestDesc_10020221"] and "等待本去找第三台机器" in text["QuestDesc_10020221"]
            and "日程" in text["QuestTarget_10020221"] and "和本联系" in text["QuestTarget_10020224"],
            "等候白祇重工消息的任务说明有变化")
    require("查看新艾利都指南" in text["QuestGuidMainQuest_WorldLevel"], "主城任务快捷入口文本变化")
    if projected["world"]["guides"]:
        require("绳网等级" in text["Text_ConditionDescription_3007"]
                and "观测数据" in text["Text_ConditionDescription_3169"], "等级与观测数据标签不符")
    actions = records(get("InteractData"), [2])
    labels = {i: [actions[i][0], text[actions[i][0]]] for row in projected["defaults"].values() for i in row["actions"]}
    name, = [n for n in ("定期清剿", "区域巡防") if n in text[shared[10020191][3]]]
    require(all(name in text[shared[k][2]] for k in (10020185, 10020186)), "巡防目标与委托说明采用不同名称")
    return dict(
        patrol=name, ranks=[[text[r["title"]], text[r["prompt"]]] for r in projected["world"]["ranks"]],
        actions=labels,
        newspapers={n: text[r["key"]] for n, r in projected["newspapers"].items()},
        fairy={item["id"]: digest(text[item["key"]]) for group in projected["notices"]["fairy"].values()
               for item in group},
        milestones={n: text[r["name"]] for n, r in projected["milestones"].items()},
    )
