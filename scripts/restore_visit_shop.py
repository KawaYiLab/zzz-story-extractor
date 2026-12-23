"""Rebuild only Anby's verified grocery-store interactions in a copy of an earlier corpus."""

from __future__ import annotations

import argparse
import shutil
import sys
from collections import defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.check_visit_shop import inventory  # noqa: E402
from zzz_story.domains.agent_views import street_sections  # noqa: E402
from zzz_story.domains.agents import _encounters, _link_interactions  # noqa: E402
from zzz_story.domains.shop_dialogue import project_shop  # noqa: E402
from zzz_story.fetch import detect_game_dir, sha256_file  # noqa: E402
from zzz_story.lore_machine import Documents  # noqa: E402
from zzz_story.manifest import save_manifest  # noqa: E402
from zzz_story.playback.city_route import require  # noqa: E402
from zzz_story.playback.storage import ALL_FILES  # noqa: E402
from zzz_story.reader import CorpusReader  # noqa: E402
from zzz_story.sources.partner_shop import ALL, SPOKEN, reviewed_shop  # noqa: E402
from zzz_story.sources.playback_resources import Resources  # noqa: E402
from zzz_story.sources.reviewed import for_revision  # noqa: E402
from zzz_story.sources.visit_chats import AUDIT  # noqa: E402
from zzz_story.textmap import load_text_map  # noqa: E402
from zzz_story.validate import validate_output  # noqa: E402
from zzz_story.writers import write_jsonl  # noqa: E402

DOCS = "lore/documents.jsonl"
PAGE = "lore/agents/01_狡兔屋.md"
OVERVIEW = "lore/agents/00_代理人全景总览.md"
DOC_ID = "lore:agents:agent:1011"


def _view(records):
    machine = Documents({}, "M")
    doc = machine.begin("agents", "1011", "安比", PAGE.removeprefix("lore/"), doc_type="agent")
    machine.end()
    _link_interactions(SimpleNamespace(machine=machine), records, {"1011"})
    groups = {"Chat": defaultdict(list), "Bubble": defaultdict(list)}
    for r in records:
        group = (r["scope"], r["family"], r["scene"], r["event_tag"])
        groups[r["family"]][group].append(r)
    chats, bubbles = (_encounters({}, group, "M") for group in groups.values())
    stats = f"街区 {len(chats)}幕" + (f" / 气泡 {len(bubbles)}组" if bubbles else "")
    return doc["items"], "\n".join(street_sections(chats, bubbles)), stats


def _document_rows(reader, old, new):
    found = False
    for row in reader.rows(DOCS):
        if row.get("doc_id") == DOC_ID:
            require(not found and row["items"][-len(old):] == old, "安比原有互动索引与原文不符")
            found = True
            row["items"][-len(old):] = new
        yield row
    require(found, "没有找到安比档案")


def _audit_rows(reader, changes):
    for row in reader.rows(AUDIT):
        if row["source_key"] not in SPOKEN:
            yield row
    yield from changes


def _replace(path, old, new):
    raw = path.read_bytes()
    newline = "\r\n" if b"\r\n" in raw else "\n"
    before, after = (s.replace("\n", newline).encode() for s in (old, new))
    require(raw.count(before) == 1, f"安比原有阅读页与互动索引不符 {path.name}")
    path.write_bytes(raw.replace(before, after))


def restore(source, destination, tables, cache, game=None):
    source, destination = source.resolve(), destination.resolve()
    require(source.is_dir() and not destination.is_relative_to(source) and not destination.exists(),
            "请把副本写到输入目录以外的新路径")
    reader = CorpusReader(source, AUDIT, DOCS)
    proof = inventory(reader, tables, cache, Resources.open(detect_game_dir(game)))
    require(proof == for_revision(reviewed_shop(), proof["sources"]["revision"]), "杂货店脚本或输入表与核对版本不同")
    text = load_text_map({k: cache / k for k in proof["sources"]["files"] if k.startswith("TextMap/")}, "CHS")
    existing = [r for r in reader.rows(AUDIT) if r.get("agent_id") == "1011" or r["source_key"] in ALL]
    inputs = [r for r in existing if r["source_key"] in ALL]
    require(len(inputs) == len(SPOKEN) and all("shop_context" not in r for r in inputs), "已补录或存在额外的杂货店记录")
    links = {r["source_key"]: r["perform"] for r in inputs} | proof["additions"]
    changes = project_shop(inputs, text, links, proof)
    old, old_page, old_count = _view(existing)
    new, new_page, new_count = _view([r for r in existing if r["source_key"] not in SPOKEN] + changes)
    require([i for i in old if i["source_key"] not in ALL] == [i for i in new if i["source_key"] not in ALL]
            and len(new) - len(old) == len(ALL) - len(SPOKEN), "其他互动的文档引用发生变化")
    summary = reader.manifest
    stats = summary["counts"]["lore"]
    for k in ("lore_dialogue_candidates", "lore_machine_items", "lore_machine_audit_references"):
        stats[k] += len(changes) - len(inputs)
    stats["lore_dialogue_speaker_resolved"] += len(SPOKEN)
    summary["playback"].pop("season1_reading", None)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=destination.parent) as temp:
        copy = Path(temp) / "corpus"
        shutil.copytree(source, copy, ignore=lambda p, _: {"season1"} if Path(p) == source / "lore/playback" else set())
        write_jsonl(_audit_rows(reader, changes), copy / AUDIT)
        write_jsonl(_document_rows(reader, old, new), copy / DOCS)
        _replace(copy / PAGE, old_page, new_page)
        overview = next(line for line in (copy / OVERVIEW).read_text(encoding="utf8").splitlines()
                        if line.startswith("| `1011` | **安比** |"))
        require(overview.endswith(f"| {old_count} |"), "代理人总览中的安比对话统计不同")
        _replace(copy / OVERVIEW, overview, overview.replace(old_count, new_count))
        save_manifest(copy, summary)
        for name in ("story.jsonl", "supplement.jsonl", "extra.jsonl", *("lore/" + f for f in ALL_FILES.values())):
            require(sha256_file(source / name) == sha256_file(copy / name), f"不应改写剧情或播放索引 {name}")
        issues = validate_output(copy)
        require(not issues, f"补录副本校验失败 {issues[:3]}")
        copy.rename(destination)
    print(f"已核对 {len(SPOKEN)} 句发言，新增两项玩家选项、一段收尾和两条独立气泡。")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--copy-to", type=Path, required=True)
    parser.add_argument("--tables", type=Path, required=True)
    parser.add_argument("--cache", type=Path, default=Path("data/cache/3.4.0"))
    parser.add_argument("--game", type=Path)
    args = parser.parse_args()
    restore(args.source, args.copy_to, args.tables, args.cache, args.game)
