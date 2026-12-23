"""Keep unplaced rescue scripts separate from task calls and replays."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.branch_history import CURRENT, DATA, digest  # noqa: E402
from scripts.branch_rescue import ARCHIVE, ENTRIES, TAPES, check_archive  # noqa: E402
from scripts.branch_rescue_client import TABLES, current_rescue  # noqa: E402
from scripts.branch_rescue_history import MENU_FILE  # noqa: E402
from scripts.checked_inputs import checked_inputs, checked_scripts  # noqa: E402
from zzz_story.fetch import detect_game_dir  # noqa: E402
from zzz_story.perform_graph import graph_from_raw  # noqa: E402
from zzz_story.playback.city_route import require  # noqa: E402
from zzz_story.playback.reading_sources import source_scene  # noqa: E402
from zzz_story.playback.recovery import _slots  # noqa: E402
from zzz_story.reader import CorpusReader  # noqa: E402
from zzz_story.sources import rescue_excerpts as excerpts  # noqa: E402
from zzz_story.sources.dialogue_nodes import dialogue_nodes  # noqa: E402
from zzz_story.sources.legacy_tables import _table  # noqa: E402
from zzz_story.sources.playback_resources import Resources  # noqa: E402
from zzz_story.sources.rescue_gal import (  # noqa: E402
    MISSING,
    PREFIX,
    READABLE,
    SCANS,
    TEXT_SHA256,
    asset_path,
)
from zzz_story.sources.reviewed import for_revision, matches_sources  # noqa: E402
from zzz_story.sources.tables import PERFORM, performances  # noqa: E402

PROJECTION = DATA / "rescue_catalog.json"
REGISTRATIONS = (108032012, 108032014)
CONTEXT_KEYS = {
    3019027: tuple(f"Chat_ChapterTGS_27_{i:02d}" for i in range(1, 4)),
    3019028: tuple(f"Chat_ChapterTGS_28_{i:02d}" for i in range(1, 12)),
}
CONTEXT_IDS = {"EX_" + k for keys in CONTEXT_KEYS.values() for k in keys}
LUNCH_GAP = "Chat_ChapterTGS_27_04"
_CHAT_HASH = "1935387d73c448f1e53257a3c1797031bb41ce642b530b8435ee0d7c6a084095"
_TABLES = ("Perform", "ArchivePerform", "ArchiveFileQuest", "TransitionConfig", "LoadingPageTips", *TABLES)


def _registrations():
    folder = "Data/ScriptConfig/Perform/Data/Chat/ChapterTGS/Chat_ChapterTGS_"
    return {
        **{int(t.split(":")[1]): [1, asset_path(t), asset_path(t)] for t in SCANS},
        **{int(t.split(":")[1]): [3, excerpts.asset_path(t), excerpts.asset_path(t)] for t in excerpts.SCANS},
        3019027: [3, folder + "27.asset", folder + "27.asset"],
        3019028: [3, folder + "28.asset", folder + "28F.asset"],
    }


def check_sample(perform, text, transitions, pages):
    """Check both views and the actual text keys without inferring which quest played them."""
    expected = _registrations()
    paths = {p for _, m, f in expected.values() for p in (m, f)}
    require({k: row for k, row in perform.items() if k in expected or paths.intersection(row[1:])} == expected,
            "搜救演出登记变化或另有脚本共用")
    gal = {k: v for k, v in text.items() if k.startswith(PREFIX)}
    chat = {k: text.get(k) for keys in CONTEXT_KEYS.values() for k in keys}
    names = {**excerpts.NAMES, "TGS_Chat04_01_Name01": "汀曼大师"}
    require(digest({k: text.get(k) for k in excerpts.NEW_KEYS}) == excerpts.NEW_TEXT
            and digest({k: text.get(k) for k in excerpts.ALL_KEYS - excerpts.NEW_KEYS}) == excerpts.EXISTING_TEXT
            and all(text.get(k) == v for k, v in names.items())
            and all(not text.get(k) for k in ("Chat_ChapterTGS_32_01F", "Chat_ChapterTGS_32_02F")),
            "搜救片段原文、缺文或角色署名变化")
    require(len(gal) == 25 and digest(gal) == TEXT_SHA256 and digest(chat) == _CHAT_HASH
            and text.get("Chat_ChapterTGS_27_Name1") == "Fairy"
            and all(not text.get(k) for k in (LUNCH_GAP, MISSING, "Chat_ChapterTGS_28_Name1")),
            "搜救原文、缺文或署名变化")
    require(transitions[10226] == [2, 30048, True, ""] and pages[30048] == [4, "LoadingQuest_30048"]
            and text.get("LoadingQuest_30048") == gal["TGSGalGame_Chapter03_01"],
            "回到六分街的转场提示与旁白不符")
    return dict(gal_sha256=TEXT_SHA256, chat_sha256=_CHAT_HASH, registration_sha256=digest(expected),
                excerpt_keys_sha256=excerpts.NEW_TEXT, reused_keys_sha256=excerpts.EXISTING_TEXT,
                excerpt_names_sha256=digest(names), excerpt_scripts=excerpts.SCANS,
                missing=[MISSING, LUNCH_GAP], transition=10226, tip=30048,
                tip_key="LoadingQuest_30048", narration_key="TGSGalGame_Chapter03_01", trigger_verified=False)


def reviewed_catalog():
    return json.loads(PROJECTION.read_bytes())


def projection(manifest):
    diagnostics = manifest.get("playback", {}).get("diagnostics", {})
    if manifest.get("source_version") != CURRENT or not diagnostics.get("rescue_city"):
        return {}
    proof = reviewed_catalog()
    bindings = proof["sources"]
    files = manifest.get("files", {})
    # Packages predating the season-access audit carry city and SMS tables
    # but did not collect the menu. Their only menu evidence is historical.
    missing_menu = (MENU_FILE not in files and "season_access" not in diagnostics
                    and "FileCfg/QuestConfigTemplateTb.json" in files
                    and "FileCfg/MessageConfigTemplateTb.json" in files)
    require(set(_TABLES) == bindings["tables"].keys()
            and MENU_FILE in bindings["files"]
            and matches_sources(manifest, proof, omitted=(MENU_FILE,) if missing_menu else ()),
            "搜救目录的任务、演出或原文版本不同")
    if report := diagnostics.get("rescue_source_check"):
        require(all(script["block"] == report["reverified_block"] and script["block_xxh64"] == report["xxh64"]
                    for item in proof["contexts"].values() for script in item["scripts"].values()),
                "搜救主城脚本与已核对的资源块不符")
    return proof


def _script_keys(number, path, script):
    keys = CONTEXT_KEYS[number]
    missing = [LUNCH_GAP] if number == 3019027 else []
    if number == 3019028:
        keys = keys[5:] if path.endswith("28F.asset") else keys[:5]
    all_keys = [*keys, *missing]
    sections = [[{"say": []}, *[{"say": [k]} for k in all_keys[:-2]],
                 {"options": [[all_keys[-2], [1, 0]]]}], [{"say": [all_keys[-1]]}]]
    require(script["sections"] == sections, "搜救主城脚本的选项、跳转或缺文位置变化")
    return keys


def check_context(proof, rows):
    require(rows.keys() == CONTEXT_IDS and digest({r["source_key"]: r["text"] for r in rows.values()}) == _CHAT_HASH,
            "搜救主城对照原文缺失或变化")
    for n, keys in CONTEXT_KEYS.items():
        item = proof["contexts"][str(n)]
        kind, male, female = _registrations()[n]
        require(item["type_id"] == kind and item["assets"] == sorted({male, female})
                and item["scripts"].keys() == {male, female} and item["lines"] == ["EX_" + k for k in keys]
                and item["missing"] == ([LUNCH_GAP] if n == 3019027 else [])
                and item["call_verified"] is False and item["tape_entry_verified"] is False,
                "搜救主城演出登记或原文清单变化")
        for path, script in item["scripts"].items():
            visible = _script_keys(n, path, script)
            sides = ["F", "M"] if male == female else ["M" if path == male else "F"]
            slots = _slots({path: script})
            for key in visible:
                row = rows["EX_" + key]
                link = row["perform"]
                require(row["line_id"] == "EX_" + key and row["source_key"] == key
                        and link["assets"] == [path] and link["sides"] == sides and len(link["occurrences"]) == 1
                        and row.get("selected_variant") == (sides[0] if len(sides) == 1 else None),
                        "搜救主城脚本的视角或原文来源不符")
                occ, = link["occurrences"]
                option = occ["is_option"]
                speaker = "Fairy" if n == 3019027 and not option else None
                require({(occ["asset"], occ["section"], occ["node"], option)} == slots[key]
                        and row["line_type"] == ("option" if option else "dialogue" if speaker else "unknown")
                        and row.get("speaker") == speaker, "搜救主城对白的节点或署名不符")


def attach_catalog(index, source, proof, rows, routes, history):
    if not proof:
        return
    require(digest(proof) == history["rescue_catalog_sha256"], "搜救对照与已核验历史版本不符")
    check_context(proof, rows)
    contexts = {}
    for key, item in proof["contexts"].items():
        require("perform:" + key not in index.media, "搜救主城脚本已有调用或索引，需要重新核实")
        scripts = {path: {k: script[k] for k in ("block", "block_xxh64", "sha256", "sections")}
                   for path, script in item["scripts"].items()}
        readings = {}
        for side, path in zip(("M", "F"), _registrations()[int(key)][1:], strict=True):
            records = []
            for name in _script_keys(int(key), path, scripts[path]):
                row = rows["EX_" + name]
                occ, = row["perform"]["occurrences"]
                records.append(dict({k: row[k] for k in ("line_id", "source_key", "line_type", "text", "speaker")
                                     if row.get(k)}, address=[occ["section"], occ["node"]]))
            readings[side] = records
        contexts[key] = dict(item, scripts=scripts, readings=readings)
    scenes = {}
    if index.diagnostics.get("rescue_dialogues"):
        for token in READABLE:
            scenes[token] = source_scene(index, token, routes, dict(comparison="rescue_dialogue", trigger_verified=False))
    chats = {}
    if index.diagnostics.get("rescue_excerpts"):
        for token in excerpts.SCANS:
            chats[token] = source_scene(index, token, routes, dict(comparison="rescue_excerpt", trigger_verified=False))
    source["rescue_catalog"] = dict(
        projection_sha256=history["rescue_catalog_sha256"], tape=proof["tape"], registrations=proof["registrations"],
        contexts=contexts, scenes=scenes, excerpts=chats, comparison=proof["comparison"], samples=list(source["counts"]),
        trigger_verified=False,
    )


def inventory(source: Path, tables: Path, cache: Path, game: Path | None = None, *, config_cache=None):
    reader = CorpusReader(source, "extra.jsonl")
    bindings, data, text, files = checked_inputs(reader.manifest, tables, cache, _TABLES, [PERFORM])
    require(reader.manifest["source_version"] == CURRENT, "搜救目录版本不同")
    perform = _table(data, "Perform")
    archive = _table(data, "ArchivePerform")
    check_archive({k: [r.number(1), r.numbers(13)] for k, r in _table(data, "ArchiveFileQuest").items()},
                  {k: [r.number(4)] for k, r in archive.items()}, later=True)
    actual = {k: [r.number(1), r.text(2), r.text(3)] for k, r in perform.items()}
    client = current_rescue(reader.manifest, bindings, cache, config_cache, data, text, actual,
                            {k: [r.number(4)] for k, r in archive.items()})
    tr = _table(data, "TransitionConfig")[10226]
    tip = _table(data, "LoadingPageTips")[30048]
    comparison = check_sample(actual, text, {10226: [tr.number(4), tr.number(5), tr.flag(6), tr.text(7)]},
                              {30048: [tip.number(3), tip.text(5)]})
    expected = _registrations()
    assets = {p for _, m, f in expected.values() for p in (m, f)}
    pairs = [(int(r.id), r.asset, r.alternate_asset) for r in performances(json.loads(files[PERFORM].read_bytes()))
             if r.asset in assets or r.alternate_asset in assets or int(r.id) in expected]
    require(sorted(pairs) == sorted((n, m, f) for n, (_, m, f) in expected.items()), "两份搜救演出表不一致")
    paths = {p for n in CONTEXT_KEYS for p in actual[n][1:]}
    scripts = {}
    for path, raw, meta in checked_scripts(Resources.open(detect_game_dir(game)), paths):
        marks, transitions, ui, calls = [], [], [], []
        sections = dialogue_nodes(raw, marks=marks, transitions=transitions, interfaces=ui, timeline_calls=calls, text=text)
        require(not (transitions or ui or calls), "搜救主城脚本另有转场、界面操作或时间轴调用")
        meta.update(occurrences=digest(graph_from_raw(raw).occurrences), sections=sections, city_marks=marks)
        scripts[path] = meta
    items = {}
    for n, keys in CONTEXT_KEYS.items():
        type_id, m, f = actual[n]
        selected = {path: scripts[path] for path in sorted({m, f})}
        missing = [key for key in _slots(selected) if not text.get(key)]
        items[str(n)] = dict(perform=n, type_id=type_id, assets=list(selected), lines=["EX_" + k for k in keys],
                             scripts=selected, missing=missing, call_verified=False, tape_entry_verified=False)
    proof = dict(
        sources=bindings, client=client,
        tape=dict(id=TAPES[1100201], episode=1100201, entries=ENTRIES, missing_registrations=list(REGISTRATIONS)),
        registrations={str(n): dict(archive_perform=n, perform=ARCHIVE[n], title=text.get(archive[n].text(1)))
                       for n in REGISTRATIONS},
        contexts=items, comparison=comparison,
    )
    selected = [r for r in reader.rows("extra.jsonl") if r["line_id"] in CONTEXT_IDS]
    require(len(selected) == len(CONTEXT_IDS), "搜救主城原文缺失或重复")
    check_context(proof, {r["line_id"]: r for r in selected})
    return proof


def main(argv=None):
    from scripts.build_branch_history import render

    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("--tables", type=Path, required=True)
    parser.add_argument("--cache", type=Path, default=Path("data/cache/3.4.0"))
    parser.add_argument("--config-cache", type=Path, default=Path("build/phase2/cfg"))
    parser.add_argument("--game", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    proof = inventory(args.source, args.tables, args.cache, args.game, config_cache=args.config_cache)
    if args.output:
        args.output.write_text(render(proof), encoding="utf-8", newline="\n")
    else:
        require(proof == for_revision(reviewed_catalog(), proof["sources"]["revision"]),
                "搜救目录或上下文脚本变化，需要重新核对")
    print("已核对搜救录像、主城对白、双视角演出登记和回到六分街的转场提示")


if __name__ == "__main__":
    main()
