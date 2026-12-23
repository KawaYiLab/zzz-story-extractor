"""Reviewed partner chats. Looking at a quest target does not call a script."""

from __future__ import annotations

import json
from pathlib import Path

from .reviewed import digest as signature

PROJECTION = Path(__file__).with_suffix(".json")
AUDIT = "lore/agents/dialogue-audit.jsonl"
AVATAR = "Avatar_Female_Size02_Anbi"
STEPS = {10050014: 900118, 10050063: 900153, 10050020: 900124}
# The last two registrations share a line, but have distinct asset bytes.
SCENES = {
    "PartnerTalkChat_Chapter1000_0019": (10050014, (30040039,), 12),
    "PartnerTalkChat_Chapter1000_0020": (10050014, (30040040,), 1),
    "PartnerTalkChat_PartnerCat_0519": (10050063, (30040519,), 10),
    "PartnerTalkChat_Chapter1000_0050": (10050020, (30040050, 30040520), 1),
}
EXIT = "PartnerTalkChat_Chapter1000_0019_12"
PARALLEL = "PartnerTalkChat_PartnerCat_0519_01"
GREETING = "PartnerTalkChat_Chapter1000_0019_01"
TIPS = {
    50020: (60020, True, "", EXIT),
    10322: (60023, False, "Street_PartnerTalk_Anbi_2_3_2_0_3", "LoadingQuest_60023"),
}


def keys_for(prefix):
    return [f"{prefix}_{i:02d}" for i in range(1, SCENES[prefix][2] + 1)]


def reviewed_chats():
    return json.loads(PROJECTION.read_bytes())


def scene_group(row):
    if row.get("scope") == "PartnerTalkChat" and row.get("family") == "Chat":
        prefix = f"PartnerTalkChat_{row['event_tag']}_{row['scene']}"
        if prefix in SCENES:
            return prefix
    return None


def _check_rows(prefix, rows, proof):
    keys = keys_for(prefix)
    if len(rows) != len(keys) or {r["source_key"] for r in rows} != set(keys):
        raise ValueError("会面原文缺失、重复或增加")
    lookup = {r["source_key"]: dict(r, line_id=r["source_key"]) for r in rows}
    if signature([[k, lookup[k]["raw_text"]] for k in keys]) != proof["text"]:
        raise ValueError("会面文本版本不同")
    for k in keys:
        row = lookup[k]
        if (
            not row["retained"] or row["text"] != row["raw_text"] or row.get("selected_variant")
            or row.get("variant") or row.get("timeline") or scene_group(row) != prefix
            or row["sequence"] != k.rsplit("_", 1)[1]
        ):
            raise ValueError("会面文本、场次或视角不符")
        if k in (EXIT, PARALLEL):
            # Original bundles left these two lines unresolved. The reviewed
            # export distinguishes an actual loading cue from a text parallel.
            expected = "narration" if k == EXIT else "text"
            legacy = row["line_type"] == "unknown" and "visit_context" not in row
            classified = (row["line_type"] == expected and row.get("speaker_status") == "not_applicable"
                          and row.get("speaker_gap_reason") is None and "visit_context" in row)
            if row.get("perform") or row["speaker"] or row.get("has_voice") or not (legacy or classified):
                raise ValueError("加载文本出现对白或说话人")
            continue
        link = row.get("perform") or {}
        option = row["line_type"] == "option"
        paths = [s["asset"] for s in proof["scripts"]]
        if (
            link.get("assets") != sorted(paths) or link.get("sides") != ["F", "M"]
            or link.get("is_option") is not option or link.get("is_narration") is not False
            or link.get("avatars") != ([] if option else [proof["actor"]])
            or [o["asset"] for o in link.get("occurrences", ())] != sorted(paths)
            or row["speaker"] != (None if option else "安比")
            or row["speaker_source"] != ("none" if option else "perform")
            or row["line_type"] not in ("dialogue", "option")
        ):
            raise ValueError("安比会面署名或脚本绑定变化")
    return lookup


def _reading(script, rows):
    from ..playback.dialogue import script_reading, validate_dialogue

    asset = script["asset"]
    occurrences = {
        k: [{a: b for a, b in o.items() if a != "asset"}
            for o in r["perform"]["occurrences"] if o["asset"] == asset]
        for k, r in rows.items() if r.get("perform")
    }
    if signature(occurrences) != script["occurrences"]:
        raise ValueError("会面对白节点或署名变化")
    item = dict(kind="Chat", lines=list(occurrences), assets=dict(F=asset, M=asset), dialogue={asset: script})
    validate_dialogue(item, rows)
    reading = script_reading(item, rows, "F")
    if reading != script_reading(item, rows, "M") or len(reading) != len(occurrences):
        raise ValueError("双视角会面顺序不一致或有重复")
    result = {}
    for i, row in enumerate(reading, 1):
        section, node = row["_address"]
        note = dict(order=i, at=[section, node], depth=row["_depth"], choice=row["_choice"])
        if choice := row["_choice"]:
            note["target"] = script["sections"][section][node]["options"][choice - 1][1]
        if tail := row.get("_after"):
            if tail != [(1, "后续指向段末，未找到目标节点")]:
                raise ValueError("未核对的会面分支标记")
            note["boundary"] = tail[0][1]
        result[row["source_key"]] = note
    return result


def project_scene(prefix, rows, proof):
    """Require the complete event, including any non-spoken source keys."""
    step, media, _ = SCENES[prefix]
    lookup = _check_rows(prefix, rows, proof)
    if [s["perform"] for s in proof["scripts"]] != list(media):
        raise ValueError("会面演出登记不同")
    order = None
    for script in proof["scripts"]:
        if script["look"] != [0, 1, STEPS[step]]:
            raise ValueError("安比会面对象不符")
        current = _reading(script, lookup)
        if order is not None and order != current:
            raise ValueError("共用原文的会面脚本分支不同")
        order = current
    common = dict(step=step, object=STEPS[step], media=list(media))
    result = {key: dict(**common, kind="script", **item) for key, item in order.items()}
    if EXIT in lookup:
        result[EXIT] = dict(**common, kind="exit_tip", transition=50020)
    if PARALLEL in lookup:
        # This text also occurs on another loading page. Its transition is
        # not invoked by this chat and its transform switch is off.
        result[PARALLEL] = dict(kind="matching_tip", transition=10322)
    return result
