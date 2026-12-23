"""Navigation for the exported books. None of these links add a playback event."""

from __future__ import annotations

from collections import Counter, defaultdict

from ..story.model import SceneKey
from .level_dialogue import anchor, threshold_anchor


def interlude_anchor(episode, position, event, area, node):
    return f"interlude-{episode}-{position}-{event}-{area}-{node}"


def cross_chapter(index, plans, reports):
    """Cross-link only a unique matched task and battle from a different chapter.

    Repeated text and a title match alone must never collapse distinct calls.
    """
    tasks = defaultdict(list)
    for name, plan in plans.items():
        for key in plan.keys(index):
            tasks[key].append(name)
    targets = defaultdict(lambda: defaultdict(list))
    for name, report in reports.items():
        entries = set()
        for item in report["witnesses"]:
            if (
                item["scope"] != "interlude"
                or len(item["tasks"]) != 1
                or len(item["battles"]) != 1
                or len(item["missions"]) != 1
            ):
                continue
            key = item["tasks"][0]
            if len(tasks[key]) != 1 or name in tasks[key]:
                continue
            event = item["battles"][0]
            eid, pos = item["episode"], item["position"]
            token = index.episodes[eid]["entries"][pos]["media"]
            if not token:
                continue
            entries.add((eid, pos, key, event))
            targets[tasks[key][0]][event, token].append((name, f"entry-{eid}-{pos}"))
        for group in report["between_entries"]:
            eid, pos, key, event = group["episode"], group["position"], group["task"], group["event"]
            if (eid, pos, key, event) not in entries or (eid, pos + 1, key, event) not in entries:
                continue
            for call in group["calls"]:
                fragment = interlude_anchor(eid, pos, event, group["area"], call["node"])
                for token in call["tokens"]:
                    targets[tasks[key][0]][event, group["area"], call["node"], token].append((name, fragment))
    return {c: {key: items[0] for key, items in refs.items() if len(items) == 1} for c, refs in targets.items()}


def city_windows(chats: list[dict], intervals: list[dict]) -> dict[str, dict]:
    """Index context only if all task references agree on a unique unlock interval."""
    by_step = defaultdict(list)
    for interval in intervals:
        for key in interval["steps"]:
            by_step[key].append(interval)
    result = {}
    for row in chats:
        matches = [by_step[s["step"]] for s in row["sources"]]
        if matches and len(matches[0]) == 1 and all(other == matches[0] for other in matches):
            result[row["media"]] = matches[0][0]
    return result


def city_anchor(token: str) -> str:
    return "city-" + token.replace(":", "-")


def task_anchor(key: int) -> str:
    return f"step-{key}"


def _contact_label(row, step):
    names = {
        a["display_name"]
        for source in row["sources"]
        if source["step"] == step
        for a in source.get("actions", ())
        if (a.get("action") in {"objective_alias", "placed_actor"} or a.get("action", "").startswith("special_"))
        and a.get("display_name")
    }
    if len(names) == 1:
        name = names.pop()
        if all(c not in name for c in "[]<>\n\r"):
            return name
    return ""


def city_navigation(view, chats: list[dict], episodes) -> None:
    """Link each conversation back to its tasks and, if unique, both unlock points."""
    pairs = set(zip(episodes, episodes[1:]))
    groups = defaultdict(list)
    for row in chats:
        token = row["media"]
        steps = list(dict.fromkeys(s["step"] for s in row["sources"]))
        for key in steps:
            items = view.context_links.setdefault(key, [])
            label = _contact_label(row, key) or f"对白 {len(items) + 1}"
            items.append(f"[{label}](#{city_anchor(token)})")
        if len(steps) == 1:
            back = f"[查看任务](#{task_anchor(steps[0])})"
        else:
            back = "相关任务　" + "、".join(view.resume_label(key) for key in steps)
        window = row.get("progress_window")
        if window and (window["previous"], window["episode"]) in pairs:
            left, right = window["previous"], window["episode"]
            label = "、".join(dict.fromkeys(view.title(key) for key in steps))
            groups[right].append((label, token))
            bounds = [
                f"[《{view.index.episodes[e]['name'] or '未命名回放'}》](#episode-{e})" for e in (left, right)
            ]
            if not getattr(view.index, "media", {}).get(token, {}).get("special_tape"):
                back += "　·　回放解锁区间　" + " 至 ".join(bounds)
        view.city_backlinks[token] = back
    for eid, items in groups.items():
        labels = Counter(label for label, _ in items)
        numbers = Counter()
        links = []
        for label, token in items:
            numbers[label] += 1
            if labels[label] > 1:
                label += f"（{numbers[label]}）"
            links.append(f"[{label}](#{city_anchor(token)})")
        view.city_links[eid] = links


def _sides(chapter: str, fragment: str, sides, *, appendix: bool = False) -> str:
    page = chapter + ("-unplaced" if appendix else "")
    return " · ".join(
        f"[{label}]({page}-{key}.md#{fragment})" for key, label in (("F", "铃"), ("M", "哲")) if sides.get(key)
    )


def highlights(entries, parts, city, tips, field, threads, interactions=(), tasks=()) -> list[str]:
    """Link the introduction to examples that are present in this export."""
    samples = []
    for step, label in ((4025137, "光映广场找车位"), (4065203, "雨果寻找线人")):
        group = [row for row in city if _contact_label(row, step)]
        if len(group) > 1 and all(r["routes"].get(s) for r in group for s in ("F", "M")):
            link = _sides(group[0]["chapter"], task_anchor(step), group[0]["routes"])
            samples.append(f"- {label} · 按交谈对象补读　{link}")
    for task in tasks:
        if not (visit := task.get("partner_visit")) or not all(visit["routes"].get(k) for k in ("F", "M")):
            continue
        if any(
            letter.get("meeting") == task["step"] and all(letter["routes"].get(k) for k in ("F", "M"))
            for other in tasks
            if other["step"] == visit["invitation"] and other["chapter"] == task["chapter"]
            for letter in other["letters"]
        ):
            link = _sides(task["chapter"], task_anchor(visit["invitation"]), visit["routes"])
            samples.append(f"- {visit['name']}的邀约私信、会面步骤与信赖回忆　{link}")
    for row in entries:
        if not all(row.get("routes", {}).values()):
            continue
        switch = row.get("battle_link", {}).get("level_cue", {}).get("transfer")
        if switch and row.get("between"):
            link = _sides(row["chapter"], f"entry-{row['episode']}-{row['position']}", row["routes"])
            samples.append(f"- 《{row['episode_name']}》的跨区域演出与转场　{link}")
    for step, label in ((10020261, "地铁空洞搜救与治安官再会"), (10020264, "第二次搜救的关卡交互")):
        rescue = next(
            (
                r
                for r in interactions
                if r["step"] == step
                and all(r["routes"].values())
                and any(k.startswith("EX_TGS_Chat") for k in r["routes"]["F"])
            ),
            None,
        )
        if rescue:
            samples.append(f"- {label}　" + _sides(rescue["chapter"], anchor(rescue), rescue["routes"]))
    if departure := next(
        (r for r in city if any(a.get("departure") for s in r["sources"] for a in s["actions"])), None
    ):
        link = _sides(departure["chapter"], city_anchor(departure["media"]), departure["routes"])
        samples.append(f"- 出发或稍等的选项与相关委托（场景线索）　{link}")
    if investigation := next((v for v in interactions if v.get("waits") and all(v["routes"].values())), None):
        link = _sides(investigation["chapter"], anchor(investigation), investigation["routes"])
        samples.append(f"- 调查现场的交互、小游戏和线索汇合　{link}")
    if closing := next(
        (
            v
            for v in city
            if any(
                mark["action"] == "journey" and mark["scope"] == "step" and mark["conditional"]
                for x in v["sources"]
                for mark in x["actions"]
            )
        ),
        None,
    ):
        link = _sides(closing["chapter"], city_anchor(closing["media"]), closing["routes"])
        samples.append(f"- 睡前选项、绳网帖子和旅程奖励　{link}")
    if entry := next((v for v in entries if v.get("between") and all(v["routes"].values())), None):
        label = entry["episode_name"]
        link = _sides(entry["chapter"], f"entry-{entry['episode']}-{entry['position']}", entry["routes"])
        samples.append(f"- 《{label}》的战斗现场对白　{link}")
    for part in parts:
        sms = part.get("message_groups", {})
        if not all(sms.get(s) and sms[s][0]["thread"] in threads for s in ("F", "M")):
            continue
        senders = [threads[sms[s][0]["thread"]][0].get("sender") for s in ("F", "M")]
        sender = senders[0] if senders[0] and senders[0] == senders[1] else ""
        link = _sides(part["chapter"], f"part-{part['part']}", part["routes"], appendix=True)
        samples.append(f"- {sender}短信与回复选项（独立对话）　{link}")
        break
    exits = {v["media"] for v in tips if v["when"] == "exit"}
    if chat := next(
        (
            v
            for v in city
            if v["media"] in exits
            and any(
                a.get("conditional") and a["action"] == "exit"
                for source in v["sources"]
                for a in source["actions"]
            )
        ),
        None,
    ):
        link = _sides(chat["chapter"], city_anchor(chat["media"]), chat["routes"])
        samples.append(f"- 主城选项与转场（场景补读）　{link}")
    groups = [r for r in field if r.get("threshold_group")]
    if groups:
        example = max(groups, key=lambda r: len(r["threshold_group"]["nodes"]))
        link = _sides(example["chapter"], threshold_anchor(example), example["routes"])
        samples.append(f"- 同一目标在不同生命值下的行进对白　{link}")
    return ["## 选一段试读", "", *samples, ""] if samples else []


def scene_comparisons(index, chapter: str, entries: list[dict], parts: list[dict], story: list[dict]):
    """Compare only by exact scene identity. Keep all matching replay positions.

    A residual key in a scene does not imply an additional line of dialogue,
    a discarded draft, a specific position, or even a previous version.
    """
    scenes = {r["line_id"]: SceneKey.from_record(r) for r in story}
    active = defaultdict(list)
    for row in entries:
        if row["kind"] != "GalGame":
            continue
        item = index.media[row["entry"]["media"]]
        if "dialogue" not in item:
            continue
        # A replay can cover several scenes. Deduplicate without letting
        # hash iteration choose which scene appears first in the table.
        counts = Counter(scenes[k] for k in dict.fromkeys(item["lines"]) if k in scenes)
        for scene, count in counts.items():
            active[scene].append((row, count))

    used = {k for item in index.media.values() for k in item["lines"] if k in scenes}
    other = defaultdict(list)
    for part in parts:
        if part["mode"] != "source":
            continue
        ids = [key for key in part["lines"] if key not in used]
        if not ids:
            continue
        scene = scenes[ids[0]]
        if scene not in active or any(scenes[key] != scene for key in ids):
            continue
        part["same_scene"] = {
            "unreferenced": ids,
            "entries": [
                {"episode": entry["episode"], "position": entry["position"]} for entry, _ in active[scene]
            ],
        }
        other[scene].append(part)
    if not other:
        return [], Counter()
    result = [
        "## 同一场景里的不同原文",
        "",
        "左侧列出回放脚本实际引用的主线原文，右侧列出同一目录场景内没有匹配到演出的文字。"
        "只按章节、文本类型和场景编号三项完全一致的记录对照。右侧文字是否曾经播放仍待核实。",
        "",
        "| 场景 | 回放引用 | 目录另存 |",
        "| --- | --- | --- |",
    ]
    stats = Counter(compare_scenes=len(other))
    for scene, positions in active.items():
        if scene not in other:
            continue
        occurrences = []
        for row, count in positions:
            title = (row["entry"].get("name") or row["episode_name"]).replace("|", r"\|")
            entry = f"entry-{row['episode']}-{row['position']}"
            occurrences.append(f"《{title}》 {count} 行 " + _sides(chapter, entry, row["routes"]))
        sources = []
        for part in other[scene]:
            keys = set(part["same_scene"]["unreferenced"])
            stats["compare_lines"] += len(keys)
            sides = {s: keys.intersection(values) for s, values in part["routes"].items()}
            sources.append(f"{len(keys)} 行 " + _sides(chapter, f"part-{part['part']}", sides, appendix=True))
        result.append(
            f"| `{scene.chapter} / {scene.scene}` | {'<br>'.join(occurrences)} | {'<br>'.join(sources)} |"
        )
    return result, stats


def chapter_book(view, plan, story, chapter: str, order: list[str], chats: list[dict]) -> str:
    """Keep navigation outside the transcript and the standalone CLI."""
    side = view.side
    other, label = ("M", "哲") if side == "F" else ("F", "铃")
    number = order.index(chapter)
    links = [
        "[返回目录](README.md)",
        "[章节衔接](progress.md)",
        "[按任务查找](city-tasks.md)",
        f"[切换到{label}]({chapter}-{other}.md)",
        f"[待定位原文]({chapter}-unplaced-{side}.md)",
        f"[核查缺口]({chapter}-gaps.md)",
    ]
    if number:
        links.insert(0, f"[上一章]({order[number - 1]}-{side}.md)")
    if number + 1 < len(order):
        links.append(f"[下一章]({order[number + 1]}-{side}.md)")
    if chapter == "Chapter070" and view.index.diagnostics.get("epilogue_route", {}).get("steps"):
        links.append(f"[主城交互与剧情顺读](Chapter070-route-{side}.md)")
    nav = " · ".join(links)
    view.anchors = True
    city_navigation(view, chats, plan.episodes)
    positions = defaultdict(list)
    for eid in plan.episodes:
        for pos, entry in enumerate(view.index.episodes[eid]["entries"]):
            if token := entry.get("media"):
                positions[token].append(f"entry-{eid}-{pos}")
    view.replay_links = {t: items[0] for t, items in positions.items() if len(items) == 1}
    headline, _, *body = view.chapter(plan, story)
    locations = [f"[{view.index.episodes[e]['name'] or '未命名回放'}](#episode-{e})" for e in plan.episodes]
    return "\n".join([headline, "", nav, "", "　·　".join(locations), "", *body, "", nav])
