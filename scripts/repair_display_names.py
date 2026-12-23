"""Remove two verified UI-name collisions from a copy of an archived CHS extraction."""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.branch_history import CURRENT, digest  # noqa: E402
from zzz_story.fetch import sha256_file  # noqa: E402
from zzz_story.manifest import save_manifest  # noqa: E402
from zzz_story.narrative import annotate_attribution, attribution_summary  # noqa: E402
from zzz_story.playback.city_route import require  # noqa: E402
from zzz_story.reader import CorpusReader  # noqa: E402
from zzz_story.speakers import load_alias_map, structured_speaker  # noqa: E402
from zzz_story.textmap import load_language_map, load_text_map  # noqa: E402
from zzz_story.validate import validate_output  # noqa: E402
from zzz_story.writers import write_jsonl  # noqa: E402

# Hash of the four TextMap input hashes. The unnumbered name and Name1
# are different fields, even when a scene has just one named character.
MAPS = "e2c81bc822b5b165ef790a43afd299a78dc02ba720538d5bb2766009b9b0ea51"
FIELDS = {
    "MainChat_Chapter00_0063_01": "MainChat_Chapter00_0063_Name",
    **{f"Chat_ChapterTGS_28_{i:02d}": "Chat_ChapterTGS_28_Name1" for i in (1, 2, 3, 5, 6, 7, 8, 9, 11)},
}
AVATARS = "FileCfg/AvatarBaseTemplateTb.json"


def matches_version(manifest):
    return (manifest.get("source_version") == CURRENT and manifest.get("language") == "CHS"
            and digest({k: v["sha256"] for k, v in manifest.get("files", {}).items()
                        if k.startswith("TextMap/")}) == MAPS)


def without_ui_name(row):
    """A compatibility view for unmodified archives. Keep the actual source evidence."""
    field = FIELDS.get(row.get("source_key"))
    if not field or row.get("speaker") != "名称":
        return row
    link = row.get("perform") or {}
    hits = link.get("occurrences", ())
    require(row.get("speaker_source") == "perform" and row["line_type"] == "dialogue"
            and row.get("speaker_id", "名称") == "名称" and not row.get("has_voice")
            and link.get("avatars") == [field] and not link.get("voice_keys")
            and len(hits) == 1 and hits[0].get("avatar") == field and hits[0].get("actor_id") == 0
            and hits[0].get("node_type") == "MainCityChatPlayStoryNode" and not hits[0].get("is_option")
            and not hits[0].get("is_narration"), "姓名键缺失的记录出现新署名依据")
    result = {k: v for k, v in row.items() if k not in ("speaker", "speaker_id")}
    result.update(line_type="unknown", speaker_source="none", speaker_confidence=0.0)
    annotate_attribution([result])
    require(result["speaker_gap_reason"] == "display_name_unresolved", "缺失的姓名键另有证据")
    result.pop("speaker_slot", None)
    return result


def _sources(manifest, cache):
    require(matches_version(manifest), "当前副本不对应已核对的中英文原文")
    files = {k: cache / k for k in manifest["files"] if k.startswith("TextMap/") or k == AVATARS}
    for k, path in files.items():
        require(sha256_file(path) == manifest["files"][k]["sha256"], f"原文表或角色表不符 {k}")
    text = load_text_map(files)
    en = load_language_map(files, "EN")
    require(en["Weapon_Sort_Name"] == "Name" and text.get("Weapon_Sort_Name") == "名称"
            and all(not text.get(k) for k in FIELDS.values()), "姓名键或界面标签有变化")
    return text, load_alias_map(text, en, json.loads(files[AVATARS].read_bytes()))


def repair(source, destination, cache):
    """Rebuild only the two affected members and counters, never a user's source directory."""
    source, destination = source.resolve(), destination.resolve()
    require(source.is_dir() and not destination.is_relative_to(source) and not destination.exists(),
            "请把副本写到输入目录以外的新路径")
    reader = CorpusReader(source)
    manifest = reader.manifest
    text, aliases = _sources(manifest, cache)
    changed = []
    found = set()

    def checked(member):
        for row in reader.rows(member):
            key = row["source_key"]
            if key in FIELDS:
                require(key not in found and row["text"] == text.get(key), "待核对的姓名键重复或原文变化")
                found.add(key)
                info = structured_speaker(row["perform"], text, aliases)
                require(not info.speaker and info.alias == FIELDS[key], "姓名键已有新的可用署名")
                corrected = without_ui_name(row)
                if corrected is not row:
                    changed.append(row["line_id"])
                require(not corrected.get("speaker") and corrected["speaker_gap_reason"] == "display_name_unresolved",
                        "旧版原文有未核对的角色名")
                row = corrected
            yield row

    story = list(checked("story.jsonl"))
    require(len(story) == manifest["counts"]["total_lines"], "主线条数与清单不符")
    manifest["counts"]["speaker_lines"] = sum(bool(row.get("speaker")) for row in story)
    manifest["attribution"] = attribution_summary(story)
    # Previously installed reading pages contain materialized attributions.
    # Exclude just that generated directory and reinstall from a fresh export.
    old = source / "lore/playback"
    for season in ("season1", "season2", "season3"):
        manifest["playback"].pop(season + "_reading", None)

    def skip(path, names):
        if Path(path) == source:
            return {"story.jsonl", "extra.jsonl", "manifest.json"}
        return {"season1", "season2", "season3"} if Path(path) == old else set()

    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=destination.parent) as temp:
        copy = Path(temp) / "corpus"
        shutil.copytree(source, copy, ignore=skip)
        write_jsonl(story, copy / "story.jsonl")
        total = write_jsonl(checked("extra.jsonl"), copy / "extra.jsonl")
        require(total == manifest["counts"]["extra_lines"] and found == FIELDS.keys(), "补充原文或姓名记录不完整")
        save_manifest(copy, manifest)
        issues = validate_output(copy)
        require(not issues, f"署名副本校验失败 {issues[:3]}")
        copy.rename(destination)
    return changed


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--copy-to", type=Path, required=True)
    parser.add_argument("--cache", type=Path, default=Path("data/cache/3.4.0"))
    args = parser.parse_args()
    corrected = repair(args.source, args.copy_to, args.cache)
    print(f"已在新副本移除 {len(corrected)} 处界面标签误署名。请用新副本重新导出顺读稿。")
