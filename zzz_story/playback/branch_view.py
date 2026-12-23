"""Render what a player can infer from quest gates and independent level checkpoints."""

from __future__ import annotations

from collections import defaultdict
from html import escape

from ..clean import catalog_text, clean_text
from .branch_access import (
    branch_access,
    object_progress,
    parallel_differences,
    parallel_progress,
    shared_mission_checks,
)
from .branch_levels import level_routes
from .branch_outpost import outpost_text
from .branch_progress import _single, _state, branch_checks, time_checks
from .city_goals import adjacent_goals, matches_objective

_LABELS = {
    "Achievement": "成就", "HollowFairyConfig": "Fairy 提示", "LockTipConfig": "解锁提示",
    "NewAccessArrayConfig": "功能入口", "PopupWindowConfig": "弹窗", "TeleportConfig": "传送点",
}


def _text(field, side):
    return escape(clean_text(field["text"], side).text.strip())


def _name(view, key):
    return view.quests.get(key, {}).get("name") or view.title(key)


def _alternative(view, entry):
    peers = entry.get("alternatives", ())
    if len(peers) != 1 or peers[0] not in view.quests or peers[0] not in view.index.steps:
        return ""
    parent = view.index.steps[peers[0]].get("parent_name")
    if not parent:
        return ""
    return f"《{parent}》的“{view.title(peers[0])}”"


def _parallel(view, task):
    if diff := task.get("parallel_difference"):
        name = _name(view, diff["peer_parent"])
        dest = view.title(diff["steps"][1])
        if diff["relation"] == "intervening_steps":
            yield (
                f"《{name}》在这一步之后直接接到“{dest}”。本线在相应的两个步骤之间另列了"
                f" {len(diff['between'])} 步，不能确定这些内容是否都会播放。"
            )
        else:
            previous = "、".join(f"“{view.title(k)}”" for k in diff["destination_previous"] if k in view.quests)
            suffix = f"它的直接前置是{previous}。" if previous else ""
            yield f"《{name}》的对应步骤接到“{dest}”。本线在此结束，“{dest}”另属一段任务。{suffix}"
    for comparison in task.get("parallel_missions", ()):
        name = view.index.steps[comparison["peer"]]["parent_name"]
        mission = _name(view, comparison["mission"])
        note = "只是可选条件之一" if comparison["rule"]["logic"] == "any" else "是完成条件"
        yield f"《{name}》也列有《{mission}》。在那条路线中，完成这项委托{note}。"
    progress = task.get("parallel_progress")
    if not progress:
        return
    steps = " → ".join(view.title(k) for k in progress["steps"])
    parent = view.index.steps[progress["peers"][0]]["parent_name"]
    yield f"**本线与《{parent}》共用的任务次序**　{steps}"
    if progress["kind"] == "popup_progress":
        first, second = (_text(t, view.side) for t in progress["titles"])
        yield f"“{first}”检查前一步是否完成，“{second}”检查后一步。每组提示都接受两条路线中的任一条进度。"
    else:
        yield "两次交谈之间，作战桌有自己单独的完成条件。第一次交谈的进度已经用于功能入口，不能据此认定第二次交谈已结束。"


def _unassigned(view, key, event):
    row = view.quests.get(key, {})
    return (key in event.get("unassigned", ()) and key not in view.index.steps
            and row.get("kind") == 5 and row.get("id") == key and row.get("previous") == row.get("next") == []
            and row.get("target_key") == f"QuestTarget_{key}" and row.get("target")
            and row.get("description_key") == f"QuestDesc_{key}" and row.get("description"))


def _description(view, key):
    raw = view.quests[key]["description"]
    return "> " + escape(clean_text(raw, view.side).text if view.side else catalog_text(raw)).strip().replace("\n", "\n> ")


def _time_notes(view, checks):
    pairs = defaultdict(int)
    for read in checks:
        item, step = read["event"], read["step"]
        if len(item["checks"]) != 2:
            continue
        states = [_state(_single(c, "rule")) for c in item["checks"]]
        if (not all(s and s["kind"] == 3014 and s["state"] in (1, 3) for s in states)
                or states[0]["step"] == states[1]["step"]):
            continue
        a, b = states
        peer = b if a["step"] == step else a
        k = peer["step"]
        if k in view.index.steps:
            if not matches_objective(view.index, view.quests, k, legacy=True) or not view.quests[k].get("target"):
                continue
        elif not _unassigned(view, k, item):
            continue
        pairs[step, k, peer["state"], read["state"]] += 1
    for (step, k, state, own), count in pairs.items():
        status = {1: "进行中", 3: "已完成"}
        scope = view.index.steps.get(k, {}).get("parent_name")
        # Chapter-spanning checks and completed/completed pairs are common.
        # Only bring a matching standalone objective into the story context.
        if ({state, own} == {1, 3} and (not scope or step not in view.index.steps)
                and view.quests[step].get("name") and view.quests[step]["name"] == view.quests[k].get("name")):
            if scope:
                path = adjacent_goals(view.index, view.quests, k, legacy=True)
                if len(path) > 1:
                    yield "**相关主线目标**　" + " → ".join(view.resume_label(s) for s in path)
            else:
                yield f"**相关目标 · {view.resume_label(k)}**"
                yield _description(view, k)
            yield (f"时间事件分别检查“{view.title(step)}”{status[own]}和“{view.title(k)}”{status[state]}。"
                   "两者之间没有直接的任务连接。")
        elif view.detail:
            label = f"《{scope}》" if scope else "未标明父任务的目标"
            yield f"{count} 条时间事件另查{label}“{view.resume_label(k)}”{status[state]}，本步检查为{status[own]}。"


def unassigned_page(view, key):
    checks = time_checks(view.index, {key}).get(key)
    if not checks or not all(_unassigned(view, key, r["event"]) for r in checks):
        return ""
    lines = [f"# {view.resume_label(key)}", _description(view, key), "这项目标没有标明父任务。"]
    lines.extend(_time_notes(view, checks))
    if view.detail:
        lines.extend(branch_details({"time_checks": checks}))
    return "\n\n".join(lines)


def branch_notes(view, task):
    yield from _time_notes(view, task.get("time_checks", ()))
    yield from _parallel(view, task)
    for item in task.get("default_objects", ()):
        name = escape(item["name"])
        if name and (key := item.get("next_target")):
            optional = item["checks"][0]["rule"]["logic"] == "any"
            rule = "把完成本步列为条件之一，满足其中一项即可" if optional else "检查本步是否完成"
            yield f"下一步“{view.title(key)}”的目标是「{name}」。它的配置{rule}。"
        if track := item.get("related_track"):
            title = view.index.steps[track[0]]["parent_name"]
            steps = " → ".join(view.title(k) for k in track)
            yield f"**独立任务《{title}》**　{steps}"
            reads = "，其中引用了本步进度" if item["reads"] else ""
            yield f"「{name}」与首个目标共用一组条件{reads}。另有一项检查《{title}》是否完成。实际触发时间待确认。"
    for ref in task.get("menu_references", ()):
        title = _text(ref["title"], view.side)
        if ref["source"] == "WorldLevel":
            yield f"“{title}”的等级配置列有这一步。该引用没有给出私信的触发时间。"
        elif ref["mission"] in view.quests:
            mission = _name(view, ref["mission"])
            yield f"代理人秘闻《{title}》的入口同时列出本步和委托《{mission}》。两者的播放先后待核实。"
    fairy = defaultdict(list)
    popups = defaultdict(list)
    for item in task.get("access_checks", ()):
        source = item["source"]
        if source == "HollowFairyConfig":
            fairy[item["group"], item["rule"]["expression"]].append(item)
        if source == "PopupWindowConfig":
            popups[item["group"], item["rule"]["expression"]].append(item)
        if source == "Achievement" and (other := _alternative(view, item)):
            yield f"完成本步或{other}，均满足成就“{_text(item['title'], view.side)}”的条件。"
        if source == "LockTipConfig":
            raw = _text(item["body"], view.side).lstrip("· ")
            if other := _alternative(view, item):
                yield f"解锁提示写着“{raw}”。完成本步或{other}均满足这条条件。"
            else:
                yield f"相关解锁提示写着“{raw}”。这条提示还包含其他条件。"
    for prompts in fairy.values():
        positions = [r["position"] for r in prompts]
        if sorted(positions) != list(range(1, len(prompts) + 1)):
            continue
        when = "本步进行期间" if all(p["state"] == 1 and p["rule"]["logic"] == "single" for p in prompts) else "本步相关"
        lines = ["> " + _text(p["body"], view.side) for p in sorted(prompts, key=lambda r: r["position"])]
        yield f"**Fairy 的界面提示**　{when}，按组内位置列出。\n\n" + "\n>\n".join(lines)
    for prompts in popups.values():
        title = _text(prompts[0]["title"], view.side)
        texts = list(dict.fromkeys(_text(p["body"], view.side) for p in prompts))
        lines = ["> " + t.replace("\n", "\n> ") for t in texts]
        yield f"<details><summary>界面提示 · {title}</summary>\n\n" + "\n\n".join(lines) + "\n\n</details>"


def branch_details(task):
    grouped = defaultdict(list)
    for read in task.get("time_checks", ()):
        event = read["event"]
        refs = "，".join(f"第 {c['slot']} 栏 `{c['rule']['expression']}`" for c in event["checks"])
        pools = "、".join(f"`{p['pool']}`（组 `{p['group']}`，第 {p['slot']} 栏）" for p in event["pools"])
        suffix = f"。所在列表 {pools}" if pools else "。未见对应的时间随机事件列表"
        if a := event.get("achievement"):
            suffix += f"。成就 `{a['id']}` 的两组条件相同，交互 `{a['action']}`"
            yield f"**独立交互 · {escape(a['title'])}**　{escape(a['body'])}不能据此定位本步对白。"
        grouped[refs + suffix].append(event["id"])
    for note, ids in grouped.items():
        yield f"时间事件 `{'、'.join(map(str, ids))}`　{note}。"
    for obj in task.get("default_objects", ()):
        name = escape(obj["name"]) or "未命名对象"
        refs = "，".join("第 " + "、".join(map(str, c["slots"])) + f" 栏 `{c['rule']['expression']}`" for c in obj["checks"])
        yield f"默认对象「{name}」`{obj['tag']}`　{refs}。"
        for opt in obj["actions"]:
            yield f"默认交互 `{opt['id']}` 的文字为“{escape(opt['name'])}”。按钮文字可复用，不能确定对白。"
        for p in obj["parameters"]:
            if p["kind"] == 3007:
                yield f"等级条件 `{p['id']}` 的值为 {p['value']}。"
            else:
                yield f"条件 `{p['id']}` 的类型为 `{p['kind']}`，参数为 `{p['arguments']}`。"
        if track := obj.get("related_track"):
            yield "独立任务的目标顺序　`" + " → ".join(map(str, track)) + "`。"
    grouped = defaultdict(list)
    for item in task.get("access_checks", ()):
        rule = item["rule"]
        grouped[item["source"], rule["expression"], rule["logic"]].append(item["reader"])
    for (source, expr, logic), keys in grouped.items():
        note = {"single": "单项", "all": "全部满足", "any": "任一满足", "mixed": "混合条件，未推断优先级"}[logic]
        yield f"{_LABELS[source]} `{'、'.join(map(str, keys))}` 引用本步，{note} `{expr}`。"
    for ref in task.get("menu_references", ()):
        yield f"配置 `{ref['source']} {ref['reader']}` 引用本步，字段 `{ref['field']}`。"
    if (track := task.get("parallel_progress")) and track["kind"] == "return_to_actor":
        term = track["completion"]
        yield f"两条路线的中间步骤均检查 `{term['id']}`，原始参数为 `{term['arguments']}`。"
    for obj in task.get("objects", ()):
        for option in obj.get("interactions", ()):
            if option["id"] in obj.get("shared_labels", ()):
                yield (
                    f"交互 `{option['id']}` 的默认文字“{escape(option['name'])}”被不同对象共用。"
                    "目标名称采用任务原文和对象配置。"
                )


def level_text(view, level):
    name = _name(view, level["mission"])
    values = " → ".join(str(e["value"]) for e in level["path"])
    title = f"《{name}》的关卡检查点　{values}"
    lines = [f"<details><summary>{escape(title)}</summary>", ""]
    if level.get("optional_completion"):
        lines.extend([f"完成《{name}》是满足目标的途径之一。下列顺序只适用于进入该关卡后的路线。", ""])
    elif not level["completion"]:
        lines.extend(["任务配置列出这项委托。以下只说明进入该关卡之后的区域变化。", ""])
    var = level["variable"]["name"]
    for point in level["path"]:
        source, value = point["previous_area"], point["value"]
        activation = point["activation"]
        via = (
            f"区域 `{source}` 的节点 `{activation['write']}` 写入 `{var}={value}`"
            if source else f"关卡初始值 `{var}={value}`"
        )
        lines.append(
            f"- {via}，节点 `{activation['path'][-1]}` 激活检查点。"
            f"主图从节点 `{point['checkpoint']}` 进入区域 `{point['area']}`。"
        )
    if separate := level["separate"]:
        lines.extend(["", "另有区域 `" + "、".join(map(str, separate)) + "`，未接入这条路径。"])
    return [*lines, "", "区域变化只说明关卡内部顺序。是否触发交互对白另行标注。", "", "</details>", ""]


def _season_task(index, quests, key, parent):
    keys = {k for k, step in index.steps.items() if step.get("parent") == parent}
    checks = branch_checks(index, quests, keys)
    branch_access(index, keys, checks)
    task = checks[key]
    for name, fn in (("parallel_difference", parallel_differences), ("parallel_progress", parallel_progress)):
        for k, data in fn(index, checks):
            if k == key:
                task[name] = data
    task["parallel_missions"] = list(shared_mission_checks(index, key, task.get("parallel_tasks", ())))
    return task


def family_note(order, side):
    role = order["roles"][side]["name"]
    return (f"先听{order['guest']}和{role}交谈，再向{role}打听她。"
            "第一次选择会听到不同的回答，第二次选择共用结尾。"
            "两段按任务目标排列，具体触发时机待核实。")


def promotion_dialogue(view, order, *, step=None):
    """Leave the commission between the last pre-trial reply and the reward conversation."""
    _, chat, account, trial, reward, disc = order["steps"]
    role = order["roles"][view.side]
    home, rules, ready, prize = order["media"]
    out = []
    if step is None:
        out.extend(["*以下按第一章幕间的任务目标和对白内容排列，具体触发时机待核实。*", "",
                    "**绳网等级达到 20 级**", ""])
    for key, token, title in (
        (chat, home, "准备回家商量"),
        (chat, rules, f"和{role['name']}聊起曾经的「传奇绳匠」账号"),
        (account, None, view.title(account)),
        (trial, ready, "确认规则后，准备参加考核"),
        (trial, None, f"完成《{view.quests[order['mission']['step']]['name']}》的正式绳匠晋升试炼"),
        (reward, prize, "晋升后的奖励"),
        (disc, None, view.title(disc)),
    ):
        if step and (step != key or not token):
            continue
        if view.detail:
            title += f"　`{key}`" + (f" · `{token}`" if token else "")
        if token:
            out.extend(view.dialogue(token, label=title))
        else:
            out.extend([f"**{title}**", ""])
            if key == account and "tips" in order["guides"][0]:
                out.extend(["*在「个人信息」里切换到「绳匠档案」，查看晋升条件和权益。*", ""])
            if key == disc and "tips" in order["guides"][1]:
                out.extend(["*检视代理人的音擎装备，找到空置的驱动盘插槽，再确认装配效果。*", ""])
    return out


def conversation_text(view, order):
    """Render one local sequence, retaining the dialogue's actual choice indentation."""
    if view.side is None or view.lines is None:
        return []
    if "visit" in order:
        return outpost_text(view, order)
    if "mission" in order:
        return promotion_dialogue(view, order)
    out = [f"*{family_note(order, view.side)}*", ""]
    for pos, (key, token) in enumerate(zip(order["steps"], order["media"], strict=True)):
        title = view.title(key)
        if view.detail:
            actor = order["roles"][view.side]["tags"][pos]
            title += f"　`{key}` · `{token}` · 对象 `{actor}` · `{order['positions'][pos]}`"
        out.extend(view.dialogue(token, label=title))
    return out


def preview_progress(view, key):
    """Use the same evidence for a quest query without constructing the entire reading."""
    index = view.index
    parents = index.diagnostics.get("season_one", {}).get("entries", ())
    if not parents:
        return []
    parent = index.steps[key].get("parent")
    objects = object_progress(index, view.quests, {key}).get(key, ())
    if parent in parents:
        task = _season_task(index, view.quests, key, parent)
    else:
        objects = [o for o in objects if o.get("related_track") or o.get("next_target")]
        if not objects:
            return []
        task = {}
    task["default_objects"] = objects
    lines = []
    for note in branch_notes(view, task):
        lines.extend([note, ""])
    if view.detail:
        for detail in branch_details(task):
            lines.extend(["- " + detail, ""])
    if parent in parents:
        for row in level_routes(index, key):
            lines.extend(level_text(view, row))
    return lines
