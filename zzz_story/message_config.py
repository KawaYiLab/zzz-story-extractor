"""Resolve SMS source references and identities from version-bound config tables."""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

from .clean import clean_text
from .filecfg import (
    AvatarFields,
    CommonFields,
    MessageFields,
    field_name,
    field_value,
    table_rows,
)
from .lore_machine import selected_variant

MESSAGE_TABLES = (
    "FileCfg/MessageConfigTemplateTb.json",
    "FileCfg/MessageGroupConfigTemplateTb.json",
    "FileCfg/MessageNPCTemplateTb.json",
    "FileCfg/MessageItemConfigTemplateTb.json",
)

_TEXT_FIELDS = {
    MessageFields.TEXT: "message",
    MessageFields.OPTION_1: "option_1", MessageFields.OPTION_2: "option_2",
    MessageFields.REPLY_1: "reply_1", MessageFields.REPLY_2: "reply_2",
}


def message_metadata(config_payload, group_payload, npc_payload, item_payload, tm, *, protagonist: str = "M") -> dict:
    """Keep alternative identity fields and events instead of selecting a guess.

    IDs in both configured name slots must agree, be nonzero and resolve to
    one displayed name. The zero sentinel alone does not identify a player.
    Source references are exact keys, never digit-prefix inference.
    """
    names = defaultdict(list)
    for row in table_rows(npc_payload):
        names[field_value(row, CommonFields.ID)].append(row)

    def identities(ids):
        result = []
        for ident in sorted(set(ids)):
            for row in names.get(ident, []):
                name_key = field_value(row, AvatarFields.NAME_KEY)
                result.append({"id": ident, "name_key": name_key,
                               "name": clean_text(tm.get(name_key or ""), protagonist=protagonist).text or None})
        return result

    group_rows = defaultdict(list)
    for row in table_rows(group_payload):
        group_rows[str(field_value(row, MessageFields.THREAD))].append(row)
    contacts = {}
    for thread, values in group_rows.items():
        ids = [field_value(row, MessageFields.CONTACT, 0) for row in values]
        candidates = identities(ids)
        displays = {item["name"] for item in candidates}
        contacts[thread] = {"contact": next(iter(displays)) if len(set(ids)) == 1 and len(displays) == 1 and None not in displays else None,
                            "candidates": candidates, "group_rows": values}

    events = []
    by_source = defaultdict(list)
    for row in table_rows(config_payload):
        sender_ids = [field_value(row, field, 0) for field in (MessageFields.SENDER_1, MessageFields.SENDER_2)]
        candidates = identities(sender_ids)
        displays = {item["name"] for item in candidates}
        agreed = len(set(sender_ids)) == 1 and bool(sender_ids[0]) and len(displays) == 1 and None not in displays
        sender = next(iter(displays)) if agreed else None
        event = {
            "config_id": field_value(row, CommonFields.ID), "thread_id": str(field_value(row, MessageFields.THREAD)),
            "section": field_value(row, MessageFields.SECTION), "sender": sender,
            "sender_status": "resolved" if sender else "unresolved",
            "sender_source": "message_config_identity" if sender else "none",
            "sender_candidates": candidates, "sender_ids": sender_ids,
            "config_row": row, "references": [], "chronology_status": "unknown",
        }
        for legacy_field, role in _TEXT_FIELDS.items():
            field = field_name(row, legacy_field)
            key = row.get(field)
            if not isinstance(key, str) or not key:
                continue
            raw = tm.get(key)
            # Some reply slots contain emoji paths. Preserve them as nontext
            # references, but never turn a path into a dialogue line.
            is_text = key in tm
            cleaned = clean_text(raw, protagonist=protagonist)
            ref = {"source_field": field, "source_key": key, "role": role,
                   "raw_text": raw if is_text else None,
                   "text": cleaned.text if is_text else None,
                   "text_variants": cleaned.variants if is_text else None,
                   "selected_variant": selected_variant(cleaned, protagonist) if is_text else None,
                   "status": "text" if is_text and raw else "empty_text" if is_text else "nontext_or_missing"}
            event["references"].append(ref)
            if is_text:
                by_source[key].append({"config_id": event["config_id"], "thread_id": event["thread_id"],
                                       "section": event["section"], "source_field": field, "role": role,
                                       "sender": sender if role == "message" else None,
                                       "sender_ids": sender_ids if role == "message" else [],
                                       "sender_candidates": candidates if role == "message" else []})
        events.append(event)
    items = []
    for row in table_rows(item_payload):
        refs = []
        for legacy_field in (MessageFields.ITEM_TEXT_1, MessageFields.ITEM_TEXT_2, MessageFields.ITEM_TEXT_3):
            field = field_name(row, legacy_field)
            key = row.get(field)
            if isinstance(key, str) and key:
                raw = tm.get(key)
                ct = clean_text(raw, protagonist=protagonist)
                refs.append({"source_field": field, "source_key": key, "raw_text": raw,
                             "text": ct.text, "text_variants": ct.variants,
                             "selected_variant": selected_variant(ct, protagonist)})
        items.append({"item_id": field_value(row, MessageFields.ITEM_ID), "config_row": row, "references": refs})
    return {"by_source": dict(by_source), "contacts": contacts, "events": events, "items": items}


def load_message_metadata(data_paths: dict[str, Path] | None, tm, *, protagonist: str = "M") -> dict:
    if not data_paths or not all(data_paths.get(rel) and data_paths[rel].is_file() for rel in MESSAGE_TABLES):
        return {}
    payloads = [json.loads(data_paths[rel].read_text(encoding="utf-8")) for rel in MESSAGE_TABLES]
    return message_metadata(*payloads, tm, protagonist=protagonist)


def source_identity(metadata: dict, key: str) -> dict:
    values = metadata.get("by_source", {}).get(key, [])
    messages = [value for value in values if value["role"] == "message"]
    displays = {value["sender"] for value in messages}
    # A TextMap key can be reused as both a received message and a reply
    # choice. Its message occurrence's identity cannot label every use.
    sender = (next(iter(displays)) if messages and len(messages) == len(values)
              and len(displays) == 1 and None not in displays else None)
    threads = {value["thread_id"] for value in values}
    return {"sender": sender, "sender_status": "resolved" if sender else "unresolved",
            "sender_source": "message_config_identity" if sender else "none",
            "thread_id": next(iter(threads)) if len(threads) == 1 else None,
            "references": values}
