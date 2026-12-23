"""Cross-reference the two Anby conversations in the 3.4.0 reading copy only.

The quest graph and original dialogue retain their independent classifications.
"""

from __future__ import annotations

from zzz_story.playback.branch_progress import paired_check
from zzz_story.playback.city_route import require
from zzz_story.playback.reading_sources import source_scene

from .city_choices import _links
from .city_review import scene_links, task_record

# The reviewed route, including the choice to stay awake. The list is script
# traversal order for displaying choices, not the order of quest execution.
_SCENES = {
    30205092: ("夜里的私信", "01 02 04 05 06 07 08 09 10 11 12 13 14 15 16 17 18 19 03", None),
    30205093: ("次日的独白", "01 03 05", "02 04 06"),
    30205094: ("商量邀约", "02 03F 05 07 09 11 13", "01 03 04 06 08 10 12"),
    30205095: (
        "回家谈起赤字",
        "02 03F 05 06 08 10 12 14 15 18 16 20 22",
        "01 03 04 06 07 09 11 13 15 17 16 19 21",
    ),
}
_TASKS = {
    4025205: ("聊起昨晚的来信", [4025206]),
    4025206: ("发送邀约", [4025207]),
    4025207: ("玩具店附近会面", [4025208, 4025209]),
    4025208: ("打断安比的沉思", []),
    4025209: ("回家交谈", [4025210]),
    4025210: ("提升绳网等级", [10020304]),
    4025212: ("另一条同名任务", [10020304]),
    10020304: ("一起看电视", []),
}


def _match(tasks, locations):
    points = {}
    for key, (label, after) in _TASKS.items():
        task = tasks.get(key, {})
        if task.get("chapter") != "Chapter03" or task.get("city_path", {}).get("next") != after:
            return {}
        points[key] = (label, task["chapter"], f"step-{key}")
    first, other = tasks[4025205], tasks[4025212]
    if first["city_path"]["label_key"] != other["city_path"]["label_key"] or first["title"] != other["title"]:
        return {}
    letters = tasks[4025206].get("letters", ())
    visit = tasks[4025207].get("partner_visit", {})
    if (
        len(letters) != 1
        or letters[0].get("group") != 200014
        or letters[0].get("meeting") != 4025207
        or visit.get("parent") != 10050062
        or visit.get("name") != "安比"
        or visit["memory"]["media"] != "perform:10040001"
        or any(not letters[0]["routes"].get(s) or not visit["routes"].get(s) for s in ("F", "M"))
    ):
        return {}
    for key, (label, f, m) in _SCENES.items():
        token = f"perform:{key}"
        if token not in locations:
            return {}
        chapter, page, anchor, row = locations[token]
        if chapter != "Chapter025" or page != "Chapter025-unplaced" or row["media"] != token:
            return {}
        for side, suffixes in (("F", f), ("M", m or f)):
            expected = [f"CH025_MainChat_{key % 100:04}_00{s}" for s in suffixes.split()]
            if row["routes"].get(side) != expected:
                return {}
            if key == 30205092 and row.get("message_groups", {}).get(side) != [
                {"thread": 1025002, "after": "CH025_MainChat_0092_0011"}
            ]:
                return {}
        points[key] = (label, page, anchor)
    return points


def _navigation(points, documents):
    # Each link is a reading suggestion; never add a next edge to a task.
    links = {
        30205092: (30205093, 4025205),
        30205093: (30205092, 30205094),
        30205094: (4025205, 4025206),
        30205095: (4025207, 4025209),
        4025205: (30205092, 30205093, 30205094),
        4025206: (30205094, 4025207),
        4025207: (4025208, 4025209),
        4025209: (30205095, 4025207),
        4025212: (4025205, 10020304),
    }
    updates = {}
    for side in ("F", "M"):
        for key, related in links.items():
            _, page, anchor = points[key]
            file = f"{page}-{side}.md"
            source = updates.get(file, documents.get(file, ""))
            marker = f'<a id="{anchor}"></a>\n\n'
            if source.count(marker) != 1:
                return False
            head, tail = source.split(marker)
            heading, sep, body = tail.partition("\n\n")
            if not sep or not heading.startswith(("### ", "- ")):
                return False
            nav = ["[安比的困扰 · 对照阅读](city-choices.md#anby-visit)"]
            for target in related:
                label, dest, to = points[target]
                path = "" if dest == page else f"{dest}-{side}.md"
                nav.append(f"[{label}]({path}#{to})")
            note = "　*对白触发待核实*" if any(k in _SCENES for k in (key, *related)) else ""
            updates[file] = head + marker + heading + sep + " · ".join(nav) + note + sep + body
    documents.update(updates)
    return True


def partner_review(version, tasks, locations, documents):
    if version != "3.4.0":
        return []
    by_id = {s["step"]: s for s in tasks}
    points = _match(by_id, locations)
    if not points or not _navigation(points, documents):
        return []

    def link(key):
        _, page, anchor = points[key]
        return _links(page, anchor)

    rows = [
        '<a id="anby-visit"></a>',
        "",
        "## 安比的困扰 · 从夜间来信到玩具店会面",
        "",
        "安比半夜问起数学，第二天绳匠才主动约她出来。两次私信各有自己的选项。"
        "这段任务属于第二章间章，通向第三章的几条分支收在第三章任务页。",
        "",
        "下表按情节对照。四段主城对白仍留在第二章间章的待定位原文里，具体由哪一步触发尚未核实。",
        "",
        "| 情节 | 任务和原文 | 可以核对的内容 |",
        "| --- | --- | --- |",
        f"| 夜里收到消息 | {link(30205092)} | 选「健康作息，睡了」才会打开安比的私信。另一项是暂时不睡。 |",
        f"| 次日找家人商量 | 独白 {link(30205093)} · 对话 {link(30205094)} · 任务 {link(4025205)} | 提起昨夜的消息，建议直接约安比见面。 |",
        f"| 发出邀约 | {link(4025206)} | 两项末尾回复都指向同一条空记录。任务检查会面委托已开始。 |",
        f"| 与安比会面 | {link(4025207)} | 含三个任务目标和信赖回忆《永远年轻，永远相信》。公开录像中，回忆的对白在第三个目标播放。 |",
        f"| 回家交谈 | 任务 {link(4025209)} · 对话 {link(30205095)} | 回家后谈起狡兔屋的赤字和房租。 |",
        "",
        f"**会面后的分支**　「打断安比的沉思」{link(4025208)} 和「回家交谈」都是会面的后继。"
        "前者与会面委托的末步同名，没有证据说明会重复对话，也不能把两个后继串成先后两步。",
        "",
        f"**同名任务的另一条走法**　另一个「聊聊安比发来的消息」{link(4025212)} 直接连到「一起看电视」{link(10020304)}。"
        f"回家交谈的分支经过「提升绳网等级」{link(4025210)} 才到这里。",
        "",
    ]
    if any(rule["step"] == 225080101 for rule in by_id[4025207]["partner_visit"]["alternative_checks"]):
        rows.extend(
            [
                "《安比的拜访》也关联同一组邀约和回忆。另有一项进度检查，满足《安比的拜访》的会面已完成、"
                "或幕间的回家交谈已开始，两者之一即可。不能据此判断两条路线都会播放。",
                "",
            ]
        )
    return rows


def partner_review_records(version, tasks, locations):
    """Structured cross-chapter evidence for the Chapter025 Anby route."""
    if version != "3.4.0":
        return []
    by_id = {s["step"]: s for s in tasks}
    points = _match(by_id, locations)
    if not points:
        return []
    route_tasks = {k: by_id[k] for k in _TASKS}
    result = []
    for key, (label, after) in _TASKS.items():
        task = by_id[key]
        row = task_record(route_tasks, key)
        row.update(
            method="manual_review", review_status="context_only", context_only=True,
            trigger_verified=False, trigger_evidence="cross_chapter_task_chain_without_scene_caller",
            route="anby_visit", title=label, related=list(after), source="city-tasks.jsonl",
            notes="任务链、私信配置、会面条件和原文位置交叉核对，实际对白发起方式仍待确认。",
            tasks=[dict(step=key, chapter=task["chapter"], parent=task["parent"],
                        previous=task.get("previous"), next=task.get("next"),
                        city_targets=row["city_targets"], city_path=task["city_path"],
                        direct_calls=row["direct_calls"])],
        )
        result.append(row)
    for key, (label, _, _) in _SCENES.items():
        token = f"perform:{key}"
        location = locations[token]
        links = scene_links(location)
        source = location[3]
        result.append(dict(
            record_type="scene", step=None,
            method="manual_review", review_status="context_only", context_only=True,
            trigger_verified=False, trigger_evidence="dialogue_location_without_task_caller",
            route="anby_visit", chapter="Chapter025", media=token,
            title=label, links=links, link=links["F"], routes=source["routes"],
            source="unplaced.jsonl",
            sources=[dict(file="unplaced.jsonl", chapter="Chapter025", part=source["part"], media=token)],
            evidence=dict(dialogue="routes_preserved", task_path="cross_chapter_comparison"),
            notes="对白保留在第二章间章原文，任务触发关系未确认。",
        ))
    return result


def branch_partner_comparisons(index, routes, keys, review):
    """Reuse the version-specific cross-check, never infer a caller from a nearby task."""
    items = [r for r in review if r.get("route") == "anby_visit"]
    if not items or not (set(_TASKS) - {10020304}) <= keys:
        return
    tasks = {r["step"]: r for r in items if r["record_type"] == "task"}
    scenes = {r["media"]: r for r in items if r["record_type"] == "scene"}
    pair = paired_check(index, 4025207)
    if (
        len(items) != len(_TASKS) + len(_SCENES)
        or set(tasks) != set(_TASKS) or set(scenes) != {f"perform:{n}" for n in _SCENES}
        or any(not r.get("context_only") or r.get("trigger_verified") is not False for r in items)
        or any(tasks[k]["city_path"] != index.steps[k]["city_path"] for k in tasks)
        or not pair or pair["kind"] != "visit" or pair["previous"] != 4025206
        or pair["group"] != 200014 or pair["quest"] != 10050062
    ):
        return
    # The last scene belongs in the comparison for one of the two possible exits.
    for number, (title, _, _) in _SCENES.items():
        token = f"perform:{number}"
        row = scenes[token]
        key = 4025209 if number == 30205095 else 4025205
        facts = dict(
            source="Chapter025-review.jsonl", links=row["links"], title=title, route=row["route"],
            compare_with=key, context_only=True, trigger_verified=False,
        )
        scene = source_scene(index, token, routes, {"manual_review": facts})
        require(scene["routes"] == row["routes"], "安比的邀约对照与原文不符")
        yield key, scene
