"""Keep loading-page narration separate from the dialogue's source lines and task ownership."""

from __future__ import annotations

import re
from collections import defaultdict

from ..clean import clean_text
from ..sources.transition_text import matches_node
from .dialogue_graph import control_graph, reverse_order
from .evidence import Evidence
from .older_catalog import source_chapters


def tip_positions(proof: dict) -> dict:
    result = {}
    if "loading" not in proof:
        return result
    sections = proof["sections"]
    if not isinstance(proof["loading"], list) or not proof["loading"]:
        raise ValueError("invalid_transition")
    for record in proof["loading"]:
        if not isinstance(record, dict) or not {"original", "at"} <= record.keys():
            raise ValueError("invalid_transition")
        at = record["at"]
        original = record["original"]
        if (
            not isinstance(at, list)
            or len(at) != 2
            or any(type(v) is not int or v < 0 for v in at)
            or at[0] >= len(sections)
            or at[1] >= len(sections[at[0]])
            or tuple(at) in result
            or any(type(record.get(k)) is not int or record[k] < 1 for k in ("transition", "tip"))
            or any(not isinstance(record.get(k), str) or not record[k].strip() for k in ("text", "source_key"))
            or original not in (None, "", str(record["transition"]))
            or not matches_node(sections[at[0]], at[1], original)
            or (
                original is None
                and "city_marks" in proof
                and [*at, "exit", record["transition"]] not in proof["city_marks"]
            )
        ):
            raise ValueError("invalid_transition")
        result[tuple(at)] = record
    return result


def _source_lines(records: list, story: list[dict]) -> dict:
    """A matching phrase alone is insufficient, even for identical transitions."""
    keys = {r["source_key"] for r in records}
    by_key = defaultdict(list)
    for row in story:
        if row["source_key"] in keys:
            by_key[row["source_key"]].append(row)
    result = {}
    for record in records:
        marker = record["source_key"], record["text"]
        if marker in result:
            continue
        result[marker] = {}
        for side in ("F", "M"):
            matches = [row for row in by_key[marker[0]] if row.get("selected_variant") in (None, side)]
            if len(matches) == 1 and matches[0]["text"] == clean_text(marker[1], side).text:
                result[marker][side] = matches[0]["line_id"]
    return result


def attach_sources(scripts: dict, story: list[dict]) -> None:
    records = [r for proof in scripts.values() for r in proof.get("loading", ())]
    if records:
        lines = _source_lines(records, story)
        for r in records:
            if ids := lines[r["source_key"], r["text"]]:
                r["lines"] = ids


def check_loading(index: Evidence, story: list[dict]) -> None:
    records = []
    for item in index.media.values():
        for proof in item.get("dialogue", {}).values():
            if "loading" in proof:
                if item["kind"] != "Chat" or not source_chapters(item):
                    raise ValueError("转场缺少主城演出")
                records.extend(tip_positions(proof).values())
    if not records:
        return
    meta = index.diagnostics.get("dialogue", {}).get("loading", {})
    sources = meta.get("sources", {})
    tables = index.diagnostics.get("data", {}).get("tables", {})
    if (
        not index.legacy
        or meta.get("status") != "checked"
        or any(
            not (source := sources.get(name))
            or not source.get("block")
            or not source.get("cab")
            or not re.fullmatch("[0-9a-f]{64}", source.get("sha256", ""))
            or (tables and source != tables.get(name))
            for name in ("TransitionConfig", "LoadingPageTips")
        )
    ):
        raise ValueError("转场配置缺少资源出处")
    lines = _source_lines(records, story)
    transitions, pages, values = {}, {}, {}
    for r in records:
        key, text = r["source_key"], r["text"]
        if (
            r.get("lines", {}) != lines[key, text]
            or transitions.setdefault(r["transition"], r["tip"]) != r["tip"]
            or pages.setdefault(r["tip"], key) != key
            or values.setdefault(key, text) != text
        ):
            raise ValueError("转场提示的引用或原文不符")


def loading_rows(index: Evidence, chapters: set[str] | None = None):
    """Each result is one reachable script address on one route, not a play count."""
    for token, item in index.media.items():
        if not any("loading" in proof for proof in item.get("dialogue", {}).values()):
            continue
        owners = source_chapters(item)
        if chapters is not None and owners.isdisjoint(chapters):
            continue
        for side in ("F", "M"):
            path = item["assets"][side]
            proof = item["dialogue"][path]
            tips = tip_positions(proof)
            if not tips:
                continue
            _, links = control_graph(proof["sections"], side)
            reachable = set(reverse_order(links))
            for at, r in tips.items():
                if at in reachable:
                    yield {
                        "chapters": sorted(owners),
                        "media": token,
                        "side": side,
                        "asset": path,
                        "at": r["at"],
                        "when": "exit" if r["original"] is None else "inline",
                        "transition": r["transition"],
                        "tip": r["tip"],
                        "source_key": r["source_key"],
                        "line": r.get("lines", {}).get(side),
                    }


def loading_counts(rows: list) -> dict:
    return {
        "media": len({r["media"] for r in rows}),
        "route_nodes": len(rows),
        "source_keys": len({r["source_key"] for r in rows}),
        "linked_lines": len({r["line"] for r in rows if r["line"]}),
    }
