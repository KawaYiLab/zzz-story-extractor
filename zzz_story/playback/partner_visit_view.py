"""Show an invitation, the partner's quest and a separately unlocked memory."""

from __future__ import annotations

from .visit_chats import MEETING_LOG, chat_text


def visit_alternatives(index, visit):
    """A separate OR rule may check progress on two routes to the same visit.

    Only accept completion of a specific meeting or the start of an
    immediate, reciprocally linked successor. This is not a playback edge.
    """
    matches = {}
    for key, step in index.steps.items():
        other = step.get("partner_visit")
        if not other or other != {**visit, "invitation": other["invitation"]}:
            continue
        matches[key, 3] = key
        for after in step.get("city_path", {}).get("next", ()):
            target = index.steps.get(after, {})
            if target.get("parent") == step["parent"] and target.get("city_path", {}).get("previous") == [key]:
                matches[after, 1] = key
    owners = set(matches.values())
    if len(owners) < 2:
        return []
    result = []
    for key, step in index.steps.items():
        rule = step.get("completion", {})
        terms = rule.get("terms", ())
        if rule.get("logic") != "any" or len(terms) != len(owners):
            continue
        choices = []
        for term in terms:
            target, state = term.get("quest"), term.get("state")
            meeting = matches.get((target, state))
            if (
                meeting is None
                or term.get("kind") != 3014
                or type(term.get("id")) is not int
                or term["id"] <= 0
                or term.get("arguments") != f"ID:{target}|State:{state}"
            ):
                break
            choices.append(dict(meeting=meeting, step=target, state=state, condition=term["id"]))
        if (
            {c["meeting"] for c in choices} == owners
            and len({c["condition"] for c in choices}) == len(owners)
            and rule.get("expression") == "|".join(str(c["condition"]) for c in choices)
        ):
            result.append(dict(step=key, any=choices))
    return result


def related_visit(index, quest, context):
    """Resolve one local pair, or a shared visit with identical underlying data."""
    if quest is None:
        return None
    step = index.steps.get(quest)
    if step and (not context or step.get("partner_invite") or step.get("partner_visit")):
        return None
    matches = [
        (key, v)
        for key, s in index.steps.items()
        if (v := s.get("partner_visit")) and (quest == v["parent"] if not step else quest in v["steps"])
    ]
    if not matches:
        return None
    _, first = matches[0]
    source = index.steps[first["invitation"]]["partner_invite"]
    if any(
        v != {**first, "invitation": v["invitation"]}
        or index.steps[v["invitation"]]["partner_invite"] != {**source, "meeting": key}
        for key, v in matches
    ):
        return None
    return first["invitation"], matches[0][0]


def visit_context(step):
    if invite := step.get("partner_invite"):
        return [invite["meeting"]]
    if meeting := step.get("partner_visit"):
        return [meeting["invitation"]]
    return []


def visit_page(view, pair, key):
    start, meet = pair
    visit = view.index.steps[meet]["partner_visit"]
    result = []
    if key in visit["steps"]:
        result.extend([f"**所查步骤**　{view.title(key)}", ""])
    result.extend(memory_sources(view.index, visit["memory"]["media"], view.title, view.detail))
    result.extend(view.task_letter(start, view.index.steps[start]["partner_invite"], shared=True))
    result.extend(meeting_text(view, meet, visit, shared=True))
    return result


def invite_heading(view, offer, *, shared=False):
    visit = view.index.steps[offer["meeting"]]["partner_visit"]
    title = view.quests[visit["parent"]]["name"]
    result = [
        f"**邀约私信 · {offer['name']}**",
        "",
        f"邀约步骤检查《{title}》是否已开始。"
        + ("" if shared else f"接下来是「{view.resume_label(offer['meeting'])}」。"),
        "",
    ]
    if view.detail:
        result.extend(
            [
                f"`MessageGroupConfig {offer['group']}` 关联任务 `{visit['parent']}`。"
                f"邀约条件检查首个步骤 `{visit['steps'][0]}` 的状态 1。"
                f"两项末尾回复都指向无正文的控制记录 `{offer['terminal']}`。",
                "",
            ]
        )
    return result


def meeting_text(view, key, visit, *, shared=False):
    parts = visit["steps"]
    owner = view.quests[visit["parent"]]["name"]
    offer = view.index.steps[visit["invitation"]]["partner_invite"]
    labels = " → ".join(view.title(k) for k in parts)
    result = [
        f"**会面任务 · {owner}**",
        "",
        labels,
        "",
        "邀约步骤检查第一个目标已开始，会面步骤检查整项委托已完成。"
        if shared
        else f"上一步「{view.resume_label(visit['invitation'])}」检查首个步骤已开始。本步检查整项任务已完成。",
        "",
    ]
    same = [
        k
        for k in view.index.steps[key]["city_path"]["next"]
        if k in view.quests and view.title(k) == view.title(parts[-1])
    ]
    if same and not shared:
        result.extend([f"*主线另有同名目标「{view.title(parts[-1])}」，不能确认会再触发一次。*", ""])
    memory = visit["memory"]
    gate = memory["condition"]
    token = memory["media"]
    if view.detail:
        route = " → ".join(f"`{k}`" for k in parts)
        result.extend(
            [
                f"邀约短信 `{offer['group']}` · 代理人 `{visit['partner']}` · 独立任务 `{visit['parent']}`。",
                "",
                f"步骤 {route}，相关对象均对应 `NPCSub {visit['npc']}`。",
                "",
                f"`PartnerMemoryConfig {memory['id']}` 的条件 `{gate['id']}` 检查 `{gate['step']}` 已完成，回忆指向 `{token}`。",
                "",
            ]
        )
        for rule in visit_alternatives(view.index, visit):
            labels = [
                f"「{view.title(c['step'])}」`{c['step']}` " + ("已完成" if c["state"] == 3 else "已开始")
                for c in rule["any"]
            ]
            result.extend([f"步骤 `{rule['step']}` 的完成条件接受任一进度。{' 或 '.join(labels)}。", ""])
    chats = view.visit_chats if view.lines is not None and visit["parent"] == 10050062 else None
    title = memory["title"].strip("「」")
    can_read = view.lines is not None and bool(view.index.media[token].get("dialogue"))
    note = "可按回忆脚本补读，" if can_read else ""
    if chats:
        timing = "录像中，这段对白先于本目标的最后一句播放。"
    elif visit["parent"] == 10050062:
        timing = f"[公开录像]({MEETING_LOG})里，这段对白在这个目标播放。"
    else:
        timing = f"{note}现场播放时机待核实。"
    recall = [
        f"**信赖回忆 · {title}**",
        "",
        f"*完成「{view.title(parts[-1])}」后满足回忆解锁条件。{timing}*",
        "",
    ]
    if view.lines is not None:
        if can_read:
            recall.extend(view.dialogue(token, label=None))
        else:
            recall.extend(["*目前无法核对这段回忆的完整对白分支。*", ""])
    result.extend(chat_text(chats, view.title, detail=view.detail, memory=recall) if chats else recall)
    return result


def memory_sources(index, token, title, detail):
    result = []
    count = 0
    for key, step in index.steps.items():
        visit = step.get("partner_visit")
        if not visit or visit["memory"]["media"] != token:
            continue
        count += 1
        invite = visit["invitation"]
        label = step.get("parent_name") or title(key)
        result.extend([f"- 《{label}》　{title(invite)} `{invite}` → {title(key)} `{key}`", ""])
        if detail:
            result.extend(
                [f"  回忆条件 `{visit['memory']['condition']['id']}` 检查任务 `{visit['steps'][-1]}` 已完成。", ""]
            )
    if result:
        result.extend(
            [
                "*以上是同一段信赖回忆关联的不同任务入口，不能据此推断重复播放。*"
                if count > 1
                else "*回忆解锁条件不代表现场调用。*",
                "",
            ]
        )
    return result
