"""Render links back to the two readings without duplicating dialogue."""

from __future__ import annotations

from zzz_story.playback.branch_access import reused_label
from zzz_story.playback.city_tasks import _call_summary
from zzz_story.playback.city_view import ACTION_LABELS
from zzz_story.playback.reading_links import task_anchor

from .city_choices import _cell


def _links(links):
    return " · ".join(
        f"[{name}]({links[s]})" for s, name in (("F", "铃"), ("M", "哲")) if s in links
    )


def _list(nums, sep="、"):
    return sep.join(map(str, nums)) or "—"


def _objects(row, shared=()):
    objects = {v["tag"]: v for v in row["city_objective"].get("objects", ())}
    result = []
    for tag in row["city_targets"]:
        obj = objects.get(tag, {})
        label = obj.get("name") or str(tag)
        options = [
            f"共用交互标签 {a['id']}" if reused_label(obj, a, shared) else a["name"]
            for a in obj.get("interactions", ()) if a.get("name")
        ]
        result.append(label + ("（" + _list(options) + "）" if options else ""))
    return _cell(_list(result))


def _status(row):
    facts = []
    if parent := row.get("subtask_of"):
        facts.append(f"{parent} 的并列子任务")
    if obj := row.get("count_objective"):
        facts.append(f"计数 {obj['count']}，交谈顺序未定")
    if row.get("resume"):
        facts.append("等待插入段完成")
    for point in row.get("checkpoints", ()):
        facts.append(f"进度表 {point['id']} · 第 {point['position']} 项")
    for clue in row.get("clue_gates", ()):
        scope = "委托" if clue["scope"] == "mission" else "任务"
        facts.append(f"线索「{_cell(clue['name'])}」检查{scope} {clue['quest']} 完成")
    if row["direct_calls"]:
        facts.append(f"脚本直接调用 {len(row['direct_calls'])} 次")
    if row["commissions"]:
        facts.extend(
            f"委托 {v['mission']}" for v in row["commissions"] if "mission" in v
        )
    if row["scene_media"]:
        facts.append(f"{len(row['scene_media'])} 段场景线索")
    if row.get("comparisons"):
        facts.append(f"[原文对读](#compare-{row['step']})")
    if row.get("unlocks"):
        facts.append(
            "解锁" + _cell(_list([v["name"] or v["episode"] for v in row["unlocks"]]))
        )
    if not facts and (gate := row["completion"].get("expression")):
        facts.append("条件 " + _cell(gate))
    return _list(facts, "<br>")


def _path(tasks, shared=()):
    last = None
    for row in tasks.values():
        rel = row["relations"]
        if not row.get("subtask_of") and row["chain"] != last:
            last = row["chain"]
            name = row["parent_name"] or "独立任务"
            prefix = "插入段 · " if row.get("resume_segment") else ""
            yield from [
                "",
                f"### {prefix}{_cell(name)}　{last}",
                "",
                "| 任务与原文 | 目标与交互 | 直接前置 | 直接后继 | 核对结果 |",
                "| --- | --- | --- | --- | --- |",
            ]
        name = _cell(row["title"])
        yield (
            f"| {row['step']} {_links(row['links'])}<br>{name} | {_objects(row, shared)} | "
            f"{_list(rel['previous'])} | {_list(rel['next'])} | {_status(row)} |"
        )


def _gate(rule):
    if not rule:
        return "待查"
    prefix = "委托" if rule["scope"] == "mission" else "任务"
    status = {1: "已开始", 3: "已完成"}.get(rule["state"], f"状态 {rule['state']}")
    return f"{prefix} {rule['quest']} {status}"


def _progress(tasks):
    gates = []
    points = []
    for step, row in tasks.items():
        for gate in row.get("progress", ()):
            target = "、".join(
                f"《{test['name']}》{test['id']}" if test["name"] else str(test["id"])
                for test in gate["requires"]
            )
            if resume := gate.get("resume"):
                segments = " / ".join(_list(v, " → ") for v in resume["segments"])
                gates.append(
                    f"- **{step} 等待插入段**　{segments}。引导 {resume['guide']} 检查{target}完成，"
                    f"再回到 {resume['next']}。"
                )
            else:
                action = "开启" if gate["field"] == "activation" else "完成"
                gates.append(f"- **{step} {action}条件**　{target}完成。")
        for point in row.get("journey_milestones", ()):
            jump = point["jump"]
            where = ("父任务 " if jump["scope"] == "parent" else "") + str(jump["id"])
            name = _cell(point["name"]) or str(point["mission"])
            points.append(
                f"| {point['journey']} | {where} | {name} | {_gate(point['activation'])} | "
                f"{_gate(point['completion'])} | {_list(point['battles'])} |"
            )
    if gates:
        yield from ["", "## 开启与接回主线", "", *gates]
    if points:
        yield from [
            "",
            "## 旅程与委托",
            "",
            "旅程检查和主城任务的完成条件分开读取。表内关卡只列关联，多个关卡的先后仍以脚本为准。",
            "",
            "| 旅程 | 跳转目标 | 委托 | 开启检查 | 完成检查 | 关联关卡 |",
            "| --- | --- | --- | --- | --- | --- |",
            *points,
        ]


def _effects(events):
    labels = []
    for e in events:
        when = _cell(e.get("when", ""))
        if e["kind"] == "exit":
            result = f"转场 {e['transition']}"
        elif e["kind"] == "write":
            result = f"{e['name']}={e['value']}"
        else:
            continue
        if not when and e.get("conditional") is not False:
            when = "条件待查"
        labels.append("　".join(x for x in (when, result) if x))
    return "<br>".join(labels)


def _branches(routes):
    labels = {s: _effects(route) for s, route in routes.items()}
    if "F" in labels and labels["F"] == labels.get("M"):
        return labels["F"]
    return "<br>".join(
        f"{name}　{labels[s]}"
        for s, name in (("F", "铃"), ("M", "哲"))
        if labels.get(s)
    )


def _scenes(scenes):
    if not scenes:
        return
    yield from [
        "",
        "## 现场对白与动作",
        "",
        "下面的站位、显示和转场都发生在对白内部。表内只列与任务目标相符的对象，选项结果不代表任务已经完成。",
        "",
        "| 原文 | 关联步骤 | 目标对象 | 动作与分支 |",
        "| --- | --- | --- | --- |",
    ]
    for row in scenes:
        operations = []
        for src in row["actions"]:
            for act in src["actions"]:
                op = act["action"]
                label = ACTION_LABELS.get(op, op)
                if op == "journey":
                    label += f" {act['start']} → {act['end']}"
                if op == "exit" and act.get("conditional"):
                    label = "满足条件后转场"
                if label not in operations:
                    operations.append(label)
        for media, routes in row["effects"].items():
            if labels := _branches(routes):
                operations.append(
                    (media + " " if media != row["media"] else "") + labels
                )
        if bridge := row.get("continuation"):
            dst = bridge["following"].split(":")[-1]
            operations.append(f"转场旁白与 {dst} 的首句同属一场，未确认自动续播")
        aliases = _list([x.split(":")[-1] for x in row.get("aliases", ())])
        title = row["title"] + (f"<br>同文入口 {aliases}" if row.get("aliases") else "")
        yield (
            f"| {title}　{_links(row['links'])} | {_list(row['relations']['task_steps'])} | "
            f"{_list(row['city_targets'])} | {_list(operations, '<br>')} |"
        )


def _reuse(tasks, scenes):
    entries = [
        *scenes,
        *(
            cue
            for r in tasks.values()
            for c in r.get("comparisons", ())
            for cue in c["scenes"]
        ),
    ]
    matches = []
    for entry in entries:
        for field in ("shared_dialogues", "contained_dialogues"):
            for alt in entry.get(field, ()):
                left = entry["media"].split(":")[-1]
                right = alt["media"].split(":")[-1]
                label = _links(alt["links"]) if alt.get("links") else "已包含在左侧"
                cells = []
                for side in ("F", "M"):
                    row = alt["overlap"].get(side)
                    if not row:
                        cells.append("—")
                        continue
                    n, a, b = row["shared"], row["left"], row["right"]
                    description = f"共用 {n} 行（{a} / {b}）"
                    if len(row["spans"]) == 1:
                        span = row["spans"][0]
                        if a == b == n:
                            description = f"{n} 行完全相同"
                        elif n == min(a, b) and span["left"] == span["right"] == 0:
                            description = f"开头 {n} 行相同，长版多 {abs(a - b)} 行"
                        elif span["left"] + n == a and span["right"] + n == b:
                            description = f"结尾共用 {n} 行（{a} / {b}）"
                    cells.append(description)
                matches.append(
                    f"| {left}　{_links(entry['links'])} | {right}　{label} | "
                    + " | ".join(cells)
                    + " |"
                )
    if matches:
        yield from [
            "",
            "## 多个入口共用的原文",
            "",
            "按两位主角各自的行 ID 与读取顺序对照。括号依次列出左右入口的行数。共用原文不能证明两个入口都会播放。",
            "",
            "| 左侧入口 | 右侧入口 | 铃 | 哲 |",
            "| --- | --- | --- | --- |",
            *matches,
        ]


def _scripts(tasks):
    for step, row in tasks.items():
        if not row["direct_calls"]:
            continue
        yield from ["", f"## 主城脚本 · {step}　{_cell(row['title'])}", ""]
        for flow in row["city_scripts"]:
            if not flow["calls"]:
                continue
            yield f"**{flow['script']}**　玩法 {flow['hall']}。"
            if flow.get("completion_matches"):
                yield f"完成条件 {flow['condition']} 也检查这一玩法。"
            yield ""
            for call in flow["calls"]:
                label = _call_summary([call])
                if wait := call.get("wait"):
                    label += (
                        "（"
                        + _list([f"{v['node']} {v['port']}" for v in wait["inputs"]])
                        + "）"
                    )
                if after := call.get("after"):
                    label += f"（{after['node']} {after['port']}）"
                if end := call.get("requests_end"):
                    label += f"，结束后请求结束玩法（节点 {end['node']}）"
                yield f"- 节点 {call['node']}　{_list(call['calls'])}　{label}"
            if flow.get("precedes"):
                yield ""
                yield "已确认的节点先后　" + _list(
                    [f"{a} → {b}" for a, b in flow["precedes"]]
                )


def _comparisons(tasks):
    if not any(row.get("comparisons") for row in tasks.values()):
        return
    yield from [
        "",
        "## 按任务对读待定位原文",
        "",
        "下列入口来自人工对读。涉及多步时只标区间，同组对白可能互斥。原文保留在待定位区，未写入自动播放顺序。",
    ]
    for step, row in tasks.items():
        if not row.get("comparisons"):
            continue
        yield from ["", f'<a id="compare-{step}"></a>']
        for note in row["comparisons"]:
            label = _list(note["steps"], " 或 " if note.get("joins_at") else " → ")
            if note.get("joins_at"):
                label += f"　汇合到 {note['joins_at']}"
            yield from ["", f"### {note['title']}　{label}", "", note["note"], ""]
            for cue in note["scenes"]:
                match = "　双视角发言人匹配" if cue.get("speech") else ""
                yield f"- {cue['media'].split(':')[-1]}　{_links(cue['links'])}{match}"
                if contact := cue.get("contact"):
                    actions = [
                        ("出场 " if e["action"] == "enter" else "注视 ")
                        + str(e["tag"])
                        + ("（任务目标）" if e["matches_target"] else "（其他对象）")
                        for e in contact
                    ]
                    yield "  <br>双视角各分支共有　" + "、".join(actions)
                if choices := _branches(cue["effects"]):
                    yield f"  <br>{choices}"


def review_page(title, records, *, shared=()):
    if not records:
        return ""
    tasks = {
        r["step"]: r
        for r in records
        if r["record_type"] == "task" and not r.get("route")
    }
    scenes = [r for r in records if r["record_type"] == "scene" and not r.get("route")]
    partner = [r for r in records if r.get("route") == "anby_visit"]
    lines = [
        f"# {title} · 主城任务与对白触发核对",
        "",
        "[返回目录](README.md) · [章节衔接](progress.md) · [按任务查找](city-tasks.md)",
        "",
        f"共 {len(tasks)} 步，{len(scenes)} 段现场对白。"
        "前置与后继只取主城任务图。进度表、线索开放条件与回放解锁可供对照，不能单独确定演出时刻。",
        *_progress(tasks),
        *_scripts(tasks),
        *_comparisons(tasks),
        *_reuse(tasks, scenes),
        "",
        "## 任务与交互",
        *_path(tasks, shared),
        *_scenes(scenes),
    ]
    gaps = [v for row in tasks.values() for v in row.get("unresolved_entries", ())]
    if gaps:
        lines.extend(["", "## 回放缺口", ""])
        for v in gaps:
            lines.append(
                f"- 《{v['episode_name']}》第 {v['position'] + 1} 项的档案 {v['archive_id']} 暂未定位，保留空位。"
            )
    if partner:
        lines.extend(
            [
                "",
                "## 安比跨章路线",
                "",
                "这条线从第三章任务跳到第二章间章的原文。同名任务有不同后继，详见[安比的困扰](city-choices.md#anby-visit)。",
                "",
                *[f"- {r['title']}　{_links(r['links'])}" for r in partner],
            ]
        )
    return "\n".join(lines)


def link_comparisons(documents, chapter, records):
    """Add links after the step title. Keep every actual line in its original appendix."""
    for side in ("F", "M"):
        name = f"{chapter}-{side}.md"
        page = documents[name]
        for row in records:
            if not row.get("comparisons"):
                continue
            marker = f'<a id="{task_anchor(row["step"])}"></a>\n\n'
            if page.count(marker) != 1:
                raise ValueError(f"{name} 任务入口不唯一 {row['step']}")
            before, body = page.split(marker)
            head, newline, rest = body.partition("\n")
            links = []
            for item in row["comparisons"]:
                targets = " · ".join(
                    f"[{i}]({cue['links'][side]})"
                    for i, cue in enumerate(item["scenes"], 1)
                )
                links.append(f"{item['title']}　{targets}")
            note = f"[对读依据]({chapter}-review.md#compare-{row['step']})"
            page = (
                before
                + marker
                + head
                + "\n\n*原文对读，触发待核实*　"
                + "　".join(links)
                + " · "
                + note
                + newline
                + rest
            )
        documents[name] = page
