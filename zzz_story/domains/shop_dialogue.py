"""Reconstruct the reviewed Anby shop choices only when all source occurrences agree."""

from __future__ import annotations

from ..clean import clean_text
from ..narrative import annotate_attribution
from ..sources.partner_shop import (
    ACTOR,
    ALL,
    BUBBLES,
    CHAT,
    CUES,
    END,
    OPTIONS,
    SHORT,
    SPOKEN,
    reviewed_shop,
    script_order,
    words,
)
from ..sources.visit_chats import AVATAR

TITLES = {
    CHAT: "汉堡的究极定义 · 炒面面包",
    SHORT: "汉堡的究极定义 · 同一站位的独立短句",
    BUBBLES[0]: "炒面汉堡 · 独立气泡",
    BUBBLES[1]: "炒面面包 · 独立气泡",
}


def _added(key, raw, link):
    family = "Bubble" if key in CUES else "Chat"
    kind = "option" if key in OPTIONS else "narration" if key == END else "unknown"
    row = dict(source_key=key, raw_text=raw, text=clean_text(raw).text, text_variants=None, variant=None,
               selected_variant=None, scope="Chat_PartnerBubble" if family == "Bubble" else "Chat_PartnerTalk",
               family=family, event_tag="Anbi", sequence=key.rsplit("_", 1)[1], agent_id="1011",
               speaker=None, source_display_role=None, speaker_source="none", speaker_confidence=0.0,
               line_type=kind, has_voice=False, retained=True, reason=None, paired_source_key=None,
               perform=link, timeline=None, chronology_status="unknown")
    row["chapter"] = row["scope"]
    annotate_attribution([row])
    return row


def project_shop(rows, text, links, proof):
    """Use the sole actor in slot 0 only within these two fully verified scripts."""
    spoken = {row["source_key"]: row for row in rows}
    if len(rows) != len(SPOKEN) or set(spoken) != set(SPOKEN):
        raise ValueError("杂货店原有对白不完整或重复")
    if words(text) != proof["client"]["text"]["lines"] or text.get(AVATAR) != text.get(ACTOR):
        raise ValueError("杂货店角色或台词变化")
    order = script_order(proof, links)
    result = []
    for key, note in order.items():
        if key in spoken:
            old = spoken[key]
            if (old.get("agent_id") != "1011" or old["event_tag"] != "Anbi" or old["scope"] != "Chat_PartnerTalk"
                    or not old["retained"] or old.get("speaker") or old["line_type"] != "unknown"
                    or old.get("speaker_gap_reason") != "node_without_display_name" or old["perform"] != links[key]
                    or old.get("has_voice") or old.get("timeline") or old["raw_text"] != text.get(key)
                    or old["text"] != clean_text(text.get(key)).text):
                raise ValueError("杂货店旧版角色、位置或正文不符")
            row = dict(old, speaker="安比", speaker_source="perform", line_type="dialogue", speaker_confidence=0.98)
            note.update(entered_at=[0, 0], actor_key=ACTOR, location=0, source_event=old["event_id"])
            annotate_attribution([row])
        else:
            row = _added(key, text.get(key), links[key])
        scene = str(note["perform"])
        row.update(scene=scene, event_id=scene, context_status="partner_shop", shop_context=note,
                   line_order_source="bubble_time" if key in CUES else "dialogue_graph")
        result.append(row)
    return result


def bind_shop(streams, audit, tm, speaker_index):
    if not speaker_index:
        return
    source = getattr(tm, "source", tm)
    if not source.get(SPOKEN[0]) or source.get(AVATAR) != "安比":
        return
    originals = [r for r in audit if r["source_key"] in ALL]
    links = {key: info.perform for key in ALL if (info := speaker_index.lookup(key)) and info.perform}
    try:
        updated = project_shop(originals, source, links, reviewed_shop())
    except ValueError:
        # A future revision can retain the name and text keys but use other
        # actors or options. Preserve the original unassigned lines verbatim.
        return
    old_groups = {("1011", (r["scope"], r["family"], r["scene"], r["event_tag"])) for r in originals}
    if any(any(r["source_key"] not in SPOKEN for r in streams[group]) for group in old_groups):
        return
    for group in old_groups:
        del streams[group]
    audit[:] = [r for r in audit if r["source_key"] not in SPOKEN] + updated
    for r in updated:
        group = (r["scope"], r["family"], r["scene"], r["event_tag"])
        streams["1011", group].append(r)


def shop_title(row):
    if note := row.get("shop_context"):
        return TITLES[note["perform"]]
    return None


def shop_line(row):
    note, text = row["shop_context"], row["text"]
    if note["kind"] == "bubble":
        return f"（气泡，发言人待核）{text}"
    if note["kind"] == "option":
        return f"**选项 {note['choice']}**　{text}"
    if note["kind"] == "narration":
        return "*两项回复在这里汇合*　" + text.replace("\n", "  \n  ")
    return ("　↳ " if note["depth"] else "") + f"【{row['speaker']}】{text}"
