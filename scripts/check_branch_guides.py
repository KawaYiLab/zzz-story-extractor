"""Reproduce the first-season UI script inventory from matching archived inputs."""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.branch_guide_history import reviewed_guides  # noqa: E402
from scripts.branch_history import CURRENT  # noqa: E402
from scripts.build_branch_history import render  # noqa: E402
from scripts.checked_inputs import checked_inputs  # noqa: E402
from zzz_story.fetch import detect_game_dir  # noqa: E402
from zzz_story.manifest import save_manifest  # noqa: E402
from zzz_story.playback.city_route import require  # noqa: E402
from zzz_story.playback.storage import ALL_FILES, read_playback  # noqa: E402
from zzz_story.reader import CorpusReader  # noqa: E402
from zzz_story.sources.city_tutorials import _groups, _source, check_tutorials  # noqa: E402
from zzz_story.sources.legacy_tables import _table  # noqa: E402
from zzz_story.sources.playback_resources import Resources  # noqa: E402
from zzz_story.sources.reviewed import for_revision  # noqa: E402
from zzz_story.sources.season_guides import TABLES, catalog, projection  # noqa: E402


def inventory(reader, tables, cache, resources):
    manifest = reader.manifest
    require(manifest["source_version"] == CURRENT, "第一季引导核对版本不符")
    summary = manifest["playback"]
    for key, path in ALL_FILES.items():
        require(reader.digest("lore/" + path) == summary["sha256"][key], f"播放文件哈希不符 {key}")
    _, data, text, _ = checked_inputs(manifest, tables, cache, TABLES)
    diagnostics = summary["diagnostics"]
    report = diagnostics["city_tutorials"]
    raw, source = _source(resources)
    # Repacking changes the containing block. Match the asset itself and
    # keep the original manifest's block reference intact.
    require(all(source[key] == report["source"][key] for key in ("path", "cab", "object", "sha256")),
            "本机引导脚本与原始语料的资源不一致")
    groups = _groups(raw, _table(data, "ConfigNewbieItem"))
    value = catalog(_table(data, "NewbieGroup"), groups, _table(data, "TipsConfig"),
                    _table(data, "ConditionConfig"), text)
    require(report.setdefault("season_guides", value) == value, "语料中留存的引导脚本或原文不符")
    index = read_playback(reader.rows, summary, input_files=manifest["files"])
    check_tutorials(index)
    return projection(value, diagnostics)


def copy_corpus(reader, dest):
    source = reader.source.resolve()
    require(source.is_dir() and not dest.resolve().is_relative_to(source), "只支持复制语料目录到外部新路径")
    shutil.copytree(source, dest)
    save_manifest(dest, reader.manifest)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--tables", type=Path, required=True, help="Archived client .bin table directory")
    parser.add_argument("--cache", type=Path, default=Path("data/cache/3.4.0"))
    parser.add_argument("--game", type=Path)
    outputs = parser.add_mutually_exclusive_group()
    outputs.add_argument("--output", type=Path, help="Write hashes and operands for review to a new file")
    outputs.add_argument("--copy-to", type=Path, help="Copy a verified corpus directory and include the guide texts")
    args = parser.parse_args()
    game = detect_game_dir(args.game)
    require(game, "未找到本机游戏")
    reader = CorpusReader(args.source, *("lore/" + path for path in ALL_FILES.values()))
    proof = inventory(reader, args.tables, args.cache, Resources.open(game))
    if args.output:
        with args.output.open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(render(proof))
    else:
        revision = reader.manifest["playback"]["diagnostics"]["data"]["revision"]
        require(proof == for_revision(reviewed_guides(), revision), "引导脚本、条件或文字变化，需要重新核对")
        if args.copy_to:
            copy_corpus(reader, args.copy_to)
    print(f"已核对 {len(proof['groups'])} 组引导、{len(proof['tips'])} 个提示及 {len(proof['words'])} 个原文键")


if __name__ == "__main__":
    main()
