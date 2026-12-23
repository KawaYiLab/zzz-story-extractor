"""Check the exact partner-chat ownership and order change between two matching packages."""

from __future__ import annotations

import argparse
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from zzz_story.playback.city_route import require  # noqa: E402
from zzz_story.playback.storage import ALL_FILES  # noqa: E402
from zzz_story.reader import CorpusReader  # noqa: E402
from zzz_story.sources.visit_chats import (  # noqa: E402
    AUDIT,
    SCENES,
    project_scene,
    reviewed_chats,
    scene_group,
)

_DOCUMENTS = "lore/documents.jsonl"
_UNCHANGED = ("story.jsonl", "supplement.jsonl", "extra.jsonl", *("lore/" + p for p in ALL_FILES.values()))
_AGENT = "lore:agents:agent:1011"
_CAT = "lore:agents:npc:cat_inkky"


def _audit(before, after):
    groups = defaultdict(list)
    changed = {}
    for left, right in zip(before.rows(AUDIT), after.rows(AUDIT), strict=True):
        prefix = scene_group(left)
        key = left["source_key"]
        if not prefix:
            require(left == right, f"出现额外的对白改动 {key}")
            continue
        require(key not in changed and "visit_context" not in left and left["line_order_source"] == "source_key",
                "旧包已包含会面对照或重复来源")
        old = "cat_inkky" if left["event_tag"] == "PartnerCat" else None
        require(left["agent_id"] == old, "原始归属不符")
        groups[prefix].append(left)
        changed[key] = right
    expected = {}
    for prefix, proof in reviewed_chats()["groups"].items():
        notes = project_scene(prefix, groups[prefix], proof)
        for row in groups[prefix]:
            key = row["source_key"]
            note = notes[key]
            order = "dialogue_graph" if note["kind"] == "script" else "source_key"
            target = dict(row, agent_id="1011", context_status="partner_visit",
                          visit_context=note, line_order_source=order)
            if note["kind"] != "script":
                target.update(line_type="narration" if note["kind"] == "exit_tip" else "text",
                              speaker_status="not_applicable", speaker_gap_reason=None)
            require(changed[key] == target, f"改动超出归属、顺序和加载文字类型 {key}")
        expected.update(notes)
    return expected


def _documents(reader, expected, *, corrected):
    remaining, attached = {}, {}
    rows = reader.rows(_DOCUMENTS)
    header = next(rows)
    seen = set()
    for doc in rows:
        key = doc["doc_id"]
        require(key not in seen, f"重复文档 {key}")
        seen.add(key)
        items = []
        for item in doc["items"]:
            source = item["source_key"]
            if source not in expected:
                items.append(item)
                continue
            require(source not in attached and item["kind"] == "audit" and item["section_kind"] == "daily"
                    and item["record_source"] == AUDIT.removeprefix("lore/"), f"重复或无效的互动来源 {source}")
            prefix = source.rsplit("_", 1)[0]
            tag, event = prefix.removeprefix("PartnerTalkChat_").split("_")
            scene = f"PartnerTalkChat|Chat|{tag}|{event}"
            old = _CAT if tag == "PartnerCat" else "lore:agents:interaction:" + scene
            require(key == (_AGENT if corrected else old) and item["scene_id"] == scene, f"文档归属不符 {source}")
            if corrected:
                require(item["scene_title"] and item["section_title"] == "安比的困扰 · " + item["scene_title"],
                        "缺少会面标题")
            attached[source] = {k: v for k, v in item.items() if k not in ("section_title", "scene_title")}
        if items:
            remaining[key] = dict(doc, items=items)
        else:
            require(not corrected and key.startswith("lore:agents:interaction:PartnerTalkChat|Chat|Chapter1000|"),
                    f"意外的空文档 {key}")
    require(attached.keys() == expected.keys(), "会面原文缺少查询引用")
    if corrected:
        order = sorted(expected, key=lambda k: expected[k]["kind"] == "matching_tip")
        require(list(attached) == order, "查询文档的选项或脚本顺序不符")
    return header, remaining, attached


def compare(before, after):
    args = (AUDIT, _DOCUMENTS, *_UNCHANGED)
    left, right = CorpusReader(before, *args), CorpusReader(after, *args)
    require(left.manifest["files"] == right.manifest["files"]
            and left.manifest["playback"] == right.manifest["playback"], "原始版本或播放索引变化")
    for member in _UNCHANGED:
        require(left.digest(member) == right.digest(member), f"不应变化的文件 {member}")
    notes = _audit(left, right)
    require(_documents(left, notes, corrected=False) == _documents(right, notes, corrected=True),
            "出现其他文档或原文改动")
    stats = dict(left.manifest["counts"]["lore"])
    stats["lore_machine_documents"] -= len(SCENES) - 1
    stats["lore_dialogue_unassigned"] -= sum(n for k, (_, _, n) in SCENES.items() if "Chapter1000" in k)
    require(stats == right.manifest["counts"]["lore"], "设定统计与原文去向不一致")
    return len(notes)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    args = parser.parse_args()
    print(f"已逐条核对 {compare(args.before, args.after)} 条互动的归属、分支和来源，其余查询文档一致")
