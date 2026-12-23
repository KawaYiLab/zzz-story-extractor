"""Compare two local extractions by public ID. No game text is written to the report."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from zzz_story.playback.recovery import check_recovered  # noqa: E402
from zzz_story.playback.rescue_excerpts import check_excerpts  # noqa: E402
from zzz_story.playback.rescue_gal import check_rescue_dialogues  # noqa: E402
from zzz_story.playback.storage import ALL_FILES, index_files  # noqa: E402
from zzz_story.reader import CorpusReader  # noqa: E402
from zzz_story.sources.rescue_excerpts import ALL_KEYS, SCANS  # noqa: E402
from zzz_story.sources.rescue_gal import GAP, MISSING, PREFIX  # noqa: E402
from zzz_story.story.model import SceneKey  # noqa: E402

STORY = "story.jsonl"
DOCUMENTS = "lore/documents.jsonl"
MEMBERS = (STORY, "supplement.jsonl", "extra.jsonl", DOCUMENTS)


@dataclass
class Snapshot:
    version: str
    hashes: dict[str, dict[str, bytes]] = field(default_factory=dict)
    titles: dict[SceneKey, str | None] = field(default_factory=dict)
    scenes: dict[str, SceneKey] = field(default_factory=dict)
    video_subtitles: set[str] = field(default_factory=set)
    recovered: set[str] = field(default_factory=set)

    @classmethod
    def read(cls, path: Path, *, playback: bool = False, legacy: bool = False) -> Snapshot:
        media_path = "lore/" + ALL_FILES["media"]
        source = CorpusReader(path, *MEMBERS, *([media_path] if legacy else []))
        snapshot = cls(source.manifest.get("source_version", "unknown"))
        extra = []
        rescue = []
        for member in MEMBERS:
            hashes = snapshot.hashes[member] = {}
            documents = member == DOCUMENTS
            local_order = {}
            for index, row in enumerate(source.rows(member)):
                if documents and index == 0:
                    if row.get("record_type") != "manifest":
                        raise ValueError(f"{path} 缺少设定文档清单")
                    continue
                key = row["doc_id" if documents else "line_id"]
                if not key or key in hashes:
                    raise ValueError(f"{member} 缺少 ID 或 ID 重复 {key}")
                if legacy and member == "extra.jsonl" and ("recovered_from" in row or extra):
                    extra.append(row)
                if legacy and not documents:
                    name = row.get("source_key", "")
                    if name in ALL_KEYS or name == MISSING or name.startswith(PREFIX):
                        if member != "extra.jsonl":
                            raise ValueError("搜救补录与其他语料冲突")
                        rescue.append(row)
                if (
                    member == "supplement.jsonl"
                    and row.get("family") == "CS"
                    and row.get("context_status") == "video_resource"
                    and (row.get("video") or {}).get("perform_ids")
                    and key == "SUP_" + row["source_key"]
                    and row["source_key"].startswith(row["video"]["resource"])
                ):
                    snapshot.video_subtitles.add(key)
                if member == STORY:
                    scene = SceneKey.from_record(row)
                    title = row.pop("scene_title", None)
                    if snapshot.titles.setdefault(scene, title) != title:
                        raise ValueError(f"同一场景出现不同标题 {scene}")
                    snapshot.scenes[key] = scene
                    if playback:
                        # Only episode membership and global catalog slots
                        # can move. Intra-scene line order is still protected.
                        index = local_order.get(scene, 0)
                        local_order[scene] = index + 1
                        for column in (
                            "order",
                            "scene_act",
                            "order_source",
                            "quest_id",
                            "quest_name",
                            "quest_source",
                            "legacy_quest_id",
                        ):
                            row.pop(column, None)
                # Document order is not part of its identity. For dialogue
                # include both serialized order and physical row position.
                canonical = json.dumps(
                    row if documents else [index, row], ensure_ascii=False, separators=(",", ":"), sort_keys=True
                )
                hashes[key] = hashlib.sha256(canonical.encode()).digest()
        if not snapshot.hashes[STORY]:
            raise ValueError(f"{path} 主线为空")
        if legacy:
            info = source.manifest["playback"]
            if index_files(info) != ALL_FILES or source.digest(media_path) != info["sha256"]["media"]:
                raise ValueError("缺少可核对的旧版演出索引")
            needed = {t for r in extra for t in (r["recovered_from"], *r.get("recovered_also", ()))}
            needed.update(SCANS)
            needed.add(GAP)
            media = {m["id"]: m for m in source.rows(media_path)
                     if m["id"] in needed or "rescue_dialogue" in m or "rescue_excerpt" in m}
            check_recovered(media, info["diagnostics"], extra)
            index = SimpleNamespace(media=media, diagnostics=info["diagnostics"])
            check_excerpts(index, rescue)
            check_rescue_dialogues(index, rescue)
            snapshot.recovered = {r["line_id"] for r in extra}
        return snapshot


def compare(before: Path, after: Path, *, playback: bool = False, legacy: bool = False) -> dict:
    if playback and legacy:
        raise ValueError("请选择一个回归阶段")
    old = Snapshot.read(before, playback=playback)
    new = Snapshot.read(after, playback=playback, legacy=legacy)
    members = {}
    preserved = True
    for name in MEMBERS:
        left, right = old.hashes[name], new.hashes[name]
        added = right.keys() - left.keys()
        lost = left.keys() - right.keys()
        changed = {k for k in left.keys() & right.keys() if left[k] != right[k]}
        allowed = new.video_subtitles if playback and name == "supplement.jsonl" else set()
        if legacy and name == "extra.jsonl":
            allowed = new.recovered
        if changed or lost or ((legacy or playback or name != DOCUMENTS) and added - allowed):
            preserved = False
        members[name] = {
            "before": len(left),
            "after": len(right),
            "added": len(added),
            "lost": len(lost),
            "changed": len(changed),
            "lost_examples": sorted(lost)[:5],
            "changed_examples": sorted(changed)[:5],
        }
    scenes = {s for s in old.titles.keys() & new.titles.keys() if old.titles[s] != new.titles[s]}
    check_name = (
        "preserved_except_catalog_and_new_video_subtitles"
        if playback
        else "preserved_except_story_titles_and_new_documents"
    )
    if legacy:
        check_name = "preserved_except_verified_legacy_additions"
        preserved &= old.version == new.version and not scenes
    return {
        "versions": [old.version, new.version],
        check_name: preserved and not (playback and scenes),
        "members": members,
        "story_titles": {
            "changed_scenes": len(scenes),
            "changed_lines": sum(s in scenes for s in old.scenes.values()),
            "removed": sum(not new.titles[s] for s in scenes),
            "replaced": sum(bool(old.titles[s] and new.titles[s]) for s in scenes),
            "added": sum(not old.titles[s] for s in scenes),
            "examples": [s._asdict() for s in sorted(scenes)[:5]],
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="按稳定 ID 对照两份绳网语料，输入可以是包或提取目录。")
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    checks = parser.add_mutually_exclusive_group()
    checks.add_argument("--check", action="store_true", help="同版回归，仅放行主线标题变化和新增设定文档")
    checks.add_argument(
        "--check-playback", action="store_true", help="对比 V2 两阶段，仅放行回放归属、跨场景目录和新增视频字幕"
    )
    checks.add_argument(
        "--check-legacy", action="store_true", help="对比第二、三阶段，仅放行经脚本核实的旧版补录行"
    )
    args = parser.parse_args(argv)
    try:
        report = compare(args.before, args.after, playback=args.check_playback, legacy=args.check_legacy)
    except (OSError, EOFError, ValueError, KeyError, TypeError, IndexError, AttributeError) as exc:
        print(f"对照失败：{exc}", file=sys.stderr)
        return 1
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if args.check_legacy:
        return int(not report["preserved_except_verified_legacy_additions"])
    if args.check_playback:
        return int(not report["preserved_except_catalog_and_new_video_subtitles"])
    return int(args.check and not report["preserved_except_story_titles_and_new_documents"])


if __name__ == "__main__":
    raise SystemExit(main())
