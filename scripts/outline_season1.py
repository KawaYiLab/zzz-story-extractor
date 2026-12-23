"""Add an outline to the season one reading made by ``export_season1.py --mcp``."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from zzz_story.playback.preview import View  # noqa: E402
from zzz_story.playback.season1_outline import LABELS, season_one_outline  # noqa: E402
from zzz_story.playback.storage import ALL_FILES, read_playback  # noqa: E402
from zzz_story.reader import CorpusReader  # noqa: E402
from zzz_story.story.index import QUEST_INDEX  # noqa: E402
from zzz_story.story.routes import select_route  # noqa: E402

NAME = "season1-outline.md"


def _rows(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def build(source: Path, reading: Path) -> str:
    files = ("story.jsonl", "supplement.jsonl", "extra.jsonl")
    quest_file = "lore/" + QUEST_INDEX
    reader = CorpusReader(source, quest_file, *files, *("lore/" + p for p in ALL_FILES.values()))
    index = read_playback(reader.rows, reader.manifest["playback"], input_files=reader.manifest.get("files", {}))
    records = {c: (_rows(reading / f"{c}-route.jsonl"), _rows(reading / f"{c}-reading.jsonl")) for c in LABELS}
    need = {r["line_id"] for _, rows in records.values() for row in rows if "archive" in row for r in row["lines"]}
    corpus = [row for file in files for row in reader.rows(file) if row["line_id"] in need]
    if missing := need - {r["line_id"] for r in corpus}:
        raise ValueError(f"读本引用的原文不在语料中，共 {len(missing)} 行")
    quests = {r["id"]: r for r in reader.rows(quest_file)}
    view = View(index, quests, "F", False, False, {r["line_id"]: r for r in select_route(corpus, "F")})
    text = ["# 第一季 · 剧情脉络", ""]
    for chapter, (route, rows) in records.items():
        text.extend(season_one_outline(view, chapter, route, rows))
    return "\n".join(text).rstrip() + "\n"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="含播放索引的 V2 包或目录")
    parser.add_argument("reading", type=Path, help="export_season1.py --mcp 的输出目录")
    args = parser.parse_args(argv)
    try:
        text = build(args.source, args.reading)
    except (OSError, ValueError, KeyError) as error:
        print(error, file=sys.stderr)
        return 1
    (args.reading / NAME).write_text(text, encoding="utf-8", newline="\n")
    print(f"已写入 {args.reading / NAME}，共 {len(text)} 字")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
