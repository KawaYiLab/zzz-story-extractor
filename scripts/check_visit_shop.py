"""Rebuild the Anby grocery-store comparison and verify the two mutually exclusive answers."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.branch_history import CURRENT, digest  # noqa: E402
from scripts.branch_visit_state import (  # noqa: E402
    CHAINS,
    PARENT,
    STORE,
    TARGETS,
    objectives,
    parent_lists,
    progress,
    text_facts,
)
from scripts.check_branch_city import TABLES, client_city  # noqa: E402
from scripts.check_visit_chats import verify_trust_ui  # noqa: E402
from scripts.checked_inputs import checked_inputs, checked_scripts, reviewed_projection  # noqa: E402
from zzz_story.fetch import detect_game_dir  # noqa: E402
from zzz_story.perform_graph import (  # noqa: E402
    graph_from_raw,
    graph_links,
    sequence,
    story_sections,
)
from zzz_story.playback.city_route import require  # noqa: E402
from zzz_story.reader import CorpusReader  # noqa: E402
from zzz_story.sources.city_positions import city_marks  # noqa: E402
from zzz_story.sources.dialogue_nodes import _instruction, _name, bubble_nodes  # noqa: E402
from zzz_story.sources.legacy_tables import _table  # noqa: E402
from zzz_story.sources.partner_shop import (  # noqa: E402
    ACTOR,
    ALL,
    BUBBLES,
    CHAT,
    END,
    KEYS,
    PROJECTION,
    SPOKEN,
    script_order,
)
from zzz_story.sources.playback_resources import Resources  # noqa: E402
from zzz_story.sources.tables import PERFORM, performances  # noqa: E402
from zzz_story.sources.transition_text import requests  # noqa: E402
from zzz_story.sources.visit_chats import AUDIT, reviewed_chats  # noqa: E402

SOURCES = (*TABLES, "SpecialQuest", "PartnerConfig", "PartnerEventConfig", "LoadingPageTips", "TransitionConfig")
OTHER_CHAT = 30040090


def _chat(raw, number):
    _, parts = story_sections(raw)
    look = [0, 1, 900107]
    require(city_marks(parts) == [[0, 1, "look", 900107]] and not requests(parts)
            and parts[0][1].get("Enable") is True, "注视对象、转场或镜头变化")
    action, = sequence(parts[0][0].get("actionList"))
    require(_name(action) == "MainCityChatNPCEnterAction" and action.get("avatarId") == 0
            and action.get("avatarName") == ACTOR and action.get("location") == 0, "杂货店进场角色不符")
    sections, occupied, trust = [], [], []
    for i, group in enumerate(parts):
        section = []
        for j, node in enumerate(group):
            kind = _name(node)
            if kind == "MainCityChatPlayStoryNode":
                require(node.get("npcLocation") == 0 and node.get("avatarId") == 0 and node.get("avatarName") == ""
                        and node.get("hideAvatarName") is False, "杂货店说话人或位置变化")
                occupied.append([i, j])
            if kind == "MainCityChatShowUIGeneralIntimacyUpNode":
                verify_trust_ui(node)
                trust.append([i, j, 101011])
                section.append({"say": []})
                continue
            section.append(_instruction(node, (i, j), j + 1 == len(group)))
        sections.append(section)
    # No other entry, exit or reassignment may intervene between entering
    # slot zero and speaking. This does not change general name inference.
    kinds = [[_name(node).removeprefix("MainCityChat") for node in group] for group in parts]
    first = ["ActionPlayNode", "LookIKNode"]
    expected = [first + ["PlayStoryNode"]]
    if number == CHAT:
        expected = [first + ["PlayStoryNode"] * 5 + ["TransitionNode"],
                    ["PlayStoryNode", "PlayStoryNode", "TransitionWithActionsNode"],
                    ["SetSpecialsNode", "ShowUIGeneralIntimacyUpNode", "PlayStoryNode", "PlayStoryNode", "JumpChapterNode"]]
    require(kinds == expected and trust == ([[2, 1, 101011]] if number == CHAT else []), "杂货店操作或信赖节点变化")
    if number == CHAT:
        cfg = parts[1][2].get("Cfg")
        require(_name(cfg) == "TransitionWithActionsCfg" and cfg.get("IsEnd") is True
                and cfg.get("DialogueKey") == END and cfg.get("IsTransition") is False and cfg.get("TransitionID") == 0
                and cfg.get("ModifyTime") is False, "杂货店收尾出现转场或时间修改")
    return dict(look=look, entry=[0, 0, ACTOR, 0], occupied=occupied, trust=trust[0] if trust else None,
                sections=sections, occurrences=digest(graph_from_raw(raw).occurrences))


def _client(data, text):
    city = client_city(data)
    quests = {k: [r.text(1), r.number(2), r.text(3), r.text(4), sorted(r.numbers(23)), sorted(r.numbers(30)),
                  r.text(11), r.text(12)] for k, r in _table(data, "QuestConfig").items()}
    rules = {k: [r.number(4), r.text(1), r.number(5), r.number(6)] for k, r in _table(data, "ConditionConfig").items()}
    partners = {k: [r.number(1), r.text(13)] for k, r in _table(data, "PartnerConfig").items()}
    specials = {k: [r.text(8), r.text(9), list(r.numbers(21))] for k, r in _table(data, "SpecialQuest").items()}
    extras = {k: [r.text(7), list(r.numbers(40))] for k, r in _table(data, "MainCityQuest").items()}
    events = _table(data, "PartnerEventConfig")
    require(all(events[k].number(2) == 101011 for k in (*CHAINS, 10050014, STORE)), "安比的伙伴事件变化")
    tip, tr = _table(data, "LoadingPageTips")[60004], _table(data, "TransitionConfig")[50004]
    require(tip.number(3) == 4 and tip.text(5) == END and tr.number(4) == 2 and tr.number(5) == 60004,
            "杂货店共用加载提示变化")
    listed = parent_lists(quests, city, specials)
    facts = dict(actors=objectives(city, extras), parents={str(k): v for k, v in listed.items()},
                 progress=progress(quests, rules, partners, later=True), text=text_facts(text))
    require(facts["parents"][str(PARENT)] == [STORE] and set(TARGETS).issubset(quests), "杂货店任务缺失")
    return city.perform, facts


def inventory(reader, tables, cache, resources):
    require(reader.manifest["source_version"] == CURRENT, "杂货店对照版本不同")
    sources, data, text, files = checked_inputs(reader.manifest, tables, cache, SOURCES, [PERFORM])
    perform, facts = _client(data, text)
    numbers = (*KEYS, OTHER_CHAT)
    paths = {perform[n][1]: n for n in numbers}
    require(len(paths) == len(numbers) and all(perform[n] == [4 if n in BUBBLES else 3, p, p] for p, n in paths.items())
            and {k for k, r in perform.items() if paths.keys() & set(r[1:])} == set(numbers), "杂货店演出路径重复或改变")
    public = [(int(r.id), r.asset, r.alternate_asset) for r in performances(json.loads(files[PERFORM].read_bytes()))
              if r.asset in paths or r.alternate_asset in paths or int(r.id) in numbers]
    require(sorted(public) == sorted((n, path, path) for path, n in paths.items()), "两份演出表记录不一致")
    scripts, graphs = {}, {}
    blocks = {(s["block"], s["block_xxh64"]) for g in reviewed_chats()["groups"].values() for s in g["scripts"]}
    for path, raw, meta in checked_scripts(resources, set(paths)):
        n = paths[path]
        meta["asset"] = path
        if n not in BUBBLES:
            require((meta["block"], meta["block_xxh64"]) in blocks, "伙伴交谈与已核对的会面脚本不在同一资源块")
        if n == OTHER_CHAT:
            require(city_marks(story_sections(raw)[1]) == [[0, 1, "look", 900105]], "樱花味汉堡另有站位")
            meta["look"] = [0, 1, 900105]
        else:
            graphs[path] = graph_from_raw(raw)
            meta.update(dict(cues=bubble_nodes(raw)) if n in BUBBLES else _chat(raw, n))
        scripts[str(n)] = meta
    links = graph_links(graphs, dict.fromkeys(graphs, {"F", "M"}))
    facts["registrations"] = {str(n): perform[n] for n in numbers}
    proof = dict(sources=sources, client=facts, scripts={str(n): scripts[str(n)] for n in numbers}, links=digest(links),
                 additions={k: links[k] for k in ALL if k not in SPOKEN})
    script_order(proof, links)
    rows = [r for r in reader.rows(AUDIT) if r["source_key"] in ALL]
    require(len(rows) in (len(SPOKEN), len(ALL)) and len({r["source_key"] for r in rows}) == len(rows)
            and set(SPOKEN).issubset(r["source_key"] for r in rows)
            and all(r["perform"] == links[r["source_key"]] and r["raw_text"] == text.get(r["source_key"]) for r in rows),
            "客户端节点与代理人原文不符")
    return proof


def main():
    from scripts.build_branch_history import render

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--tables", type=Path, required=True)
    parser.add_argument("--cache", type=Path, default=Path("data/cache/3.4.0"))
    parser.add_argument("--game", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    proof = inventory(CorpusReader(args.source, AUDIT), args.tables, args.cache, Resources.open(detect_game_dir(args.game)))
    output = render(proof)
    if args.output:
        args.output.write_text(output, encoding="utf8", newline="\n")
    else:
        require(render(reviewed_projection(PROJECTION, proof)) == output, "杂货店脚本、来源或核对字段变化")
    print("已核对安比的两份交谈、两条气泡、另一事件的站位及三条独立任务链")


if __name__ == "__main__":
    main()
