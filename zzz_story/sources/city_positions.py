"""Read optional city staging data. An object or transition is not a Perform call."""

from __future__ import annotations

import re
import struct
from collections import defaultdict

from ..odin import Node, OdinError
from ..perform_graph import sequence
from .gameplay import CITY_TABLES, DataAssets
from .legacy_tables import _table


def _type(value) -> str:
    return (value.type_name or "").split(",")[0].rsplit(".", 1)[-1] if isinstance(value, Node) else ""


def _positive(value) -> bool:
    return type(value) is int and value > 0


def _actions(node: Node):
    """Keep the operation type. IDs used by different kinds of actors can collide."""
    kind = _type(node)
    if kind == "MainCityChatSetExitChatTransitionNode":
        if _positive(key := node.get("TransitionID")):
            yield "exit", key
    elif kind == "MainCityChatTransitionWithActionsNode":
        cfg = node.get("Cfg")
        if _type(cfg) != "TransitionWithActionsCfg":
            return
        if cfg.get("SetPlayerTransform") is True and not cfg.get("OutOfValidScenePosition"):
            name = cfg.get("TransformKey")
            if isinstance(name, str) and name and "_PlayerPos_" in name:
                yield "position", name
        if cfg.get("SetTagVisible") is True and cfg.get("Params") is not None:
            for tag in sequence(cfg.get("Params")):
                if _type(tag) != "TagBoolPair" or not _positive(key := tag.get("TagID")):
                    continue
                if type(shown := tag.get("IsVisible")) is bool:
                    yield "show" if shown else "hide", key
    elif kind == "MainCityChatActionPlayNode" and node.get("actionList") is not None:
        for action in sequence(node.get("actionList")):
            if _type(action) == "MainCityChatNPCEnterAction" and _positive(key := action.get("avatarId")):
                yield "enter", key
    elif (
        kind == "MainCityChatLookIKNode" and node.get("Enable") is True and _positive(key := node.get("AvatarID"))
    ):
        yield "look", key
    elif (
        kind == "MainCityChatPlayStoryNode" and node.get("dialogueKey") and _positive(key := node.get("avatarId"))
    ):
        yield "speaker", key


def city_marks(sections: list) -> list[list]:
    """Record script addresses independently of the section's text instructions."""
    marks = []
    for s, group in enumerate(sections):
        for n, node in enumerate(group):
            try:
                actions = dict.fromkeys(_actions(node))
            except (OdinError, AttributeError, TypeError):
                # A malformed optional action cannot invalidate the dialogue.
                continue
            marks.extend([s, n, op, value] for op, value in actions)
    entered = {v for _, _, op, v in marks if op in ("enter", "look")}
    return [m for m in marks if m[2] != "speaker" or m[3] in entered]


def opening_actor(group: list, text=None) -> dict | None:
    """Bind a unique primary slot in the initial straight-line sequence.

    An NPC enters with a city tag but can speak with an AvatarBase ID (or
    zero). A renamed slot in a legacy chat requires additional objective
    evidence in actor_candidate and the same localized name on both keys.
    """
    if not group or _type(group[0]) != "MainCityChatActionPlayNode":
        return None
    try:
        actions = sequence(group[0].get("actionList"))
    except (OdinError, AttributeError, TypeError):
        return None
    if not actions or any(_type(a) != "MainCityChatNPCEnterAction" for a in actions):
        return None
    primary = [a for a in actions if type(a.get("location")) is int and a.get("location") == 0]
    if len(primary) != 1:
        return None
    actor = primary[0]
    key = actor.get("avatarName")
    target = actor.get("avatarId")
    if type(target) is not int or target < 0 or not isinstance(key, str) or not key:
        return None
    look = None
    for pos, node in enumerate(group[1:], 1):
        if _type(node) == "MainCityChatLookIKNode":
            if type(node.get("AvatarID")) is int and node.get("AvatarID") == target:
                if look or node.get("Enable") is not True:
                    return None
                look = pos
            continue
        if _type(node) != "MainCityChatPlayStoryNode" or not look:
            return None
        if type(node.get("npcLocation")) is not int or node.get("npcLocation") != 0:
            return None
        speaker = node.get("avatarId")
        spoken = node.get("avatarName")
        alias = {}
        if spoken != key:
            if (
                not text
                or not target
                or speaker != 0
                or not isinstance(spoken, str)
                or not re.fullmatch(r"Chat_Chapter\d+_\d+_Name\d+", key)
                or not re.fullmatch(r"Chat_Chapter\d+_\d+_Name\d+", spoken)
                or spoken.split("_")[1] != key.split("_")[1]
                or not (name := text.get(key))
                or text.get(spoken) != name
            ):
                return None
            alias = {"speech_name_key": spoken, "display_name": name}
        if node.get("dialogueKey") and type(speaker) is int and speaker >= 0:
            return {
                "object": target,
                "name_key": key,
                "slot": 0,
                "look": look,
                "speech": pos,
                "speaker": speaker,
                "source_key": node.get("dialogueKey"),
                **alias,
            }
        return None
    return None


def _objectives(data, steps, quests, objects):
    """The threshold belongs to the condition, the target list to MainCityQuest."""
    conditions = _table(data, "ConditionConfig")
    for key, step in steps.items():
        rule = step.get("completion", {})
        if not step.get("parent") or key not in quests or rule.get("logic") != "single":
            continue
        term = rule["terms"][0]
        if (
            term.get("kind") != 3006
            or term.get("arguments") != ""
            or not (condition := conditions.get(term["id"]))
        ):
            continue
        targets = quests[key].numbers(38)
        count = condition.number(5)
        if (
            condition.number(4) == 3006
            and count > 1
            and count == len(targets) == len(set(targets))
            and all(t in objects and objects[t].text(2) for t in targets)
        ):
            token = f"objective:{key}"
            yield token, {"id": token, "condition": term["id"], "count": count, "targets": list(targets)}


def _locations(data: DataAssets, index) -> dict:
    """Keep only table rows used by a bound script, and all owners of a reused target."""
    requested = defaultdict(set)
    for item in index.media.values():
        for proof in item.get("dialogue", {}).values():
            if actor := proof.get("city_actor"):
                if not actor["object"]:
                    requested["name"].add(actor["name_key"])
            for _, _, op, value in proof.get("city_marks", ()):
                requested[op].add(value)
            for action in proof.get("city_ui", ()):
                if action["kind"] == "game":
                    requested["game"].add(action["npc"])
                elif action["kind"] == "journey":
                    requested["journey"].add(action["end"])
    objects = requested["show"] | requested["hide"] | requested["enter"] | requested["look"]
    objects.update(requested["game"])
    city_objects = _table(data, "MainCityObject")
    quests = _table(data, "MainCityQuest")
    names = defaultdict(list)
    if requested["name"]:
        for key, row in city_objects.items():
            if (name := row.text(4)) in requested["name"]:
                names[name].append(key)
    unique_names = {
        ids[0]: name
        for name, ids in names.items()
        if len(ids) == 1 and re.fullmatch(r"Main_Chat_Chapter\d+_\d+_Name_\d+", name)
    }
    objects.update(unique_names)
    beds = {}
    if requested["journey"]:
        # A common story location has different transforms for the two
        # protagonists. Keep the pair, not a substring match for "Bed".
        for key, row in city_objects.items():
            pos = row.text(2)
            if pos.endswith("_StoreNPC_BedMale") and row.text(35) == pos.removesuffix("Male") + "Female":
                beds[key] = row.text(35)
        objects.update(beds)
    result = dict(_objectives(data, index.steps, quests, city_objects))
    for group in result.values():
        objects.update(group["targets"])
    owners = defaultdict(set)
    sole = defaultdict(list)
    for key, row in quests.items():
        targets = row.numbers(38)
        for value in objects.intersection(targets):
            owners[value].add(key)
            if value in beds and len(targets) == 1:
                sole[value].append(key)
        if key not in index.steps or not index.steps[key].get("parent"):
            continue
        # Earlier text slots and the commission list at slot 37 are
        # independent. In particular, do not play battles at the former.
        fields = []
        for slot in range(19, 23):
            value = row.text(slot)
            if re.fullmatch(r"[1-9]\d{0,9}", value) and f"mission:{value}" in index.legacy:
                fields.append([slot, int(value)])
        if fields:
            token = f"mention:{key}"
            result[token] = {"id": token, "fields": fields}
    for key, row in city_objects.items():
        if key not in owners or not (position := row.text(2)):
            continue
        token = f"object:{key}"
        result[token] = {"id": token, "position": position, "owners": sorted(owners[key])}
        if key in unique_names:
            result[token]["name_key"] = unique_names[key]
        if key in beds and sole[key]:
            result[token].update(alternate=beds[key], sole=sorted(sole[key]))
    for key, row in _table(data, "TransitionConfig").items():
        if key not in requested["exit"] or not row.flag(6) or not (position := row.text(7)):
            continue
        token = f"transition:{key}"
        result[token] = {"id": token, "position": position}
    return result


_SIBLINGS = {"M": "Avatar_Female_Size02_Belle", "F": "Avatar_Male_Size01_Wise"}


def sibling_profiles(data, text) -> dict:
    """The sibling opposite each protagonist, identified by AvatarBase, never by tag order."""
    if text is None or "AvatarBase" not in data.tables:
        return {}
    result = {}
    try:
        avatars = _table(data, "AvatarBase")
        for side, key in _SIBLINGS.items():
            ids = [i for i, v in avatars.items() if v.text(2) == key]
            if len(ids) != 1 or ids[0] <= 0 or not (name := text.get(key)):
                return {}
            result[side] = dict(id=ids[0], key=key, name=name)
    except (ValueError, TypeError, IndexError, struct.error, KeyError):
        return {}
    return result if result["F"]["name"] != result["M"]["name"] else {}


def check_profiles(profiles):
    if (
        profiles.keys() != _SIBLINGS.keys()
        or any(
            profiles[s]["key"] != key
            or not _positive(profiles[s]["id"])
            or not isinstance(profiles[s]["name"], str)
            or not profiles[s]["name"]
            for s, key in _SIBLINGS.items()
        )
        or any(profiles["M"][field] == profiles["F"][field] for field in ("id", "name"))
    ):
        raise ValueError("双视角角色编号与名称不符")


def load_locations(data: DataAssets, index) -> None:
    """Never discard validated battle data because an optional table is missing."""
    report = {"missing": sorted(set(CITY_TABLES) - data.tables.keys()), "interfaces": 1}
    index.diagnostics["legacy"]["locations"] = report
    try:
        result = _locations(data, index)
    except (ValueError, struct.error, IndexError, TypeError, KeyError) as exc:
        report.update(status="unavailable", reason=type(exc).__name__)
        return
    index.legacy.update(result)
    report.update(status="partial", records=len(result))
