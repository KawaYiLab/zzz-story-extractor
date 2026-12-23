"""Keep display names on the objects and objectives where the client defines them."""

from __future__ import annotations

import re
import struct
from collections import defaultdict

from .legacy_tables import _table

_TABLES = {"MainCityObject", "NPCSub", "AvatarBase"}


def _contact_scope(index, obj, tag, label):
    """Use a position naming this exact step, or a counted set of matching positions."""
    if len(obj["owners"]) != 1:
        return None
    key = obj["owners"][0]
    step = index.steps.get(key, {})
    if not step.get("parent") or step.get("city_targets", ()).count(tag) != 1:
        return None
    position = obj["position"]
    objective = index.legacy.get(f"objective:{key}")
    if objective:
        match = re.fullmatch(r"[A-Za-z0-9]+_PlayerPos_(Chapter\d+)_[A-Za-z]+_[1-9]\d*", position)
        if (
            match
            and label == f"NPCName_Quest{tag}"
            and objective["targets"] == step["city_targets"]
            and objective["count"] == len(objective["targets"]) > 1
        ):
            return dict(step=key, chapter=match[1], action="objective_alias")
    elif match := re.fullmatch(rf"[A-Za-z0-9]+_NPCPos_(Chapter\d+)_{key}_[1-9]\d*", position):
        if obj.get("name_key") == label and re.fullmatch(rf"Main_Chat_{match[1]}_[1-9]\d*_Name_\d+", label):
            return dict(step=key, chapter=match[1], action="placed_actor")
    return None


def _contacts(index, data, text):
    objects = _table(data, "MainCityObject")
    # The localized alias belongs to the scene object. The generic NPC model
    # can have a different name. Never project this alias onto other objects.
    by_name = defaultdict(list)
    for tag, row in objects.items():
        if (label := row.text(4)) and (name := text.get(label)) and name.strip():
            by_name[name].append(tag)
    for name, tags in by_name.items():
        if len(tags) != 1:
            continue
        tag = tags[0]
        token = f"object:{tag}"
        obj = index.legacy.get(token)
        row = objects[tag]
        if not obj or row.text(2) != obj["position"]:
            continue
        if scope := _contact_scope(index, obj, tag, row.text(4)):
            yield token, dict(**scope, key=row.text(4), name=name)


def bind_contacts(index, data, text):
    if text is None or "MainCityObject" not in data.tables:
        return
    try:
        contacts = dict(_contacts(index, data, text))
    except (ValueError, TypeError, IndexError, KeyError, struct.error):
        return
    if contacts:
        for token, info in contacts.items():
            index.legacy[token]["contact"] = info
        index.diagnostics["legacy"]["locations"]["contacts"] = len(contacts)


def check_contacts(index):
    data = getattr(index, "diagnostics", {})
    declared = data.get("legacy", {}).get("locations", {}).get("contacts", 0)
    names = {}
    for token, obj in index.legacy.items():
        if not token.startswith("object:") or "contact" not in obj:
            continue
        tag = int(token.split(":")[1])
        info = obj["contact"]
        scope = _contact_scope(index, obj, tag, info["key"])
        name = info["name"]
        if (
            not scope
            or info != dict(**scope, key=info["key"], name=name)
            or not isinstance(name, str)
            or not name.strip()
            or name in names
        ):
            raise ValueError("主城交谈对象的归属、站位或名称不符")
        names[name] = (tag, info)
    if type(declared) is not int or declared != len(names):
        raise ValueError("主城交谈对象数量不符")
    if names:
        sources = data.get("data", {}).get("tables", {})
        for key in ("MainCityObject", "MainCityQuest", "ConditionConfig"):
            source = sources.get(key, {})
            if (
                not source.get("block")
                or not source.get("cab")
                or not re.fullmatch("[0-9a-f]{64}", source.get("sha256", ""))
            ):
                raise ValueError("主城交谈对象缺少原始配置")
    return names


def scene_prefix(position: str, tag: int) -> str:
    """These positions explicitly identify their chapter, area and object."""
    head, _, value = position.rpartition("_NPCPos_")
    return head if value == str(tag) and re.fullmatch(r"Main_Chapter\d+_[A-Za-z0-9]+", head) else ""


def _profiles(index, data, text):
    objects = _table(data, "MainCityObject")
    npcs = _table(data, "NPCSub")
    avatars = defaultdict(list)
    for key, row in _table(data, "AvatarBase").items():
        if (label := row.text(2)).startswith("Avatar_") and (name := text.get(label)):
            avatars[name].append((key, label))
    for token, obj in index.legacy.items():
        if not token.startswith("object:") or len(obj["owners"]) != 1:
            continue
        tag = int(token.split(":")[1])
        if not scene_prefix(obj["position"], tag) or tag not in objects:
            continue
        target = objects[tag]
        npc = target.number(1)
        if npc <= 0 or npc not in npcs or npcs[npc].text(1) != f"NPCName_{npc}":
            continue
        key = npcs[npc].text(1)
        name = text.get(key)
        override = target.text(4)
        if (
            not name
            or not name.strip()
            or (override and (override != f"NPCName_{tag}" or text.get(override) != name))
        ):
            continue
        identity = dict(npc=npc, key=key, name=name)
        if override:
            identity["override"] = override
        if len(avatars[name]) == 1:
            actor, title = avatars[name][0]
            identity.update(avatar=actor, avatar_key=title)
        elif avatars[name] or not override:
            continue
        yield token, identity


def bind_npcs(index, data, text):
    """Optional provenance. A missing table cannot discard other city evidence."""
    if text is None or not _TABLES <= data.tables.keys():
        return
    try:
        profiles = dict(_profiles(index, data, text))
    except (ValueError, TypeError, IndexError, KeyError, struct.error):
        return
    if profiles:
        for key, profile in profiles.items():
            index.legacy[key]["npc"] = profile
        index.diagnostics["legacy"]["locations"]["npc_profiles"] = len(profiles)


def check_npcs(index):
    """Reconcile duplicated look targets, names and the source table references."""
    data = getattr(index, "diagnostics", {})
    declared = data.get("legacy", {}).get("locations", {}).get("npc_profiles", 0)
    known = {}
    profiles = {}
    for token, obj in index.legacy.items():
        if not token.startswith("object:") or "npc" not in obj:
            continue
        tag = int(token.split(":")[1])
        info = obj["npc"]
        npc, key, name = info["npc"], info["key"], info["name"]
        if (
            not scene_prefix(obj["position"], tag)
            or len(obj["owners"]) != 1
            or type(npc) is not int
            or npc <= 0
            or key != f"NPCName_{npc}"
            or not isinstance(name, str)
            or not name.strip()
            or known.setdefault(key, name) != name
            or "override" in info
            and info["override"] != f"NPCName_{tag}"
        ):
            raise ValueError("主城场景对象与 NPC 名称不符")
        if "avatar" in info or "avatar_key" in info:
            avatar, label = info.get("avatar"), info.get("avatar_key")
            if (
                type(avatar) is not int
                or avatar <= 0
                or not isinstance(label, str)
                or not label.startswith("Avatar_")
                or known.setdefault(avatar, (label, name)) != (label, name)
                or known.setdefault(label, (avatar, name)) != (avatar, name)
            ):
                raise ValueError("主城 NPC 的角色名称不符")
        elif "override" not in info:
            raise ValueError("主城 NPC 缺少对象名称键")
        profiles[tag] = info
    if type(declared) is not int or declared != len(profiles):
        raise ValueError("主城 NPC 记录数量不符")
    if profiles:
        tables = data.get("data", {}).get("tables", {})
        for key in _TABLES:
            source = tables.get(key, {})
            if (
                not source.get("block")
                or not source.get("cab")
                or not re.fullmatch("[0-9a-f]{64}", source.get("sha256", ""))
            ):
                raise ValueError("主城 NPC 缺少原始配置")
    return profiles
