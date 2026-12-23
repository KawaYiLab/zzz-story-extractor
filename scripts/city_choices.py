"""Index verified conditional exits without moving any text into the timeline."""

from __future__ import annotations

from collections import defaultdict

from zzz_story.playback.chat_timelines import timeline_title
from zzz_story.playback.city_encounters import comparison_anchor, comparisons
from zzz_story.playback.reading_links import city_anchor, task_anchor


def _cell(text):
    return " ".join(text.split()).replace("|", r"\|").replace("[", r"\[").replace("]", r"\]")


def _links(page, anchor, sides=("F", "M")):
    return " · ".join(
        f"[{label}]({page}-{s}.md#{anchor})" for s, label in (("F", "铃"), ("M", "哲")) if s in sides
    )


def dialogue_locations(city, parts, older=()):
    candidates = defaultdict(list)
    for records, appendix in ((city, False), (parts, True)):
        for item in records:
            if not (token := item.get("media")):
                continue
            chapter = item["chapter"]
            anchor = f"part-{item['part']}" if appendix else city_anchor(token)
            page = chapter + ("-unplaced" if appendix else "")
            for entry in [token, *item.get("aliases", ())]:
                candidates[entry].append((chapter, page, anchor, item))
    for item in older:
        if item.get("context_only") or item["mode"] != "dialogue":
            continue
        for token in [item["media"], *item.get("aliases", ())]:
            candidates[token].append((item["chapter"], "older", item["anchor"], item))
    return {k: v[0] for k, v in candidates.items() if len(v) == 1}


def _opening(index, location, routes, sides=("F", "M")):
    _, page, anchor, item = location
    roles = index.media[item["media"]].get("catalog_speakers", {})
    labels = {}
    for side in ("F", "M"):
        if side not in sides:
            continue
        route = item["routes"].get(side, [])
        if not route or not (first := routes[side].get(route[0])):
            labels[side] = "查看对白"
            continue
        who = first.get("speaker") or roles.get(route[0], {}).get(side, {}).get("name")
        text = _cell(first["text"])
        text = text if len(text) <= 24 else text[:23] + "…"
        labels[side] = ("**" + _cell(who) + "**　" if who else "") + text
    if len(labels) == 1:
        side, label = next(iter(labels.items()))
        prefix = "仅铃视角" if side == "F" else "仅哲视角"
        return f"{prefix}　{label}　{_links(page, anchor, sides)}"
    if labels["F"] == labels["M"]:
        return f"{labels['F']}　{_links(page, anchor)}"
    return "<br>".join(f"{_links(page, anchor, (s,))}　{label}" for s, label in labels.items())


def attach_comparisons(index, tasks, scope, locations):
    """Add a separate reference field only to task copies in the reading export."""
    matches = comparisons(index, scope=scope)
    for task in tasks:
        links = [
            v
            for v in matches.get(task["step"], ())
            if v["media"] in locations and locations[v["media"]][0] == task["chapter"]
        ]
        if links:
            task["comparisons"] = links


def _compare(index, tasks, locations, routes):
    by_id = {s["step"]: s for s in tasks}
    body = []
    for task in tasks:
        key = task["step"]
        group = [v for v in task.get("comparisons", ()) if v["steps"][0] == key]
        if not group:
            continue
        chapter = task["chapter"]
        sample = group[0]
        a, b = sample["steps"]
        first, second = by_id[a], by_id[b]
        title = first["title"]
        if title != second["title"]:
            title += " → " + second["title"]
        if sample["relation"] == "shared_target":
            info = "两个连续步骤都指向这位交谈对象。"
        else:
            info = "后一步的交谈对象使用了含前一步编号的站位。站位名称可能沿用旧配置。"
        body.extend(
            [
                f'<a id="{comparison_anchor(sample)}"></a>',
                "",
                f"### {title}",
                "",
                f"{info}　前一步 {_links(chapter, task_anchor(a))}　后一步 {_links(chapter, task_anchor(b))}",
                "",
            ]
        )
        if eid := sample.get("recording"):
            name = index.episodes[eid]["name"]
            link = _links(chapter, f"episode-{eid}")
            body.extend([f"后一步检查回放《{name}》的完成状态。　{link}", ""])
        if second.get("reward"):
            names = "、".join(m["name"] for m in second["reward"]["markers"])
            body.extend([f"后一步的一次性奖励包括{names}。", ""])
        for match in group:
            label = _opening(index, locations[match["media"]], routes)
            if match.get("speaker_conflict"):
                label += "　*首句显示名相同，两个视角的角色编号不同，需核查*"
            body.extend([f"- {label}", ""])
    if not body:
        return []
    return [
        "## 相邻任务与待定位对话",
        "",
        "这里对照交谈对象、相邻目标与可用的回放或物品记录。无法确定由哪一步发起对话，"
        "同组入口也可能互斥。对白仍保留在原位置。",
        "",
        *body,
    ]


def _exits(actions, locations):
    """Merge only aliases already proven identical, with identical branch semantics."""
    groups = defaultdict(lambda: defaultdict(list))
    for row in actions:
        if row["kind"] != "exit" or not row.get("when") or row.get("conditional") is not True:
            continue
        token = row["media"]
        if token not in locations:
            continue
        chapter, page, anchor, item = locations[token]
        key = (chapter, page, anchor, item["media"], row["transition"], row["when"], row.get("otherwise"))
        groups[key][row["side"]].append(token)
    return groups


def _tracking(actions, locations):
    """Keep the order within a menu. Distinct menus do not form a task sequence."""
    menus = defaultdict(dict)
    for row in actions:
        if row["kind"] != "track" or not row.get("targets") or row["media"] not in locations:
            continue
        key = (
            row["media"],
            tuple(row["at"]),
            tuple((v["quest"], v.get("after"), v.get("transition"), v.get("tip")) for v in row["targets"]),
        )
        menus[key][row["side"]] = row
    if not menus:
        return []
    body = [
        '<a id="quest-tracking"></a>',
        "",
        "## 按委托查追踪对话",
        "",
        "每段对话提供多项选择。选中后，脚本写入对应的追踪目标。表中列出委托的起始目标，"
        "玩家可能已经完成其中的步骤。这些选择不能确定接取时间或各委托的先后。",
        "",
        "| 追踪选项 | 委托 | 起始目标 | 写入追踪目标后 | 对话原文 |",
        "| --- | --- | --- | --- | --- |",
    ]
    for (token, _, _), by_side in menus.items():
        _, page, anchor, _ = locations[token]
        source = _links(page, anchor, tuple(by_side))
        for pos, target in enumerate(next(iter(by_side.values()))["targets"], 1):
            title = _cell(target.get("name", "名称待核查"))
            goal = _cell(target.get("objective", "—"))
            after = {"end": "本段结束", "boundary": "跳转后续未核实", "exit": "设置转场"}.get(
                target.get("after"), "待核查"
            )
            if target.get("tip"):
                after = "设置转场，提示见原文"
            body.append(f"| {pos} | {title} | {goal} | {after} | {source} |")
    return [*body, ""]


def _timelines(index, actions, locations, routes):
    calls = [r for r in actions if r["kind"] == "timeline" and r["media"] in locations]
    stops = {(r["media"], r["side"], tuple(r["play_at"])) for r in calls if r.get("play_at")}
    groups = defaultdict(set)
    for call in calls:
        if call["op"] != "play":
            continue
        token = call["media"]
        entry = locations[token][3]["media"]
        at = tuple(call["at"])
        paired = (token, call["side"], at) in stops
        when = call.get("when") or ("进入本段后" if call["conditional"] is False else "分支待核实")
        title = timeline_title(call)
        groups[entry, at, title, when, call["wait"], paired, "binding" in call].add(call["side"])
    if not groups:
        return []
    body = [
        '<a id="chat-timelines"></a>',
        "",
        "## 对话里的演出",
        "",
        "这里从对话内部开始核对。未要求等待时，下一条指令可以在演出结束前发出。"
        "停止指令只在能沿每条来路找到同一次播放请求时配对。未找到配对也可能由其他机制结束。",
        "",
        "| 对话开头与原文 | 播放条件 | 演出 | 等待播完 | 配对的停止指令 |",
        "| --- | --- | --- | --- | --- |",
    ]
    for (token, _, title, when, wait, paired, verified), sides in groups.items():
        label = _opening(index, locations[token], routes, sides)
        title += "" if verified else "（资源待核实）"
        body.append(
            f"| {label} | {_cell(when)} | {title} | {'是' if wait else '否'} | {'有' if paired else '未找到'} |"
        )
    return [*body, ""]


def _departures(index, tasks, locations, actions, routes):
    by_step = {task["step"]: task for task in tasks}
    body = []
    for row in tasks:
        if not (pair := row.get("departure")):
            continue
        here, following = row["step"], pair["following"]
        first, last = pair["media"], pair["encounter"]
        if first not in locations or last not in locations or following not in by_step:
            raise ValueError("出发对照缺少相邻任务或会合对白")
        chapter = row["chapter"]
        if (
            by_step[following]["chapter"] != chapter
            or any(locations[t][0] != chapter for t in (first, last))
            or last not in by_step[following]["context_only"]
        ):
            raise ValueError("出发对照越过了章节或没有对应的会合线索")
        description = _cell(by_step[following]["title"])
        body.extend(
            [
                f'<a id="departure-{here}"></a>',
                "",
                f"### 和家人交谈 → {description}",
                "",
                f"出发前　{_links(chapter, task_anchor(here))}　·　下一步　{_links(chapter, task_anchor(following))}",
                "",
                _opening(index, locations[first], routes),
                "",
            ]
        )
        choices = defaultdict(list)
        for action in actions:
            if action["media"] == first and action["kind"] == "exit":
                choices[action["when"], action["otherwise"]].append(action["side"])
        for (when, otherwise), sides in choices.items():
            prefix = "" if len(sides) == 2 else "铃视角　" if sides == ["F"] else "哲视角　"
            body.extend([f"- {prefix}{when}，请求转场。", f"- {prefix}{otherwise}，本次不请求转场。", ""])
        body.extend([f"下一步的场景线索　{_opening(index, locations[last], routes)}", ""])
        if by_step[following]["commissions"]:
            body.extend(["前一步提到同一委托。会合后的对话另有进入空洞的选择，仍可暂缓。", ""])
    if not body:
        return []
    return [
        '<a id="departures"></a>',
        "",
        "## 出发前与会合后",
        "",
        "两位主角分别和对应的家人说话。下列转场配置的地名与下一步的场景吻合，但站位开关未启用。"
        "这里只对照相邻目标和对话，无法确定转场后会直接抵达或自动接话。",
        "",
        *body,
    ]


def _repairs(index, actions, locations, routes):
    entries = []
    choices = defaultdict(dict)
    for action in actions:
        if not (match := action.get("repair")):
            continue
        source, reply = action["media"], match["media"]
        if source not in locations or reply not in locations:
            continue
        choices[source, reply][action["side"]] = action.get("when") or "对话内打开"
    for (source, reply), both in choices.items():
        if set(both) != {"F", "M"}:
            continue
        when = both["F"] if both["F"] == both["M"] else f"铃视角　{both['F']}<br>哲视角　{both['M']}"
        first = _opening(index, locations[source], routes)
        last = _opening(index, locations[reply], routes)
        entries.append(f"| {first} | {_cell(when)} | {last} |")
    if not entries:
        return []
    return [
        '<a id="repairs"></a>',
        "",
        "## 修好邦布后，去哪里找相关对白",
        "",
        f"共 {len(entries)} 组。左栏对话里选择帮忙，完成小游戏后，脚本会隐藏故障对象并显示新对象。"
        "右栏对话开头的视线指令使用了同一批新对象。两位主角都能对上，尚未确认会自动接话。",
        "",
        "| 遇到邦布 | 进入小游戏 | 修复后的对象出现在 |",
        "| --- | --- | --- |",
        *entries,
        "",
    ]


def choice_page(index, tasks, locations, actions, labels, routes, review=()):
    compare = _compare(index, tasks, locations, routes)
    exits = _exits(actions, locations)
    tracking = _tracking(actions, locations)
    timelines = _timelines(index, actions, locations, routes)
    repairs = _repairs(index, actions, locations, routes)
    departures = _departures(index, tasks, locations, actions, routes)
    if not any((exits, compare, review, tracking, timelines, repairs, departures)):
        return None
    result = [
        "# 第一季 · 对话选项与转场",
        "",
        "[返回目录](README.md) · [按任务查演出](city-tasks.md) · [脚本操作](city-actions.jsonl)",
        "",
        "选项后的「确认」是第二次操作。只核查脚本有没有设置对话结束时的转场。实际切换场景或推进任务还要看调用方。",
        "",
    ]
    groups = defaultdict(list)
    variants = {t for group in exits.values() for values in group.values() for t in values}
    for (chapter, _, _, token, _, when, alternative), group in exits.items():
        opening = _opening(index, locations[token], routes, tuple(group))
        groups[chapter].append(
            f"| {opening} | {_cell(when)} | {_cell(alternative) if alternative else '待核查'} |"
        )
    if groups:
        result.extend(
            [
                f"共 {len(variants)} 个演出配置有可定位的条件转场。同脚本别名合并展示。"
                "两位主角的选项或转场不同就分开列。各节按目录查找，表格行序不代表播放顺序。",
                "",
                " · ".join(f"[{label}](#choices-{c})" for c, label in labels.items() if c in groups),
                "",
            ]
        )
    result.extend(compare)
    result.extend(departures)
    result.extend(tracking)
    result.extend(timelines)
    result.extend(repairs)
    result.extend(review)
    for chapter, label in labels.items():
        if chapter in groups:
            result.extend(
                [
                    f'<a id="choices-{chapter}"></a>',
                    "",
                    f"## {label}",
                    "",
                    "| 对话开头与原文 | 设置转场 | 本段未设置这项转场 |",
                    "| --- | --- | --- |",
                    *groups[chapter],
                    "",
                    "[返回目录](README.md)",
                    "",
                ]
            )
    return "\n".join(result)
