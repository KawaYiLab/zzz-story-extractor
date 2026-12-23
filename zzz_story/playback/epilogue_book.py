"""Read the checked epilogue sequence without changing canonical task or replay order."""

from __future__ import annotations

from .city_route import require
from .epilogue_reading import remainder_links
from .epilogue_route import PLAY_LOG, SOURCES, related_scenes
from .epilogue_view import TITLES, route_dialogue
from .reading_links import task_anchor
from .voice import reading

_NAMES = {"F": "铃", "M": "哲"}
_SHORTCUTS = (
    (4070101, "开场"),
    (4070105, "打探消息"),
    (4070110, "薇薇安的往事"),
    (4070113, "拍鸟"),
    (4070115, "晚宴"),
    (4070116, "雨果的回忆"),
    (4070210, "港口会合"),
    (4070118, "阻止蒂娜"),
    (4070120, "回家"),
    (4070301, "游方闲客"),
)


def _fallback(index, steps):
    """A changed bridge must not break links to separately verified cases."""
    for key in steps:
        case = index.steps[key]["city_reading"]
        yield dict(
            steps=[key],
            title=TITLES[key],
            sources=case["sources"],
            blocks=[
                dict(
                    kind=kind,
                    media=[c["media"] for c in case[group]],
                    folded=group == "optional",
                )
                for group, kind in (("optional", "options"), ("scenes", "review"))
                if case.get(group)
            ],
        )


def _line_ids(item, lines, side):
    ids = [r["line_id"] for r in reading(item, lines, side)]
    require(ids, f"{item['id']} 缺少顺读原文")
    return ids


def _record(index, token, routes, facts):
    item = index.media[token]
    record = dict(
        media=token,
        kind=item["kind"],
        facts=facts,
        routes={s: _line_ids(item, rows, s) for s, rows in routes.items()},
    )
    if ref := facts.get("replay"):
        entry = index.episodes[ref["episode"]]["entries"][ref["position"]]
        require(entry["media"] == token, "尾音回放位置与演出不一致")
        record["facts"] = {**facts, "replay": {**ref, "entry": entry}}
    if alternate := facts.get("same_text"):
        record["alternate_routes"] = {s: _line_ids(index.media[alternate], rows, s) for s, rows in routes.items()}
    if item.get("dialogue"):
        for side in routes:
            script = item["dialogue"][item["assets"][side]]
            if tips := script.get("loading"):
                record.setdefault("loading", {})[side] = [
                    dict(line_id=t["lines"][side], at=t["at"], transition=t["transition"]) for t in tips
                ]
    return record


def sequence_rows(index, routes, evidence):
    """Export source IDs and facts alongside a human reading order, never as script edges."""
    report = index.diagnostics.get("epilogue_route", {})
    if not (steps := report.get("steps")):
        return
    seq = index.diagnostics.get("epilogue_sequence", {})
    support = seq.get("support", {})
    journeys = {c["step"]: c for c in support.get("commissions", ())}
    scene_support = {
        4070113: "photo_feedback",
        4070205: "search",
        4070210: "port_actors",
        4070118: "home",
        4070121: "rest",
    }
    windows = seq.get("windows") or list(_fallback(index, steps))
    graphs = {g["task"]: g for g in report["graphs"]}
    gates = {g["step"]: g for g in report["gates"]}
    seen = {side: set() for side in routes}
    for pos, group in enumerate(windows, 1):
        keys = group["steps"]
        first = keys[0]
        row = dict(
            chapter="Chapter070",
            position=pos,
            step=first,
            steps=keys,
            title=group["title"],
            context_only=True,
            sources=group["sources"],
            blocks=[],
            tasks=[],
        )
        if group.get("note"):
            row["note"] = group["note"]
        if case := index.steps[first].get("city_reading"):
            row["review"] = case
        if first == 4070116:
            row["resume"] = report["window"]
        if (key := scene_support.get(first)) and key in support:
            row[key] = support[key]
        if first in (4070110, 4070211) and "pendant" in support:
            # Never attach the contents of the opened pendant to the earlier scene.
            row["clue"] = support["pendant"]["earlier" if first == 4070110 else "later"]
        if first == 4070205:
            row["separate"] = dict(
                step=4070206,
                shared="ongoing:110701018",
                position_unknown=True,
                extra=_record(index, "ongoing:110701044", routes, {"city_call": {"step": 4070206}}),
            )
        if first == 4070304:
            row["separate"] = dict(step=4070305, shared="perform:807033004", position_unknown=True)
        for key in keys:
            s = index.steps[key]
            task = dict(step=key, parent=s["parent"], city_path=s["city_path"])
            if objective := s.get("city_objective"):
                task["objective"] = objective
            if graph := graphs.get(key):
                task["graph"] = graph
            if key in journeys:
                task["commission"] = journeys[key]
            if condition := gates.get(key):
                task["gate"] = condition
            if key in report["checkpoints"]["steps"]:
                task["checkpoint"] = report["checkpoints"]["id"]
            row["tasks"].append(task)
        for block in group["blocks"]:
            scenes = [_record(index, token, routes, evidence.get(token, {})) for token in block["media"]]
            for scene in scenes:
                for side, ids in scene["routes"].items():
                    require(seen[side].isdisjoint(ids), f"顺读重复原文 {scene['media']}")
                    seen[side].update(ids)
            row["blocks"].append({**{k: v for k, v in block.items() if k != "media"}, "scenes": scenes})
        yield row


def _reference_links(index, row):
    labels = {
        url: index.episodes[12210700 + n]["name"] if n <= 11 else {12: "游方闲客流程", 13: "游方闲客对白"}[n]
        for n, url in SOURCES.items()
    }
    return " · ".join(f"[{labels[url]}]({url})" for url in row["sources"])


def _notes(view, row, book):
    lines = ["<details><summary>查看任务与顺序依据</summary>", ""]
    for task in row["tasks"]:
        key = task["step"]
        name = view.title(key)
        if book:
            name = f"[{name}](Chapter070-{view.side}.md#{task_anchor(key)})"
        line = f"- {name}　`{key}`"
        if gate := task.get("gate"):
            label = "开启" if gate["field"] == "activation" else "完成"
            line += f"。{label}条件 `{gate['condition']}` 检查任务 `{gate['quest']}` 已完成"
        if graph := task.get("graph"):
            line += f"。主城运行图 `{graph['id']}`"
        if checkpoint := task.get("checkpoint"):
            line += f"。进度表 `{checkpoint}` 有此步骤"
        lines.extend([line, ""])
    if clue := row.get("clue"):
        lines.extend(
            [
                f"线索「{clue['name']}」`{clue['id']}` 的条件 `{clue['condition']}` "
                f"检查 `{clue['quest']}` 完成。只用于核对这时能读到的物品说明。",
                "",
                "> " + clue["description"].replace("\n", "\n> "),
                "",
            ]
        )
    if row.get("photo_feedback"):
        lines.extend(
            [
                "小肥啾分支显示三只麻雀，企鹅布分支显示五只鸽子。切换时另一组鸟也会隐藏。"
                "这些鸟在反馈地点出现，和拍照时的三个目标分开记录。",
                "",
            ]
        )
    if search := row.get("search"):
        for n, stop in enumerate(search["stops"], 1):
            first, other = stop["approaches"]
            dx, dy = other[-1]["tests"]
            lines.extend(
                [
                    f"- 第 {n} 处先检查到调整区域中心的水平距离。小于 {first[0]['tests'][0]['radius']:g} 时先调整站位，"
                    f"否则等待距标记点小于 {dx['radius']:g} 且与演出点的高度差小于 {dy['radius']:g}。"
                    "对白和移动分别启动，不要求走完才开始说话。",
                    "",
                ]
            )
    if actors := row.get("port_actors"):
        a, b = actors
        lines.extend(
            [
                f"梦里的莱卡恩 `{a['tag']}` 和药效褪去后会合的莱卡恩 `{b['tag']}` "
                "使用不同站位和初始姿态。两次会面分别保留。",
                "",
            ]
        )
    if home := row.get("home"):
        a, b = home["comparisons"][view.side][:2]
        lines.extend(
            [
                f"上一段交谈结束后会执行转场 `{home['transition']}`。"
                f"在同区域的家人站位中，落点距本步目标最近（{a['distance']:g}），"
                f"其次是任务 `{b['step']}` 的目标（{b['distance']:g}）。距离不能证明自动开口。",
                "",
            ]
        )
    if rest := row.get("rest"):
        lines.extend(
            [
                f"楼上休息使用床 `{rest['tag']}` 的交互 `{rest['interaction']}`，本路线站位为 "
                f"`{rest['positions'][view.side]}`。这段对话还会打开旅程终点 `{rest['journey']}`。",
                "",
            ]
        )
    case = row.get("review", {})
    if case:
        lines.extend(
            [
                "该步没有直接调用记录。下列对应关系由任务目标、对白内容与相邻事件交叉核对。",
                "",
            ]
        )
        if target := case.get("targets", {}).get(view.side):
            lines.extend(
                [
                    f"本视角对话目标为{_NAMES['M' if view.side == 'F' else 'F']} `{target}`。",
                    "",
                ]
            )
        if row["step"] == 4070125:
            lines.extend(
                [
                    "沙发 `1007` 的默认交互为「休息」`10000020`。与对话选项以及休息后的转场一致。",
                    "",
                ]
            )
        if row["step"] == 4070113:
            lines.extend(
                [
                    "拍错时会隐藏原先的薇薇安和另一种反馈对象，再显示本次的反馈对象。"
                    "后续追问的视线指向刚显示的对象。拍中乌鸦后，薇薇安登场、说话、退场。",
                    "",
                ]
            )
        for cue in related_scenes(case):
            for event in cue["routes"][view.side].get("events", ()):
                if event["kind"] == "write":
                    lines.extend(
                        [
                            f"- {event['when']}，写入 `{event['name']}={event['value']}`。",
                            "",
                        ]
                    )
            if placement := cue.get("placement"):
                a, b = placement["comparisons"][:2]
                lines.extend(
                    [
                        f"玩家落点离目标 `{a['tag']}` 约 {a['distance']:g}，"
                        f"离另一候选 `{b['tag']}` 约 {b['distance']:g}。配置距离仅用于区分站位。",
                        "",
                    ]
                )
        if entry := case.get("commission"):
            lines.extend(
                [
                    f"任务 `{entry['activation']['quest']}` 完成后，旅程 `{entry['journey']}` 开放。"
                    f"任务 `{entry['step']}` 要求完成委托 `{entry['mission']}`，对应战斗 `{entry['event']}`。",
                    "",
                ]
            )
    for task in row["tasks"]:
        if (journey := task.get("commission")) and journey != case.get("commission"):
            lines.extend(
                [
                    f"旅程 `{journey['journey']}` 在 `{journey['activation']['quest']}` 完成后开放。"
                    f"本步检查委托 `{journey['mission']}` 完成，对应战斗 `{journey['event']}`。",
                    "",
                ]
            )
    for block in row["blocks"]:
        for scene in block["scenes"]:
            facts = scene["facts"]
            if alt := facts.get("same_text"):
                lines.extend(
                    [
                        f"`{scene['media']}` 与 `{alt}` 在两条路线的旁白相同。"
                        "本次醒来只读一遍，实际采用的脚本未定。",
                        "",
                    ]
                )
            if facts.get("walkthrough_only"):
                lines.extend([f"`{scene['media']}` 的位置按公开对白记录核对，发起条件未知。", ""])
            if interact := facts.get("interaction"):
                lines.extend(
                    [
                        f"跟随对象 `{interact['npc']}` 的交互 `{interact['interact']}` "
                        f"调用 `{scene['media']}`，收到 `OnFinishChat` 后退出。",
                        "",
                    ]
                )
    if row["step"] == 4070210:
        lines.extend(
            [
                "第一处交互由节点 `18` 进入 `21`。对话关闭后，"
                "后续路径分别经过交互 `35 → 38` 和进入范围 `48 → 53`。两者互无先后约束。",
                "",
            ]
        )
    lines.extend(["流程对照　" + _reference_links(view.index, row), "", "</details>", ""])
    return lines


def _render_block(view, block):
    title = block.get("title")
    result = []
    if block.get("folded"):
        result.extend([f"<details><summary>可选 · {title}</summary>", ""])
    elif title:
        result.extend([f"**{title}**", ""])
    for scene in block["scenes"]:
        token = scene["media"]
        label = view.label(token)
        result.extend(view.dialogue(token, label=label if label.startswith("《") else None))
    if block.get("folded"):
        result.extend(["</details>", ""])
    return result


def _focused(rows, focus):
    if focus is None:
        return rows
    selected = [r for r in rows if focus in r["steps"]]
    require(len(selected) == 1, "这个任务没有固定的顺读段落，请使用 --quest 配合 --context 单独查看")
    if focus == 4070116:
        # Expand through the interleaved segment and the first passage after it.
        steps = set(selected[0]["resume"]["segment"])
        return [r for r in rows if steps.intersection(r["steps"])]
    return selected


def sequence_page(view, rows, *, book=False, evidence=False, focus=None, remainder=()):
    side = view.side
    peer = "M" if side == "F" else "F"
    full = bool(view.index.diagnostics.get("epilogue_sequence", {}).get("windows"))
    suffix = "剧情顺读" if full else "主城交互对照"
    title = f"# 将眼泪与过往一同埋葬 下 · {_NAMES[side]}视角 · {suffix}"
    body = [title, ""]
    rows = _focused(rows, focus)
    if book:
        body.extend(
            [
                f"[返回目录](README.md) · [换到{_NAMES[peer]}视角](Chapter070-route-{peer}.md) · "
                f"[原始回放与任务](Chapter070-{side}.md) · [逐段依据](Chapter070-route.jsonl)",
                "",
            ]
        )
    if focus is not None:
        body.extend(
            ["> 本段按相邻任务和剧情对照。窗口内可能包含前后步骤的对白，不能据此认定是同一步发起调用。", ""]
        )
    elif full:
        body.extend(
            [
                " · ".join(f"[{label}](#route-{step})" for step, label in _SHORTCUTS),
                "",
                "> 依剧情播放顺序试读。插叙保留在揭晓的位置，选项下的缩进只属于对应回答。"
                "可展开查看支线和触发依据。行进对白可能随玩家路线中断或跳过。",
                "",
            ]
        )
    else:
        body.extend(["> 这里只列出已有对照的主城任务，段落之间还有其他剧情。", ""])
    body.extend(
        [
            f"顺序参考[分段实机记录]({PLAY_LOG})和公开对白记录。"
            "对白与转场取自游戏原文。部分主城对白尚未找到发起调用，穿插位置为对照结果。",
            "",
        ]
    )
    for row in rows:
        for step in row["steps"]:
            body.extend([f'<a id="route-{step}"></a>', ""])
        body.extend([f"## {row['title']}", ""])
        body.extend(section_body(view, row, book=book, evidence=evidence))
    if book:
        body.extend(remainder_links(side, remainder))
        body.extend(["[回到开场](#route-4070101) · [返回目录](README.md)", ""])
    return "\n".join(body).rstrip() + "\n"


def section_body(view, row, *, book=False, evidence=False):
    """Render the same choices and interleaved scenes for a book or a standalone search result."""
    key, side, body = row["step"], view.side, []
    if note := row.get("note"):
        body.extend([note, ""])
    if row.get("review"):
        body.extend(route_dialogue(view, key, book=True))
    for block in row["blocks"]:
        if block["kind"] not in {"options", "review"}:
            body.extend(_render_block(view, block))
    if book or evidence:
        body.extend(_notes(view, row, book))
    if key == 4070205:
        path = "继续寻找塞蕾娜"
        if book:
            path = f"[{path}](Chapter070-{side}.md#{task_anchor(4070206)})"
        body.extend(
            [
                "<details><summary>另一段寻找记录</summary>",
                "",
                f"「{path}」的插入位置未知。它包含一段引导和上面第二处藏身点的同一段对白。",
                "",
                *view.dialogue("ongoing:110701044", label="独立引导"),
                *(
                    [
                        "引导对白结束并靠近第二处标记后，对话与移动分别开始。"
                        "移动结束还要通过镜头检查，才会创建塞蕾娜。对白自身有独立出口，所以未必看到她。",
                        "",
                    ]
                    if row.get("search")
                    else []
                ),
                "</details>",
                "",
            ]
        )
    if key == 4070304:
        other = f"[另一条任务记录](Chapter070-{side}.md#{task_anchor(4070305)})" if book else "另一条任务记录"
        body.extend([f"*{other}指向同一只邦布，先后未定。这里仅展示一次修理过程。*", ""])
    return body
