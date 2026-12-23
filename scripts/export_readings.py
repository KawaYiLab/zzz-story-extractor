"""Export continuous readings for season two or three, one page per chapter and protagonist."""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from zzz_story.playback.city_letters import read_letters  # noqa: E402
from zzz_story.playback.message_threads import MESSAGES, read_threads  # noqa: E402
from zzz_story.playback.plan import chapter_plan  # noqa: E402
from zzz_story.playback.preview import View  # noqa: E402
from zzz_story.playback.script_notes import note_ids  # noqa: E402
from zzz_story.playback.season_book import SeasonBook  # noqa: E402
from zzz_story.playback.season_order import chapter_sequence, scene_links  # noqa: E402
from zzz_story.playback.season_outline import chapter_outline  # noqa: E402
from zzz_story.playback.storage import ALL_FILES, read_playback  # noqa: E402
from zzz_story.playback.stories import MATCHES  # noqa: E402
from zzz_story.reader import CorpusReader  # noqa: E402
from zzz_story.story.index import QUEST_INDEX  # noqa: E402
from zzz_story.story.routes import select_route  # noqa: E402

SEASONS = {
    2: tuple(f"Chapter1{n}0" for n in range(1, 10)),
    3: tuple(f"Chapter2{n}0" for n in range(1, 6)),
}
SIDES = {"F": "铃", "M": "哲"}


def _summary(rows: list[dict], own: set[str]) -> Counter:
    """Count every story line once, by the best evidence it has."""
    seen = set()
    result = Counter()
    ranks = ("script_call", "task_order", "replay_order", "scene_link", "unconnected", "number_clue", "text_clue", "none", "unscripted")
    for basis in ranks:
        for row in rows:
            if row["basis"] == basis:
                lines = own.intersection(row["lines"]) - seen
                seen |= lines
                clue = basis in ("number_clue", "text_clue")
                result["none" if clue else basis] += len(lines)
                result["clue"] += len(lines) if clue else 0
    result["total"] = len(own)
    result["missing"] = len(own - seen)
    return result


def _readme(season: int, stats: list[tuple]) -> str:
    result = [
        f"# 第{' 一二三'[season]}季 · 连续读本",
        "",
        "按任务顺序和游戏回放顺序合并，铃、哲各一份。没有查到位置的对白另列一页，脚本没有引用的文本也在那一页的末尾，它们可能是改稿前的台词。",
        "",
        f"先看[剧情脉络](season{season}-outline.md)：每章一篇，按先后列出各段演出的官方梗概。",
        "",
        "| 章节 | 铃 | 哲 | 有先后依据的原文 | 只知所在步骤的场景对白 | 未定位 | 脚本没有引用 |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for chapter, label, count in stats:
        placed = sum(count[k] for k in ("script_call", "task_order", "replay_order"))
        rest = count["unconnected"] + count["none"]
        others = f"{rest} 行" + (f"（{count['clue']} 行有委托线索）" if count["clue"] else "") + (f"　[铃]({chapter}-other-F.md) · [哲]({chapter}-other-M.md)" if count["none"] else "")
        result.append(
            f"| {label} | [阅读]({chapter}-F.md) | [阅读]({chapter}-M.md) | {placed} / {count['total']} 行 | {count['scene_link']} 行 | {others} | {count['unscripted']} 行 |"
        )
    result.extend(["", "行数为两个视角合计，同一行只计一次。委托线索来自资源编号或对白内容，只说明接近哪个委托，不代表先后。`order.jsonl` 逐段记录依据和原文 ID。", ""])
    return "\n".join(result)


def export(source: Path, output: Path, season: int, chapters: tuple[str, ...] = ()) -> list[tuple]:
    chapters = chapters or SEASONS[season]
    if unknown := [c for c in chapters if c not in SEASONS[season]]:
        raise ValueError("不属于所选的季 " + "、".join(unknown))
    if source.is_dir() and output.resolve().is_relative_to(source.resolve()):
        raise ValueError("请将读本输出到输入目录之外")
    if output.exists() and any(output.iterdir()):
        raise ValueError("请指定新的或空的读本目录，避免覆盖原稿")
    files = ("story.jsonl", "supplement.jsonl", "extra.jsonl")
    quest_file = "lore/" + QUEST_INDEX
    reader = CorpusReader(source, quest_file, MESSAGES, *files, *("lore/" + p for p in ALL_FILES.values()))
    summary = reader.manifest.get("playback", {})
    index = read_playback(reader.rows, summary, input_files=reader.manifest.get("files", {}))
    for key, path in ALL_FILES.items():
        if reader.digest("lore/" + path) != summary["sha256"][key]:
            raise ValueError(f"播放文件哈希不符 {key}")
    quests = {r["id"]: r for r in reader.rows(quest_file)}
    letters = read_letters(reader, index.steps, quests)
    threads = read_threads(reader, index.media.values())
    need = {k for item in index.media.values() for k in (*item["lines"], *note_ids(item))}
    story, corpus = defaultdict(list), {}
    for file in files:
        for row in reader.rows(file):
            chosen = file == "story.jsonl" and row["chapter"] in chapters
            if chosen:
                story[row["chapter"]].append(row)
            if chosen or row["line_id"] in need:
                corpus[row["line_id"]] = row
    if missing := [c for c in chapters if not story[c]]:
        raise ValueError("未找到章节 " + "、".join(missing))
    routes = {side: {r["line_id"]: r for r in select_route(list(corpus.values()), side)} for side in SIDES}
    matches = json.loads(MATCHES.read_text(encoding="utf-8"))
    documents, order, stats, outlines = {}, [], [], []
    for chapter in chapters:
        plan = chapter_plan(index, chapter)
        sequence = chapter_sequence(index, plan)
        links = scene_links(index, sequence.steps, chapter)
        records, books = [], {}
        for side, lines in routes.items():
            view = View(index, quests, side, False, False, lines, threads=threads, letters=letters)
            books[side] = book = SeasonBook(view, plan, story[chapter], sequence, links, matches)
            documents.update(book.pages())
            records.extend(book.rows)
        outlines.extend(chapter_outline(books))
        order.extend(records)
        count = _summary(records, {r["line_id"] for r in story[chapter]})
        count["unmet"] = len(books["F"].unmet())
        stats.append((chapter, story[chapter][0]["chapter_label"], count))
    title = f"# 第{' 一二三'[season]}季 · 剧情脉络"
    documents[f"season{season}-outline.md"] = "\n".join([title, "", *outlines]).rstrip() + "\n"
    documents["README.md"] = _readme(season, stats)
    output.mkdir(parents=True, exist_ok=True)
    for name, text in documents.items():
        (output / name).write_text(text, encoding="utf-8", newline="\n")
    with (output / "order.jsonl").open("w", encoding="utf-8", newline="\n") as handle:
        for row in order:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    return stats


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="含播放索引的 V2 包或目录")
    parser.add_argument("--output", type=Path, required=True, help="新的或空的输出目录")
    parser.add_argument("--season", type=int, choices=SEASONS, required=True)
    parser.add_argument("--chapter", action="append", help="只生成指定章节，可重复")
    args = parser.parse_args(argv)
    try:
        stats = export(args.source, args.output, args.season, tuple(args.chapter or ()))
    except (OSError, ValueError) as error:
        print(error, file=sys.stderr)
        return 1
    for chapter, label, count in stats:
        print(chapter, label, dict(count))
        if count["unmet"]:
            print(f"{chapter} 有 {count['unmet']} 个场景指定的任务不在读本里", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
