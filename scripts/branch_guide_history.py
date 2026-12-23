"""Trace actual guide requirements across the complete historical quest tables."""

from __future__ import annotations

import json
import re

from scripts.branch_history import DATA, condition_ids, digest
from zzz_story.playback.city_route import require
from zzz_story.sources.season_guides import GROUPS


def reviewed_guides():
    return json.loads((DATA / "guides.json").read_bytes())


def _required(quests, rules):
    """An identical condition on two pages says nothing about which group was checked."""
    required = {}
    for step, quest in quests.items():
        for field, expression in zip(("activation", "completion"), quest[6:8], strict=True):
            for n in condition_ids(expression):
                # Unresolved condition IDs are reported by collect_readers, never assumed to be guides.
                term = rules.get(n)
                if term is None or term[0] != 3080:
                    continue
                match = re.fullmatch(r"GroupID:([1-9]\d*)", term[1])
                require(match, f"引导条件缺少完整的组号 {n}")
                group = int(match[1])
                if group not in GROUPS:
                    continue
                require(term[2:] == [1, 2] and field == "completion" and expression == str(n) and quest[1] == 5,
                        f"引导不是唯一的完成条件 {step}/{group}")
                required.setdefault(group, []).append([step, n])
    return required


def _path(quests, start, stop):
    """Stop on a fork, a merge or a cycle, including edges outside the 167 steps."""
    steps = [start]
    seen = {start}
    while steps[-1] != stop:
        key = steps[-1]
        following = quests[key][5]
        if len(following) != 1:
            return []
        successor, = following
        if successor in seen or quests[successor][4] != [key] or quests[successor][1] != 5:
            return []
        steps.append(successor)
        seen.add(successor)
    return steps


def _links(entry, quests):
    """Relate state reads to a later completion test, without inventing a UI playback edge."""
    openings, paths = [], []
    for condition, kind, args, value, mode in entry.get("conditions", ()):
        if kind != 3014:
            continue
        match = re.fullmatch(r"ID:([1-9]\d*)\|State:3", args)
        require(match and (value, mode) == (1, 2), "引导开放条件不再检查已完成状态")
        step = int(match[1])
        require(step in quests and quests[step][1] in (3, 5), f"缺少引导开放条件引用的任务 {step}")
        openings.append([condition, step, quests[step][1]])
    for step, _ in entry["required"]:
        previous, following = quests[step][4:6]
        require(len(previous) == 1 and quests[previous[0]][5] == [step] and len(following) <= 1
                and all(quests[k][4] == [step] for k in following), f"引导完成任务不再是连续步骤 {step}")
        path = [previous[0], step]
        # Require the sole gate itself to read this city's task. A shared
        # condition on a separate training quest never becomes a city state.
        if len(openings) == 1 and entry["expression"] == str(openings[0][0]) and openings[0][2] == 5:
            path = _path(quests, openings[0][1], step)
            require(len(path) >= 2, f"引导入口与完成任务之间存在分支或断点 {step}")
        paths.append(dict(step=step, steps=path, following=following))
    return dict(openings=openings, paths=paths)


def guide_history(records, get, version, quests, rules, guides):
    """Inspect fields of each sample directly, even if its city path matches another sample."""
    v = tuple(map(int, version.split(".")))
    late = v >= (2, 6)
    page = 2 if late else 5 if v <= (1, 2) else 3
    slots = [page, page + 3, page + 4] + ([] if late else [2])
    rows = records(get("NewbieGroup"), slots)
    required = _required(quests, rules)
    result = {}
    for n in GROUPS:
        if n not in rows:
            require(n not in required, f"任务引用的引导没有登记 {version}/{n}")
            continue
        name, first, second, *rest = rows[n]
        ids = [i for i in (first, second) if i]
        require(name and all(type(i) is int and i >= 0 for i in (first, second))
                and [n, *ids] == [s["id"] for s in guides["groups"][str(n)]["scripts"]],
                f"历史引导的关联配置变化 {version}/{n}")
        entry = dict(page=name, alternatives=ids, required=sorted(required.get(n, ())))
        if not late:
            expr, = rest
            entry.update(expression=expr, conditions=[[key, *rules[key]] for key in condition_ids(expr)])
        entry.update(_links(entry, quests))
        result[n] = entry
    return result


def guide_words(records, get, text, history, guides):
    """Use the tip's explicit localization key. Several IDs have different zero padding."""
    tips = records(get("TipsConfig"), [1, 2])
    differences = {}
    for n in history:
        for path in guides["groups"][str(n)]["scripts"]:
            for tip, _, action in path["nodes"]:
                if tip:
                    key, icon = guides["tips"][str(tip)]
                    if tip in tips:
                        require(tips[tip] == [key, icon], f"提示键或显示组有变化 {n}/{tip}")
                        require(text.get(key), f"历史界面提示缺少原文 {key}")
                        if digest(text[key]) != guides["words"][key]:
                            differences[key] = digest(text[key])
                    else:
                        differences[key] = None
                if action in guides["words"] and digest(text.get(action)) != guides["words"][action]:
                    differences[action] = digest(text[action]) if text.get(action) else None
    return dict(sorted(differences.items()))


def guide_nodes(payload, history, guides):
    """Compare script operands directly, even for samples with identical quest tables."""
    entries = payload["NewbieGroup"]
    scripts = {g["GroupId"]: g for g in entries}
    require(len(scripts) == len(entries), "历史引导脚本编号重复")
    same, changed, retained, garage = [], {}, [], {}
    for group, row in guides["groups"].items():
        registration = history.get(int(group))
        for base in row["scripts"]:
            key = base["id"]
            if key not in scripts:
                require(registration is None, f"已登记引导缺少历史脚本 {key}")
                continue
            script = scripts[key]
            require(script["ManualStart"] is False and script["Group_ForceEnd"] is base["force_end"]
                    and script["Newbie"], f"历史引导开始或强制结束标记变化 {key}")
            nodes = []
            for step in script["Newbie"]:
                tip, end, action = step["FairyId"], step["IsEnd"], step["TagFairyNextKey"]
                require(type(tip) is int and tip >= 0 and type(end) is bool and isinstance(action, str)
                        and step.get("ConditionMatch", 0) == 0, f"历史引导节点或条件变化 {key}")
                # Keep blank positions, repeated operands and nodes after every IsEnd.
                nodes.append([tip, end, action])
            if not registration:
                retained.append(key)
            if nodes == base["nodes"]:
                same.append(key)
            else:
                changed[key] = nodes
            if group == "8":
                garage[key] = [[[h["ExtraPrefab"], h["HighLightPath"]] for h in step.get("HighLights", [])]
                               for step in script["Newbie"]]
    return dict(same=same, changed=changed, retained=retained, garage=garage)


def historical_tips(records, get, text, layouts, guides):
    """Bind historical-only tips by TipsConfig, never by formatting their IDs."""
    tips = records(get("TipsConfig"), [1, 2])
    extra, words = {}, {}
    for key, nodes in layouts["changed"].items():
        if key in layouts["retained"]:
            continue
        for tip, _, action in nodes:
            if tip and str(tip) not in guides["tips"]:
                require(tip in tips and text.get(tips[tip][0]), f"历史引导缺少提示原文 {key}/{tip}")
                name, icon = tips[tip]
                extra[tip] = [name, icon]
                words[name] = digest(text[name])
            if action.startswith("NewBie_SubTips_") and action not in guides["words"]:
                require(text.get(action), f"历史引导缺少操作原文 {key}/{action}")
                words[action] = digest(text[action])
    return dict(tips=extra, words=words)
