"""Resolve playable identities, partner events and linked profile sources."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .. import lore_machine as machine_output
from ..clean import clean_text
from ..dedupe import display_side
from ..filecfg import AvatarFields, CommonFields, field_value, table_rows
from ..narrative import annotate_attribution
from ..partner_dialogue import parse_partner_dialogue
from ..sources.visit_chats import scene_group
from ..textmap import TextMap
from .agent_config import (
    CAMP_ID_MAP,
    DIALOGUE_TAG_ALIASES,
    EARLY_AVATAR_ATTR_MAP,
    NPC_DIALOGUE_TAG_ALIASES,
    TALENT_PREFIX_ALIASES,
    VARIANT_INHERIT_MAP,
)
from .agent_views import event_label, rendered_dialogues, write_camps, write_overview
from .common import (
    _clean,
)
from .shop_dialogue import bind_shop, shop_title
from .visit_dialogue import (
    bind_visits,
    encounter_order,
    interaction_order,
    visit_heading,
    visit_title,
)


@dataclass(slots=True)
class Roster:
    playable: list[dict]
    playable_ids: set[str]
    tag_to_aid: dict[str, str]
    bmw_by_name: dict[str, dict]
    bmw_id_to_playable_aid: dict[str, str]


@dataclass(slots=True)
class Interactions:
    audit: list[dict]
    gal: dict
    chat: dict
    bubble: dict
    unknown: dict


def _roster(tm, avatar_base_data, bmw_entries, protagonist: str) -> Roster:
    # 1. Parse playable avatars from AvatarBaseTemplateTb
    playable: list[dict[str, Any]] = []
    name_to_aid: dict[str, str] = {}
    tag_candidates = defaultdict(set)
    for tag, aid in DIALOGUE_TAG_ALIASES.items():
        tag_candidates[tag].add(aid)

    for entry in table_rows(avatar_base_data, allow_other_wrapper=True):
        name = tm.get(field_value(entry, AvatarFields.NAME_KEY) or "")
        aid = str(field_value(entry, CommonFields.ID, 0))
        code = str(field_value(entry, AvatarFields.CODE) or "").lower()
        if name:
            canonical = name_to_aid.setdefault(name, aid)
            if canonical == aid:
                playable.append(entry)
            # Same-name skins share the displayed dossier. A later duplicate
            # must not redirect its entire dialogue stream to an omitted ID.
            if code:
                tag_candidates[code].add(canonical)
                tag_candidates[f"partner{code}"].add(canonical)
            tag_candidates[f"partner{aid}"].add(canonical)
    playable_ids = {str(field_value(entry, CommonFields.ID, 0)) for entry in playable}
    tag_to_aid = {tag: next(iter(ids)) for tag, ids in tag_candidates.items() if len(ids) == 1}
    playable_name_map: dict[str, str] = {}
    for entry in playable:
        aid_val = str(field_value(entry, CommonFields.ID, 0))
        p_name = _clean(tm.get(field_value(entry, AvatarFields.NAME_KEY) or ""), protagonist=protagonist)
        p_full = _clean(
            tm.get(field_value(entry, AvatarFields.FULL_NAME_KEY) or "", p_name), protagonist=protagonist
        )
        for alias in (p_name, p_full, p_name.replace(" ", ""), p_full.replace(" ", "")):
            if alias:
                playable_name_map.setdefault(alias, aid_val)
    bmw_by_name: dict[str, dict[str, Any]] = {}
    bmw_id_to_playable_aid: dict[str, str] = {}
    for entry in bmw_entries or ():
        for alias in (entry["name"], entry["name"].replace(" ", "")):
            if alias:
                bmw_by_name.setdefault(alias, entry)
                if alias in playable_name_map and entry["id"] not in bmw_id_to_playable_aid:
                    bmw_id_to_playable_aid[entry["id"]] = playable_name_map[alias]
    return Roster(playable, playable_ids, tag_to_aid, bmw_by_name, bmw_id_to_playable_aid)


def _interactions(
    tm, roster: Roster, speaker_index, npc_entity_ids, npc_dialogue_streams, protagonist
) -> Interactions:
    streams = defaultdict(list)
    dialogue_audit = []
    pending = defaultdict(list)
    for key, raw in tm.items():
        parsed = parse_partner_dialogue(key)
        if parsed is None:
            continue
        info = speaker_index.lookup(key) if speaker_index else None
        link = info.perform if info and info.perform else {}
        timeline = info.timeline if info and info.timeline else None
        aid = roster.tag_to_aid.get((parsed.agent_tag or "").lower())
        if aid not in roster.playable_ids:
            aid = None
        npc_id = None
        if aid is None:
            candidate_npc = NPC_DIALOGUE_TAG_ALIASES.get((parsed.agent_tag or "").lower())
            if candidate_npc and candidate_npc in roster.bmw_id_to_playable_aid:
                aid = roster.bmw_id_to_playable_aid[candidate_npc]
            elif candidate_npc and npc_entity_ids and candidate_npc in npc_entity_ids:
                npc_id = candidate_npc
        owner_id = aid or npc_id
        gender = display_side(info, parsed.variant, protagonist)
        ct = clean_text(raw, gender)
        display = clean_text(info.speaker, gender).text if info and info.speaker else None
        is_option = (
            display in {"选项", "玩家选项"}
            or bool(speaker_index and speaker_index.is_option(key))
            or "_Option" in key
        )
        display_role = display if display in {"选项", "玩家选项", "旁白", "玩家"} else None
        speaker = None if is_option or display_role else display
        row = {
            "source_key": key,
            "raw_text": raw,
            "text": ct.text,
            "text_variants": ct.variants,
            "variant": parsed.variant,
            "selected_variant": machine_output.selected_variant(ct, gender),
            "scope": parsed.scope,
            "family": parsed.family,
            "event_id": parsed.event,
            "event_tag": parsed.agent_tag,
            "chapter": parsed.scope,
            "scene": parsed.event,
            "sequence": parsed.sequence,
            "agent_id": owner_id,
            "context_status": "source_tag" if owner_id else "unresolved",
            "speaker": speaker,
            "source_display_role": display_role,
            "speaker_source": info.source if speaker else "none",
            "speaker_confidence": info.confidence if speaker else 0.0,
            "speaker_status": "not_applicable" if is_option else "resolved" if speaker else "unresolved",
            "line_type": "option"
            if is_option
            else "narration"
            if display_role == "旁白"
            else "dialogue"
            if speaker
            else "unknown",
            "has_voice": bool(info and info.has_voice),
            "retained": bool(ct.text),
            "reason": None if ct.text else "empty_text",
            "paired_source_key": None,
            "perform": link or None,
            "timeline": timeline,
            "chronology_status": "unknown",
            "line_order_source": "source_key",
        }
        annotate_attribution([row])
        dialogue_audit.append(row)
        # The source family is part of an event's identity. Chat and bubble
        # resources with the same numeric ID are not one dialogue stream.
        if prefix := scene_group(row):
            pending[prefix].append(row)
        elif npc_id is not None and npc_dialogue_streams is not None:
            npc_dialogue_streams[npc_id].append(row)
        else:
            streams[(aid, parsed.group)].append(row)
    bind_visits(pending, tm, roster.playable)
    bind_shop(streams, dialogue_audit, tm, speaker_index)
    for rows in pending.values():
        for row in rows:
            group = (row["scope"], row["family"], row["scene"], row["event_tag"])
            streams[(row["agent_id"], group)].append(row)
    gal_events, chat_events, bubble_events = defaultdict(dict), defaultdict(dict), defaultdict(dict)
    unknown_events = {}
    for (aid, group), rows in streams.items():
        if aid is None:
            unknown_events[group] = rows
            continue
        category = gal_events if group[1] == "GalGame" else bubble_events if "Bubble" in group[1] else chat_events
        category[aid][group] = rows
    return Interactions(dialogue_audit, gal_events, chat_events, bubble_events, unknown_events)


def _biography(tm, aid: str, protagonist: str) -> dict:
    # Birthday & Stature with early and variant fallback
    birthday = _clean(tm.get(f"Partner_Birthday_{aid}", ""), protagonist=protagonist)
    stature = _clean(tm.get(f"Partner_Stature_{aid}", ""), protagonist=protagonist)

    if not birthday or not stature:
        early_idx = EARLY_AVATAR_ATTR_MAP.get(aid)
        if early_idx:
            if not birthday:
                birthday = _clean(tm.get(f"Partner_Birthday_{early_idx}", ""), protagonist=protagonist)
            if not stature:
                stature = _clean(tm.get(f"Partner_Stature_{early_idx}", ""), protagonist=protagonist)

    if not birthday or not stature:
        base_aid = VARIANT_INHERIT_MAP.get(aid)
        if base_aid:
            if not birthday:
                birthday = _clean(tm.get(f"Partner_Birthday_{base_aid}", ""), protagonist=protagonist)
            if not stature:
                stature = _clean(tm.get(f"Partner_Stature_{base_aid}", ""), protagonist=protagonist)

    if stature and stature.isdigit():
        stature = f"{stature} cm"

    feature_desc = _clean(tm.get(f"Item_Avatar_{aid}_Des", ""), protagonist=protagonist)

    # HIA Investigation License & Ether Aptitude
    outlook_desc = _clean(tm.get(f"Partner_OutlookDesc_{aid}", ""), protagonist=protagonist)
    aptitude = "待协会测定"
    if outlook_desc:
        if "优秀的以太适性" in outlook_desc:
            aptitude = "优秀"
        elif "良好的以太适性" in outlook_desc:
            aptitude = "良好"
        elif "以太适性为保密" in outlook_desc or "保密" in outlook_desc:
            aptitude = "保密"
        elif "尚未得到具体信息" in outlook_desc:
            aptitude = "待协会测定"
        else:
            aptitude = "已留档"

    # Profile entries (Partner_ProfileDesc_{aid}, _1, _2...)
    profiles: list[str] = []
    p_main = _clean(tm.get(f"Partner_ProfileDesc_{aid}", ""), protagonist=protagonist)
    if p_main:
        profiles.append(p_main)
    for i in range(1, 10):
        p_sub = _clean(tm.get(f"Partner_ProfileDesc_{aid}_{i}", ""), protagonist=protagonist)
        if p_sub:
            profiles.append(p_sub)

    # Impressions (Wise & Belle sibling dual-view)
    impression_wise = _clean(tm.get(f"Partner_Impression_m_{aid}", ""), protagonist=protagonist)
    impression_belle = _clean(tm.get(f"Partner_Impression_f_{aid}", ""), protagonist=protagonist)
    impression_gen = _clean(tm.get(f"Partner_Impression_{aid}", ""), protagonist=protagonist)
    return {
        "birthday": birthday,
        "stature": stature,
        "aptitude": aptitude,
        "outlook_desc": outlook_desc,
        "feature_desc": feature_desc,
        "profiles": profiles,
        "impression_wise": impression_wise,
        "impression_belle": impression_belle,
        "impression_gen": impression_gen,
    }


def _equipment(tm, aid: str, protagonist: str, handled_awaken_ids):
    # Signature W-Engines
    w_engines: list[dict[str, str]] = []
    for rank in ("S", "A", "B"):
        w_name = _clean(tm.get(f"Item_Weapon_{rank}_{aid}_Name", ""), protagonist=protagonist)
        if w_name:
            w_short = _clean(tm.get(f"Item_Weapon_{rank}_{aid}_ShortDesc", ""), protagonist=protagonist)
            w_desc = _clean(tm.get(f"Item_Weapon_{rank}_{aid}_Desc", ""), protagonist=protagonist)
            w_engines.append(
                {
                    "name": f"{w_name} ({rank}级)",
                    "short_desc": w_short,
                    "desc": w_desc,
                }
            )

    raw_tm = getattr(tm, "source", tm)
    awaken_info: dict[str, str] = {}
    for slot, suf in (("name", "Name"), ("des", "Des"), ("story", "Story")):
        akey = f"Item_AvatarAwaken_{aid}_{suf}"
        aval = _clean(raw_tm.get(akey, ""), protagonist=protagonist)
        if aval:
            machine_output.source(tm, akey, section_kind="biography", section_title="潜在觉醒")
            awaken_info[slot] = aval
    if handled_awaken_ids is not None and awaken_info.get("story"):
        handled_awaken_ids.add(aid)
    return w_engines, awaken_info


def _dossier(tm, roster: Roster, name: str, full_name: str, merged_bmw_ids) -> list[str]:
    bmw_dossier: list[str] = []
    bmw_entry = None
    for alias in (name, full_name, name.replace(" ", ""), full_name.replace(" ", "")):
        if alias and alias in roster.bmw_by_name:
            bmw_entry = roster.bmw_by_name[alias]
            break
    if bmw_entry is not None and (merged_bmw_ids is None or bmw_entry["id"] not in merged_bmw_ids):
        if merged_bmw_ids is not None:
            merged_bmw_ids.add(bmw_entry["id"])
        if bmw_entry["desc_text"]:
            machine_output.source(tm, bmw_entry["desc_key"], section_kind="biography", section_title="人物志")
            bmw_dossier.append(bmw_entry["desc_text"])
        for ek, etxt in zip(bmw_entry["extra_keys"], bmw_entry["extra_texts"]):
            machine_output.source(tm, ek, section_kind="biography", section_title="人物志")
            bmw_dossier.append(etxt)
    return bmw_dossier


def _mindscape(tm, code: str, all_talent_prefixes, protagonist: str) -> list[dict]:
    # Mindscape Cinema 6 Acts
    talent_prefix = TALENT_PREFIX_ALIASES.get(code.lower())
    if not talent_prefix:
        for p in sorted(all_talent_prefixes):
            if p.lower() == code.lower():
                talent_prefix = p
                break

    cinema_acts: list[dict[str, Any]] = []
    if talent_prefix:
        for act in range(1, 7):
            title = _clean(tm.get(f"{talent_prefix}_Talent_{act:02d}_Title", ""), protagonist=protagonist)
            story = _clean(tm.get(f"{talent_prefix}_Talent_{act:02d}_Desc_02", ""), protagonist=protagonist)
            buff = _clean(tm.get(f"{talent_prefix}_Talent_{act:02d}_Desc_01", ""), protagonist=protagonist)
            if title or story:
                if not buff or buff == "PlaceHolder":
                    buff = "[技能等级强化] 普通攻击、闪避、支援技、特殊技、连携技技能等级提升。"
                cinema_acts.append(
                    {
                        "act": act,
                        "title": title or f"第{act}幕",
                        "story": story,
                        "buff": buff,
                    }
                )
    return cinema_acts


def _encounters(tm, groups: dict, protagonist: str, *, with_title: bool = False) -> list[dict]:
    encounters = []
    for group in sorted(groups, key=lambda g: encounter_order(g, groups[g])):
        eid = visit_heading(groups[group][0]) or event_label(group)
        entry = {"eid": eid, "lines": rendered_dialogues(groups[group])}
        if with_title:
            entry["title"] = _clean(tm.get(f"Title_{group[2]}", f"专属邀约 {eid}"), protagonist=protagonist)
        encounters.append(entry)
    return encounters


def _profiles(
    tm, roster: Roster, events: Interactions, playable_name_to_aid, handled_awaken_ids, merged_bmw_ids, protagonist
):
    # Identify all Mindscape Cinema prefixes
    all_talent_prefixes: set[str] = set()
    for k in tm.keys():
        if "_Talent_01_Title" in k:
            all_talent_prefixes.add(k.split("_Talent_01_Title")[0])

    camp_groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    avatar_info_list: list[dict[str, Any]] = []

    for a in roster.playable:
        aid = str(field_value(a, CommonFields.ID, 0))
        machine_output.begin(tm, "agents", aid, aid, "agents/12_漫游者与特别存在.md", doc_type="agent")
        name = _clean(tm.get(field_value(a, AvatarFields.NAME_KEY, ""), ""), protagonist=protagonist)
        full_name = _clean(tm.get(field_value(a, AvatarFields.FULL_NAME_KEY, ""), name), protagonist=protagonist)
        if playable_name_to_aid is not None:
            for alias in (name, full_name, name.replace(" ", ""), full_name.replace(" ", "")):
                if alias:
                    playable_name_to_aid.setdefault(alias, aid)
        camp_id = field_value(a, AvatarFields.CAMP, 0)
        camp_group = field_value(a, AvatarFields.CAMP_GROUP, 0)
        c_idx = (camp_group // 100) - 100 if camp_group >= 10000 else camp_id
        camp_name = CAMP_ID_MAP.get(c_idx, CAMP_ID_MAP.get(camp_id))
        if not camp_name:
            camp_name = _clean(
                tm.get(f"PartnerCamp_Name_{camp_id:02d}", tm.get(f"PartnerCamp_Name_{camp_id}", "漫游者")),
                protagonist=protagonist,
            )
        code = str(field_value(a, AvatarFields.CODE) or "")

        biography = _biography(tm, aid, protagonist)
        w_engines, awaken_info = _equipment(tm, aid, protagonist, handled_awaken_ids)
        info = {
            "id": aid,
            "name": name,
            "full_name": full_name,
            "camp": camp_name,
            "code": code,
            **biography,
            "w_engines": w_engines,
            "awaken": awaken_info,
            "bmw_dossier": _dossier(tm, roster, name, full_name, merged_bmw_ids),
            "cinema_acts": _mindscape(tm, code, all_talent_prefixes, protagonist),
            "gals": _encounters(tm, events.gal.get(aid, {}), protagonist, with_title=True),
            "chats": _encounters(tm, events.chat.get(aid, {}), protagonist),
            "bubbles": _encounters(tm, events.bubble.get(aid, {}), protagonist),
        }
        avatar_info_list.append(info)
        camp_groups[camp_name].append(info)
        if (machine := getattr(tm, "machine", None)) and machine.current is not None:
            machine_output.describe(tm, name)
            machine.profile(machine.current, faction=camp_name, agent_id=aid, config=a)
        machine_output.end(tm)
    return camp_groups, avatar_info_list


def _link_interactions(tm, dialogue_audit, playable_ids) -> None:
    if machine := getattr(tm, "machine", None):
        for row in sorted(
            dialogue_audit,
            key=lambda r: (r["scope"], r["family"], interaction_order(r)),
        ):
            if not row["retained"]:
                continue
            aid = row["agent_id"]
            if aid is not None and aid not in playable_ids:
                continue
            scene_identity = f"{row['scope']}|{row['family']}|{row.get('event_tag') or ''}|{row['scene']}"
            if aid is not None:
                doc = machine.documents.get(f"lore:agents:agent:{aid}")
            else:
                entity = scene_identity
                doc = machine.begin(
                    "agents",
                    entity,
                    f"{row['scope']} · {row['scene']}",
                    "agents/13_未关联代理人互动.md",
                    doc_type="interaction",
                )
            if doc is None:
                raise ValueError(f"retained interaction has no agent document: {row['source_key']}")
            kind = "bubble" if "Bubble" in row["family"] else "trust" if "GalGame" in row["family"] else "daily"
            heading = visit_title(row)
            shop = shop_title(row)
            machine.audit(
                doc,
                "agents/dialogue-audit.jsonl",
                row,
                section_kind=kind,
                section_title=(f"安比的困扰 · {heading}" if heading else shop or row["scope"]),
                scene_id=scene_identity,
                scene_title=heading or shop,
            )
        machine.end()


def _extract_agents(
    tm: TextMap,
    avatar_base_data: dict[str, Any] | list[Any] | None,
    agents_dir: Path,
    *,
    speaker_index=None,
    protagonist: str = "M",
    playable_name_to_aid: dict[str, str] | None = None,
    handled_awaken_ids: set[str] | None = None,
    npc_entity_ids: set[str] | None = None,
    npc_dialogue_streams: dict[str, list[dict[str, Any]]] | None = None,
    bmw_entries: list[dict[str, Any]] | None = None,
    merged_bmw_ids: set[str] | None = None,
) -> dict[str, int]:
    agents_dir.mkdir(parents=True, exist_ok=True)
    roster = _roster(tm, avatar_base_data, bmw_entries, protagonist)
    events = _interactions(tm, roster, speaker_index, npc_entity_ids, npc_dialogue_streams, protagonist)
    groups, avatars = _profiles(
        tm, roster, events, playable_name_to_aid, handled_awaken_ids, merged_bmw_ids, protagonist
    )
    write_camps(tm, agents_dir, groups)
    write_overview(agents_dir, avatars, events.unknown, events.audit)
    _link_interactions(tm, events.audit, roster.playable_ids)
    dialogue_audit = events.audit
    return {
        "lore_agents": len(avatars),
        "lore_dialogue_candidates": len(dialogue_audit),
        "lore_dialogue_removed": sum(not row["retained"] for row in dialogue_audit),
        "lore_dialogue_unassigned": sum(row["agent_id"] is None for row in dialogue_audit),
        "lore_dialogue_speaker_resolved": sum(row["retained"] and bool(row["speaker"]) for row in dialogue_audit),
    }
