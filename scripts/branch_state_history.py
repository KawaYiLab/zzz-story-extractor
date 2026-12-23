"""Read versioned quest conditions, Journey pointers, and replay catalog positions."""

from __future__ import annotations

import re
from collections import defaultdict

from scripts.branch_history import condition_ids
from scripts.branch_rescue import check_archive
from zzz_story.playback.city_route import require

# Only the explicitly reviewed releases and columns in versions.json are read.
EPISODES = (1012001, 1100001, 1100002, 1100003, 1100201, 12210301, 12210302, 12210312,
            12215101, 12215102, 12215103, 12215201, 12220701, 12220702, 12220704, 12222201)
CHAPTER3_GOALS = (10020304, 10020305, 10020324, 10020325, 10020326, 10020327, 10020332)
PARENT_READERS = (10020033, 10021154, 10020204, 10020190, 4025102, 10020305, 10020399, 4030103, 4070116, 4070401)
NIGHT = (10020331, 10020333)
LICENSE = (4030103, 4030104, 4030105, 4030133, 4030125, 4030126, 4030127)
RELATED = (*NIGHT, *LICENSE, 4030129)
_STATE = re.compile(r"ID:([1-9]\d*)\|State:(\d+)")
JOURNEY_BOUNDS = (1010401, 1040101)


def condition_table(records, get, version):
    if version in ("1.1", "1.2", "1.3"):
        columns = [2, 4, 3, 1]
    elif tuple(map(int, version.split("."))) <= (2, 5):
        columns = [4, 1, 5, 6]
    else:
        columns = [2, 1, 3, 4]
    return records(get("ConditionConfig"), columns)


def state_reads(expr, rules, keys=None):
    """Return exact state tests, never drop the other terms of AND / OR."""
    result = []
    for number in condition_ids(expr):
        kind, args, value, mode = rules[number]
        if kind != 3014:
            continue
        match = _STATE.fullmatch(args)
        require(match and value == 1 and mode == 2, f"历史状态读取参数异常 {number}")
        key, state = map(int, match.groups())
        if keys is None or key in keys:
            result.append([number, key, state])
    return result


def journey_order(nodes, start, end):
    """Use literal Journey pointers. A second inbound edge outside the slice still matters."""
    track = [start]
    while track[-1] != end:
        after = nodes[track[-1]]["next"]
        require(len(after) == 1 and after[0] in nodes and after[0] not in track
                and nodes[after[0]]["previous"] == [track[-1]], "旅程后继断开、分叉、汇合或成环")
        track.append(after[0])
    return track


def _journey(records, get, version, rules, outside):
    # Starting with 2.6 this JSON source no longer exposes activation.
    # Missing fields cannot be interpreted as empty conditions.
    newer = tuple(map(int, version.split("."))) >= (2, 6)
    slots = [2, 3, 4, 5, 7, 8] if newer else [3, 4, 5, 6, 7, 9, 10]
    nodes = records(get("JourneyNode"), slots)
    jumps = records(get("JourneyQuestJump"), [1])
    before = defaultdict(list)
    for key, (after, *_) in nodes.items():
        require(isinstance(after, list) and len(set(after)) == len(after), "旅程后继重复")
        for other in after:
            before[other].append(key)
    links = {key: dict(previous=sorted(before[key]), next=row[0]) for key, row in nodes.items()}
    corridor = set(journey_order(links, *JOURNEY_BOUNDS))
    relevant = {}
    for key in sorted(nodes.keys() | jumps.keys()):
        jump = jumps.get(key, [[]])[0]
        if type(jump) is int and version in ("1.7", "2.0"):
            jump = [jump]
        require(isinstance(jump, list) and all(type(i) is int for i in jump), "旅程跳转格式变化")
        targets = outside.intersection(jump)
        if key not in nodes:
            if targets:
                relevant[key] = dict(jump=jump, node=False)
            continue
        row = nodes[key]
        if newer:
            row.insert(1, None)
        after, activation, desc, completion, title, kind, chapter = row
        checks = []
        for field, expr in (("activation", activation), ("completion", completion)):
            for number, step, state in state_reads(expr, rules, outside):
                checks.append([field, number, step, state])
        if not checks and not targets and key not in corridor:
            continue
        relevant[key] = dict(
            node=True, jump=jump, previous=links[key]["previous"], next=after,
            kind=kind, chapter=chapter, description=desc, title=title,
            activation=activation, completion=completion, checks=checks,
            gates={n: rules[n] for expr in (activation, completion) for n in condition_ids(expr)},
        )
    return relevant


def _archive(records, get, version, quests, rules):
    newer = tuple(map(int, version.split("."))) >= (2, 6)
    column = 9 if newer or version in ("1.1", "1.2") else 11
    files = records(get("ArchiveFileQuest"), [1, column])
    perform = records(get("ArchivePerform"), [3 if newer else 4])
    check_archive(files, perform, later=tuple(map(int, version.split("."))) >= (2, 5))
    result = {}
    for eid in EPISODES:
        if eid not in files:
            require(eid not in quests, "回放任务缺少目录")
            continue
        tape, positions = files[eid]
        require(positions and len(set(positions)) == len(positions), "回放目录为空或含重复位置")
        entry = dict(tape=tape, entries=[[i, perform[i][0]] for i in positions])
        if eid in quests:
            opening, completion = quests[eid][6:8]
            terms = state_reads(opening, rules)
            require(opening and opening == completion and "&" not in opening
                    and len(terms) == len(condition_ids(opening)) and all(s == 3 for _, _, s in terms),
                    f"回放解锁条件需要重新核实 {version}/{eid}")
            entry.update(expression=opening, checks=terms)
        result[eid] = entry
    return result


def _parents(quests, rules):
    result = {}
    for key in PARENT_READERS:
        if key not in quests:
            continue
        phase = "completion" if key == 4070116 else "activation"
        expr = quests[key][7 if phase == "completion" else 6]
        terms = state_reads(expr, rules)
        require(len(terms) == len(condition_ids(expr)) == 1, "跨章状态读取条件变化")
        condition, parent, state = terms[0]
        require(quests[parent][1] == 4 and state == 3, "条件并未检查父任务完成")
        result[key] = dict(phase=phase, parent=parent, condition=condition, state=state)
    return result


def _task_fields(quests, rules, keys):
    result = {}
    for key in keys:
        before, after, activation, completion = quests[key][4:]
        result[key] = dict(previous=before, next=after, activation=activation, completion=completion,
                           gates={n: rules[n] for expr in (activation, completion) for n in condition_ids(expr)})
    return result


def _related(quests, rules):
    result = _task_fields(quests, rules, RELATED)
    for chain in (NIGHT, LICENSE):
        for a, b in zip(chain, chain[1:]):
            require(result[a]["next"] == [b] and result[b]["previous"] == [a], "执照更新的相邻任务发生变化")
    return result


def collect_state(records, get, version, ref, quests, conditions, outside):
    archive = _archive(records, get, version, quests, conditions)
    parents = _parents(quests, conditions)
    slots = [3, 6, 7, 8] if tuple(map(int, version.split("."))) <= (2, 5) else [1, 2, 3, 4]
    teleports = {}
    for number, (expr, area, section, point) in records(get("TeleportConfig"), slots).items():
        if not expr or expr == "-1":
            continue
        reads = state_reads(expr, conditions, outside)
        terms = {i: conditions[i] for i in condition_ids(expr)}
        teleports[number] = dict(expression=expr, area=area, section=section, position=point, checks=reads, gates=terms)
    facts = dict(replays=archive, parents=parents, teleports=teleports, related=_related(quests, conditions))
    sources = quests[10020304][4]
    facts["chapter3"] = _task_fields(quests, conditions, [*sources, *CHAPTER3_GOALS])
    if "JourneyNode" in ref["sha256"]:
        facts["journey"] = _journey(records, get, version, conditions, outside)
    return facts


def grouped_states(samples):
    """Store each distinct projection once and keep all actual sampling dates."""
    result = defaultdict(list)
    locations = {i for state in samples.values() for i, item in state["teleports"].items() if item["checks"]}
    changes = {}
    for version, state in samples.items():
        for key, facts in state.items():
            if key == "teleports":
                for number in sorted(locations):
                    if number not in facts:
                        continue
                    variants = changes.setdefault(number, [])
                    value = facts[number]
                    if variants and variants[-1]["data"] == value:
                        variants[-1]["versions"].append(version)
                    else:
                        variants.append(dict(versions=[version], data=value))
                continue
            if result[key] and result[key][-1]["data"] == facts:
                result[key][-1]["versions"].append(version)
            else:
                result[key].append(dict(versions=[version], data=facts))
    return dict(result, teleports=changes)


def city_objects(city, tags, text):
    actors, states, options = {}, {}, {}
    for tag in sorted(tags):
        npc, point, pose, actions = city.objects[tag]
        require(type(npc) is int and type(pose) is int and isinstance(actions, list)
                and len(set(actions)) == len(actions), "历史对象的交互或姿态格式不符")
        actors[tag] = [npc, point, pose, actions]
        if pose:
            params = city.poses[pose]
            states[pose] = [params[i:i + 3] for i in (0, 3, 6) if params[i]]
        for action in actions:
            label, = city.actions[action]
            require(label and text.get(label), "交互配置的名称缺失")
            options[action] = [label, text[label].strip()]
    return dict(actors=actors, poses=states, interactions=options)
