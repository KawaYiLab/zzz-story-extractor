"""Shared helpers for retaining source fields and rendering lore."""

from __future__ import annotations

import re
import sys
import warnings
from pathlib import Path
from typing import Any

from .. import lore_machine as machine_output
from ..clean import clean_text
from ..fetch import read_json
from ..filecfg import table_rows
from ..textmap import TextMap


def _clean(raw: str, default: str = "", *, protagonist: str = "M") -> str:
    if not raw:
        return default
    cleaned = clean_text(raw, protagonist).text.strip()
    return cleaned if cleaned else default


def _raw_map(tm: TextMap) -> Any:
    return getattr(tm, "source", tm)


def _clean_raw(raw_tm: Any, key: str, protagonist: str) -> str:
    raw = raw_tm.get(key, "") if key else ""
    if not isinstance(raw, str) or not raw:
        return ""
    return clean_text(raw, protagonist).text.strip()


def _load_table(data_paths: dict[str, Path] | None, rel: str) -> list[dict[str, Any]]:
    if not data_paths:
        return []
    path = data_paths.get(rel)
    if not path or not path.is_file():
        return []
    try:
        return table_rows(read_json(path), allow_other_wrapper=True)
    except Exception:
        return []


def _warn_if_empty(table_rel: str, row_count: int, extracted_count: int) -> None:
    if row_count > 0 and extracted_count == 0:
        msg = f"warning: {table_rel} has {row_count} rows but 0 records extracted; obfuscated column names may need updating"
        print(msg, file=sys.stderr)
        warnings.warn(msg, stacklevel=2)


def _emit_doc(
    tm: TextMap,
    category: str,
    doc_type: str,
    entity_id: str,
    default_title: str,
    source_file: str,
    specs: list[tuple[str, str, str]],
    *,
    protagonist: str = "M",
    title_slots: tuple[str, ...] = ("name", "title"),
    section_title: str = "",
) -> dict[str, Any] | None:
    """Probe raw TextMap keys first; only begin/source non-empty documents."""
    raw_tm = _raw_map(tm)
    resolved: list[tuple[str, str, str, str]] = []
    seen_keys: set[str] = set()
    by_slot: dict[str, str] = {}
    for slot, key, skind in specs:
        if not key or key in seen_keys:
            continue
        text = _clean_raw(raw_tm, key, protagonist)
        if not text:
            continue
        seen_keys.add(key)
        resolved.append((slot, key, skind, text))
        if slot not in by_slot:
            by_slot[slot] = text
    if not resolved:
        return None
    title = next((by_slot[s] for s in title_slots if by_slot.get(s)), "") or default_title
    machine_output.begin(tm, category, entity_id, title, source_file, doc_type=doc_type)
    for _, key, skind, _ in resolved:
        machine_output.source(tm, key, section_kind=skind, section_title=section_title)
    machine_output.end(tm)
    return {
        "id": entity_id,
        "title": title,
        "slots": by_slot,
        "lines": [(slot, key, text) for slot, key, _, text in resolved],
    }


def _quote_block(text: str) -> str:
    return "> " + text.replace("\n", "\n> ")


def _num_sort_key(token: str) -> tuple[int, int, str]:
    digits = re.sub(r"\D", "", token)
    return (0, int(digits), token) if digits else (1, 0, token)
