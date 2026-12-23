"""A season reading map. The links show progression conditions, never forced playback."""

from __future__ import annotations

from collections import defaultdict

from .reading_links import task_anchor


def nav(order, chapter, side):
    pos = order.index(chapter)
    other, label = ("M", "哲") if side == "F" else ("F", "铃")
    links = [
        "[返回目录](README.md)",
        "[章节衔接](progress.md)",
        "[按任务查找](city-tasks.md)",
        f"[切换到{label}]({chapter}-{other}.md)",
    ]
    if pos:
        links.insert(0, f"[上一章]({order[pos - 1]}-{side}.md)")
    if pos + 1 < len(order):
        links.append(f"[下一章]({order[pos + 1]}-{side}.md)")
    return links


def progress(rows):
    """Retain AND gates in full. A reference to a parent is never replaced with one of its children."""
    parents = {row["parent"]: row["parent_name"] for row in rows if row["parent"]}
    tasks = {row["step"]: row for row in rows}
    result = []
    for row in rows:
        for role in ("activation", "completion"):
            rule = row[role]
            if rule["logic"] not in ("single", "all") or not rule["terms"]:
                continue
            requirements = []
            for term in rule["terms"]:
                if term.get("kind") != 3014 or term.get("state") != 3:
                    break
                key = term["quest"]
                if key in tasks:
                    scope = "step"
                    name = tasks[key]["title"]
                elif key in parents and key != row["parent"]:
                    scope = "parent"
                    name = parents[key]
                else:
                    break
                requirements.append({"id": key, "scope": scope, "name": name, "condition": term["id"]})
            else:
                if (
                    role == "completion"
                    and "resume" not in row
                    and not any(r["scope"] == "parent" for r in requirements)
                ):
                    continue
                result.append(
                    {
                        "chapter": row["chapter"],
                        "step": row["step"],
                        "parent": row["parent"],
                        "field": role,
                        "logic": rule["logic"],
                        "requires": requirements,
                        **({"window": row["window"]} if "window" in row and role == "activation" else {}),
                        **({"resume": row["resume"]} if "resume" in row and role == "completion" else {}),
                    }
                )
    return result


def _links(row):
    return " · ".join(
        f"[{name}]({row['chapter']}-{s}.md#{task_anchor(row['step'])})" for s, name in (("F", "铃"), ("M", "哲"))
    )


def inventory(index, rows):
    """Audit season completeness without deriving playback order from the roster."""
    roster = index.diagnostics.get("season_one", {})
    if roster.get("status") != "checked":
        return []
    parents = set(roster["entries"])
    expected = {k for k, s in index.steps.items() if s.get("parent") in parents}
    found = {r["step"] for r in rows}
    summary = (
        f"客户端第一季清单共 {len(roster['entries'])} 条父任务记录，去重后 {len(parents)} 项。"
        f"按父任务归属核对了 {len(found & expected)} / {len(expected)} 个主城步骤，"
        f"另有 {len(found - expected)} 步从分支或子任务连接收录。"
        "清单用于检查遗漏，排列顺序不代表剧情顺序。"
    )
    if missing := sorted(expected - found):
        summary += " 尚未定位的任务为 " + "、".join(f"`{k}`" for k in missing) + "。"
    return [summary, ""]


def page(order, labels, rows, gates, specials, *, roster=()):
    by_chapter = defaultdict(list)
    tasks = {r["step"]: r for r in rows}
    if len(tasks) != len(rows):
        raise ValueError("章节任务重复，无法建立独立索引")
    for item in gates:
        by_chapter[item["chapter"]].append(item)
    extras = {s.chapter: s for s in specials}
    result = [
        "# 第一季 · 章节与任务衔接",
        "",
        "[返回目录](README.md) · [按任务查演出](city-tasks.md) · [条件记录](progress.jsonl)",
        "",
        "各章正文按录像带阅读。下表只列游戏明确检查的任务进度。整项任务完成与某一个步骤完成分别列出，不能用其中最后一段对白代替完成条件。",
        "",
    ]
    result.extend(roster)
    for name in order:
        result.extend(
            [
                f"## {labels[name]}",
                "",
                f"[铃视角]({name}-F.md) · [哲视角]({name}-M.md) · [全部任务](city-tasks.md#tasks-{name})",
                "",
            ]
        )
        if book := extras.get(name):
            result.extend([f"独家视界，衔接{labels[book.before]}和{labels[book.following]}。", ""])
        if not by_chapter[name]:
            continue
        result.extend(["| 要先完成 | 才满足哪项条件 | 核查编号 |", "| --- | --- | --- |"])
        for gate in by_chapter[name]:
            target = tasks[gate["step"]]
            action = "开启条件" if gate["field"] == "activation" else "完成条件"
            before = []
            ids = []
            for req in gate["requires"]:
                if req["scope"] == "parent":
                    desc = f"整项《{req['name']}》 `{req['id']}`"
                else:
                    desc = f"步骤「{req['name']}」 {_links(tasks[req['id']])}"
                before.append(desc)
                ids.append(f"`{req['condition']}`")
            label = target["title"].replace("|", r"\|")
            result.append(
                f"| {' **且** '.join(before)} | {action} · {label} {_links(target)} | {'、'.join(ids)} |"
            )
        result.append("")
        for gate in by_chapter[name]:
            if window := gate.get("window"):
                target = tasks[gate["step"]]
                start, end = tasks[window["after"]], tasks[window["active"]]
                result.extend(
                    [
                        f'<a id="window-{target["step"]}"></a>',
                        "",
                        f"**独立任务**　{target['title']}　{_links(target)}",
                        "",
                        f"- 开启条件　完成“{start['title']}”　{_links(start)}　`{window['activation']}`",
                        f"- 完成条件　“{end['title']}”开始进行　{_links(end)}　`{window['completion']}`",
                        "",
                        "两侧任务仍直接相连。这里仅标明进度范围，不推断演出的播放位置。",
                        "",
                    ]
                )
                if comparison := target.get("text_overlap"):
                    a, b = (tasks[k] for k in comparison["steps"])
                    name = next(x["name"] for x in b["unlocks"] if x["episode"] == comparison["episode"])
                    result.extend(
                        [
                            f"这条记录复用了“{a['title']}”和“{b['title']}”的文字。"
                            f"《{name}》的解锁条件 `{comparison['condition']}` 检查的是后一步　{_links(b)}。"
                            "没有证据表明同一段演出在这里又播放了一次。",
                            "",
                        ]
                    )
    return "\n".join(result)
