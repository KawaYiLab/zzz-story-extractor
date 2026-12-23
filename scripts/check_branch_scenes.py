"""Verify the historical comparison inventory against a local 3.4.0 playback package."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.branch_assets import SIDES, reviewed, scene_record, token_for  # noqa: E402
from scripts.branch_history import CURRENT, DATA  # noqa: E402
from scripts.branch_meeting import NUMBERS, comparison_index, projection  # noqa: E402
from scripts.build_branch_history import render  # noqa: E402
from zzz_story.playback.city_route import require  # noqa: E402
from zzz_story.playback.storage import ALL_FILES, read_playback  # noqa: E402
from zzz_story.reader import CorpusReader  # noqa: E402
from zzz_story.story.routes import select_route  # noqa: E402


def inventory(source, numbers):
    files = ("story.jsonl", "supplement.jsonl", "extra.jsonl")
    reader = CorpusReader(source, *files, *("lore/" + path for path in ALL_FILES.values()))
    require(reader.manifest["source_version"] == CURRENT, "语料版本不符")
    summary = reader.manifest["playback"]
    for key, path in ALL_FILES.items():
        require(reader.digest("lore/" + path) == summary["sha256"][key], f"播放文件哈希不符 {key}")
    index = read_playback(reader.rows, summary, input_files=reader.manifest.get("files", {}))
    extra = projection(reader.manifest) if numbers.intersection(NUMBERS) else {}
    missing = [n for n in sorted(numbers) if token_for(n) not in index.media and token_for(n) not in extra]
    require(not missing, f"完整核对需要包含下列演出的语料包 {missing}")
    needed = {line for n in numbers for line in (extra.get(token_for(n)) or index.media[token_for(n)])["lines"]}
    needed.update(line for item in extra.values() for line in item["lines"])
    corpus = [r for file in files for r in reader.rows(file) if r["line_id"] in needed]
    require(len(corpus) == len(needed) == len({r["line_id"] for r in corpus}), "原文缺失或重复")
    index = comparison_index(index, extra, {r["line_id"]: r for r in corpus})
    selected = {n: index.media[token_for(n)] for n in sorted(numbers)}
    routes = {side: {r["line_id"]: r for r in select_route(corpus, side)} for side in SIDES}
    return {n: scene_record(item, routes) for n, item in selected.items()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--include", type=int, nargs="+", default=[], help="Additional reviewed Perform IDs")
    parser.add_argument("--output", type=Path, help="Write to a new file for review instead of checking")
    args = parser.parse_args()
    if args.include and not args.output:
        parser.error("--include requires --output")
    expected = reviewed()
    actual = inventory(args.source, expected.keys() | set(args.include))
    changed = [n for n in expected if actual[n] != expected[n]]
    require(not changed, f"演出登记、脚本或原文变化，需要重新核查 {changed}")
    if args.output:
        with args.output.open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(render(actual))
    else:
        require(render(actual) == (DATA / "scenes.json").read_text(encoding="utf-8"), "清单顺序或格式不符")
    print(f"已核对 {len(actual)} 组演出的双视角登记、脚本和原文")


if __name__ == "__main__":
    main()
