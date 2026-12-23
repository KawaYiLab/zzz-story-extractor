"""A short page per chapter: every scene outline in reading order, both protagonists together."""

from __future__ import annotations

import re
from collections import defaultdict

from .season_book import SeasonBook

_PLACED = {"script_call", "task_order", "replay_order"}
_CAST = "　出场："
_WORDS = re.compile(r"哲|铃|哥哥|妹妹|兄长|他|她")


def _same(first: str, second: str) -> bool:
    return _WORDS.sub("", first) == _WORDS.sub("", second)


def _cast(book: SeasonBook, token: str) -> str:
    rows = [book.view.lines[k] for k in book.index.media[token]["lines"] if k in book.view.lines]
    return "、".join(dict.fromkeys(r["speaker"] for r in rows if r.get("speaker")))


def _missing(book: SeasonBook, token: str) -> str:
    """Cutscenes rarely have an outline, yet often carry the turning point. Their subtitles are short enough to quote."""
    item = book.index.media[token]
    caption = ""
    if token in book.where:
        eid, pos = book.where[token]
        caption = " ".join((book.index.episodes[eid]["entries"][pos].get("description") or "").split())
    if cast := _cast(book, token):
        return f"（没有提纲，回放说明）{caption}{_CAST}{cast}" if caption else f"（没有提纲）出场：{cast}"
    lines = [" ".join(book.view.lines[k]["text"].split()) for k in item["lines"] if k in book.view.lines]
    if not lines:
        if caption:
            return f"（没有提纲{'' if item['lines'] else '和字幕'}，回放说明）{caption}"
        return "（没有提纲，见原文）" if item["lines"] else "（过场动画，没有提纲和字幕）"
    kind = {"Video": "过场字幕", "Timeline": "过场字幕", "Comic": "漫画对白"}.get(item["kind"], "对白")
    return f"（没有提纲，以下为{kind}原文，数据未标说话人）" + " / ".join(lines)


def _scene(token: str, books: dict[str, SeasonBook], shown: dict[str, set]) -> tuple[str, str] | None:
    """Name and outline of a scene. Scenes the player sees in only one route are marked."""
    sides = [s for s in books if token in shown[s]]
    book = books[sides[0]]
    outline = book.outlines.get(token)
    if not outline and token not in book.where:
        return None
    name = book.names.get(token) or book.index.media[token].get("title", "").strip("「」") or "未命名"
    text = outline or _missing(book, token)
    if len(sides) == 1:
        return f"《{name}》（仅{'铃' if sides[0] == 'F' else '哲'}视角）", text
    other = books[sides[1]].outlines.get(token)
    if outline and other and not _same(outline, other):
        text += f"（哲视角：{other}）"
    return f"《{name}》", text


def goal(view, key: int) -> str | None:
    """A target and its quest log entry, which often sums up what has just happened."""
    title = view.title(key)
    note = view.note(key)
    if "无目标文字" in title:
        return f"- 任务说明：{note}" if note else None
    return f"- 目标「{title}」" + (f"：{note}" if note and note != title else "")


def _list(tokens, books, shown) -> list[str]:
    """Consecutive parts of one scene share an outline. One replay caption can cover several scenes."""
    groups, caption = [], None
    for scene in filter(None, (_scene(t, books, shown) for t in tokens)):
        head, mark, cast = scene[1].partition(_CAST)
        if mark and head == caption:
            scene = (scene[0], f"（同一段说明）出场：{cast}")
        caption = head if mark else None
        if groups and groups[-1][1] == scene[1]:
            groups[-1][0].append(scene[0])
        else:
            groups.append(([scene[0]], scene[1]))
    return [f"- {''.join(names)}：{text}" for names, text in groups]


def chapter_outline(books: dict[str, SeasonBook]) -> list[str]:
    """Join the rows both pages recorded. The pages have to be written first."""
    first = books["F"]
    shown = {s: {t for r in b.rows for t in r["media"]} for s, b in books.items()}
    rows = {s: [r for r in b.rows if r["basis"] in _PLACED] for s, b in books.items()}
    # Both routes share the sequence, so scenes only the other route shows are found by their step or replay range.
    # Several rows can share a range. Scenes in both routes always keep the place of the first page.
    match = defaultdict(list)
    for row in rows["M"]:
        only = [t for t in row["media"] if t not in shown["F"]]
        match[row["kind"] == "replay", row.get("step"), row.get("after"), row.get("before")].extend(only)
    done, section, targets = set(), None, []
    label = first.story[0]["chapter_label"]
    result = [
        f"## {label} · 剧情脉络",
        "",
        f"> {label}的剧情脉络，按任务和回放的先后排列。目标后面是游戏的任务说明，《》后面是游戏自带的场景提纲，都不是台词，其中的「我」指主角。没有提纲的场景列出回放目录里的说明，过场直接引用字幕。完整原文见读本 {first.chapter}。"
        "两位主角的提纲只差称呼时，列铃视角。",
        "",
    ]

    def flush():
        if targets:
            result.extend([*dict.fromkeys(targets), ""])
            targets.clear()

    for row in rows["F"]:
        step = row.get("step")
        if step is not None:
            name = first.index.steps[step]["parent_name"] or "关联任务"
            if name != section:
                flush()
                section = name
                # The search counts lines, and a long chapter with its name in one line would lose to short pages.
                result.extend([f"### {name}（{label}）", ""])
            if text := goal(first.view, step):
                targets.append(text)
        key = (row["kind"] == "replay", step, row.get("after"), row.get("before"))
        tokens = [t for t in dict.fromkeys([*row["media"], *match.get(key, ())]) if t not in done]
        done.update(tokens)
        if scenes := _list(tokens, books, shown):
            flush()
            if row["kind"] == "replay":
                result.extend(["（以下按回放目录排入，对应的任务目标未确认）", ""])
            result.extend([*scenes, ""])
    flush()
    rest = [t for t in first.outlines if t not in done and any(t in shown[s] for s in books)]
    rest += [t for t in books["M"].outlines if t in shown["M"] and t not in done and t not in rest]
    if rest:
        result.extend(["### 先后未确认的场景", "", *_list(rest, books, shown), ""])
    return result
