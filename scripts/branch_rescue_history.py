"""Read both versions of the video-store rescue from pinned tables, independently of script placement."""

from __future__ import annotations

from collections import Counter

from scripts.branch_history import digest
from scripts.branch_rescue import ARCHIVE, RESCUE_ROUTE, _route_edges
from scripts.branch_rescue_messages import historical_letters
from scripts.branch_state_history import state_reads
from zzz_story.playback.city_route import require

DETACHED = (10020267, 10020268, 10020279)
OLD = (*RESCUE_ROUTE, *DETACHED)
PARENT = 12036701
TWINS = tuple(range(1203670101, 1203670117))
UNLINKED = 1203670108
ROUTE = tuple(k for k in TWINS if k != UNLINKED)
NEW_ACTORS = tuple(range(616701001, 616701010))
EXTRA_ACTORS = (2104, 2186, 2314)
ACTIONS = (10000009, 10000013, 20000002)
NEW_ACTIONS = tuple(range(616701001, 616701026))
TRANSITIONS = (10226, 10228, 10229)
NEW_TRANSITIONS = (9670101, 9670102, 9670103, 9670104)
MENU_FILE = "FileCfg/CharacterQuestEntryTemplateTb.json"
MENU = [10018, "MainStory/PageVideo/ChapterPersonal/ChapterGeminiM1", "QuestName_1100201",
        "Quest_VHSDesc_Phaethon_001", "Quest_Archive_UnlockTips_ChapterGeminiM1", [12222201]]
TAPE = ["Quest_VHSName_Phaethon_001", "Quest_VHS_Chapter_Phaethon_001"]
_START = "Companion_Twins_Workshop_PlayerPos_1203670101__1"
SPAWN = f"2011:{_START}|2021:{_START}"
_JOIN = ("156ef6b56db67098e41df072b0f4432892a34c2a7942cb346743ea963963cb87",
         "8796a82e1143ff916643209ac226fc31a4deeea642104f2e41264b5fbf1ba956")


def registrations(perform, archive):
    # The number range also includes unrelated NPC chats, Chapter02 and videos.
    selected = {k: row for k, row in perform.items()
                if any("/ChapterTGS/" in path or "/CutScene_TGS" in path for path in row[1:])}
    counts = Counter(row[0] for row in selected.values())
    require(counts == {1: 4, 3: 33, 4: 34, 5: 3}
            and {k: row[0] for k, row in archive.items() if row[0] in selected} == ARCHIVE,
            "搜救演出数量或录像归属变化")
    return dict(sha256=digest(selected), counts={str(k): counts[k] for k in sorted(counts)})


def _state(quests, rules, *, later):
    related = (*OLD, 10030250, *TWINS, PARENT)
    require({k for k in related if k in quests} == set(related if later else (*OLD, 10030250)),
            "搜救任务或秘闻所属版本变化")
    _route_edges({k: q[4:6] for k, q in quests.items() if k in (*RESCUE_ROUTE, 10021174, 10021185)}, later)
    for k in (*DETACHED, 10030250):
        require(quests[k][4:] == [[], [], "", "1040890013" if k == 10020268 else ""], "搜救独立任务出现连接或条件")
    require(rules[1040890013] == [3089, "", 4, 2] and quests[10030250][1] == 4, "搜救私信关联任务的完成条件变化")
    for step, condition, mission in ((10020261, 30100171, 10019810), (10020264, 30100172, 10019811)):
        require(quests[step][6:] == ["", str(condition)]
                and rules[condition] == [3010, f"ID:{mission}|State:3", 1, 2], "搜救委托完成条件变化")
    if not later:
        return
    require(quests[PARENT][1] == 4 and quests[PARENT][4:] == [[], [], "", ""]
            and quests[UNLINKED][4:] == [[], [], "", ""], "秘闻父任务或独立查看私信已有连接")
    missions = {1203670110: (1020149909, 10019810), 1203670115: (1020149910, 10019811)}
    for i, k in enumerate(ROUTE):
        before, after = list(ROUTE[max(0, i - 1):i]), list(ROUTE[i + 1:i + 2])
        check = ""
        if k in missions:
            cid, mission = missions[k]
            check = str(cid)
            require(state_reads(check, rules) == [[cid, mission, 2]], "秘闻委托状态不是 2")
        require(quests[k][4:] == [before, after, "", check], f"秘闻任务的连接或条件变化 {k}")


def _city(quests, city, *, later):
    owners = {k for k, row in city.items() if row[3] in (PARENT, 10030250)}
    require(owners == (set(TWINS) if later else set()) and not (set(TWINS) - owners).intersection(city),
            "秘闻主城任务归属不符")
    # Check all rows, not only the two routes. In particular, neither the
    # coffee shop nor the final workshop actor identifies a rescue objective.
    matches = {k: row[-1] for k, row in city.items() if {2104, 2314, *NEW_ACTORS}.intersection(row[-1])}
    expected = {1003021513: [2019, 2104]}
    if later:
        expected.update({1203670101: [616701001, 616701002], 1203670103: [616701003, 616701004], 1203670106: [616701009]})
    require(matches == expected, "汀曼大师、录像店或秘闻对象另有任务目标")
    missions = {10020261: [10019810], 10020264: [10019811], 1203670110: [10019810], 1203670115: [10019811]}
    for k in (*OLD, *owners):
        parent = PARENT if k in owners else 0 if k in DETACHED[:2] else 100301001
        require(quests[k][1] == 5 and city[k][3:5] == [parent, missions.get(k, [])], "搜救任务父项或委托列表变化")


def project_city(quests, city, objects, poses, interactions, transitions, rules, graphs, *, later, options):
    _state(quests, rules, later=later)
    _city(quests, city, later=later)
    if graphs is not None:
        require(not any({*OLD, *TWINS, 10030250, PARENT}.intersection(ids) for ids, in graphs.values()),
                "搜救任务出现主城图绑定，需要核对实际调用")
    tags = {tag for k in OLD for tag in city[k][-1]} | set(EXTRA_ACTORS)
    require(len(tags) == 21 and (set(NEW_ACTORS) & objects.keys()) == (set(NEW_ACTORS) if later else set()),
            "搜救主城对象有变化")
    require(_actions_match(interactions, later) and (set(NEW_TRANSITIONS) & transitions.keys()) ==
            (set(NEW_TRANSITIONS) if later else set()), "秘闻交互或传送位置版本变化")
    require({k for k, r in transitions.items() if "Companion_Twins_" in r[3]} ==
            (set(NEW_TRANSITIONS) if later else set()), "秘闻另有传送位置")
    if options:
        require(not any(set(NEW_ACTIONS).intersection(row[3]) for row in objects.values()),
                "秘闻交谈选项出现对象绑定")
    result = {}
    slices = [("original", OLD, tags, ACTIONS, TRANSITIONS)]
    if later:
        slices.append(("alternate", TWINS, NEW_ACTORS, NEW_ACTIONS, NEW_TRANSITIONS))
    for name, steps, actors, actions, points in slices:
        tasks = {}
        for k in steps:
            q = quests[k]
            tasks[str(k)] = dict(kind=city[k][0], label=city[k][1], section=city[k][2], parent=city[k][3],
                                 missions=city[k][4], targets=city[k][5], activation=q[6], completion=q[7])
        # The original route has two different entry/exit pairs, checked in
        # _route_edges. Don't conflate a changed predecessor with changed text.
        identifiers = (*steps, 10030250 if name == "original" else PARENT)
        keys = digest([[k, *quests[k][:4]] for k in identifiers])
        result[name] = dict(tasks=tasks, keys=keys,
                            objects={str(k): objects[k][:3] for k in sorted(actors)},
                            poses={str(k): poses[k] for k in sorted({objects[t][2] for t in actors})},
                            actions={str(k): interactions[k][0] for k in actions},
                            transitions={str(k): transitions[k] for k in points})
        if options:
            result[name]["defaults"] = {str(k): objects[k][3] for k in sorted(actors)}
    return result


def _actions_match(interactions, later):
    found = {k: interactions[k] for k in NEW_ACTIONS if k in interactions}
    return found == ({k: ["InteractDes_1001"] for k in NEW_ACTIONS} if later else {})


def check_text(text, *, later):
    require([text.get(k) for k in ("InteractDes_1001", "InteractDes_1011", "InteractDes_1018",
                                   "AchievementName_1005003", "AchievementDes_1005003", "QuestName_10030250")] ==
            ["交谈", "自由委托", "拉面店", "家人", "完成「只是录像店平凡的一天」。", "只是录像店平常的一天"],
            "搜救交互、成就或同伴任务名称变化")
    desc = digest(" ".join(text.get("QuestDesc_10020280").split()))
    require(desc == _JOIN[int(later)], "家人交谈说明变化")
    words = dict(description=desc, targets=digest([text.get(f"QuestTarget_{k}") or "" for k in OLD]))
    if later:
        require([text.get(k) for k in (*TAPE, MENU[2], f"QuestName_{PARENT}")] ==
                ["只是录像店平凡的一天", "「法厄同」", "艺术源于生活", "艺术源于生活"], "秘闻标题或录像带变化")
        words["twins"] = digest([[text.get(f"QuestTarget_{k}"), text.get(f"QuestDesc_{k}")] for k in TWINS])
    return words


def achievement(record, rules, *, later):
    expression = "1140140039|1640006702" if later else "1200140067"
    checks = [[1140140039, 10020266, 3], [1640006702, 1203670116, 3]] if later else [[1200140067, 10020280, 3]]
    require(record == ["AchievementName_1005003", "AchievementDes_1005003", expression]
            and state_reads(expression, rules) == checks, "家人成就检查的任务或逻辑变化")
    return dict(id=1005003, expression=expression, checks=checks, logic="any" if later else "single")


def menu_entry(entries, *, later):
    require(10030250 not in entries and (PARENT in entries) == later, "搜救任务的秘闻入口变化")
    if later:
        require(entries[PARENT][:6] == MENU and [k for k, row in entries.items() if row[0] == 10018] == [PARENT],
                "秘闻菜单的任务、录像带或章节变化")


def _menu(records, get, ver, rules, text):
    old, present = ver == (2, 5), ver >= (2, 5)
    fields = [1, 4] if not present else [1, 3, 4, 5, 8, 19, 7, 11, 23] if old else [0, 2, 3, 4, 5, 13]
    entries = records(get("CharacterQuestEntry"), fields, primary=1 if ver > (2, 5) else 2)
    menu_entry(entries, later=present)
    if not present:
        return None
    group = records(get("CharacterQuestConfig"), [3])
    require({k: ids for k, (ids,) in group.items() if {10157, 10158}.intersection(ids)} ==
            {PARENT: [10157, 10158]}, "秘闻联系人另有归属")
    tape = records(get("HollowArchive"), [1, 11, 15] if old else [1, 8, 11])[10018]
    resources = tape[-1] if ver >= (3, 0) else [tape[-1]]
    require(tape[:2] == TAPE and resources == ([10107] if old else [10217]), "秘闻录像资源变化")
    fields = [16, 18, 20] if old else [19] if ver >= (2, 8) else []
    parents = records(get("SpecialQuest"), fields)
    require(10030250 not in parents and PARENT in parents, "搜救秘闻父任务登记变化")
    menu = dict(parent=PARENT, tape=10018, episode=12222201, contacts=group[PARENT][0], tape_resources=resources,
                task_resources=None, gate=None, separate_check=None)
    if old:
        gate, hint, other = entries[PARENT][6:]
        require(gate == "1040140931&1040140060" and state_reads(gate, rules) ==
                [[1040140931, 10021185, 3], [1040140060, 10020223, 3]]
                and hint == "Quest_Archive_Unlock_TipClick_12036701"
                and text.get(hint) == "完成法厄同纪事「在空洞的中心呼唤…？」后解锁"
                and other == "1140140039" and state_reads(other, rules) == [[1140140039, 10020266, 3]]
                and parents[PARENT] == [SPAWN, PARENT, []], "秘闻入口说明、独立检查或起始站位变化")
        menu.update(gate=dict(expression=gate, checks=state_reads(gate, rules), hint=hint),
                    separate_check=dict(expression=other, checks=state_reads(other, rules)), start=SPAWN)
    elif ver >= (2, 8):
        require(parents[PARENT] == [[10107]], "秘闻父任务资源变化")
        menu["task_resources"] = parents[PARENT][0]
    return menu


def compare_current(city, letters, words, current):
    """Check what is actually present in a historical sample. No backfilling absent fields."""
    for name, group in city.items():
        require(all(value == current["city"][name][k] for k, value in group.items()),
                "搜救主城对象、交互、目标或位置不同")
    for n, group in letters["registrations"].items():
        config = current["letters"]["registrations"][n]
        require(all(config[k] == v for k, v in group.items() if k != "gate" or v is not None)
                and letters["scripts"][n] == current["letters"]["scripts"][n], "搜救私信与客户端记录不同")
    if words:
        require(letters["words"] == current["letters"]["words"] and
                all(v == current["text"][k] for k, v in words.items() if k != "description"),
                "搜救目标或私信原文与客户端记录不同")


def historical_rescue(records, get, version, tables, quests, rules, current, text):
    ver = tuple(map(int, version.split(".")))
    later, late = ver >= (2, 5), ver >= (2, 6)
    graph = {k: [row[2]] for k, row in tables.graphs.items()} if tables.graphs is not None else None
    city = project_city(
        quests, tables.tasks, tables.objects, tables.poses, tables.actions,
        records(get("TransitionConfig"), [4, 5, 6, 7]), rules, graph, later=later, options=not late,
    )
    acts = registrations(tables.perform, records(get("ArchivePerform"), [3 if late else 4]))
    require(acts == current["registrations"], f"搜救演出登记与当前版本不同 {version}")
    menu = _menu(records, get, ver, rules, text)
    award = achievement(records(get("Achievement"), [1, 2, 5])[1005003], rules, later=later)
    letters = historical_letters(records, get, version, rules, text)
    words = check_text(text, later=later) if text is not None else None
    compare_current(city, letters, words, current)
    # Store one common projection in the catalog. The history only needs
    # per-source coverage, independent conditions and actual differences.
    state = dict(original=True, alternate=later, graph_checked=graph is not None, defaults_checked=not late,
                 letter_gates_checked=not late, achievement=award, menu=menu)
    result = dict(rescue_history=state)
    if words:
        result["rescue_text"] = dict(**words, messages=letters["words"])
    return result
