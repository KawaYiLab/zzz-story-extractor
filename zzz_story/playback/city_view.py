"""Show potential city context separately from witnessed playback and task events."""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import TYPE_CHECKING

from .city_effects import actions_for
from .outcomes import choice_text, choices_for_nodes
from .reading_links import city_anchor
from .special_progress import progress, reference
from .voice import reading, same_dialogue

if TYPE_CHECKING:
    from .preview import View

ACTION_LABELS = {
    "position": "设置玩家站位",
    "exit": "对话结束时转场",
    "show": "显示任务目标",
    "hide": "隐藏任务目标",
    "enter": "任务目标出场并发言",
    "look": "任务目标有视线动作和发言",
    "journey": "打开旅程页面",
    "game": "打开与任务目标对应的小游戏",
    "actor": "任务对象在首位出场，视线动作与首句发言对应同一角色",
    "named_actor": "任务对象与出场、首句发言共用唯一的角色名称键",
    "placed_actor": "站位指向本步，任务对象与对白首句共用同一名称键",
    "objective_alias": "任务对象的显示名与本章唯一一处同名开场对白一致",
    "sibling": "两个视角分别与家人交谈，两个站位对象只对应这一步",
    "tagged_family": "两个视角的角色出场、视线和首句发言分别指向对应的家人，站位相同",
    "guest_and_sibling": "客人先发言，两个视角的家人分别出场并接话，站位相同",
    "actor_exit": "离场角色的站位指向本步，同一节点显示目标并由其接话",
    "rescue_cast": "旧版搜救脚本里的目标对象出场并发言，尚未确认任务发起调用",
    "shared_actor": "两条路线共用这个出场对象，发起对白的步骤待核实",
    "paired_cast": "两个视角的前两句原文与发言人一致",
    "focused_npc": "首句发言人与开场视线指向的任务对象一致",
    "accompanied_npc": "首句发言人与本步目标一致，出场的兄妹和上一步交谈的兄妹使用相同的角色资料",
    "gal_visit": "同一位来访者先在街上与主角见面，再在录像店与兄妹交谈。两个地点分别对应相邻的任务目标。",
    "gal_crowd": "任务目标和两位市民都出现在这段对话里。另一段现场对话开头隐藏了这些对象，未确认两段会自动相接。",
    "focused_family": "开场视线涉及两名家人，按所选主角进入对应的对话分支",
    "special_actor": "独家视界的目标与发言角色共用唯一的名称键",
    "special_menu": "任务目标的名称键指向这段随机菜单，站位对应本步",
    "special_look": "视线动作指向本步的任务对象",
    "special_show": "场景显示本步的任务对象",
    "special_hide": "场景隐藏本步的任务对象",
    "special_position": "玩家站位与任务目标站位对应，对象名称键也出现在发言中",
}


def mentioned(view: View, key: int) -> str:
    refs = view.index.steps[key].get("commission_refs")
    if not refs:
        return ""
    titles = []
    for row in refs:
        name = view.quests[row["mission"]].get("name") or view.title(row["mission"])
        label = f"《{name.strip('《》')}》"
        if view.detail:
            label += f"（主城任务字段 `{row['slot']}`，委托 `{row['mission']}`，后继步骤 `{row['step']}`）"
        titles.append(label)
    return "此步与下一步都关联" + "、".join(titles)


def travel_note(key, pair, title, *, detail=False):
    next_step = pair["following"]
    left, right = title(key), title(next_step)
    if detail:
        left += f" `{key}`"
        right += f" `{next_step}`"
    text = f"任务顺序　{left} → {right}。出发对话和会合地点可对照，尚未找到发起对话的直接调用。"
    if detail:
        t = pair["transition"]
        text += (
            f" 出发 `{pair['media']}`，转场 `{t['id']}` 的站位名为 `{t['label']}`，站位开关未启用。"
            f" 会合 `{pair['encounter']}` 另有玩家站位 `{pair['player']}`。"
        )
    return text


def travel_dialogue(view: View, key: int, pair: dict) -> list[str]:
    token = pair["media"]
    result = ["## 出发前的交谈 · 任务对照", "", travel_note(key, pair, view.title, detail=view.detail), ""]
    if view.lines is not None:
        result.extend(view.dialogue(token, label=None))
    result.extend(action_evidence(view, view.index.media[token], detail=view.detail))
    if view.index.steps[key].get("commission_refs"):
        result.extend(["这里确认出发，下一步还有一次是否进入空洞的选择。", ""])
    return result


def action_evidence(view: View, item: dict, *, detail: bool = True) -> list[str]:
    """Do not turn a result write into a later event that has no caller."""
    notes = []
    choices = defaultdict(list)
    for side in (view.side,) if view.side else ("F", "M"):
        actions = list(actions_for(item, side, view.lines))
        summarized = {tuple(w["at"]) for r in actions if r["kind"] == "game" for w in r.get("writes", ())}
        for row in actions:
            kind = row["kind"]
            if kind == "write" and row["name"] == "GameCompleted" and tuple(row["at"]) in summarized:
                continue
            if not detail:
                if kind == "exit" and row.get("when"):
                    choices[row["when"], row.get("otherwise")].append(side)
                continue
            if kind == "write":
                label = f"写入 `{row['name']} = {row['value']}`"
            elif kind == "timeline":
                verb = "请求播放" if row["op"] == "play" else "请求停止"
                label = f"{verb} `{row['timeline_key']}`，`WaitFinish={row['wait']}`"
                if "play_at" in row:
                    a, b = row["play_at"]
                    label += f"，前置播放请求 `{a}/{b}`"
            elif kind == "exit":
                label = f"设置对话结束转场 `{row['transition']}`"
            elif kind == "game":
                label = f"打开小游戏 `{row['game']}`，NPC `{row['npc']}`"
                if row.get("writes"):
                    label += "，界面后续分别写入 `GameCompleted` " + " / ".join(
                        str(w["value"]) for w in row["writes"]
                    )
            elif kind == "journey":
                label = f"打开旅程 `{row['start']} → {row['end']}`"
                node = view.index.journey.get(row["end"], {})
                terms = node.get("completion", {}).get("terms", [])
                if node.get("kind") == 4 and len(terms) == 1 and terms[0].get("state") == 3:
                    term = terms[0]
                    label += f"，奖励条件 `{term['id']}` 要求完成任务 `{term['quest']}`"
            elif kind == "post":
                label = f"打开绳网帖子 `{row['post']}`"
            elif kind == "item":
                label = f"查看物品 `{row['item']}`"
            elif kind == "message":
                label = f"打开短信组 `{row['group']}`"
            else:
                label = "选择追踪任务 " + " / ".join(f"`{k}`" for k, _ in row["branches"])
            s, n = row["at"]
            when = row.get("when") or (
                "部分分支" if row["conditional"] else "必经" if row["conditional"] is False else "路径未定"
            )
            notes.extend([f"- {side} `{s}/{n}`　{when} → {label}", ""])
    if not detail:
        for (condition, other), sides in choices.items():
            who = "" if view.side or len(set(sides)) == 2 else ("铃视角" if sides[0] == "F" else "哲视角") + "　"
            alternative = f"。{other}时未设置这项转场" if other else ""
            notes.extend([f"> {who}{condition}时设置对话结束后的转场{alternative}。", ""])
        return notes
    if notes:
        return ["**对白内的操作**　只记录脚本调用和写入值，后续剧情是否启动仍需核对调用方。", "", *notes]
    return []


def position_text(mark: dict, side: str | None) -> str:
    """Only the paired, verified bedroom slots carry a route-specific alternate."""
    primary = mark["position"]
    if not (alternate := mark.get("alternate")):
        return f"`{primary}`"
    if primary.endswith("_StoreNPC_BedMale") and alternate == primary.removesuffix("Male") + "Female":
        if side == "F":
            return f"`{alternate}`"
        if side == "M":
            return f"`{primary}`"
    return f"`{primary}` / `{alternate}`"


def _action(view: View, item: dict, mark: dict) -> str:
    text = ACTION_LABELS[mark["action"]]
    if mark["action"] == "paired_cast":
        side = "哲" if mark["bound_side"] == "M" else "铃"
        text += f"。只有{side}视角写明了场景对象"
    if mark["action"] == "journey":
        if mark["scope"] == "step":
            text += "，页面奖励要求完成这一步"
        else:
            text += "，奖励条件只指向整条任务。根据末段委托后的休息目标，暂列在这里"
    elif mark["action"] == "game" and len(mark["candidates"]) > 1:
        text += "，有多个步骤共用这个目标，尚不能确定是哪一步"
    if view.side in mark["conditional"]:
        condition = ""
        if view.lines is not None:
            proof = item["dialogue"][item["assets"][view.side]]
            answer = choices_for_nodes(proof, view.side, mark["nodes"][view.side])
            if answer:
                condition = choice_text(item, view.lines, view.side, answer)
        text = (condition or "部分分支") + " → " + text
    elif not view.side and mark["conditional"]:
        text = "部分分支 → " + text
    if view.detail:
        number = "" if mark["action"] == "position" else f" `{mark['value']}`"
        if mark["action"] == "journey":
            number = f"　旅程 `{mark['start']} → {mark['end']}`，条件 `{mark['condition']}` 指向 `{mark['quest']}`，末段委托步骤 `{mark['via']}`，目标 `{mark['target']}`"
        elif mark["action"] in ("gal_visit", "gal_crowd"):
            number += f"　{mark['npc']['name']} `NPCSub {mark['npc']['npc']}`"
            if mark["action"] == "gal_visit":
                number += f"　下一步 `{mark['following']}`，对应对象 `{mark['second']}`"
            else:
                number += f"　关联 `{mark['related']}`　" + "、".join(
                    f"{person['name']} `{person['tag']}` 对应 `{person['gal']}`" for person in mark["guests"]
                )
        elif mark["action"] in ("focused_npc", "accompanied_npc"):
            npc, role = mark["npc"], mark["role"]
            number += f"　`NPCSub {npc['npc']}` 对应{npc['name']}，首句署名键 `{role['name_key']}`"
            if "companions" in mark:
                number += f"　上一步 `{mark['previous']}`，玩家站位 `{mark['player']}`。对象对照　" + "、".join(
                    f"`{v['origin']}` 与 `{v['shown']}` 共用 `NPCSub {v['npc']}`"
                    for v in mark["companions"].values()
                )
            if departure := mark.get("departure"):
                number += f"　委托 `{departure['mission']}`，完成条件 `{departure['condition']}`"
                for opt in departure["options"]:
                    number += f"　`{opt['key']}` 写入 `{departure['variable']} = {opt['value']}`"
        elif mark["action"] in ("tagged_family", "focused_family"):
            number = "　" + "、".join(
                f"{s} 对象 `{mark['value'][s]}` 对应{p['name']} `{p['name_key']}`"
                for s, p in mark["roles"].items()
                if not view.side or s == view.side
            )
        elif mark["action"] == "paired_cast":
            number = f"　{mark['bound_side']} 对象 `{mark['value']}`、`{mark['second']}`　" + "、".join(
                f"{v['name']} `{v['speaker']}`" for v in mark["roles"]
            )
        elif mark["action"] == "sibling":
            number = "　" + "、".join(
                f"{s} 对象 `{mark['value'][s]}` 对应{p['name']} `{p['id']}`"
                for s, p in mark["roles"].items()
                if not view.side or s == view.side
            )
        elif mark["action"] == "game":
            number += f"　NPC `{mark['npc']}`，商店 `{mark['store']}`"
        elif mark["action"].startswith("special_"):
            number += f"　{mark['display_name']}　名称键 `{mark['name_key']}`"
        elif mark["action"] in {"placed_actor", "objective_alias"}:
            number += f"　{mark['display_name']}　对象 `{mark['object_key']}`，发言 `{mark['name_key']}`"
        elif mark["action"] in {"actor", "named_actor"}:
            number += f"　名称键 `{mark['name_key']}`，发言编号 `{mark['speaker']}`"
            if "speech_name_key" in mark:
                number += f"　首句使用另一名称键 `{mark['speech_name_key']}`，两者显示为{mark['display_name']}"
        text += number + "　" + position_text(mark, view.side)
        for side, nodes in mark["nodes"].items():
            if view.side and side != view.side:
                continue
            addresses = "、".join(f"`{s}/{n}`" for s, n in nodes)
            text += f"　{side} 节点 {addresses}"
    return text


def _actor(matches):
    for _, marks in matches:
        for m in marks:
            if m["action"] in {"sibling", "tagged_family", "focused_family"}:
                return m["value"]["M"], m["value"]["F"]
    return next(
        (
            m["value"]
            for _, marks in matches
            for m in marks
            if m["action"]
            in (
                "actor",
                "named_actor",
                "placed_actor",
                "objective_alias",
                "paired_cast",
                "focused_npc",
                "accompanied_npc",
            )
        ),
        None,
    )


def city_groups(index, keys: list[int]):
    """Group equivalent configuration numbers only inside one matching set of objectives."""
    records = defaultdict(list)
    for key in dict.fromkeys(keys):
        for ref in index.steps[key].get("city_clues", ()):
            records[ref["media"]].append((key, ref["actions"]))
    groups = {}
    aliases = defaultdict(list)
    for token, sources in records.items():
        prior = next(
            (t for t, v in groups.items() if v == sources and same_dialogue(index.media[token], index.media[t])),
            None,
        )
        if prior:
            aliases[prior].append(token)
        else:
            groups[token] = sources
    # Keep a second question menu next to the matching actor. Configuration
    # numbers and list positions never establish which conversation plays first.
    buckets = defaultdict(list)
    for t, v in groups.items():
        buckets[tuple(k for k, _ in v), _actor(v)].append(t)
    return {t: groups[t] for batch in buckets.values() for t in batch}, aliases


def _actor_title(view, item):
    if not view.lines or not view.side:
        return None
    proof = item["dialogue"][item["assets"][view.side]]
    if not (actor := proof.get("city_actor")):
        return None
    key = actor["source_key"]
    choices = {v.get("speaker") for k in item["lines"] if (v := view.lines.get(k)) and v["source_key"] == key}
    return choices.pop() if len(choices) == 1 else None


def _target_note(view, key, records):
    """The tag changed by a transition need not be the first speaker."""
    links = view.index.steps[key].get("city_clues", ())
    if not links or not all(link.get("context_only") for link in links):
        return ""
    targets = [
        {m["value"] for m in marks if m["action"] in ("hide", "show")}
        for matches in records.values() for step, marks in matches if step == key
    ]
    goal = view.index.legacy.get(f"objective:{key}")
    if (
        goal and len(targets) == goal["count"] and all(len(t) == 1 for t in targets)
        and set().union(*targets) == set(goal["targets"])
    ):
        source = f"（条件 `{goal['condition']}`）" if view.detail else ""
        return f"这 {len(targets)} 段对白分别对应不同目标，与任务要求的计数一致{source}。交谈顺序未确定。"
    if len(targets) > 1:
        return "同一任务有多段相关对白，选用条件和先后顺序未确定。"
    return ""


def city_chats(view: View, keys: list[int], *, departure: bool = False) -> list[str]:
    """Group by media, so a transition involving two tasks is printed only once."""
    records, aliases = city_groups(view.index, keys)
    if not records:
        return []
    groups = {t: tuple(k for k, _ in matches) for t, matches in records.items()}
    single = len(keys) == 1 and not view.chapter_scope and not view.detail and view.lines is not None
    output = ["## 主城对白补读", ""]
    if departure:
        output = ["**出发选择 · 场景线索**", ""]
    elif single:
        output.extend(["*以下对白与任务场景相关，尚未确认触发方式。*", ""])
    else:
        output.extend(
            [
                "> 按相关任务分组。站位、任务目标及对白里打开的界面可以帮助辨认情境。进入对白的具体时机仍待核实，同一任务下的多段对白可能互斥。",
                "",
            ]
        )
    sizes = Counter(groups.values())
    total = Counter((groups[t], _actor(matches)) for t, matches in records.items())
    numbers = Counter()
    seen = defaultdict(set)
    tapes = {}
    last = None
    for token, matches in records.items():
        group = groups[token]
        actor = _actor(matches)
        sub = group, actor
        numbers[sub] += 1
        item = view.index.media[token]
        tasks = "、".join(view.title(k) + (f" `{k}`" if view.detail else "") for k, _ in matches)
        if view.anchors:
            output.extend([f'<a id="{city_anchor(token)}"></a>', ""])
        if group != last:
            if not single and not departure:
                output.extend(["### " + tasks, ""])
            if (tid := item.get("special_tape")) and len(group) == 1:
                if tid not in tapes:
                    tapes[tid] = progress(view.index, tid)
                point = tapes[tid].get(group[0], {})
                if label := reference(view.index, point, links=view.anchors, detail=view.detail):
                    output.extend([f"*{label}。*", ""])
                if view.anchors and (resume := point.get("resume")):
                    scope = "本段末步" if resume["scope"] == "step" else "本段所属的整项任务"
                    output.extend([f"完成{scope}才能满足「{view.resume_label(resume['step'])}」的进度要求。", ""])
            if len(group) == 1 and sizes[group] > 1 and (note := _target_note(view, group[0], records)):
                output.extend([f"*{note}*", ""])
            elif len(group) == 1 and (objective := view.index.legacy.get(f"objective:{group[0]}")):
                targets = {_actor(v) for t, v in records.items() if groups[t] == group}
                if targets == set(objective["targets"]):
                    line = f"本步有 {objective['count']} 个交谈对象，分别列出。对象之间的交谈顺序未确定。"
                    if view.detail:
                        line += f" 条件 `{objective['condition']}` 的计数与目标数一致。"
                    output.extend([f"*{line}*", ""])
            elif sizes[group] > 1 and any(m["action"] == "placed_actor" for _, marks in matches for m in marks):
                output.extend(["*以下按交谈对象分列。未确定先后，也没有找到要求逐一交谈的条件。*", ""])
            last = group
        if link := view.city_backlinks.get(token):
            output.extend([link, ""])
        family = next(
            (
                m["roles"][view.side]["name"]
                for _, marks in matches
                for m in marks
                if m["action"] in ("tagged_family", "focused_family") and view.side in m["roles"]
            ),
            None,
        )
        special = "、".join(
            dict.fromkeys(
                m["display_name"] for _, marks in matches for m in marks if m["action"].startswith("special_")
            )
        )
        staged = item.get("title") if item["kind"] == "GalGame" else None
        title = staged or special or family or (actor and _actor_title(view, item)) or "现场对话"
        if (
            total[sub] > 1 and view.side and view.lines and len(group) == 1
            and all(link.get("context_only") for link in view.index.steps[group[0]]["city_clues"])
            and (rows := reading(item, view.lines, view.side)) and (first := rows[0].get("speaker"))
        ):
            title = f"{first}先开口"
        elif total[sub] > 1:
            title += f" · 入口 {numbers[sub]}"
        if not seen[group].isdisjoint(item["lines"]):
            output.extend(["*本入口与前面的对话共用原文。请按当前入口的选项阅读。*", ""])
        seen[group].update(item["lines"])
        if view.detail:
            output.extend([f"**{title}**　`{token}`", ""])
            if aliases.get(token):
                output.extend(["同脚本配置　" + "、".join(f"`{t}`" for t in aliases[token]), ""])
        notes = []
        for key, marks in matches:
            for mark in marks:
                if departure := mark.get("departure"):
                    mission = view.quests[departure["mission"]]
                    title_text = mission.get("name") or view.title(departure["mission"])
                    notes.append(
                        f"这一步要求完成《{title_text}》。对话记下了是否出发的选择，尚未确认选完会直接进入委托。"
                    )
                if (
                    not view.detail
                    and mark["action"] not in ("exit", "journey", "game", "paired_cast", "gal_visit", "gal_crowd")
                    and not mark["conditional"]
                ):
                    continue
                prefix = f"`{key}`　" if len(matches) > 1 and view.detail else ""
                notes.append(prefix + _action(view, item, mark))
        for note in dict.fromkeys(notes):
            output.extend([f"- {note}", ""])
        if view.lines is not None:
            # The first line already carries the speaker's name. A heading is
            # useful only to distinguish multiple conversations on this task.
            label = title if (staged or sizes[group] > 1) and not view.detail else None
            output.extend(view.dialogue(token, label=label))
        elif not view.detail:
            scenes = "、".join(str(scene["scene"]) for scene in item["scenes"] or item.get("legacy_scenes", ()))
            output.extend([f"- {special or '现场对话'} {scenes}".rstrip(), ""])
    return output
