"""Add the reviewed ChapterTGS scenes to a copy of an earlier 3.4.0 extraction."""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.branch_history import CURRENT  # noqa: E402
from scripts.checked_inputs import checked_inputs, checked_scripts  # noqa: E402
from zzz_story.fetch import detect_game_dir, sha256_file  # noqa: E402
from zzz_story.manifest import save_manifest  # noqa: E402
from zzz_story.perform_graph import graph_from_raw, graph_links  # noqa: E402
from zzz_story.playback.city_route import require  # noqa: E402
from zzz_story.playback.rescue_excerpts import check_excerpts, connect_excerpts  # noqa: E402
from zzz_story.playback.rescue_gal import (  # noqa: E402
    check_rescue_dialogues,
    connect_rescue_dialogues,
)
from zzz_story.playback.storage import counts, read_playback  # noqa: E402
from zzz_story.reader import CorpusReader  # noqa: E402
from zzz_story.sources import rescue_excerpts as excerpts  # noqa: E402
from zzz_story.sources.legacy_tables import _table  # noqa: E402
from zzz_story.sources.playback_resources import Resources  # noqa: E402
from zzz_story.sources.playback_tables import GameplayTables, Performance  # noqa: E402
from zzz_story.sources.rescue_gal import (  # noqa: E402
    BLOCK,
    BLOCK_HASH,
    MISSING,
    PREFIX,
    READABLE,
    SCANS,
    asset_path,
)
from zzz_story.sources.tables import AVATAR, PERFORM, performances  # noqa: E402
from zzz_story.speakers import (  # noqa: E402
    SpeakerIndex,
    SpeakerStats,
    load_alias_map,
    structured_speaker,
)
from zzz_story.textmap import load_language_map  # noqa: E402
from zzz_story.validate import validate_output  # noqa: E402


def _recheck(resources, index, text, aliases, paths_by_token, blocks):
    """A later hotfix can reuse an unchanged block. Recheck all previously bound objects in it."""
    existing = {p: s for m in index.media.values() for p, s in m.get("dialogue", {}).items() if s["block"] in blocks}
    wanted = set(paths_by_token.values())
    paths = wanted | existing.keys()
    located = resources.locate(paths)
    require(wanted.isdisjoint(existing) and located.keys() == blocks.keys()
            and {s["block"] for s in existing.values()} == blocks.keys()
            and all(str(resources.entries[f"Blocks/{k}.blk"]["md5"]) == h for k, h in blocks.items()),
            "搜救资源块与旧版演出登记不符或已有补录")
    graphs = {}
    for path, raw, source in checked_scripts(resources, paths):
        if path in wanted:
            graphs[path] = graph_from_raw(raw)
        else:
            require(all(source[k] == existing[path][k] for k in ("block", "cab", "object", "sha256")),
                    "搜救同块的已收录演出发生变化")
    links = graph_links(graphs, dict.fromkeys(wanted, {"M", "F"}))
    speakers = SpeakerIndex(
        {k: structured_speaker(v, text, aliases) for k, v in links.items()}, SpeakerStats(),
        {k for k, v in links.items() if v["is_option"]},
    )
    return speakers, len(existing)


def _append(path, rows):
    with path.open("rb") as saved:
        saved.seek(-1, 2)
        require(saved.read() == b"\n", "原文件末行不完整")
    with path.open("a", encoding="utf8", newline="\n") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n")


def restore(source, destination, tables, cache, game=None):
    source, destination = source.resolve(), destination.resolve()
    require(source.is_dir() and not destination.is_relative_to(source) and not destination.exists(),
            "请把副本写到输入目录以外的新路径")
    reader = CorpusReader(source)
    manifest = reader.manifest
    summary = manifest["playback"]
    require(manifest["source_version"] == CURRENT and manifest["protagonist"] == "mixed"
            and summary["diagnostics"].get("rescue_city"), "需要含旧版主城搜救的双视角提取目录")
    require(all(reader.digest("lore/" + member) == summary["sha256"][k] for k, member in summary["files"].items()),
            "播放索引与原清单不符")
    index = read_playback(reader.rows, summary, input_files=manifest["files"])
    inputs = [AVATAR, PERFORM, *(k for k in manifest["files"] if k.startswith("TextMap/TextMap_EN"))]
    _, data, text, files = checked_inputs(manifest, tables, cache, ["Perform"], inputs)
    registry = GameplayTables()
    registry.perform = {k: Performance(r.number(1), r.text(2), r.text(3), r.text(8))
                        for k, r in _table(data, "Perform").items()}
    need_gal = "rescue_dialogues" not in index.diagnostics
    need_chats = "rescue_excerpts" not in index.diagnostics
    require(need_chats or need_gal, "此包已包含搜救补录")
    paths_by_token, blocks = {}, {}
    if need_gal:
        paths_by_token.update({t: asset_path(t) for t in SCANS})
        blocks[BLOCK] = BLOCK_HASH
    if need_chats:
        paths_by_token.update({t: excerpts.asset_path(t) for t in excerpts.SCANS})
        blocks.update(excerpts.BLOCKS)
    paths = set(paths_by_token.values())
    records = [(int(r.id), r.asset, r.alternate_asset) for r in performances(json.loads(files[PERFORM].read_bytes()))
               if r.asset in paths or r.alternate_asset in paths or "perform:" + r.id in paths_by_token]
    require(sorted(records) == sorted((int(t.split(":")[1]), path, path) for t, path in paths_by_token.items()),
            "双视角演出快照与搜救脚本不符")
    aliases = load_alias_map(text, load_language_map(files, "EN"), json.loads(files[AVATAR].read_bytes()))
    resources = Resources.open(detect_game_dir(game))
    speakers, checked = _recheck(resources, index, text, aliases, paths_by_token, blocks)
    extra = list(reader.rows("extra.jsonl"))
    start = len(extra)
    require(start == manifest["counts"]["extra_lines"], "补充原文数量与清单不符")
    originals = excerpts.ALL_KEYS | {MISSING}
    other = [r for member in ("story.jsonl", "supplement.jsonl") for r in reader.rows(member)
             if r["source_key"].startswith(PREFIX) or r["source_key"] in originals]
    if need_gal:
        connect_rescue_dialogues(index, resources, registry, text, speakers, extra, other=(other,))
    if need_chats:
        connect_excerpts(index, resources, registry, text, speakers, extra, other=(other,))
    require(check_rescue_dialogues(index, extra) == set(READABLE), "未能还原完整搜救对白")
    require(check_excerpts(index, extra) == set(excerpts.SCANS), "未能还原完整搜救片段")
    added = extra[start:]
    del extra
    recheck = dict(
        base_manifest_sha256=index.diagnostics["resources"]["manifest_sha256"],
        read_manifest_sha256=resources.digest, verified_existing_scripts=checked, blocks=sorted(blocks),
    )
    if need_gal:
        index.diagnostics["rescue_dialogues"]["recheck"] = recheck
    if need_chats:
        index.diagnostics["rescue_excerpts"]["recheck"] = recheck
    summary["counts"] = counts(index)
    manifest["counts"]["extra_lines"] += len(added)
    manifest["counts"]["extra_by_domain"]["legacy"] += len(added)
    for season in ("season1", "season2", "season3"):
        summary.pop(season + "_reading", None)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=destination.parent) as temp:
        copy = Path(temp) / "corpus"
        old = source / "lore/playback"
        shutil.copytree(source, copy, ignore=lambda p, _: {"season1", "season2", "season3"} if Path(p) == old else set())
        _append(copy / "extra.jsonl", added)
        media = copy / "lore" / summary["files"]["media"]
        _append(media, (index.media[t] for t in paths_by_token if t in index.media))
        summary["sha256"]["media"] = sha256_file(media)
        save_manifest(copy, manifest)
        issues = validate_output(copy)
        require(not issues, f"搜救补录副本校验失败 {issues[:3]}")
        copy.rename(destination)
    print(f"已复核同块 {checked} 份脚本，在新副本补入 {len(added)} 条搜救原文。")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--copy-to", type=Path, required=True)
    parser.add_argument("--tables", type=Path, required=True)
    parser.add_argument("--cache", type=Path, default=Path("data/cache/3.4.0"))
    parser.add_argument("--game", type=Path)
    args = parser.parse_args()
    restore(args.source, args.copy_to, args.tables, args.cache, args.game)
