"""Bind only complete partner-chat scenes to a playable agent, before NPC routing."""

from __future__ import annotations

from ..filecfg import AvatarFields, CommonFields, field_value
from ..partner_dialogue import sequence_order
from ..sources.visit_chats import (
    AVATAR,
    SCENES,
    project_scene,
    reviewed_chats,
    scene_group,
)
from .shop_dialogue import shop_title

_HEADINGS = {
    "PartnerTalkChat_Chapter1000_0019": "和安比打个招呼",
    "PartnerTalkChat_Chapter1000_0020": "同一站位的汉堡推荐",
    "PartnerTalkChat_PartnerCat_0519": "和安比聊聊「正事」",
    "PartnerTalkChat_Chapter1000_0050": "打断安比的沉思",
}
_TIPS = {"exit_tip": "对话结束时的加载提示", "matching_tip": "与另一条加载提示相同的文字"}


def bind_visits(pending, tm, playable):
    if not pending:
        return
    source = getattr(tm, "source", tm)
    agents = [str(field_value(a, CommonFields.ID)) for a in playable if field_value(a, AvatarFields.NAME_KEY) == AVATAR]
    proofs = reviewed_chats()["groups"]
    for prefix, rows in pending.items():
        # PartnerCat_0519 is not an alias for all of PartnerCat. If an input
        # changed, leave this group unassigned instead of trusting its filename.
        for row in rows:
            row.update(agent_id=None, context_status="unresolved")
        proof = proofs[prefix]
        if (
            agents != ["1011"] or source.get(AVATAR) != "安比" or source.get(proof["actor"]) != "安比"
            or prefix.endswith("PartnerCat_0519")
            and source.get("LoadingQuest_60023") != source.get(f"{prefix}_01")
        ):
            continue
        try:
            notes = project_scene(prefix, rows, proof)
        except ValueError:
            continue
        for row in rows:
            note = notes[row["source_key"]]
            row.update(agent_id="1011", context_status="partner_visit", visit_context=note)
            if note["kind"] == "script":
                row["line_order_source"] = "dialogue_graph"
            else:
                row.update(line_type="narration" if note["kind"] == "exit_tip" else "text",
                           speaker_status="not_applicable", speaker_gap_reason=None)


def visit_title(row):
    if note := row.get("visit_context"):
        return _TIPS.get(note["kind"]) or _HEADINGS[scene_group(row)]
    return None


def interaction_order(row):
    if note := row.get("shop_context"):
        return (0, False, len(SCENES), note["perform"], note["order"])
    if note := row.get("visit_context"):
        return (0, note["kind"] == "matching_tip", tuple(SCENES).index(scene_group(row)),
                "order" not in note, note.get("order"))
    return (1, row["scene"], sequence_order(row["sequence"]), row["source_key"])


def encounter_order(group, rows):
    if note := rows[0].get("shop_context"):
        return (0, len(SCENES), note["perform"])
    if rows[0].get("visit_context"):
        return (0, tuple(SCENES).index(scene_group(rows[0])))
    return (1, str(group))


def visit_heading(row):
    if row.get("visit_context"):
        return "安比的困扰 · " + _HEADINGS[scene_group(row)]
    return shop_title(row)


def visit_line(row):
    note = row["visit_context"]
    if note["kind"] != "script":
        return f"（{visit_title(row)}）{row['text']}"
    if note["choice"]:
        return f"**选项 {note['choice']}**　{row['text']}"
    return ("　↳ " if note["depth"] else "") + f"【{row['speaker']}】{row['text']}"
