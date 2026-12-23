"""Legacy rescue dialogue uses a separate key family and a shared script on both routes."""

from __future__ import annotations

import re

from ..perform_graph import sequence
from .city_positions import _type

_PATH = re.compile(r"Data/ScriptConfig/Perform/Data/Chat/ChapterTGS/Chat_ChapterTGS_(\d{2})\.asset")
LINE = re.compile(r"TGS_Chat(\d{2})_\d{2}")
SHEPHERD_ASSET = "Data/ScriptConfig/Perform/Data/Chat/ChapterTGS/Chat_ChapterTGS_02.asset"
SHEPHERD_SHA256 = "18c906116d4a0f00ea06da9626dd88127ba0159f5c5b4076bfbe010a45a5e1bc"
SHEPHERD_NAME = "TGS_Chat02_01_Name01"
# Unlike the other shared chats, the entry uses slot 0, all five lines
# use slot 1, and the seven text keys have the previous scene's prefix.
SHEPHERD_KEYS = tuple(f"TGS_Chat01_{i:02d}" for i in range(7))
_POSITIONS = ((0, 2), (0, 3), (0, 4), (0, 5), (0, 5), (1, 0), (1, 1))


def rescue_path(item, *, city=False):
    assets = item.get("assets", {})
    if city:
        if item.get("registry_only") is not True or "rescue_context" not in item:
            return None
    elif item.get("registry_only"):
        return None
    if (
        item.get("kind") == "Chat"
        and item.get("binding") == "perform_asset"
        and assets.keys() == {"M", "F"}
        and assets["M"] == assets["F"]
        and isinstance(assets["M"], str)
        and _PATH.fullmatch(assets["M"])
    ):
        return assets["M"]
    return None


def _local_speaker(parts, text):
    """One named entrance, one actor and slot, no subsequent cast changes."""
    opening = parts[0][0]
    if _type(opening) != "MainCityChatActionPlayNode":
        return None
    actions = sequence(opening.get("actionList"))
    if len(actions) != 1 or _type(actions[0]) != "MainCityChatNPCEnterAction":
        return None
    action = actions[0]
    tag, slot, key = action.get("avatarId"), action.get("location"), action.get("avatarName")
    if (
        type(tag) is not int
        or tag <= 0
        or type(slot) is not int
        or slot < 0
        or not isinstance(key, str)
        or not re.fullmatch(r"TGS_Chat\d{2}_\d{2}_Name\d{2}", key)
        or not (name := text.get(key))
    ):
        return None
    lines = []
    for section, group in enumerate(parts):
        for node, call in enumerate(group):
            if not section and not node:
                continue
            kind = _type(call)
            if kind in ("MainCityChatTransitionNode", "MainCityChatLookIKNode"):
                continue
            if (
                kind != "MainCityChatPlayStoryNode"
                or call.get("avatarName")
                or type(actor := call.get("avatarId")) is not int
                or actor != tag
                or type(location := call.get("npcLocation")) is not int
                or location != slot
                or not (source := call.get("dialogueKey"))
                or not LINE.fullmatch(source)
                or not key.startswith(source.rpartition("_")[0] + "_")
            ):
                return None
            lines.append([section, node, source])
    if lines and key.startswith(lines[0][2] + "_Name"):
        return dict(actor=tag, slot=slot, entry=[0, 0], key=key, name=name, lines=lines)
    return None


def rescue_actor(parts, text):
    if text is not None:
        try:
            return _local_speaker(parts, text)
        except (ValueError, AttributeError, TypeError, IndexError, KeyError):
            return None
    return None


def rescue_cast(parts, text):
    """The street scenes can seat two actors, including a named off-screen speaker."""
    if not text or _type(parts[0][0]) != "MainCityChatActionPlayNode":
        return []
    cast = {}
    for entry in sequence(parts[0][0].get("actionList")):
        slot, actor, key = entry.get("location"), entry.get("avatarId"), entry.get("avatarName")
        if (
            _type(entry) != "MainCityChatNPCEnterAction"
            or type(slot) is not int or slot < 0 or slot in cast
            or type(actor) is not int or actor < 0
            or not isinstance(key, str) or actor and not key
        ):
            return []
        cast[slot] = dict(slot=slot, actor=actor, key=key, name=text.get(key) if key else "", lines=[])
    if not cast or 0 not in cast or not cast[0]["actor"] or len({v["actor"] for v in cast.values()}) != len(cast):
        return []
    shepherd = len(cast) == 1 and cast[0]["actor"] == 2163 and cast[0]["key"] == SHEPHERD_NAME
    for s, section in enumerate(parts):
        for n, call in enumerate(section):
            kind = _type(call)
            if (s, n) == (0, 0) or kind in ("MainCityChatTransitionNode", "MainCityChatLookIKNode"):
                continue
            slot = call.get("npcLocation")
            if shepherd:
                if type(slot) is not int or slot != 1 or call.get("avatarName") != "":
                    return []
                cast[0]["speech_slot"] = slot
                slot = 0
            if (
                kind != "MainCityChatPlayStoryNode"
                or type(slot) is not int or slot not in cast
                or type(call.get("avatarId")) is not int or call.get("avatarId") != cast[slot]["actor"]
                or not (key := call.get("dialogueKey"))
                or not isinstance(alias := call.get("avatarName"), str)
                or not alias and not cast[slot]["name"]
            ):
                return []
            cast[slot]["lines"].append([s, n, key, alias])
    if shepherd and cast[0]["lines"] != [
        [*_POSITIONS[i], SHEPHERD_KEYS[i], ""] for i in (0, 1, 2, 5, 6)
    ]:
        return []
    return [cast[k] for k in sorted(cast)] if all(actor["lines"] for actor in cast.values()) else []


def rescue_line(item, key, link, *, city=False):
    """Validate the exact script, instruction kind, and key. No filename-only recovery."""
    path = rescue_path(item, city=city)
    match = LINE.fullmatch(key)
    if (
        not path
        or not match
        or link.get("assets") != [path]
        or link.get("sides") not in (["F", "M"], ["M", "F"])
        or link.get("copy_of")
        or link.get("explicit_gender")
        or link.get("paired_key")
        or not isinstance(link.get("occurrences"), list)
        or len(link["occurrences"]) != 1
        or not isinstance(link["occurrences"][0], dict)
    ):
        return False
    occ = link["occurrences"][0]
    if city and path == SHEPHERD_ASSET:
        if item.get("id") != "perform:3019002" or key not in SHEPHERD_KEYS:
            return False
        i = SHEPHERD_KEYS.index(key)
        if ((occ.get("section"), occ.get("node")) != _POSITIONS[i]
                or link.get("is_option") is not (i in (3, 4))
                or occ.get("actor_id") != (None if i in (3, 4) else 2163)
                or occ.get("avatar") or link.get("avatars")):
            return False
    elif match[1] != _PATH.fullmatch(path)[1]:
        return False
    if link.get("is_option"):
        expected = ("MainCityChatTransitionDisplayItem", "MainCityChatTransitionNode", "textKey", True)
    else:
        expected = ("MainCityChatPlayStoryNode", "MainCityChatPlayStoryNode", "dialogueKey", False)
        if type(occ.get("actor_id")) is not int or occ["actor_id"] < 0 or occ.get("hide_name") is not False:
            return False
        if occ["actor_id"] == 0 and not (city and occ.get("avatar") and link.get("avatars") == [occ["avatar"]]):
            return False
    return (
        occ.get("asset") == path
        and occ.get("is_narration") is False
        and tuple(occ.get(k) for k in ("node_type", "parent_node_type", "text_field", "is_option")) == expected
    )


def rescue_speaker(proof, key, link):
    if cast := proof.get("rescue_cast"):
        occ = link["occurrences"][0]
        if link.get("is_option") or link.get("avatars") or occ.get("avatar"):
            return None
        matches = [
            actor["name"] for actor in cast if actor["actor"] == occ["actor_id"] and actor["actor"] > 0
            and [occ["section"], occ["node"], key, ""] in actor["lines"]
        ]
        return matches[0] if len(matches) == 1 else None
    if link.get("is_option") or link.get("avatars") or not (actor := proof.get("rescue_actor")):
        return None
    occ = link["occurrences"][0]
    lines = [
        [s, n, k]
        for s, group in enumerate(proof["sections"])
        for n, node in enumerate(group)
        for k in node.get("say", ())
    ]
    if (
        lines
        and actor["entry"] == [0, 0]
        and proof["sections"][0][0] == {"say": []}
        and actor["actor"] == occ["actor_id"]
        and not occ.get("avatar")
        and type(actor["slot"]) is int
        and actor["slot"] >= 0
        and re.fullmatch(re.escape(lines[0][2]) + r"_Name\d{2}", actor["key"])
        and actor["lines"] == lines
        and [occ["section"], occ["node"], key] in lines
        and isinstance(actor["name"], str)
        and actor["name"].strip()
    ):
        return actor["name"]
    return None
