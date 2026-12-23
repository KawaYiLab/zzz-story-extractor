"""NPC profiles and shared character dossiers."""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from typing import Any

from ..filecfg import PHASE1_TABLE_FIELDS, field_name, field_value
from ..partner_dialogue import sequence_order
from ..textmap import TextMap
from ..writers import _record_line
from .common import (
    _clean_raw,
    _emit_doc,
    _load_table,
    _quote_block,
    _raw_map,
    _warn_if_empty,
)


def load_bmw_character_entries(
    raw_tm: Any,
    data_paths: dict[str, Path] | None,
    *,
    protagonist: str = "M",
) -> list[dict[str, Any]]:
    """Load BMW character collection entries and matching BMW_CharacterKeyDesc_* texts."""
    schema = PHASE1_TABLE_FIELDS["BMWCharacter"]
    rows = _load_table(data_paths, "FileCfg/BMWCharacterCollectionConfigTemplateTb.json")

    key_desc_by_id: dict[str, list[str]] = defaultdict(list)
    for k in sorted(raw_tm.keys()):
        if not k.startswith("BMW_CharacterKeyDesc_"):
            continue
        suf = k[len("BMW_CharacterKeyDesc_") :]
        if suf == "9999":
            continue
        if len(suf) == 4 and suf.isdigit():
            key_desc_by_id[suf].append(k)
        elif len(suf) == 6 and suf.isdigit():
            key_desc_by_id[suf[:4]].append(k)

    entries: list[dict[str, Any]] = []
    seen_cids: set[str] = set()
    for row in rows:
        cid = str(field_value(row, schema["id"], ""))
        nk = str(field_value(row, schema["name_key"], "") or "")
        dk = str(field_value(row, schema["desc_key"], "") or "")
        gk = str(field_value(row, schema["group_key"], "") or "")
        if not cid or cid in seen_cids:
            continue
        name = _clean_raw(raw_tm, nk, protagonist)
        if not name or name == "？？？":
            continue
        seen_cids.add(cid)
        group_name = _clean_raw(raw_tm, gk, protagonist) or "新艾利都"
        desc_text = _clean_raw(raw_tm, dk, protagonist)
        extra_keys: list[str] = []
        extra_texts: list[str] = []
        for ek in key_desc_by_id.get(cid, []):
            if etxt := _clean_raw(raw_tm, ek, protagonist):
                extra_keys.append(ek)
                extra_texts.append(etxt)
        entries.append(
            {
                "id": cid,
                "name": name,
                "group_name": group_name,
                "name_key": nk,
                "group_key": gk,
                "desc_key": dk,
                "desc_text": desc_text,
                "extra_keys": extra_keys,
                "extra_texts": extra_texts,
                "row": row,
            }
        )
    _warn_if_empty("FileCfg/BMWCharacterCollectionConfigTemplateTb.json", len(rows), len(entries))
    return entries


def extract_npc_profiles(
    tm: TextMap,
    agents_dir: Path,
    data_paths: dict[str, Path] | None,
    playable_name_to_aid: dict[str, str],
    *,
    protagonist: str = "M",
    npc_dialogue_streams: dict[str, list[dict[str, Any]]] | None = None,
    bmw_entries: list[dict[str, Any]] | None = None,
    merged_bmw_ids: set[str] | None = None,
) -> dict[str, int]:
    """Attach remaining BMW character dossiers to playable agents or emit NPC profiles."""
    agents_dir.mkdir(parents=True, exist_ok=True)
    raw_tm = _raw_map(tm)
    machine = getattr(tm, "machine", None)
    schema = PHASE1_TABLE_FIELDS["BMWCharacter"]
    npc_streams = npc_dialogue_streams or {}
    entries = (
        bmw_entries
        if bmw_entries is not None
        else load_bmw_character_entries(raw_tm, data_paths, protagonist=protagonist)
    )
    already_merged = set(merged_bmw_ids or ())

    npc_docs: list[dict[str, Any]] = []
    merged_count = 0
    for entry in entries:
        cid = entry["id"]
        if cid in already_merged:
            continue
        name = entry["name"]
        group_name = entry["group_name"]
        nk, gk, dk = entry["name_key"], entry["group_key"], entry["desc_key"]
        extra_keys = entry["extra_keys"]
        row = entry["row"]

        aid = playable_name_to_aid.get(name) or playable_name_to_aid.get(name.replace(" ", ""))
        if aid:
            if machine is not None:
                doc = machine.documents.get(f"lore:agents:agent:{aid}")
                if doc is not None:
                    existing_keys = {item.get("source_key") for item in doc.get("items", [])}
                    prev = machine.current
                    machine.current = doc
                    if entry["desc_text"] and dk not in existing_keys:
                        machine.source(dk, section_kind="biography", section_title="人物志")
                    for ek in extra_keys:
                        if ek not in existing_keys:
                            machine.source(ek, section_kind="biography", section_title="人物志")
                    machine.current = prev
            merged_count += 1
            continue

        specs: list[tuple[str, str, str]] = [
            ("name", nk, "introduction"),
            ("group", gk, "introduction"),
            ("desc", dk, "introduction"),
        ]
        for idx, ek in enumerate(extra_keys):
            specs.append((f"key_desc_{idx}", ek, "biography"))
        doc_info = _emit_doc(
            tm,
            "agents",
            "npc",
            cid,
            name,
            "agents/14_人物志与重要NPC.md",
            specs,
            protagonist=protagonist,
            title_slots=("name",),
            section_title="人物志",
        )
        if doc_info:
            if machine is not None:
                mdoc = machine.documents.get(f"lore:agents:npc:{cid}")
                if mdoc is not None:
                    mdoc["profile"] = {
                        "faction": group_name,
                        "facts": [
                            {
                                "field": "faction",
                                "value": group_name,
                                "item_index": None,
                                "source_ref": {
                                    "file": "FileCfg/BMWCharacterCollectionConfigTemplateTb.json",
                                    "field": field_name(row, schema["group_key"]),
                                    "id": cid,
                                },
                            }
                        ],
                    }
            npc_docs.append({**doc_info, "group": group_name})

    # Also ensure non-BMW special NPCs (e.g. cat_inkky) with retained dialogue streams become NPC profiles.
    npc_meta = {"cat_inkky": ("流浪猫小黑", "六分街")}
    docs_by_id = {d["id"]: d for d in npc_docs}
    for cid, stream_rows in sorted(npc_streams.items()):
        retained_rows = [r for r in stream_rows if r.get("retained")]
        if not retained_rows:
            continue
        if cid not in docs_by_id and cid in npc_meta:
            npc_name, npc_grp = npc_meta[cid]
            doc_entry = {"id": cid, "title": npc_name, "slots": {}, "lines": [], "group": npc_grp}
            npc_docs.append(doc_entry)
            docs_by_id[cid] = doc_entry
            if machine is not None:
                mdoc = machine.begin("agents", cid, npc_name, "agents/14_人物志与重要NPC.md", doc_type="npc")
                mdoc["profile"] = {
                    "faction": npc_grp,
                    "facts": [
                        {
                            "field": "faction",
                            "value": npc_grp,
                            "item_index": None,
                            "source_ref": {"source": "PartnerCat / PartnerCatTrust", "id": cid},
                        }
                    ],
                }
                machine.end()
        if machine is not None:
            mdoc = machine.documents.get(f"lore:agents:npc:{cid}")
            if mdoc is None:
                raise ValueError(f"retained NPC interaction has no NPC document: {cid}")
            for row in sorted(
                retained_rows,
                key=lambda r: (
                    r["scope"],
                    r["family"],
                    r["scene"],
                    sequence_order(r["sequence"]),
                    r["source_key"],
                ),
            ):
                scene_identity = f"{row['scope']}|{row['family']}|{row.get('event_tag') or ''}|{row['scene']}"
                skind = (
                    "trust" if row["family"] == "GalGame" else "bubble" if "Bubble" in row["family"] else "daily"
                )
                stitle = f"{row['scope']} · {row['scene']}"
                machine.audit(
                    mdoc,
                    "agents/dialogue-audit.jsonl",
                    row,
                    section_kind=skind,
                    section_title=stitle,
                    scene_id=scene_identity,
                    scene_title=stitle,
                )

    npc_md = [
        "# 新艾利都人物志与重要 NPC 档案\n",
        f"> 收录非自机关键人物的官方人物志与随主线解锁的履历记录（共 {len(npc_docs)} 位）。\n",
    ]
    for doc in npc_docs:
        npc_md.append(f"## {doc['title']}（{doc['group']} · `{doc['id']}`）\n")
        for slot, _, text in doc["lines"]:
            if slot in ("name", "group"):
                continue
            npc_md.append(f"{_quote_block(text)}\n")
        retained_rows = [r for r in npc_streams.get(doc["id"], []) if r.get("retained")]
        if retained_rows:
            by_scene: dict[tuple[str, str, str], list[dict[str, Any]]] = defaultdict(list)
            for row in retained_rows:
                by_scene[(row["scope"], row["family"], row["scene"])].append(row)
            for (scope, family, scene), srows in sorted(by_scene.items()):
                npc_md.append(f"### {scope} · {family} · `{scene}`\n")
                for row in sorted(srows, key=lambda r: (sequence_order(r["sequence"]), r["source_key"])):
                    npc_md.append(f"- {_record_line(row)} (`{row['source_key']}`)")
                npc_md.append("")
    (agents_dir / "14_人物志与重要NPC.md").write_text("\n".join(npc_md), encoding="utf-8")

    return {"lore_npcs": len(npc_docs), "lore_agent_bmw_merged": len(already_merged) + merged_count}
