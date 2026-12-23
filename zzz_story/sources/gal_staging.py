"""Optional GalGame actor entrance records. Ignore fades and picture overlays."""

from __future__ import annotations

import re

from ..odin import OdinError
from ..perform_graph import sequence
from .city_positions import _type

_BACKDROP = re.compile(r"UI/Sprite/A1DynamicLoad/Galgame/FullScreen/UnPacker/([A-Za-z0-9_]+)/[A-Za-z0-9_-]+\.png")


def backdrop_area(key):
    if isinstance(key, str) and (match := _BACKDROP.fullmatch(key.replace("\\", "/"))):
        return match[1]
    return ""


def valid_actors(actors):
    if not isinstance(actors, list) or not actors or len(actors) > 3:
        return False
    slots = set()
    for a in actors:
        if (
            not isinstance(a, dict)
            or a.keys() != {"id", "slot"}
            or type(a["id"]) is not int
            or a["id"] <= 0
            or type(a["slot"]) is not int
            or a["slot"] not in range(3)
            or a["slot"] in slots
        ):
            return False
        slots.add(a["slot"])
    return True


def _entrance(node, address):
    if _type(node) != "GalActionPlayNode" or (node.get("sectionIdx"), node.get("subSectionIdx")) != address:
        return None
    actions = sequence(node.get("actionList"))
    if not actions or any(_type(a) != "GalGameNPCEnterAction" for a in actions):
        return None
    key = actions[0].get("backgroundKey")
    timed = actions[0].get("useMainCityTimeBackGround")
    if (
        not backdrop_area(key)
        or type(timed) is not bool
        or any(a.get("backgroundKey") != key or a.get("useMainCityTimeBackGround") is not timed for a in actions)
    ):
        return None
    actors = [dict(id=a.get("actorId"), slot=a.get("location")) for a in actions]
    if valid_actors(actors):
        return dict(at=list(address), background=key, city_time=timed, actors=actors)
    return None


def entrances(parts):
    """Keep other locations in the same script only when it uses city-time backgrounds."""
    marks = []
    for i, group in enumerate(parts):
        for j, node in enumerate(group):
            try:
                mark = _entrance(node, (i, j))
            except (OdinError, AttributeError, TypeError, IndexError):
                continue
            if mark:
                marks.append(mark)
    return marks if any(m["city_time"] for m in marks) else []
