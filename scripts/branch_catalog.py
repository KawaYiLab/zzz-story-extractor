"""Independently compare the agent menu, task paths and the first replay tape."""

from __future__ import annotations

from scripts.branch_history import BASELINE, digest
from scripts.branch_state_history import state_reads
from zzz_story.playback.city_route import require

AGENT_MAIN = (10025257, 10025210, 10025217, 10025251, 10025216, 10025211)
AGENT_OTHER = 10025219
AGENT_STEPS = (*AGENT_MAIN, AGENT_OTHER)
AGENT_EPISODE = 1100001
AGENT_FILMS = tuple(range(1511020, 1511027))
COMMISSION_TEXT = (10010201, 10010302, 19900102, 10019801)


def catalog_state(records, get, version, quests, rules):
    """Only the old menu had a condition column. The numeric reference to
    10020151 survives in the newer table, independently of this condition.
    """
    early = version in ("1.1", "1.2")
    late = tuple(map(int, version.split("."))) >= (2, 6)
    if late:
        slots = [0, 3, 6, 12, 13]
    elif early:
        slots = [1, 4, 10, 20, 7, 8]
    else:
        slots = [1, 4, 9, 18, 19, 7]
    entries = records(get("CharacterQuestEntry"), slots, primary=1 if late else 2)
    tape, title, reference, mission, episodes, *condition = entries[10030116]
    require([tape, title, reference, mission, episodes] ==
            [10001, "QuestEntryName_1100001", 10020151, 10019801, [AGENT_EPISODE]],
            f"代理人秘闻入口或任务关联变化 {version}")
    menu = dict(tape=tape, parent=10030116, title_key=title, reference=reference,
                mission=mission, episodes=episodes, condition_available=not late)
    if condition:
        reads = state_reads(condition[0], rules)
        require(len(reads) == 1 and reads[0][-1] == 3 and str(reads[0][0]) == condition[0],
                "代理人秘闻入口条件变化")
        menu.update(expression=condition[0], reads=reads)
    branch = {}
    for key in AGENT_STEPS:
        before, after, activation, completion = quests[key][4:]
        require(quests[key][1] == 5 and not activation, "秘闻任务类型或开启条件有变化")
        branch[key] = dict(previous=before, next=after, completion=completion)
    for offset, key in enumerate(AGENT_MAIN):
        after = list(AGENT_MAIN[offset + 1:offset + 2])
        if key == 10025210:
            after.append(AGENT_OTHER)
        require(branch[key]["previous"] == list(AGENT_MAIN[max(0, offset - 1):offset])
                and branch[key]["next"] == after, "秘闻前后关系或车库分支发生变化")
    require(branch[AGENT_OTHER] == dict(previous=[10025210], next=[], completion="")
            and [k for k in branch if branch[k]["completion"]] == [10025216]
            and state_reads(branch[10025216]["completion"], rules) == [[1040140020, 10019801, 3]]
            and branch[10025216]["completion"] == "1040140020", "秘闻委托的状态或分支不符")
    return dict(menu=menu, tasks=branch)


def catalog_details(city, quests, text):
    result = {}
    for key in AGENT_STEPS:
        _, parent, _, _, targets, missions, hint, _ = city[key]
        require(parent == (0 if key == AGENT_OTHER else 10030116), "秘闻所属父任务有变化")
        result[key] = dict(parent=parent or None, targets=targets, missions=missions,
                           mentioned=int(hint) if hint else None, target=digest(text[quests[key][3]].strip()))
    for key in COMMISSION_TEXT:
        name, kind, description, target = quests[key][:4]
        require(kind == 3, "关联委托类型变化")
        result[key] = dict(text=digest([text[k].strip() for k in (name, description, target)]))
    # The same chat keys were rewritten along with both the objective and
    # the description. Store hashes only. No legacy script is assumed.
    result[3020066] = dict(text=digest([text[f"Chat_Chapter02_66_0{i}"] for i in (1, 2)]))
    return result


def _agent_path(index, quests, groups, snapshots):
    reference = groups[0]["data"]["tasks"]
    for sample in groups:
        require(sample["data"]["tasks"] == reference, "秘闻上篇的主城路线发生变化")
    result = []
    for key in AGENT_STEPS:
        current = index.steps[key]
        path = reference[str(key)]
        q = quests[key]
        require(current["city_path"]["previous"] == path["previous"] == q["previous"]
                and current["city_path"]["next"] == path["next"] == q["next"]
                and current["completion"]["expression"] == path["completion"]
                and not current["activation"]["expression"], "秘闻当前步骤与历史任务表不同")
        cfg = snapshots[BASELINE]["catalog"][key]
        require(current["parent"] == cfg["parent"] and digest(q["target"].strip()) == cfg["target"]
                and all(s["catalog"][key] == cfg for s in snapshots.values()), "秘闻上篇目标或父任务变化")
        # The parentless conversation is outside the current parent projection.
        if key != AGENT_OTHER:
            require(current["city_targets"] == cfg["targets"], "秘闻上篇主城对象变化")
        actors = []
        for tag in cfg["targets"]:
            actor = snapshots[BASELINE]["actors"][tag]
            require(all(s["actors"][tag] == actor for s in snapshots.values()), "秘闻上篇的对象站位或姿势有变")
            actions = []
            for number in actor[3]:
                action = snapshots[BASELINE]["interactions"][number]
                require(all(s["interactions"][number] == action for s in snapshots.values()), "秘闻上篇的交互选项变化")
                actions.append(dict(id=number, name=action[1]))
            actors.append(dict(tag=tag, npc=actor[0], position=actor[1], pose=actor[2], interactions=actions))
        result.append(dict(step=key, parent=cfg["parent"], objects=actors, target=q["target"],
                           current_targets_checked=key != AGENT_OTHER, trigger_verified=False, **path))
    require(index.steps[10025251]["commission_refs"] == [dict(mission=10019801, slot=19, step=10025216)]
            and index.steps[10025216]["legacy"] == [dict(mission=10019801, condition=1040140020, listed=True)]
            and snapshots[BASELINE]["catalog"][10025251]["mentioned"] == 10019801
            and snapshots[BASELINE]["catalog"][10025216]["missions"] == [10019801],
            "秘闻委托的提及、登记与完成检查无法对应")
    require(result[2]["target"] == result[3]["target"] and result[2]["objects"][0]["position"] == "Street_NPCPos_ToWorkshop"
            and [o["position"] for o in result[3]["objects"]] == ["Workshop_NPCPos_ARole_24"] * 2
            and [o["position"] for o in result[5]["objects"]] == ["Workshop_NPCPos_ARole_23"] * 2
            and result[6]["objects"][0]["npc"] == result[1]["objects"][-1]["npc"] == 100172042,
            "秘闻入口和交谈的地点对照变化")
    return result


def _agent_menu(groups, outside, versions):
    require([v for group in groups for v in group["versions"]] == versions, "代理人入口版本缺失")
    menu = [dict(versions=g["versions"], **g["data"]["menu"]) for g in groups]
    require(len(menu) == 3 and menu[0]["reads"] == [[1040150051, 10021121, 3]]
            and menu[0]["versions"][-1] == "2.4" and menu[1]["versions"] == ["2.5"]
            and menu[1]["reads"] == [[1040150057, 10020280, 3]] and not menu[2]["condition_available"],
            "代理人秘闻入口的条件发生变化")
    if refs := outside[10020151].get("menu_references"):
        require(any(r["source"] == "CharacterQuestEntry" and r["reader"] == 10030116
                    and r["title"]["source_key"] == menu[0]["title_key"]
                    and r["mission"] == 10019801 and r["steps"] == [10020151] for r in refs),
                "代理人入口与当前第一季菜单关联不符")
    return menu


def check_agent(index, quests, tasks, source, outside, snapshots, rules):
    for mission in COMMISSION_TEXT:
        text = digest([quests[mission][k].strip() for k in ("name", "description", "target")])
        require(quests[mission]["kind"] == 3 and all(s["catalog"][mission]["text"] == text for s in snapshots.values()),
                f"委托名称、目标或说明变化 {mission}")
    groups = source["state_checks"]["agent"]
    menu = _agent_menu(groups, outside, list(source["snapshots"]))
    path = _agent_path(index, quests, groups, snapshots)
    paired = []
    for version, snapshot in snapshots.items():
        reader = snapshot["tasks"][10020146]
        require(reader[:2] == [[10021122], [10021119]], "阅览录像带的前后任务变化")
        if reader[3] == "1040140123":
            paired.append(version)
        else:
            require(version == BASELINE and reader[3] == "30070001", "代理人秘闻检查变化")
    require(paired == list(snapshots)[:-1] and rules[1040140123]["kind"] == 3014
            and rules[1040140123]["arguments"] == "ID:10025211|State:3", "未确认旧版秘闻进度")
    for group in source["state_checks"]["replays"]:
        for offset, end in enumerate((10025211, 10025213, 10025215)):
            replay = group["data"][str(AGENT_EPISODE + offset)]
            require(replay["tape"] == 10001 and len(replay["checks"]) == 1
                    and replay["checks"][0][1:] == [end, 3], "秘闻三篇的解锁条件混淆")
    item = dict(menu=menu, main=list(AGENT_MAIN), other=AGENT_OTHER, tasks=path,
                episode=AGENT_EPISODE, state=3, mission=10019801, end=10025211, paired=paired,
                completion=1040140123, replay=1140140027, trigger_verified=False)
    tasks[10020146]["playback"]["agent_story"] = item
    for key in (10020151, 10021121, 10020280):
        tasks[key]["playback"]["agent_menu"] = dict(
            step=10020146, reference=key == 10020151, reads=[
                group for group in menu if group.get("reads") and group["reads"][0][1] == key
            ], trigger_verified=False,
        )
