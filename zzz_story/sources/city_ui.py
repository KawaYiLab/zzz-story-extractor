"""Preserve the typed destination of an explicit MainCityChatShowUINode."""

from __future__ import annotations

import re
import struct
from collections import defaultdict

from ..filecfg import MessageFields as M
from ..filecfg import field_value, table_rows
from ..textmap import TextMap
from .city_positions import _positive, _type
from .gameplay import DataAssets
from .legacy_tables import _table

# The same integer can identify a quest, post, performance or store. Only the
# matching Config class determines which table to consult.
_CONFIGS = {
    "MainCityChatShowJourneyConfig": ("journey", {"start": "startNodeID", "end": "endNodeID"}),
    "MainCityChatShowPostConfig": ("post", {"post": "PostId"}),
    "MainCityChatShowMessageItem": ("item", {"item": "ItemConfigId"}),
    "MainCityChatBeginUIGameConfig": ("game", {"game": "GameId", "npc": "NpcId", "store": "StoreConfigId"}),
}
_FIELDS = {kind: set(names) for kind, names in _CONFIGS.values()}
_POST_TEXT = {"author": 13, "title": 17, "body": 18}
_ANNOTATIONS = {"post": "article", "game": "config", "item": "attachment"}


def ui_actions(parts: list) -> list[dict]:
    actions = []
    for s, group in enumerate(parts):
        for n, node in enumerate(group):
            if _type(node) != "MainCityChatShowUINode":
                continue
            config = node.get("Config")
            if spec := _CONFIGS.get(_type(config)):
                kind, names = spec
                fields = {k: config.get(f) for k, f in names.items()}
                if all(_positive(v) for v in fields.values()):
                    actions.append({"at": [s, n], "kind": kind, **fields})
    return actions


def ui_positions(proof: dict) -> dict:
    """Keep UI evidence separate from the instruction's control-flow destinations."""
    result = {}
    sections = proof["sections"]
    for row in proof.get("city_ui", ()):
        kind = row["kind"]
        names = _FIELDS.get(kind)
        at = row["at"]
        optional = {_ANNOTATIONS[kind]} if kind in _ANNOTATIONS else set()
        if (
            not names
            or not isinstance(at, list)
            or len(at) != 2
            or any(type(n) is not int or n < 0 for n in at)
            or at[0] >= len(sections)
            or at[1] >= len(sections[at[0]])
            or "ui" not in sections[at[0]][at[1]]
            or tuple(at) in result
            or row.keys() - names - optional - {"at", "kind"}
            or not all(_positive(row.get(k)) for k in names)
        ):
            raise ValueError("主城界面节点或参数无效")
        result[tuple(at)] = row
    return result


def _articles(wanted: set, data: DataAssets, text: TextMap) -> dict:
    posts = _table(data, "InterknotConfig")
    conditions = _table(data, "ConditionConfig")
    result = {}
    for key in wanted.intersection(posts):
        source = posts[key]
        keys = {k: source.text(slot) for k, slot in _POST_TEXT.items()}
        if not all(keys.values()):
            continue
        raw = {k: text.get(name) for k, name in keys.items()}
        if not all(v and v.strip() for v in raw.values()):
            continue
        article = {"keys": keys, **raw}
        # A condition on the post is not a callback or a prerequisite of the
        # chat that opens it. Keep its direction and do not expand compounds.
        expr = source.text(2)
        if re.fullmatch(r"[1-9]\d{0,9}", expr) and (test := conditions.get(int(expr))) and test.number(4) == 3014:
            if m := re.fullmatch(r"ID:([1-9]\d{0,9})\|State:3", test.text(1)):
                article["condition"] = {"id": int(expr), "quest": int(m[1])}
        result[key] = article
    return result


def _games(wanted: set, data: DataAssets) -> dict:
    result = {}
    for key, row in _table(data, "MainCityGameConfig").items():
        if key in wanted and row.number(1) > 0 and row.number(2) > 0:
            result[key] = {"type": row.number(1), "level": row.number(2)}
    return result


def _attachments(wanted, data, text, message_items):
    """Bind the opened letter, not its inventory description or a same-numbered chat."""
    items = _table(data, "Item")
    by_id = defaultdict(list)
    for row in table_rows(message_items):
        uid = field_value(row, M.ITEM_ID)
        if uid in wanted:
            by_id[uid].append(row)
    result = {}
    for uid in wanted.intersection(items):
        item = items[uid]
        stem = f"MessageItem_{uid}_"
        if (
            len(by_id[uid]) != 1
            or item.number(3) != 72
            or item.text(22) != "MessageItem"
            or item.text(1) != stem + "name"
            or item.text(6) != stem + "des"
        ):
            continue
        (row,) = by_id[uid]
        title = field_value(row, M.ITEM_TEXT_1)
        body = field_value(row, M.ITEM_TEXT_2)
        if title != stem + "title" or body != stem + "detail":
            continue
        name = text.get(title)
        content = text.get(body)
        if name and name.strip() and name == text.get(item.text(1)) and content and content.strip():
            result[uid] = dict(title=name, body=content, keys=dict(title=title, body=body))
    return result


def bind_ui(
    scripts: dict, data: DataAssets | None, text: TextMap | None, eligible: set[str], *, message_items=None
) -> dict:
    """An absent optional table must not discard either the call or its dialogue."""
    actions = []
    for path, proof in scripts.items():
        if path not in eligible or data is None:
            proof.pop("city_ui", None)
        else:
            actions.extend(proof.get("city_ui", ()))
    if not actions or data is None:
        return {}
    report = {}
    for kind, table in (("post", "InterknotConfig"), ("game", "MainCityGameConfig"), ("item", "Item")):
        wanted = {r[kind] for r in actions if r["kind"] == kind}
        if not wanted or table not in data.tables or kind != "game" and text is None:
            continue
        try:
            if kind == "item":
                found = _attachments(wanted, data, text, message_items)
            elif kind == "post":
                found = _articles(wanted, data, text)
            else:
                found = _games(wanted, data)
        except (ValueError, struct.error, TypeError, IndexError, KeyError):
            report[table] = {"status": "invalid_table"}
            continue
        report[table] = {"status": "checked", "source": data.tables[table].reference(), "resolved": len(found)}
        for r in actions:
            if r["kind"] == kind and r[kind] in found:
                r[_ANNOTATIONS[kind]] = found[r[kind]]
    return report
