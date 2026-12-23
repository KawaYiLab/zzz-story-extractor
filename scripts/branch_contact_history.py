"""Project message readers and quest state checks independently of scene placement."""

from __future__ import annotations

from collections import defaultdict

from scripts.branch_history import condition_ids, digest
from scripts.branch_state_history import state_reads
from zzz_story.playback.city_route import require
from zzz_story.playback.legacy_letters import ISOLATED, OUTPOST, SCRIPTS
from zzz_story.sources.city_progress import thread_digest
from zzz_story.sources.visit_chats import (
    GREETING,
    PARALLEL,
    SCENES,
    STEPS,
    TIPS,
    keys_for,
    reviewed_chats,
)

VISIT = tuple(STEPS)
TRIAL = (1399002110, 1399002115, 1399002120)
GROUPS = (1021, 9903, 9904, 10201, 10501, 10902, 10904, 90201, 90203, 200014, 1010002, 1025002,
          2005001, 2010001, 3020011, 3020019, 3020020, 3020075)
# Same values as the client table projection in city_progress.message_scripts.
_SCRIPT = (1, 2, 4, 9, 10, 11, 14, 17, 7, 12, 13, 15, 16)


def group_rows(records, get, version):
    """The two quest lists moved in 1.3. After 2.5 the gate column is absent."""
    newer = tuple(map(int, version.split("."))) >= (2, 6)
    fields = [2, 3, 11, 10] if newer else [5, 7, *((16, 17) if version in ("1.1", "1.2") else (17, 16)), 3]
    return records(get("MessageGroupConfig"), fields)


def message_groups(records, get, version, rules, outside):
    result = {}
    for group, (contact, chat, references, companion, *condition) in group_rows(records, get, version).items():
        gate = condition[0] if condition else None
        checks = state_reads(gate, rules, outside) if gate else []
        if group not in GROUPS:
            require(not checks, f"需要增加私信组核查 {version}/{group}")
            continue
        item = dict(contact=contact, group_chat=bool(chat), references=references, companion=companion, gate=gate)
        if gate:
            item.update(reads=state_reads(gate, rules), gates={k: rules[k] for k in condition_ids(gate)})
        result[group] = item
    require(set(result) == set(GROUPS), "私信入口登记不完整")
    return result


def _path(quests, keys, rules):
    records = []
    for i, k in enumerate(keys):
        q = quests[k]
        prev = list(keys[i - 1:i]) if i else []
        require(q[1] == 5 and q[4:6] == [prev, list(keys[i + 1:i + 2])], f"独立任务链存在额外连接 {k}")
        gates = {n: rules[n] for expr in q[6:8] for n in condition_ids(expr)}
        records.append(dict(step=k, previous=q[4], next=q[5], activation=q[6], completion=q[7], gates=gates))
    return records


def visit_state(records, get, version, quests, rules):
    memory = records(get("PartnerMemoryConfig"), [1, 2, 4, 5])[10001]
    require(memory == ["MemoryName_10001", 101011, 10040001, "1090140003"] and
            state_reads(memory[-1], rules) == [[1090140003, VISIT[-1], 3]], "安比的回忆解锁条件不同")
    # Before 1.4 both PartnerEvent rows exist but the observed field is zero.
    events = records(get("PartnerEventConfig"), [2 if version in ("1.1", "1.2") else 1])
    agent, = events[10050062]
    require(agent in (0, 101011) and events[VISIT[0]] == [agent], "邀约委托与首步的代理人字段不一致")
    result = dict(steps=_path(quests, VISIT, rules), agent=agent or None, memory=memory)
    require(quests[10050062][1] == 4 and quests[4025206][4:8] == [[4025205], [4025207], "", "1050140001"]
            and quests[4025207][4:8] == [[4025206], [4025208, 4025209], "", "1090140028"]
            and quests[4025208][4:6] == [[4025207], []] and quests[4025209][4:6] == [[4025207], [4025210]]
            and state_reads(quests[4025206][7], rules) == [[1050140001, VISIT[0], 1]]
            and state_reads(quests[4025207][7], rules) == [[1090140028, 10050062, 3]], "安比会面分支变化")
    if 225070102 in quests:
        require(quests[225070102][5:8] == [[225070103], "", "1050140001"]
                and quests[225070103][4] == [225070102] and quests[225070103][7] == "1090140028"
                and quests[225080101][7] == "1040141010|1090140096"
                and state_reads(quests[225080101][7], rules) == [[1040141010, 225070103, 3], [1090140096, 4025209, 1]],
                "另一路会面目标或任选条件变化")
        result["alternative"] = dict(invite=225070102, meet=225070103, reader=225080101, gate=quests[225080101][7])
    else:
        require(225070103 not in quests and 225080101 not in quests, "另一路会面任务不完整")
    return result


def visit_chats(records, get, city, text, version, quests):
    """Compare historical registrations and words only. The control graph is current."""
    perf = records(get("Perform"), [1, 2, 3])
    transitions = records(get("TransitionConfig"), [4, 5, 6, 7])
    tips = records(get("LoadingPageTips"), [3, 5])
    proof = reviewed_chats()
    props = records(get("MainCityObject"), [26 if version == "1.1" else 25])
    fields = records(get("MainCityQuest"), [2, 7, 10, 27 if version == "1.1" else 31])
    for step, tag in STEPS.items():
        target = proof["targets"][str(step)]
        require([k for k, r in city.items() if tag in r[4]] == [step]
                and city[step][1] == 10050062 and city[step][4] == [tag], "历史会面目标不唯一")
        require(props[tag] == [target["prop"]] and fields[step] == target["objective"]
                and digest(text[quests[step][2]]) == target["description"]
                and digest(text[quests[step][3]]) == target["target"], "会面任务说明、道具或时段字段变化")
    require(not city[4025208][1] and not city[4025208][4] and fields[4025208] == [1, "", 1, []]
            and text[quests[4025208][3]] == text[quests[10050020][3]]
            and text[quests[4025208][2]] == text[quests[10050020][2]] + "。", "同名任务归属变化")
    for key, (tip, enabled, position, source) in TIPS.items():
        require(transitions[key] == [2, tip, enabled, position] and tips[tip] == [4, source]
                and text.get(source), "历史会面转场登记变化")
    require(text[PARALLEL] == text[TIPS[10322][-1]], "会面加载页同文关系变化")
    proofs = proof["groups"]
    result = {}
    for prefix, (_, media, _) in SCENES.items():
        proof = proofs[prefix]
        paths = [s["asset"] for s in proof["scripts"]]
        require(text.get(proof["actor"]) == "安比" and all(
            perf[n] == [3, path, path] for n, path in zip(media, paths, strict=True)
        ), "安比的伙伴对话登记变化")
        originals = [[k, text[k]] for k in keys_for(prefix)]
        for n in media:
            result[n] = dict(words=digest(originals), registration=digest(perf[n]))
            if originals[0][0] == GREETING:
                result[n].update(opening=text[GREETING], rest=digest(originals[1:]))
    return result


def compare_visit(chats, snapshots, visit, quests):
    by_step = {s["step"]: s for s in visit["steps"]}
    openings = defaultdict(list)
    for step, tag in STEPS.items():
        target = chats["targets"][str(step)]
        require(digest(quests[step]["description"]) == target["description"]
                and digest(quests[step]["target"]) == target["target"]
                and all(s["actors"][tag] == [100172041, target["position"], target["pose"], []]
                        and s["poses"][target["pose"]] == target["parameters"] for s in snapshots.values()),
                "会面任务文字、初始姿态或默认交互不符")
    for scene in chats["scenes"]:
        target = by_step[scene["step"]]
        require(target["tag"] == scene["object"] and target["position"] == scene["position"],
                "伙伴对话与历史站位不一致")
        words = {r["source_key"]: r["text"] for r in scene["lines"]}
        prefix = next(k for k, (_, ids, _) in SCENES.items() if list(ids) == scene["media"])
        words.update({t["source_key"]: t["text"] for t in chats["tips"] if t["source_key"] in keys_for(prefix)})
        pairs = sorted(words.items())
        for script in scene["scripts"]:
            matches = []
            for version, sample in snapshots.items():
                ref = sample["visit_chats"][script["perform"]]
                require(ref["registration"] == digest([3, script["asset"], script["asset"]]),
                        "伙伴对话与历史脚本登记不符")
                if pairs[0][0] == GREETING:
                    require(digest(pairs[1:]) == ref["rest"]
                            and digest([(GREETING, ref["opening"]), *pairs[1:]]) == ref["words"],
                            "安比开场以外的原文有变化")
                    openings[ref["opening"]].append(version)
                if digest(pairs) == ref["words"]:
                    matches.append(version)
            require(matches == (["2.5"] if GREETING in words else list(snapshots)), "会面文字版本不符")
            script["matching_registration_and_text"] = matches
    require(len(openings) == 2, "安比会面的问候版本变化")
    chats["openings"] = [dict(text=text, versions=versions) for text, versions in openings.items()]
    chats["matching_registration"] = list(snapshots)
    visit["chats"] = chats


def trial_state(quests, rules):
    if TRIAL[0] not in quests:
        require(not set(TRIAL).intersection(quests), "独立晋升任务不完整")
        return {}
    steps = _path(quests, TRIAL, rules)
    require(quests[13990021][1] == 4 and steps[0]["completion"] == "1060619933"
            and rules[1060619933] == [3061, "LetterGroupID:90203|Status:2", 1, 2]
            and steps[1]["completion"] == "1060149905" and steps[2]["completion"] == "1060149902"
            and state_reads(steps[1]["completion"], rules) == [[1060149905, 19900102, 0]]
            and state_reads(steps[2]["completion"], rules) == [[1060149902, 19900102, 2]]
            and not steps[1]["activation"] and not steps[2]["activation"], "绳之道Ⅱ的独立任务状态检查变化")
    return dict(parent=13990021, steps=steps)


def time_controls(records, get, text):
    rows = records(get("TimeSectionInfo"), [1, 2, 4])
    by_section = defaultdict(dict)
    for period, section, label in rows.values():
        require(label == f"TimePeriod{period:02d}" and period not in by_section[section], "时段标签重复或不符")
        by_section[section][period] = text[label]
    expected = {1: "上午", 2: "下午", 3: "夜晚", 4: "凌晨"}
    require(by_section and all(labels == expected for labels in by_section.values()), "时段与场景名称不一致")
    return {n: dict(label=label, sections=len(by_section)) for n, label in expected.items()}


def script_rows(records, get, version, wanted):
    # From 2.6 the column before the text key is absent. Config IDs are
    # unique across the entire table, not just within one conversation.
    late = tuple(map(int, version.split("."))) >= (2, 6)
    fields = [i - 1 if late and i >= 6 else i for i in _SCRIPT]
    raw = records(get("MessageConfig"), [0, *fields], primary=1)
    groups = defaultdict(list)
    for key, (group, *row) in raw.items():
        if group in wanted:
            require(key == row[0] and row[1] == row[2], "消息的编号或发送人不符")
            groups[group].append(row)
    return groups


def outpost_history(records, get, version, quests, rules, text):
    """Check the two letters, the two separate visits and the older desk-state readers."""
    release = tuple(map(int, version.split(".")))
    old, late = release < (2, 5), release >= (2, 6)
    groups = group_rows(records, get, version)
    scripts = script_rows(records, get, version, OUTPOST)
    names = records(get("MessageNPC"), [2])
    for group, (sender, name, signature, words) in OUTPOST.items():
        script = scripts[group]
        require(groups[group] == [sender, 0, [], [], *([] if late else [""])]
                and thread_digest(script) == signature and {r[1] for r in script if r[1]} == {sender},
                f"哨站私信入口、署名或跳转变化 {version}/{group}")
        if text:
            keys = sorted({k for row in script for k in row[8:] if k})
            require(digest([[k, text[k]] for k in keys]) == words and text[names[sender][0]] == name,
                    f"哨站私信原文变化 {version}/{group}")
    lead = [10021149, 10020244, 10020245]
    desk = [10021137, 10021138, 10021146, 10021139, 10021140, 10021141, 10021142]
    patrol = [10020191, 10020185, 10020186]
    shop = [10020187, 10020188, 10020189]
    paths = ([lead + desk, [10020190, *patrol, *shop]] if old else
             [lead, desk, list(range(225050101, 225050108)), [10020190], [10021189, *patrol], [10021190, *shop]])
    for path in paths:
        _path(quests, path, rules)
    require(quests[10020190][6] == "1040140185" and rules[1040140185] == [3014, "ID:100302000|State:3", 1, 2]
            and quests[10020191][7] == ("1130100015" if old else "30070001")
            and rules[1130100015] == [3080, "GroupID:71", 1, 2], "区域巡防前置或引导变化")
    # Slot 12 is distinct from the achievement condition in slot 5. The
    # later layouts omit it, which must not be read as a cleared condition.
    state = None
    if not late:
        expression = "1080140004" if old else "1040141005|1040140215"
        selected = [*range(2004023, 2004029), 2004030]
        if release >= (1, 4):
            selected.append(2004034)
        if not old:
            selected.append(2004053)
        awards = records(get("Achievement"), [2, 5, 12])
        require(sorted(k for k, row in awards.items() if row[2] == expression) == selected
                and all(awards[k][1] != expression and (not text or "式舆防卫战" in text[awards[k][0]])
                        for k in selected), "式舆成就关联条件变化")
        terms = [1080140004] if old else [1040141005, 1040140215]
        targets = [10021140] if old else [225050104, 10021139]
        require(all(rules[n] == [3014, f"ID:{k}|State:3", 1, 2] for n, k in zip(terms, targets, strict=True)),
                "式舆成就检查的进度变化")
        state = dict(achievements=selected, expression=expression, completed=targets)
    return dict(linked_before=old, patrol_first=10020190 if old else 10021189,
                access_fields=not late, secondary_condition=state)


def isolated_letters(records, get, version, quests, rules, city, text):
    """Verify objectives dropped by the parent filter, including the contrary fourth-chapter checklist."""
    release = tuple(map(int, version.split(".")))
    groups = group_rows(records, get, version)
    scripts = script_rows(records, get, version, SCRIPTS)
    names = records(get("MessageNPC"), [2])
    latest = release >= (2, 6)
    expected = {99007} if version == "1.1" else set(SCRIPTS)
    require(scripts.keys() == expected == groups.keys() & SCRIPTS.keys(), "旧版独立消息组不全")
    for group, script in scripts.items():
        contact, sender, name, signature, words = SCRIPTS[group]
        condition = "1040140427" if group == 1040003 else ""
        require(groups[group] == [contact, 0, [], [], *([] if latest else [condition])]
                and thread_digest(script) == signature and {r[1] for r in script if r[1]} == {sender},
                f"旧版私信入口、发言人或分支变化 {version}/{group}")
        if text:
            keys = sorted({k for row in script for k in row[8:] if k})
            require(digest([[k, text[k]] for k in keys]) == words and text[names[sender][0]] == name
                    and text[names[contact][0]] == ("「牧羊人」" if group == 99007 else name),
                    f"私信正文或署名不一致 {version}/{group}")
    for k, rule in ISOLATED.items():
        if k in (4040142, 4040143) and version == "1.1":
            require(k not in quests and k not in city.tasks, "过早出现第四章目标")
            continue
        entry = city.tasks[k]
        label = f"MainCityQuestDescText_{k}" if k in (10020174, 10020175) else f"QuestTarget_{k}"
        require(quests[k] == [f"QuestName_{k}", 5, f"QuestDesc_{k}", f"QuestTarget_{k}",
                              [], [], "", str(rule[0]) if rule else ""]
                and entry == [1, label, 2 if k in (10020174, 10020175) else 1, 0,
                              [1228010102] if k == 10020175 else [], [1002] if k == 10020175 else []]
                and (not rule or rules[rule[0]] == [*rule[1:], 1, 2]), f"无父任务目标或完成条件变化 {version}/{k}")
    require(city.objects[1002][1] == "Workshop_NPCPos_Hollow", "空洞深潜系统对象变化")
    result = dict(groups=sorted(scripts), access_fields=not latest)
    if not latest:
        require(city.sections[10020174][2] == "1228010102", "牧羊人私信关联值变化")
        dungeons = records(get("AbyssDungeon"), [13 if release <= (1, 2) else 11])
        owners = sorted(k for k, (raw,) in dungeons.items() if "3601:1228010102" in raw.split("|"))
        require({122810101, 122810102} <= set(owners), "外围和前线不再共用该值")
        result["dungeons"] = owners
    if 1040003 in scripts:
        path = list(range(4042001, 4042008))
        require(all(city.tasks[k][3] == 40420 and quests[k][4:6] == [path[max(0, i-1):i], path[i+1:i+2]]
                    for i, k in enumerate(path)) and city.tasks[path[-1]][5] == [1017]
                and quests[path[0]][6] == "1040140391" and rules[1040140391] == [3014, "ID:40401|State:3", 1, 2]
                and quests[4045001][4:] == [[], [], "1040140424", ""]
                and city.tasks[4045001][3] == 40450 and city.tasks[1301010020][3] == 0,
                "《意外的新顾客》路线、任务入口或回店目标变化")
        column = 1 if release <= (1, 2) else 20 if not latest else 11 if release < (3, 0) else 10
        checklist, = records(get("SpecialQuest"), [column])[40401]
        pos = checklist.index(4040141)
        require(checklist[pos:pos+4] == [4040141, 4040142, 4040143, 4040130]
                and quests[4040141][5] == [4040130] and quests[4040130][4] == [4040141]
                and quests[1301010020][4:] == [[], [], "1040140424", "1040890103"]
                and rules[1040140424] == [3014, "ID:40420|State:3", 1, 2]
                and rules[1040890103] == [3089, "", 4, 2]
                and rules[1040140427] == [3014, "ID:1301010020|State:3", 1, 2], "第四章任务指针或私信入口变化")
    if text:
        require(text[quests[122810101][0]] == "资质考核·外围" and text[quests[122810102][0]] == "资质考核·前线"
                and "「牧羊人」" in text[quests[10020174][3]] and "零号空洞" in text[quests[10020175][3]],
                "旧版考核与私信目标文字变化")
        if 1040003 in scripts:
            require(text[quests[4040142][3]] == text[quests[4040143][3]] == "查看凯撒发来的信息"
                    and text[quests[40420][0]] == "悠然插曲·意外的新顾客", "新顾客或同名目标变化")
    return result


def message_scripts(records, get, text, version):
    npc = records(get("MessageNPC"), [2])
    partner = records(get("PartnerConfig"), [1, 3, 4] if version == "1.1" else [1, 2, 3])
    require(partner[101011] == [1011, "Partner_Name_1011", 100172041] and text[partner[101011][1]] == "安比·德玛拉"
            and text[npc[10001][0]] == "安比" and text["MemoryName_10001"] == text["Title_10040001"],
            "安比的代理人、联系人或回忆名称不符")
    groups = script_rows(records, get, version, GROUPS)
    result = {}
    for group in GROUPS:
        script = groups[group]
        keys = sorted({key for r in script for key in r[8:] if key})
        names = {n: npc[n][0] for n in sorted({r[1] for r in script if r[1]})}
        require(keys and all(text.get(k) for k in keys), "私信原文键不全")
        # A non-speaking terminal was removed after 2.4. Keep the complete
        # source signature as well as the signature of its visible prefix.
        terminal = []
        if group == 90201 and script[-1][0] == 9020128:
            require(script[-1][1:5] == [0, 0, 10, 3] and not any(script[-1][5:]), "晋升私信末尾出现新操作")
            terminal = [script[-1]]
        item = dict(rows=len(script), script_sha256=thread_digest(script), keys=len(keys),
                    words=digest([[k, text[k]] for k in keys]),
                    speakers=[[n, k, text.get(k)] for n, k in names.items()])
        if terminal:
            item.update(tail=terminal[0][0], prefix_sha256=thread_digest(script[:-1]))
        if group == 90201:
            item["observations"] = [k for k in keys if "空洞观测数据" in text[k]]
        result[group] = item
    return result
