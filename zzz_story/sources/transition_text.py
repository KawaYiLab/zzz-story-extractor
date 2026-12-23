"""Trace explicit city transitions to the type-4 text in LoadingPageTips."""

from __future__ import annotations

import struct
from collections import Counter

from ..odin import Node
from ..textmap import TextMap
from .gameplay import DataAssets
from .legacy_tables import _table


def _name(node) -> str:
    return (node.type_name or "").split(",")[0].rsplit(".", 1)[-1] if isinstance(node, Node) else ""


def requests(parts: list) -> list:
    result = []
    for s, group in enumerate(parts):
        for n, node in enumerate(group):
            kind = _name(node)
            if kind == "MainCityChatSetExitChatTransitionNode":
                key, inline = node.get("TransitionID"), None
            elif kind == "MainCityChatTransitionWithActionsNode":
                cfg = node.get("Cfg")
                if _name(cfg) != "TransitionWithActionsCfg" or cfg.get("IsTransition") is not True:
                    continue
                key, inline = cfg.get("TransitionID"), cfg.get("DialogueKey")
                if not isinstance(inline, str):
                    continue
            else:
                continue
            if type(key) is int and key > 0:
                result.append((s, n, key, inline))
    return result


def _read(data: DataAssets, wanted: set[int]) -> dict:
    transitions = _table(data, "TransitionConfig")
    pages = _table(data, "LoadingPageTips")
    result = {}
    for key in wanted:
        row = transitions.get(key)
        if not row or row.number(4) != 2:
            continue
        target = row.number(5)
        page = pages.get(target)
        if page and target > 0 and page.number(3) == 4 and (name := page.text(5)):
            result[key] = target, name
    return result


def bind_transitions(scripts: dict, data: DataAssets | None, text: TextMap | None, eligible: set[str]) -> dict:
    """Do not replace nonempty text keys or resolve numbers by a name pattern."""
    by_path = {}
    for path, script in scripts.items():
        if (pending := script.pop("transition_requests", None)) and path in eligible:
            by_path[path] = pending
    if not by_path or data is None or text is None:
        return {}
    names = ("TransitionConfig", "LoadingPageTips")
    sources = {name: data.tables[name].reference() for name in names if name in data.tables}
    if len(sources) != len(names):
        return {"status": "missing_table"}
    wanted = {row[2] for requests in by_path.values() for row in requests}
    try:
        pages = _read(data, wanted)
    except (ValueError, struct.error, IndexError, TypeError, KeyError):
        return {"status": "invalid_table"}
    counts = Counter()
    for path, requests_for_path in by_path.items():
        records = []
        for s, n, key, original in requests_for_path:
            if key not in pages:
                continue
            tip, name = pages[key]
            if original and (original != str(key) or text.get(original)):
                counts["same_key" if original == name else "different_key"] += 1
                continue
            if not (raw := text.get(name)) or not raw.strip():
                counts["missing_text"] += 1
                continue
            section = scripts[path]["sections"][s]
            if not matches_node(section, n, original):
                counts["ambiguous"] += 1
                continue
            counts["exit" if original is None else "inline"] += 1
            records.append(
                {
                    "at": [s, n],
                    "transition": key,
                    "tip": tip,
                    "source_key": name,
                    "text": raw,
                    "original": original,
                }
            )
        if records:
            scripts[path]["loading"] = records
    return {"status": "checked", "sources": sources, "requests": dict(counts)}


def matches_node(section: list, n: int, original: str | None) -> bool:
    if section[n] != {"say": [original] if original else []}:
        return False
    # Exit instructions schedule a later action. Only place one here if
    # no dialogue, choice, jump or competing transition follows it.
    return (
        original is not None
        or n == len(section) - 1
        or (n == len(section) - 2 and bool(section[-1].keys() & {"set", "sync"}))
    )
