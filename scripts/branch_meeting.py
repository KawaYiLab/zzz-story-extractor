"""Read only the dialogue occurrences checked against both ChapterTGS registrations.

The extra records are a comparison layer. They never enter the playback index
used to find callers, bind chapter scenes or generate the main route.
"""

from __future__ import annotations

import json
from dataclasses import replace

from scripts.branch_assets import token_for
from scripts.branch_history import CURRENT, DATA, digest
from zzz_story.playback.ambient import validate_bubble
from zzz_story.playback.city_route import require
from zzz_story.playback.dialogue import validate_dialogue
from zzz_story.sources.reviewed import matches_sources

PROJECTION = DATA / "meeting.json"
STEPS = (10020256, 10020251)
CAST = {"M": (2312, 100172091, "铃"), "F": (2313, 100172081, "哲")}
PLACE = "Street_PlayerPos_ChapterTGS_01"
CHATS = (3019024, 3019025)
CALLS = (4019031, 4019032)
REMINDERS = (4019034, 4019035)
LUNCH = 4019023
UNTIMED = 4019034
NUMBERS = (*CHATS, *CALLS, *REMINDERS, LUNCH)


def check_historical_meeting(city, text):
    """Search the whole city table before filtering to the first season."""
    tags = [v[0] for v in CAST.values()]
    owners = {k: r[4] for k, r in city.items() if set(tags).intersection(r[4])}
    require(owners == dict.fromkeys(STEPS, tags), "临街出口的目标对象另有历史引用")
    for n in CHATS:
        for slot, (_, _, name) in enumerate(CAST.values(), 1):
            require(text.get(f"Chat_ChapterTGS_{n % 100}_Name{slot}") == name, "临街出口的历史角色名不同")


def projection(manifest):
    diagnostics = manifest.get("playback", {}).get("diagnostics", {})
    if manifest.get("source_version") != CURRENT or not diagnostics.get("rescue_city"):
        return {}
    proof = json.loads(PROJECTION.read_bytes())
    require(matches_sources(manifest, proof), "临街出口的主城配置、演出或原文版本不同")
    if report := diagnostics.get("rescue_source_check"):
        require(all(script["block"] == report["reverified_block"] and script["block_xxh64"] == report["xxh64"]
                    for n in CHATS for script in proof["items"][token_for(n)]["dialogue"].values()),
                "临街出口交谈与已核对的搜救资源块不符")
    return proof["items"]


def check_material(items, rows):
    """Verify every original node, including options and the two protagonist variants."""
    require(set(items) == {token_for(n) for n in NUMBERS}, "临街出口的成对登记缺失")
    for n in NUMBERS:
        item = items[token_for(n)]
        require(item["id"] == token_for(n) and item["registry_only"], "临街出口对照类型变化")
        selected = [rows[key] for key in item["lines"]]
        paths = set(item["assets"].values())
        require(len(selected) == len({r["source_key"] for r in selected}) and all(
            r["line_id"] == "EX_" + r["source_key"] and r["family"] == item["kind"]
            and set(r["perform"]["assets"]) <= paths for r in selected
        ), "临街出口的原文或演出路径变化")
        scripts = item.get("dialogue") or item.get("bubble") or item.get("untimed")
        for path in paths:
            occurrences = {}
            for r in selected:
                for occ in r["perform"]["occurrences"]:
                    require(occ["asset"] in paths, "临街出口原文多出脚本")
                    if occ["asset"] == path:
                        occurrences.setdefault(r["source_key"], []).append(
                            {k: v for k, v in occ.items() if k != "asset"}
                        )
            require(digest(occurrences) == scripts[path]["occurrences"], "临街出口的脚本节点与语料不符")
        if n in CHATS:
            validate_dialogue(item, rows)
            continue
        line, = selected
        cue, = line["perform"]["occurrences"]
        require(not line.get("speaker") and not line.get("selected_variant") and cue["speaker_slot"] == "A"
                and cue["actor_id"] is None and cue["avatar"] is None and not cue["voice_keys"]
                and item["assets"]["M"] == item["assets"]["F"], "临街出口的气泡署名或视角变化")
        if n == UNTIMED:
            require("bubble" not in item and [cue["start_time"], cue["end_time"]] == [0, 0]
                    and scripts[item["assets"]["M"]]["raw_cue"] == [line["source_key"], 0, 0],
                    "无时长气泡的节点发生变化")
        else:
            validate_bubble(item, rows)


def comparison_index(index, items, rows):
    if not items:
        return index
    require(not index.media.keys() & items.keys(), "临街出口的对照演出已另有索引，需要核查调用")
    check_material(items, rows)
    return replace(index, media={**index.media, **items})
