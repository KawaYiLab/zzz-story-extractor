"""Reproduce the five partner-chat projections from local, verified game assets."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.build_branch_history import render  # noqa: E402
from scripts.checked_inputs import checked_inputs, reviewed_projection  # noqa: E402
from zzz_story.fetch import detect_game_dir  # noqa: E402
from zzz_story.perform_graph import (  # noqa: E402
    asset_hash,
    graph_from_raw,
    has_story_sections,
    perform_objects,
    sequence,
    story_sections,
)
from zzz_story.playback.city_route import require  # noqa: E402
from zzz_story.reader import CorpusReader  # noqa: E402
from zzz_story.sources.city_positions import city_marks  # noqa: E402
from zzz_story.sources.dialogue_nodes import _instruction, _name  # noqa: E402
from zzz_story.sources.legacy_tables import _table  # noqa: E402
from zzz_story.sources.playback_resources import Resources  # noqa: E402
from zzz_story.sources.tables import AVATAR as AVATAR_TABLE  # noqa: E402
from zzz_story.sources.tables import PERFORM, performances  # noqa: E402
from zzz_story.sources.transition_text import requests  # noqa: E402
from zzz_story.sources.visit_chats import (  # noqa: E402
    AUDIT,
    AVATAR,
    PARALLEL,
    PROJECTION,
    SCENES,
    STEPS,
    TIPS,
    keys_for,
    project_scene,
    scene_group,
    signature,
)

_TABLES = ("MainCityQuest", "MainCityObject", "MainCityObjectState", "QuestConfig",
           "PartnerEventConfig", "PartnerConfig", "NPCSub",
           "Perform", "LoadingPageTips", "TransitionConfig")


def load_sources(manifest, tables, cache):
    bindings, data, text, files = checked_inputs(manifest, tables, cache, _TABLES, (PERFORM, AVATAR_TABLE))
    return bindings, data, text, json.loads(files[PERFORM].read_bytes())


def check_tasks(data, text):
    quests = _table(data, "MainCityQuest")
    objects = _table(data, "MainCityObject")
    states = _table(data, "MainCityObjectState")
    rows = _table(data, "QuestConfig")
    partners = _table(data, "PartnerConfig")[101011]
    events = _table(data, "PartnerEventConfig")
    require(partners.number(1) == 1011 and partners.number(4) == 100172041 and partners.text(15) == AVATAR
            and events[10050062].number(2) == events[10050014].number(2) == 101011
            and text.get(_table(data, "NPCSub")[100172041].text(1)) == text.get(AVATAR) == "安比",
            "会面角色不符")
    targets = {}
    for step, tag in STEPS.items():
        q, obj = quests[step], objects[tag]
        owners = [k for k, q in quests.items() if tag in q.numbers(38)]
        require(owners == [step] and q.numbers(38) == (tag,) and q.number(11) == 10050062
                and obj.number(1) == 100172041 and not obj.numbers(41), "会面任务目标或交互变化")
        state = states[obj.number(24)]
        targets[str(step)] = dict(
            position=obj.text(2), pose=obj.number(24), prop=obj.text(26),
            parameters=[[state.text(k + j) for j in range(3)] for k in (3, 6, 9) if state.text(k)],
            objective=[q.number(2), q.text(7), q.number(10), list(q.numbers(36))],
            description=signature(text.get(rows[step].text(3))), target=signature(text.get(rows[step].text(4))),
        )
    positions = {k: t["position"] for k, t in targets.items()}
    require(all(positions.values()) and len(set(positions.values())) == 3, "站位重复或缺失")
    require([t["prop"] for t in targets.values()] == ["Hamburger:true", "", ""]
            and not quests[4025208].number(11) and not quests[4025208].numbers(38)
            and text.get(rows[4025208].text(4)) == text.get(rows[10050020].text(4))
            and text.get(rows[4025208].text(3)) == text.get(rows[10050020].text(3)) + "。",
            "会面道具或同名目标变化")
    for k, (tip, enabled, position, key) in TIPS.items():
        tr = _table(data, "TransitionConfig")[k]
        page = _table(data, "LoadingPageTips")[tip]
        require(tr.number(4) == 2 and tr.number(5) == tip and tr.flag(6) is enabled and tr.text(7) == position
                and page.number(3) == 4 and page.text(5) == key and text.get(key), "会面加载文字变化")
    require(text.get(PARALLEL) == text.get(TIPS[10322][-1]), "同文加载提示变化")
    return targets


def verify_trust_ui(node):
    require(_name(node) == "MainCityChatShowUIGeneralIntimacyUpNode"
            and node.get("PartnerID") == 101011 and node.get("ModTrustType") == 1
            and node.get("usePopShowModel") is False and node.get("allowSkip") is False
            and node.get("nodeType") == 19, "信赖界面参数变化")


def project(raw, number, tag, actor):
    _, parts = story_sections(raw)
    exit_chat = number == 30040039
    require(city_marks(parts) == [[0, 1, "look", tag]] + ([[2, 2, "exit", 50020]] if exit_chat else [])
            and requests(parts) == ([(2, 2, 50020, None)] if exit_chat else []), "注视对象或转场变化")
    sections, entries, trust = [], [], []
    for i, group in enumerate(parts):
        section = []
        for j, node in enumerate(group):
            kind = _name(node)
            if kind == "MainCityChatActionPlayNode":
                action, = sequence(node.get("actionList"))
                require(_name(action) == "MainCityChatNPCEnterAction" and action.get("location") == 0
                        and action.get("avatarId") == 0 and action.get("avatarName") == actor, "安比进场角色不符")
                entries.append([i, j])
            if kind == "MainCityChatPlayStoryNode":
                require(node.get("npcLocation") == 0 and node.get("avatarName") == actor
                        and node.get("avatarId") == (1011 if actor == AVATAR else 0), "安比说话槽变化")
            if kind == "MainCityChatShowUIGeneralIntimacyUpNode":
                # This one reviewed, non-branching UI cue must not relax
                # the general city dialogue reader's handling of new nodes.
                verify_trust_ui(node)
                trust.append([i, j, node.get("PartnerID")])
                section.append({"say": []})
            else:
                section.append(_instruction(node, (i, j), j + 1 == len(group)))
        sections.append(section)
    require(entries == ([[0, 0], [0, 2]] if actor == AVATAR else [[0, 0]])
            and trust == ([[2, 0, 101011]] if exit_chat else []), "进场或信赖界面节点变化")
    return dict(sha256=hashlib.sha256(raw).hexdigest(), look=[0, 1, tag], entries=entries,
                trust=trust, exit=[2, 2, 50020] if exit_chat else None, sections=sections,
                occurrences=signature(graph_from_raw(raw).occurrences))


def inventory(reader, tables, cache, resources):
    bindings, data, text, payload = load_sources(reader.manifest, tables, cache)
    targets = check_tasks(data, text)
    perf = _table(data, "Perform")
    paths, groups = {}, {}
    for prefix, (step, media, _) in SCENES.items():
        actor = AVATAR if prefix.endswith("PartnerCat_0519") else f"{prefix}_Name01"
        require(text.get(actor) == "安比", "会面角色名称不符")
        groups[prefix] = dict(actor=actor, text=signature([[k, text.get(k)] for k in keys_for(prefix)]), scripts=[])
        for number in media:
            row = perf[number]
            asset = row.text(2)
            require(row.number(1) == 3 and asset and asset == row.text(3) and asset not in paths,
                    "伙伴对话双视角路径不符或重复")
            paths[asset] = (number, STEPS[step], prefix)
    pairs = [(int(r.id), r.asset, r.alternate_asset) for r in performances(payload)
             if r.asset in paths or r.alternate_asset in paths]
    require(sorted(pairs) == sorted((n, p, p) for p, (n, _, _) in paths.items()), "演出登记不一致")
    seen = set()
    for block, names in resources.locate(set(paths)).items():
        hashes = {asset_hash(p): p for p in names}
        require(len(hashes) == len(names), "伙伴脚本路径哈希冲突")
        for cab, content in resources.cabs(block):
            if not has_story_sections(content):
                continue
            for path, obj, raw in perform_objects(content, hashes):
                require(path not in seen, "伙伴脚本重复")
                seen.add(path)
                number, tag, prefix = paths[path]
                proof = groups[prefix]
                proof["scripts"].append(dict(
                    perform=number, asset=path, block=block, cab=cab, object=obj,
                    block_xxh64=resources.entries[f"Blocks/{block}.blk"]["md5"],
                    **project(raw, number, tag, proof["actor"]),
                ))
    require(seen == paths.keys(), "未找到全部伙伴脚本")
    audit = [r for r in reader.rows(AUDIT) if scene_group(r)]
    for prefix, proof in groups.items():
        proof["scripts"].sort(key=lambda s: s["perform"])
        project_scene(prefix, [r for r in audit if scene_group(r) == prefix], proof)
    return dict(sources=bindings, targets=targets, groups=groups)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--tables", type=Path, required=True, help="Archived client .bin table directory")
    parser.add_argument("--cache", type=Path, default=Path("data/cache/3.4.0"))
    parser.add_argument("--game", type=Path)
    parser.add_argument("--output", type=Path, help="Write a new projection for review instead of checking")
    args = parser.parse_args()
    game = detect_game_dir(args.game)
    require(game, "未找到本机游戏")
    reader = CorpusReader(args.source, AUDIT)
    proof = inventory(reader, args.tables, args.cache, Resources.open(game))
    if args.output:
        with args.output.open("x", encoding="utf-8", newline="\n") as f:
            f.write(render(proof))
    else:
        require(proof == reviewed_projection(PROJECTION, proof), "安比会面脚本或来源变化，需要重新核查")
    print("已核对安比会面的三个任务目标、五份双视角脚本和两条加载文字")


if __name__ == "__main__":
    main()
