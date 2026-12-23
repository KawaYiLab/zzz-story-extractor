"""Rebuild the ChapterTGS meeting comparison from local scripts and archived 3.4 inputs."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.branch_assets import token_for  # noqa: E402
from scripts.branch_history import CURRENT, digest  # noqa: E402
from scripts.branch_meeting import (  # noqa: E402
    CAST,
    CHATS,
    NUMBERS,
    PLACE,
    PROJECTION,
    STEPS,
    UNTIMED,
    check_material,
)
from scripts.build_branch_history import render  # noqa: E402
from scripts.checked_inputs import checked_inputs, checked_scripts, reviewed_projection  # noqa: E402
from zzz_story.clean import clean_text  # noqa: E402
from zzz_story.fetch import detect_game_dir  # noqa: E402
from zzz_story.perform_graph import (  # noqa: E402
    graph_from_raw,
    sequence,
    story_sections,
)
from zzz_story.playback.city_route import require  # noqa: E402
from zzz_story.reader import CorpusReader  # noqa: E402
from zzz_story.sources.dialogue_nodes import _name, bubble_nodes, dialogue_nodes  # noqa: E402
from zzz_story.sources.legacy_tables import _table  # noqa: E402
from zzz_story.sources.playback_resources import Resources  # noqa: E402
from zzz_story.sources.tables import PERFORM, performances  # noqa: E402


def _targets(data):
    owners = {k: row for k, row in _table(data, "MainCityQuest").items()
              if set(row.numbers(38)) & {v[0] for v in CAST.values()}}
    require(set(owners) == set(STEPS), "临街出口人物另有任务引用")
    for section, key in enumerate(STEPS, 1):
        row = owners[key]
        require(row.number(11) == 100301001 and row.number(2) == 1 and row.number(10) == section
                and row.numbers(36) == (section,) and row.numbers(38) == tuple(v[0] for v in CAST.values()),
                "临街出口的目标或区域变化")
    objects = _table(data, "MainCityObject")
    for tag, npc, _ in CAST.values():
        require(objects[tag].number(1) == npc and objects[tag].text(2) == PLACE, "临街出口的站位或 NPC 变化")


def _registered(data, payload):
    table = _table(data, "Perform")
    pairs = [(n, table[n].text(2), table[n].text(3)) for n in NUMBERS]
    paths = set()
    for n, male, female in pairs:
        require(male and female and (male == female) == (n not in CHATS)
                and table[n].number(1) == (3 if n in CHATS else 4)
                and not paths & {male, female}, "临街出口的双视角登记不同或脚本共用")
        paths.update((male, female))
    ids = {str(n) for n in NUMBERS}
    sources = [(int(r.id), r.asset, r.alternate_asset) for r in performances(payload)
               if r.asset in paths or r.alternate_asset in paths or r.id in ids]
    owners = {k for k, r in table.items() if r.text(2) in paths or r.text(3) in paths}
    require(sorted(sources) == sorted(pairs) and owners == set(NUMBERS), "临街出口的两份演出表不一致或另有登记")
    return pairs


def _chat(raw, side, text):
    tag, _, name = CAST[side]
    _, parts = story_sections(raw)
    action, = sequence(parts[0][0].get("actionList"))
    actor = action.get("avatarName")
    require(_name(action) == "MainCityChatNPCEnterAction" and action.get("avatarId") == tag
            and action.get("location") == 0 and text.get(actor) == name, "临街出口的进场角色不符")
    speech = [[i, j, node] for i, part in enumerate(parts) for j, node in enumerate(part)
              if _name(node) == "MainCityChatPlayStoryNode"]
    slots = {node.get("npcLocation") for _, _, node in speech}
    require(len(slots) == 1 and len(speech) == 5 and all(
        node.get("avatarId") == tag and node.get("avatarName") == actor for _, _, node in speech
    ), "交谈的发言人与进场角色不同")
    marks, moves, ui, calls = [], [], [], []
    sections = dialogue_nodes(raw, marks=marks, transitions=moves, interfaces=ui, timeline_calls=calls, text=text)
    require(not (moves or ui or calls) and marks == [[0, 0, "enter", tag]] + [
        [i, j, "speaker", tag] for i, j, _ in speech
    ], "临街出口交谈中另有动作或转场")
    return dict(sections=sections, city_marks=marks, actor_key=actor, entry_slot=0, speech_slot=slots.pop())


def _untimed(raw):
    # Zero duration has no verified playback semantics. Retain the source
    # node alone without passing it through the timed-bubble reader.
    _, (group,) = story_sections(raw)
    opener, line = group
    action, = sequence(opener.get("actionList"))
    require(_name(opener) == "GalActionPlayNode" and _name(action) == "GalBubbleAction"
            and _name(line) == "GalBubbleStoryNode" and line.get("Speaker") == "A"
            and line.get("Text") == "Bubble_ChapterTGS_34_01" and not line.get("Voice")
            and all((node.get("sectionIdx"), node.get("subSectionIdx")) == (0, i)
                    for i, node in enumerate(group))
            and line.get("StartTime") == line.get("EndTime") == 0, "无时长气泡节点变化")
    return dict(raw_cue=[line.get("Text"), 0, 0])


def inventory(reader, tables, cache, resources):
    require(reader.manifest["source_version"] == CURRENT, "临街出口的核对版本不同")
    sources, data, text, files = checked_inputs(reader.manifest, tables, cache,
                                               ["Perform", "MainCityObject", "MainCityQuest"], [PERFORM])
    _targets(data)
    pairs = _registered(data, json.loads(files[PERFORM].read_bytes()))
    paths = {p: (n, side) for n, m, f in pairs for p, side in ((m, "M"), (f, "F"))}
    scripts, keys = {}, {}
    for path, raw, meta in checked_scripts(resources, set(paths)):
        n, side = paths[path]
        if n in CHATS:
            report = reader.manifest["playback"]["diagnostics"].get("rescue_source_check")
            require(not report or (meta["block"] == report["reverified_block"]
                                   and meta["block_xxh64"] == report["xxh64"]), "搜救资源块不符")
            meta.update(_chat(raw, side, text))
        elif n == UNTIMED:
            meta.update(_untimed(raw))
        else:
            meta.update(cues=bubble_nodes(raw))
        occurrences = graph_from_raw(raw).occurrences
        meta["occurrences"] = digest(occurrences)
        keys.setdefault(n, set()).update(occurrences)
        scripts[path] = meta
    items = {}
    for n, male, female in pairs:
        field = "dialogue" if n in CHATS else "untimed" if n == UNTIMED else "bubble"
        item = dict(id=token_for(n), kind="Chat" if n in CHATS else "Bubble", type_id=3 if n in CHATS else 4,
                    binding="perform_occurrences", assets=dict(M=male, F=female), registry_only=True,
                    lines=["EX_" + k for k in sorted(keys[n])])
        item[field] = {p: scripts[p] for p in (male, female)}
        items[item["id"]] = item
    wanted = set(paths)
    selected = [r for r in reader.rows("extra.jsonl") if wanted.intersection((r.get("perform") or {}).get("assets", ()))]
    rows = {r["line_id"]: r for r in selected}
    require(len(rows) == len(selected) and rows.keys() == {k for item in items.values() for k in item["lines"]}
            and all(r["text"] == clean_text(text.get(r["source_key"]), r.get("selected_variant")).text
                    for r in selected), "临街出口脚本与语料原文不一致")
    check_material(items, rows)
    return dict(sources=sources, items=items)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--tables", type=Path, required=True)
    parser.add_argument("--cache", type=Path, default=Path("data/cache/3.4.0"))
    parser.add_argument("--game", type=Path)
    parser.add_argument("--output", type=Path, help="Write a new projection for review instead of checking")
    args = parser.parse_args()
    game = detect_game_dir(args.game)
    require(game, "未找到本机游戏")
    reader = CorpusReader(args.source, "extra.jsonl")
    proof = inventory(reader, args.tables, args.cache, Resources.open(game))
    if args.output:
        with args.output.open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(render(proof))
    else:
        require(proof == reviewed_projection(PROJECTION, proof), "临街出口脚本或来源变化，需要重新核查")
    print(f"已核对 {len(STEPS)} 个任务目标、{len(CHATS)} 组双视角交谈和 {len(NUMBERS) - len(CHATS)} 条气泡")


if __name__ == "__main__":
    main()
