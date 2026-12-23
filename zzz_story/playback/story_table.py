"""The table of all stories, so that a reader can find one by name and see what comes before it."""

from __future__ import annotations

import json
from pathlib import Path

from .season_book import for_side
from .stories import KINDS, RELEASES, unscripted
from .story_book import between, opening

VIDEOS = Path(__file__).with_name("story_videos.json")
_TIMELINE = "主线的先后，以及其他故事的开放顺序。主线委托按箭头和行的先后依次进行。「此后开放」的故事最早在那里能玩到，之后随时可以做，彼此之间也没有先后，除非总表另有说明。活动的开启条件往往只是一道通用门槛，不代表故事紧接着这里发生；标了「才上线」的能看出是后来的版本加的。两种依据都没有的故事不在这里，见「与主线的先后未确认」。"
# A search for a chapter finds this table too. Naming the outline in full here would rank the table above it.
_ASIDE = "> 只列主线以外的故事，主线本身的经过见这一章的脉络篇。"
_HEAD = [
    "| 故事 | 类型 | 主要人物 | 与主线的先后 | 有先后依据的原文 |",
    "| --- | --- | --- | --- | --- |",
]


def _row(story, place, count, book) -> str:
    speakers = {}
    for row in book.story:
        if (name := row.get("speaker")) and name not in {"铃", "哲", "？？？", "???"}:
            speakers[name] = speakers.get(name, 0) + 1
    cast = "、".join(sorted(speakers, key=speakers.get, reverse=True)[:5]) or "—"
    placed = sum(count[k] for k in ("script_call", "task_order", "replay_order", "trust_level", "trust_number", "trust_list"))
    matched = count["quest_text"] + count["trust_text"]
    numbered = f"，另 {matched} 行按内容认出属于哪个任务" if matched else ""
    numbered += f"，另 {count['scene_number']} 行按编号排" if count["scene_number"] else ""
    return f"| {story.title}（{story.key}） | {KINDS[story.kind]} | {cast} | {place[1]} | {placed} / {count['total']} 行{numbered} |"


def timeline(stories, stats: list[tuple]) -> list[str]:
    """The whole main line on one page, with the stories that open after each commission."""
    released = {text: version for version, text in RELEASES.items()}
    released |= dict.fromkeys(("序章", "第一季 第一章", "第一季 第二章", "第一季 第三章"), "1.0")

    def version_of(label):
        return next((v for text, v in released.items() if label and label.startswith(text)), "")

    opened, told = {}, {}
    for story, *_ in stats:
        places = {q: p for q in story.quests if (p := stories.place(q))}
        if places:
            start = opening(stories, story, places)[0]
            first = places[start].quest
            low, high = story.between or (story.version, story.version)
            late = list(RELEASES).index(low) > list(RELEASES).index(version_of(stories.chapter(first)) or low) if low else False
            when = low if low == high else f"{low} 到 {high}"
            notes = [f"还要先完成{names}"] if (names := between(stories, story, start)) else []
            if late:
                notes.append(f"{'' if story.version else '约 '}{when} 版本才上线")
            opened.setdefault(first, []).append(story.label + (f"（{'，'.join(notes)}）" if notes else ""))
        elif clue := stories.said(story):
            told.setdefault(clue["chapter"], []).append(story.label)
    chapters = []
    for quest in stories.access["main_order"]:
        label, name = stories.chapter(quest), stories.name(quest)
        if not chapters or chapters[-1][0] != label:
            chapters.append((label, []))
        names = chapters[-1][1]
        # one commission may be split into several quests of the same name
        if name and (not names or names[-1][0] != name):
            names.append((name, []))
        if names:
            names[-1][1].extend(opened.get(quest, ()))
    result = ["", "## 故事总表 · 全部剧情先后一览", "", f"> {_TIMELINE}", ""]
    for label, names in chapters:
        if not names:
            continue
        version = version_of(label)
        result.extend([f"### {label or '章节未确认'}" + (f"（{version} 版本上线）" if version else ""), ""])
        line = ""
        for name, extra in names:
            line += ("" if not line else " → ") + f"《{name}》"
            if extra:
                result.extend([f"- {line}", f"  - 此后开放：{'、'.join(extra)}"])
                line = ""
        if line:
            result.append(f"- {line}")
        if label in told:
            result.append(f"- 没有开启条件，但文本里说到了这一章的事，所以不早于它：{'、'.join(told[label])}")
        result.append("")
    return result


def story_table(stories, stats: list[tuple]) -> str:
    """Grouped by the main chapter that opens them, in the order of the main line."""
    result = [
        "# 全部故事总表",
        "",
        "> 主线以外的全部故事，按开放时的主线进度排列。先后依据是任务的开启条件，说明最早何时能玩到；没有查到条件、但文本里说到主线某件事的，单列为「按文本内容推断」；两样都没有的列在最后，不猜，其中有上线版本线索的按版本排在前面。",
        "",
    ]
    result.extend(timeline(stories, stats))
    section = None
    for story, place, count, book in stats:
        quests = [p for q in story.quests if (p := stories.place(q))]
        chapter = min(quests, key=lambda p: p.order).chapter if quests else None
        clue = None if chapter else stories.said(story) or stories.awaits(story)
        title = "信赖事件，取得代理人之后按信赖等级开放" if story.kind == "trust" else f"{chapter}期间或之后开放" if chapter else "没有开启条件，按文本内容推断" if clue else "与主线的先后未确认"
        if title != section:
            section = title
            result.extend(["", f"## 故事总表 · {title}", "", *([_ASIDE, ""] if chapter else []), *_HEAD])
        result.append(_row(story, place, count, book))
    return "\n".join(result).rstrip() + "\n"


# What the catalogue of texts holds beside the stories. None of it has a fixed place in time.
_OTHERS = {
    "hollow": ("空洞事件", "在空洞里随机遇到的事件和对话，没有固定先后。"),
    "other": ("街头、周常和其他对白", "没有归到某个故事的对白。名字带章节的只说明文本属于那一章的制作批次，章内先后未确认。"),
    "legacy": ("旧版文本", "早期版本用过、现在的任务已经不再调用的对白。内容可能和现行剧情不一致，引用时要说明是旧版。"),
}
_LORE = [
    ("手机短信、绳网私信", "lore/interknot/02_绳网私信与手机短信.md", "同一段对话内有先后，不同对话之间没有。"),
    ("邮件、生日祝福", "lore/interknot/04_邮件档案与生日祝福.md", "没有先后。"),
    ("报刊新闻、社区热议", "lore/interknot/03_报刊亭新闻与社区热议.md", "没有先后。"),
    ("路人闲聊", "lore/street/01_街区路人与市井闲聊.md", "没有先后。"),
    ("代理人档案、好感对话", "lore/agents/", "互动之间、和主线之间的先后都未确认。"),
    ("录像带、影评、观影约会", "lore/cinema/", "没有先后。"),
    ("世界观词条、以骸图鉴、成就", "lore/glossary/", "没有先后。"),
    ("音擎、驱动盘、邦布、名片说明", "lore/equipment/", "没有先后。"),
    ("任务日志的目标和说明", "lore/interknot/任务步骤.md", "同一任务内按步骤排。"),
]


_VIDEO = 4
_LOOSE = "没有查到这段视频在哪里播放，可能是片头、预告或活动过场。编号只说明它和哪一章一起制作，不能据此判断剧情先后。字幕没有标说话人。"
_RECAP = "没有查到这段视频在哪里播放，编号和{label}同一批。{note}字幕没有标说话人。"
_CLIPS = "这些过场是按编号和内容对应到这个活动的，没有查到由哪个任务播放。字幕没有标说话人。"


def _group_rows(groups: dict[str, list[dict]], asides: dict[str, dict]) -> list[str]:
    result = ["| 名称 | 分组 | 行数 | 说话最多的人 |", "| --- | --- | --- | --- |"]
    for group, rows in sorted(groups.items(), key=lambda p: -len(p[1])):
        count = {}
        for row in rows:
            if (name := row.get("speaker")) and name not in {"铃", "哲", "？？？", "???"}:
                count[name] = count.get(name, 0) + 1
        cast = "、".join(sorted(count, key=count.get, reverse=True)[:5]) or "—"
        name = asides[group]["title"] if group in asides else rows[0]["chapter_label"]
        result.append(f"| {name} | {group} | {len(rows)} | {cast} |")
    return result


def _videos(rows: list[dict], placed: set[str]):
    """The videos that no reading shows, each with what the review found out about it."""
    known = {(v["chapter"], v["scene"]): v for v in json.loads(VIDEOS.read_text(encoding="utf-8"))}
    scenes = {}
    for row in rows:
        if row["family"] in {"CS", "Timeline"}:
            scenes.setdefault((row["chapter"], str(row["scene"])), []).append(row)
    for key, lines in scenes.items():
        # a few stray lines are the other wording of a scene that is already there
        if len(lines) < _VIDEO or any(r["line_id"] in placed for r in lines):
            continue
        text = " / ".join(dict.fromkeys(" ".join(for_side(r["text"], "F").split()) for r in lines))
        yield known.get(key, {}), lines[0]["chapter_label"], key[1], text


def event_clips(rows: list[dict], placed: set[str], groups: tuple[str, ...]) -> list[str]:
    """Cutscenes of one event, which the files keep among the videos of a main chapter."""
    clips = [text for video, *_, text in _videos(rows, placed) if video.get("group") in groups]
    return ["### 过场视频的字幕", "", _CLIPS, "", *(f"- {t}" for t in clips), ""] if clips else []


def loose_videos(rows: list[dict], placed: set[str]) -> list[str]:
    """The rest of these videos. Some recap a whole season in the words of the game."""
    result = []
    for video, label, scene, text in _videos(rows, placed):
        if "group" in video:
            continue
        title = f"{video['title']}（视频字幕 {scene}）" if video else f"{label} · 视频字幕 {scene}（没有查到播放位置）"
        note = _RECAP.format(label=label, note=video["note"]) if video else _LOOSE
        result.extend([f"## {title}", "", f"> {note}", "", text, ""])
    return result


def other_table(rows: list[dict], main: list[dict] = (), placed: set[str] = frozenset(),
                asides: dict[str, dict] | None = None) -> str:
    """Everything that is no story: what there is, where to look, and that it has no fixed order."""
    asides = asides or {}
    domains = {k: {} for k in _OTHERS}
    for row in rows:
        domain = "other" if row["chapter"] in asides else row["chapter"].partition(".")[0]
        if domain in domains:
            domains[domain].setdefault(row["chapter"], []).append(row)
    result = [
        "# 其余文本总表",
        "",
        "> 主线和各个故事以外的文本。都能在原始场景或资料里搜到，但没有固定先后，不要推测它们发生在哪一章前后。",
        "",
    ]
    for domain, groups in domains.items():
        if groups:
            name, note = _OTHERS[domain]
            result.extend([f"## 其余文本 · {name}", "", f"> {note}", "", *_group_rows(groups, asides), ""])
    result.extend(["## 其余文本 · 资料", "", "| 内容 | 位置 | 先后 |", "| --- | --- | --- |"])
    result.extend(f"| {name} | {path} | {note} |" for name, path, note in _LORE)
    unused = unscripted(list(main))
    left = {}
    for row in main:
        if placed and row["line_id"] not in placed:
            count = left.setdefault(row["chapter"], dict(label=row["chapter_label"], unused=0, scripted=0, other=0))
            count["unused" if row["line_id"] in unused else "scripted" if row.get("perform") else "other"] += 1
    if left:
        result.extend(["", "## 其余文本 · 主线章节里没进读本的对白", "",
                       "> 主线的剧情演出都在读本里，这里是剩下的。「没有任务触发」是有演出脚本、但没查到由哪个任务触发的对白，多是街头对话，章内先后未确认。"
                       "「脚本没有引用」的行只在文本表里，可能是改稿前的台词，不能当作游戏里出现过的对白引用。"
                       "「其他」是没有查到播放位置的字幕、提示和漫画对白。", "",
                       "| 章节 | 分组 | 没有任务触发 | 脚本没有引用 | 其他 |", "| --- | --- | --- | --- | --- |"])
        result.extend(f"| {v['label']} | {k} | {v['scripted']} | {v['unused']} | {v['other']} |" for k, v in left.items())
        result.extend(["", *loose_videos(list(main), placed)])
    return "\n".join(result).rstrip() + "\n"
