"""Read entrance actions only on the selected, executable dialogue route."""

from __future__ import annotations

from collections import defaultdict

from ..sources.gal_staging import backdrop_area, valid_actors
from .dialogue_graph import reverse_order


def entrances_at(item, proof, nodes, links):
    """Only label the immediate text. A jump can cross sections, never a shared join."""
    if "gal_staging" not in proof:
        return {}
    marks = proof["gal_staging"]
    if (
        item["kind"] != "GalGame"
        or not isinstance(marks, list)
        or not marks
        or not any(m.get("city_time") is True for m in marks)
    ):
        raise ValueError("invalid_gal_staging")
    active = set(reverse_order(links))
    incoming = defaultdict(set)
    for here in active:
        for child in links[here]:
            incoming[child].add(here)
    previous = (-1, -1)
    result = {}
    for mark in marks:
        at = mark["at"]
        if (
            not isinstance(at, list)
            or len(at) != 2
            or any(type(v) is not int or v < 0 for v in at)
            or tuple(at) <= previous
            or nodes.get(tuple(at)) != {"say": []}
            or type(mark.get("city_time")) is not bool
            or not backdrop_area(mark.get("background"))
            or not valid_actors(mark.get("actors"))
        ):
            raise ValueError("invalid_gal_entrance")
        previous = tuple(at)
        if previous not in active:
            continue
        cursor = previous
        while len(links[cursor]) == 1:
            cursor = links[cursor][0]
            if len(incoming[cursor]) != 1:
                break
            node = nodes[cursor]
            if "jump" in node:
                continue
            if len(node.get("say", ())) == 1 or node.get("options"):
                result[cursor] = mark
            break
    return result


def stage_text(mark, detail):
    """A background is an illustration, not the player's position."""
    area = backdrop_area(mark["background"])
    label = {
        "Street": "六分街",
        "Studio": "录像店",
        "FortuneSquare": "光映广场",
        "SkyScraper": "芭莱大厦",
        "OuterRing": "外环",
        "Port": "港口",
        "Garage": "车库",
    }.get(area)
    if not label and not detail:
        return ""
    text = "登场背景 · " + (label or area)
    if detail:
        at = "/".join(map(str, mark["at"]))
        actors = "、".join(str(v["id"]) for v in mark["actors"])
        clock = "，使用主城时间" if mark["city_time"] else ""
        text += f"　`{at}`　`{mark['background']}`　角色 `{actors}`{clock}"
    return text
