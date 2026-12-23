"""Outline of season one, on top of its reviewed reading order.

The scenes of its first chapters have no outline of their own. The quest log, the commission
briefs and the captions of the replay catalogue take that place, each under its own name.
"""

from __future__ import annotations

import re
from collections import defaultdict

from .archive import entry_kind
from .season_outline import goal

LABELS = {
    "Chapter00": "序章",
    "Chapter01": "第一季 第一章",
    "Chapter02": "第一季 第二章",
    "Chapter025": "第一季 第二章间章",
    "Chapter03": "第一季 第三章",
    "Chapter040": "第一季 第四章",
    "Chapter050": "第一季 第五章",
    "Chapter060": "第一季 尾音 上",
    "Chapter070": "第一季 尾音 下",
}
_NOTE = (
    "> {label}的剧情脉络，小节顺序来自任务链、回放目录和人工核对，没有确认的衔接在该节注明。"
    "「目标」和「委托」后面是游戏的任务说明，《》后面是游戏自带的场景提纲或回放简介，都不是台词。"
    "写法以铃为主角。完整原文见读本 {page}。"
)
_QUOTED = {"Video", "Timeline", "Comic"}


def commissions(step: dict, quests: dict) -> list[int]:
    """Commissions this step waits for."""
    found = [t.get("quest") for t in step["completion"]["terms"] if t.get("kind") == 3014 and t.get("state") == 3]
    return [k for k in found if k in quests and quests[k]["name"] and quests[k]["description"]]


def _flat(text: str | None) -> str:
    return " ".join((text or "").split())


def scene_text(row: dict, entry: dict, kind: str, lines: dict) -> tuple[str, str]:
    """The outline or caption of a scene, and what the caption leaves out."""
    rows = [lines[r["line_id"]] for r in row["lines"] if r["line_id"] in lines]
    if outline := next((_flat(r["scene_intro"]) for r in rows if r.get("scene_intro")), ""):
        return outline, ""
    caption = _flat(entry.get("description"))
    if not rows:
        return caption, "过场动画，没有字幕" if kind in _QUOTED else "战斗，没有对白"
    text = [_flat(r["text"]) for r in rows]
    cast = "、".join(dict.fromkeys(r["speaker"] for r in rows if r.get("speaker")))
    if kind in _QUOTED and not cast:
        return caption, "字幕原文，数据未标说话人：" + " / ".join(text)
    narration = [t for r, t in zip(rows, text, strict=True) if r.get("line_type") == "narration" and len(t) > 14]
    more = [f"出场：{cast}"] if cast else []
    if narration:
        more.append("旁白：" + " / ".join(narration))
    return caption, "；".join(more)


def _entry(index, archive: dict) -> dict:
    return index.episodes[archive["episode"]]["entries"][archive["position"]]


def season_one_outline(view, chapter: str, route: list[dict], reading: list[dict]) -> list[str]:
    index, quests, lines = view.index, view.quests, view.lines
    label = LABELS[chapter]
    result = [f"## {label} · 剧情脉络", "", _NOTE.format(label=label, page=f"{chapter}-route"), ""]
    scenes = defaultdict(list)
    for row in reading:
        if row["route"] == view.side and "archive" in row:
            scenes[row["section"]].append(row)
    done, previous = set(), None
    for section in route:
        body = []
        if note := section.get("note"):
            body.extend([f"*{note.strip('*')}*", ""])
        goals = []
        for key in section["steps"]:
            if text := goal(view, key):
                goals.append(text)
            for mission in commissions(index.steps[key], quests):
                if mission not in done:
                    done.add(mission)
                    goals.append(f"- 委托《{quests[mission]['name']}》：{view.note(mission)}")
        body.extend([*dict.fromkeys(goals), ""] if goals else [])
        listed = []
        for row in scenes[section["position"]]:
            token = row["media"]
            entry = _entry(index, row["archive"])
            if (token or entry["archive_id"]) in done:
                continue
            done.add(token or entry["archive_id"])
            caption, more = scene_text(row, entry, entry_kind(index, entry), lines)
            # One caption can cover a whole episode of scenes.
            shown = "" if caption == previous else caption
            previous = caption
            text = re.sub(r"(?<![。？！…」])$", "。", shown) + more if shown and more else shown or more
            name = _flat(entry.get("name")) or "未命名"
            listed.append(f"- 《{name}》" + (f"：{text}" if text else ""))
        body.extend([*listed, ""] if listed else [])
        result.extend([f"### {section['position']:02} {section['title']}（{label}）", "", *body])
    return result
