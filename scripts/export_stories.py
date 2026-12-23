"""Export every story outside the main chapters: one page each, their outlines and the table of all stories."""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from zzz_story.playback.city_letters import read_letters  # noqa: E402
from zzz_story.playback.message_threads import MESSAGES, read_threads  # noqa: E402
from zzz_story.playback.preview import View  # noqa: E402
from zzz_story.playback.script_notes import note_ids  # noqa: E402
from zzz_story.playback.storage import ALL_FILES, read_playback  # noqa: E402
from zzz_story.playback.stories import StoryIndex, reviewed_groups  # noqa: E402
from zzz_story.playback.story_book import (  # noqa: E402
    StoryBook,
    position,
    story_links,
    story_outline,
    story_plan,
    story_sequence,
)
from zzz_story.playback.story_table import event_clips, other_table, story_table  # noqa: E402
from zzz_story.playback.trust_book import (  # noqa: E402
    ARCHIVE,
    TrustBook,
    archive_rows,
    letter_threads,
)
from zzz_story.reader import CorpusReader  # noqa: E402
from zzz_story.story.index import QUEST_INDEX  # noqa: E402
from zzz_story.story.routes import select_route  # noqa: E402

FILES = ("story.jsonl", "supplement.jsonl", "extra.jsonl")


def placed_lines(readings: tuple[Path, ...]) -> set[str]:
    """Lines of the main chapters that the season readings have put in order."""
    result = set()
    for path in (p for folder in readings for p in sorted(folder.glob("*.jsonl"))):
        for text in path.read_text(encoding="utf-8").splitlines():
            row = json.loads(text)
            result.update(v["line_id"] if isinstance(v, dict) else v for v in row.get("lines") or ()
                          if not isinstance(v, dict) or "line_id" in v)
    return result


def export(source: Path, output: Path, only: tuple[str, ...] = (), readings: tuple[Path, ...] = ()) -> list[tuple]:
    if source.is_dir() and output.resolve().is_relative_to(source.resolve()):
        raise ValueError("请将读本输出到输入目录之外")
    if output.exists() and any(output.iterdir()):
        raise ValueError("请指定新的或空的读本目录，避免覆盖原稿")
    quest_file = "lore/" + QUEST_INDEX
    reader = CorpusReader(source, quest_file, MESSAGES, ARCHIVE, *FILES, *("lore/" + p for p in ALL_FILES.values()))
    summary = reader.manifest.get("playback", {})
    index = read_playback(reader.rows, summary, input_files=reader.manifest.get("files", {}))
    for key, path in ALL_FILES.items():
        if reader.digest("lore/" + path) != summary["sha256"][key]:
            raise ValueError(f"播放文件哈希不符 {key}")
    quests = {r["id"]: r for r in reader.rows(quest_file)}
    letters = read_letters(reader, index.steps, quests)
    threads = read_threads(reader, index.media.values())
    need = {k for item in index.media.values() for k in (*item["lines"], *note_ids(item))}
    main, extra = list(reader.rows("story.jsonl")), list(reader.rows("extra.jsonl"))
    supplement = list(reader.rows("supplement.jsonl"))
    corpus = {r["line_id"]: r for rows in (main, supplement) for r in rows if r["line_id"] in need}
    corpus.update((r["line_id"], r) for r in extra)
    # One tape between two main chapters only has subtitles.
    groups = reviewed_groups()
    extra.extend(r for r in supplement if r["chapter"] in groups and r["line_id"] in need)
    routes = {side: {r["line_id"]: r for r in select_route(list(corpus.values()), side)} for side in "FM"}
    stories = StoryIndex(index, quests, extra, main)
    documents, order, stats, outlines = {}, [], [], {}
    listed = stories.stories()
    partners = {f"trust-{p['avatar']}": p for p in stories.trust}
    if unknown := set(only) - {s.key for s in listed} - set(partners):
        raise ValueError("没有这些故事 " + "、".join(sorted(unknown)))
    for story in listed:
        if only and story.key not in only:
            continue
        plan, tokens = story_plan(stories, story)
        sequence = story_sequence(stories, story, plan)
        links = story_links(stories, story, tokens, sequence)
        books, records = {}, []
        for side, lines in routes.items():
            view = View(index, quests, side, False, False, lines, threads=threads, letters=letters)
            books[side] = book = StoryBook(view, stories, story, plan, tokens, sequence, links)
            documents.update(book.pages())
            records.extend(book.rows)
        if any(r["lines"] for r in records):
            outlines[story.key] = story_outline(books)
        order.extend(records)
        own = {r["line_id"] for g in story.groups for r in stories.rows[g]}
        stats.append((story, position(stories, story), _summary(records, own), books["F"]))
    archive, messages = archive_rows(reader.rows(ARCHIVE)), letter_threads(reader.rows(MESSAGES))
    for key, partner in partners.items():
        if only and key not in only:
            continue
        books = {s: TrustBook(stories, partner, archive, messages, lines, s) for s, lines in routes.items()}
        documents.update((f"{key}-{s}.md", book.page()) for s, book in books.items())
        records = [r for book in books.values() for r in book.rows]
        order.extend(records)
        outlines[key] = books["F"].outline()
        stats.append((books["F"].item, books["F"].place, _summary(records, {r["line_id"] for r in books["F"].story}), books["F"]))
    stats.sort(key=lambda row: row[1][0])
    placed = placed_lines(readings)
    if placed:
        placed.update(k for row in order for k in row["lines"])
        for story, *_ in stats:
            if story.key in outlines:
                outlines[story.key].extend(event_clips([*main, *supplement], placed, story.groups))
    for kind, name in (("agent", "秘闻"), ("special", "特别篇"), ("trust", "信赖事件"), ("side", "支线"), ("event", "活动")):
        parts = [t for story, *_ in stats if story.kind == kind and story.key in outlines for t in outlines[story.key]]
        if parts:
            documents[f"outline-{kind}.md"] = "\n".join([f"# {name} · 剧情脉络", "", *parts]).rstrip() + "\n"
    documents["stories.md"] = story_table(stories, stats)
    # Four stories only have passing remarks, so no page of theirs says where to find them.
    silent = {g: {"title": s.title} for s, *_ in stats if s.key not in outlines for g in s.groups}
    documents["other-texts.md"] = other_table(extra, [*main, *supplement], placed, stories.asides | silent)
    output.mkdir(parents=True, exist_ok=True)
    for name, text in documents.items():
        (output / name).write_text(text, encoding="utf-8", newline="\n")
    with (output / "order.jsonl").open("w", encoding="utf-8", newline="\n") as handle:
        for row in order:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    return stats


def _summary(rows: list[dict], own: set[str]) -> Counter:
    seen, result = set(), Counter(total=len(own))
    for basis in ("script_call", "task_order", "replay_order", "quest_text", "trust_level", "trust_number", "trust_text", "trust_list",
                  "scene_link", "unconnected", "scene_number", "chat_number", "unscripted"):
        for row in rows:
            if row["basis"] == basis:
                lines = own.intersection(row["lines"]) - seen
                seen |= lines
                result[basis] += len(lines)
    result["left"] = len(own - seen)
    return result


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="含播放索引的 V2 包或目录")
    parser.add_argument("--output", type=Path, required=True, help="新的或空的输出目录")
    parser.add_argument("--story", action="append", help="只生成指定故事，可重复")
    parser.add_argument("--reading", type=Path, action="append", help="已导出的分季读本目录，用来统计主线剩余对白，可重复")
    args = parser.parse_args(argv)
    try:
        stats = export(args.source, args.output, tuple(args.story or ()), tuple(args.reading or ()))
    except (OSError, ValueError) as error:
        print(error, file=sys.stderr)
        return 1
    for story, _, count, book in stats:
        print(story.key, story.label, dict(count))
        if story.kind != "trust" and (unmet := book.unmet()):
            print(f"{story.key} 有 {len(unmet)} 个场景指定的任务不在读本里：" + "、".join(m["scene"] for m in unmet), file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
