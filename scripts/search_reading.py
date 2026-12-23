"""Player-facing sections for the format-1 Markdown index. Keep local verification pages separate."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import replace

from zzz_story.clean import catalog_text
from zzz_story.playback.branch_outpost import outpost_text
from zzz_story.playback.branch_view import conversation_text, unassigned_page
from zzz_story.playback.city_goals import objective_context
from zzz_story.playback.epilogue_book import section_body
from zzz_story.playback.legacy_letters import thread_note
from zzz_story.playback.preview import _QUESTS, letter_text, notice_text
from zzz_story.sources.reviewed import digest

from .chapter_reviews import CHAPTERS
from .history_detours import assignment_text

REPORT = "season-reading-report.jsonl"
_SIDES = {"F": "铃", "M": "哲"}


def source_digest(reader):
    playback = reader.manifest["playback"]
    return digest([playback["sha256"], playback["diagnostics"]["data"]["manifest_sha256"],
                   *(reader.digest(name) for name in ("story.jsonl", "extra.jsonl", "supplement.jsonl", _QUESTS))])


def _body(lines):
    # The MCP serves individual lines without an HTML renderer. Keep the
    # beginning and end of every optional scene explicit in plain Markdown.
    depth = 0
    for line in lines:
        if m := re.fullmatch(r"<details><summary>(.+)</summary>", line):
            depth += 1
            yield f"**独立片段 · {m[1]}**"
        elif line == "</details>" and depth:
            depth -= 1
            yield "*独立片段结束*"
        elif line:
            yield line
    if depth:
        raise ValueError("顺读分支没有结束")


def _chapter(chapter, view, rows, bodies):
    label = CHAPTERS[chapter][0] if chapter in CHAPTERS else "第一季尾音下"
    if chapter == "Chapter070":
        bodies = [section_body(replace(view, explained_choices=False), row) for row in rows]
    for number, (row, body) in enumerate(zip(rows, bodies, strict=True), 1):
        if number != row["position"] or not any(body):
            raise ValueError(f"顺读缺段 {chapter}/{number}")
        yield f"## {label} · {number:02}　{row['title']} · {_SIDES[view.side]}视角"
        yield from _body(body)
        goals = list(dict.fromkeys(view.title(k) for k in row["steps"] if view.quests[k].get("target")))
        if goals:
            join = " 或 " if row.get("joins_at") else " · "
            yield "**相关目标**　" + join.join(goals)


def _tasks(view, branches, views, letters, notice, detours):
    # One article per connected fragment. An editorial gap is never a
    # successor, even if both objectives happen to have the same title.
    for group in branches:
        tasks = group["tasks"]
        titles = [view.title(t["step"]) for t in tasks if view.quests[t["step"]].get("target")]
        if not titles:
            continue
        label = tasks[0]["parent_name"] or "未标明所属任务"
        yield f"## {label} · 其他任务 · {titles[0]}"
        yield "*此处列出任务目标和原文说明，插入主线的位置未确定。*"
        for task in tasks:
            key = task["step"]
            quest = view.quests[key]
            if quest.get("target"):
                yield f"**{view.title(key)}**"
            if text := catalog_text(quest.get("description", "")):
                yield text
            for line in objective_context(view, key):
                if "多个前置目标" in line or "多个后续目标" in line:
                    yield line
        orders = [(t["family_order"]["guest"], t["family_order"]) for t in tasks if "family_order" in t]
        if order := group.get("promotion_order"):
            orders.append(("第一次声望晋升 · 绳之道Ⅰ", order))
        if order := group.get("outpost"):
            title = "区域巡防 · 罗兰的邀约与军方补给" if order["visit"] == "patrol" else "式舆防卫战 · 罗兰与作战桌"
            orders.append((title, order))
        for title, order in orders:
            for side, source in views.items():
                yield f"## {label} · {title} · {_SIDES[side]}视角"
                plain = replace(source, anchors=False, detail=False, explained_choices=False)
                yield from (line.rstrip() for line in _body(conversation_text(plain, order)))
                if not detours and (alt := group.get("outpost_alternative")):
                    yield f"## 式舆防卫战 · 另一种开场 · 蕾的电话录音 · {_SIDES[side]}视角"
                    yield from (line.rstrip() for line in _body(outpost_text(plain, alt, intro_only=True)))
        if notice and group.get("promotion_order"):
            yield from _body(notice_text(notice))
    phone = next((b["outpost_alternative"] for b in branches if "outpost_alternative" in b), None)
    for path in detours:
        for side, source in views.items():
            yield f"## {path['name']} · 独立委托 · {_SIDES[side]}视角"
            plain = replace(source, anchors=False, detail=False, explained_choices=False)
            yield from _body(assignment_text(plain, path, phone, search=True))
    data = view.index.diagnostics.get("season_conditions", {})
    for key in sorted({k for e in data.get("time_events", ()) for k in e.get("unassigned", ())}):
        if page := unassigned_page(view, key):
            yield page.replace("# ", "## 其他任务 · ", 1)
    for item in letters:
        group = item["group"]
        if group == 99007:
            yield "## 零号空洞 · 牧羊人的合作邀请"
            yield "*这封私信在主线中的位置未确定。*"
        else:
            yield "## 悠然插曲·意外的新顾客 · 月城柳来信谈录像带"
        yield thread_note(group)
        yield from _body(letter_text(item["route"]))


def _jsonl(rows):
    return "\n".join(json.dumps(row, ensure_ascii=False, separators=(",", ":")) for row in rows)


def search_documents(reader, sections, chapters, views, branches, records, ending, report, *,
                     detours=(), letters=(), notice=()):
    docs = {}
    for chapter, rows in chapters.items():
        if not rows:
            continue
        lines = ending if chapter == "Chapter070" else records[chapter + "-reading"]
        if not lines or not report["chapters"][chapter]["archive_exact"]:
            raise ValueError(f"双视角回放位置未核实 {chapter}")
        for side, view in views.items():
            text = _chapter(chapter, view, rows, sections.get((chapter, side)))
            docs[f"{chapter}-route-{side}.md"] = "\n\n".join(text)
        docs[chapter + "-route.jsonl"] = _jsonl(rows)
        docs[chapter + "-reading.jsonl"] = _jsonl(lines)
    if not docs:
        raise ValueError("没有可检索的顺读章节")
    plain = replace(views["F"], side=None, detail=False, anchors=False)
    tasks = "\n\n".join(_tasks(plain, branches, views, letters, notice, detours))
    if tasks:
        docs["season-objectives.md"] = tasks
    files = {k: hashlib.sha256((v.rstrip()+"\n").encode()).hexdigest() for k, v in docs.items()}
    docs[REPORT] = _jsonl([dict(report, search=dict(source=source_digest(reader), files=files))])
    return docs
