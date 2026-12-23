"""Use distinctive quest rewards as progress markers, never as dialogue calls.

A target can be identical across adjacent steps. Require a unique QuestConfig
reference checked against the input snapshot and a named item in OnceReward.
Currency, materials and generic progression rewards have no narrative role.
"""

from __future__ import annotations

import re
import struct
from collections import Counter

from ..filecfg import QuestFields, field_value, table_rows
from .legacy_tables import _table
from .tables import QUESTS

_REWARD = struct.Struct("<III")
_BASE = {"QuestConfig", "OnceReward", "Item"}


def _kind(item_id, category, name, desc):
    if category == 19 and (name, desc) == (f"VHSCollection_Name_{item_id}", f"VHSCollection_Desc_{item_id}"):
        return "filmcase"
    if category == 3 and name.startswith("Avatar_") and desc == "Item_Avatar_Des":
        return "agent"
    if category == 68 and name == f"Decoration_ItemName_{item_id}" and desc == "Item_Photo_des":
        return "photo"
    if category == 72 and (name, desc) == (f"MessageItem_{item_id}_name", f"MessageItem_{item_id}_des"):
        return "message_item"
    return None


def _film_keys(name, desc):
    match = re.fullmatch(r"VHSCollection_Name_([1-9]\d*)", name)
    return bool(match and desc == f"VHSCollection_Desc_{match[1]}")


def _marker(item_id, row, films, agents, text):
    category, name, desc = row.number(3), row.text(1), row.text(6)
    kind = _kind(item_id, category, name, desc)
    if not kind or not (label := text.get(name)) or not text.get(desc):
        return None
    marker = dict(item=item_id, category=category, kind=kind, name_key=name, description_key=desc, name=label)
    if kind == "filmcase":
        if not (film := films.get(item_id)):
            return None
        title, summary = film.text(4), film.text(5)
        if not _film_keys(title, summary) or title == name or not (value := text.get(title)):
            return None
        marker["film"] = dict(name_key=title, description_key=summary, title=value)
    if kind == "agent":
        if not (agent := agents.get(item_id)) or agent.text(2) != name:
            return None
        marker["avatar_key"] = name
    return marker


def _collect(steps, assets, inputs, text):
    quests = _table(assets, "QuestConfig")
    local = {key: row.number(13) for key, row in quests.items()}
    references = Counter(local.values())
    snapshot = {
        field_value(row, QuestFields.ID): row.get(QuestFields.ONCE_REWARD_34)
        for row in table_rows(inputs.get(QUESTS), source=QUESTS)
    }
    rewards = _table(assets, "OnceReward")
    items = _table(assets, "Item")
    films = _table(assets, "VHSCollectionConfig")
    agents = _table(assets, "AvatarBase")
    result = {}
    for key, step in steps.items():
        reward = local.get(key)
        if (
            not step.get("parent")
            or not reward
            or references[reward] != 1
            or snapshot.get(key) != reward
            or reward not in rewards
        ):
            continue
        entries = rewards[reward].structs(5, _REWARD)
        if not entries or len({i for i, _, _ in entries}) != len(entries):
            continue
        if any(i not in items or not count or extra for i, count, extra in entries):
            continue
        markers = []
        for i, count, _ in entries:
            if count == 1 and (marker := _marker(i, items[i], films, agents, text)):
                markers.append(marker)
        if markers:
            result[key] = {"id": reward, "markers": markers}
    return result


def _summary(values):
    return {
        "steps": len(values),
        "markers": dict(Counter(m["kind"] for value in values.values() for m in value["markers"])),
    }


def connect_rewards(index, assets, inputs, text):
    if not _BASE.issubset(assets.tables):
        return
    try:
        values = _collect(index.steps, assets, inputs, text)
    except (ValueError, TypeError, IndexError, KeyError, struct.error) as exc:
        index.diagnostics["city_reward"] = {"status": "unavailable", "reason": type(exc).__name__}
        return
    for key, reward in values.items():
        index.steps[key]["city_reward"] = reward
    if values:
        index.diagnostics["city_reward"] = _summary(values)


def _valid(marker, tables):
    i = marker["item"]
    if type(i) is not int or i <= 0 or not isinstance(marker.get("name"), str) or not marker["name"].strip():
        return False
    kind = _kind(i, marker["category"], marker["name_key"], marker["description_key"])
    if not kind or marker["kind"] != kind:
        return False
    if ("film" in marker) != (kind == "filmcase") or ("avatar_key" in marker) != (kind == "agent"):
        return False
    if kind == "filmcase":
        film = marker["film"]
        return (
            "VHSCollectionConfig" in tables
            and _film_keys(film["name_key"], film["description_key"])
            and film["name_key"] != marker["name_key"]
            and isinstance(film["title"], str)
            and bool(film["title"].strip())
        )
    if kind == "agent":
        return "AvatarBase" in tables and marker["avatar_key"] == marker["name_key"]
    return True


def check_rewards(index):
    values = {k: s["city_reward"] for k, s in index.steps.items() if "city_reward" in s}
    stats = index.diagnostics.get("city_reward", {})
    if not values and not stats.get("steps"):
        return
    tables = index.diagnostics.get("data", {}).get("tables", {})
    seen = set()
    for key, entry in values.items():
        markers = entry["markers"]
        if (
            not _BASE.issubset(tables)
            or not index.steps[key].get("parent")
            or type(entry["id"]) is not int
            or entry["id"] <= 0
            or entry["id"] in seen
            or not markers
            or any(not _valid(m, tables) for m in markers)
            or len({m["item"] for m in markers}) != len(markers)
        ):
            raise ValueError(f"主城任务一次性奖励依据无效 {key}")
        seen.add(entry["id"])
    if _summary(values) != stats:
        raise ValueError("主城任务一次性奖励统计不符")
