"""Cross-check departures with adjacent objectives and separate arrival scripts.

No links here are calls. A disabled transform label can suggest which of
two departures a menu belongs to. The second conversation must stand on
independent scene evidence even if that label is removed.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict

from ..sources.city_npcs import scene_prefix
from ..sources.city_travel import exit_area, travel_sources
from .city_cast import _speaker
from .city_focus import _departure
from .older_catalog import city_chapter
from .outcomes import choices_for_nodes


def _adjacent(steps, key):
    a = steps[key]
    edge = a.get("city_path", {}).get("next", ())
    if not a.get("parent") or len(edge) != 1 or edge[0] not in steps:
        return None
    b = steps[edge[0]]
    if (
        b["parent"] == a["parent"]
        and b["chain"] == a["chain"]
        and b["offset"] == a["offset"] + 1
        and b.get("city_path", {}).get("previous") == [key]
        and a.get("resource_groups") == b.get("resource_groups")
    ):
        return edge[0]
    return None


def _family(index, k, npcs, profiles):
    tags = index.steps[k].get("city_targets", ())
    if len(tags) != 2 or not set(tags) <= npcs.keys():
        return None
    roles = {}
    zones = set()
    for tag in tags:
        obj = index.legacy[f"object:{tag}"]
        if obj["owners"] != [k]:
            return None
        zones.add(scene_prefix(obj["position"], tag))
        npc = npcs[tag]
        for side, sibling in profiles.items():
            if (npc.get("avatar"), npc.get("avatar_key"), npc["name"]) == (
                sibling["id"],
                sibling["key"],
                sibling["name"],
            ):
                roles[side] = tag
    if set(roles) == {"M", "F"} and len(zones) == 1 and "" not in zones:
        return zones.pop(), roles
    return None


def _confirmation(proof):
    """Both the menu and the confirmation can defer. Only success sets the exit."""
    marks = proof.get("city_marks", ())
    if len(marks) != 1 or marks[0][2] != "exit":
        return None
    done, pos, _, transition = marks[0]
    parts = proof["sections"]
    if pos != 1 or parts[done] != [{"set": {"EnterMainQuest": 1}}, {"say": []}]:
        return None
    sets = [(i, j, n["set"]) for i, g in enumerate(parts) for j, n in enumerate(g) if "set" in n]
    declined = [i for i, j, v in sets if j == 0 and v == {"EnterMainQuest": 0}]
    if len(sets) != 2 or len(declined) != 1 or len(parts[declined[0]]) != 1:
        return None
    hold = [declined[0], 0]
    for side in ("M", "F"):
        yes = choices_for_nodes(proof, side, [[done, pos]])
        if not yes or len(yes) != 1 or len(yes[0]) != 2:
            return None
        (menu, branch), (ask, option) = yes[0]
        no = (((menu, 0), (ask, 1)), ((menu, 1),))
        if (
            branch != 0
            or option != 0
            or choices_for_nodes(proof, side, [hold]) != no
            or choices_for_nodes(proof, side, [[done, pos]], avoid=True) != no
            or parts[ask[0]][ask[1]] != {"confirm": [[done, 0], hold]}
        ):
            return None
        options = parts[menu[0]][menu[1]].get("options", [])
        if (
            len(options) != 2
            or options[0][0] == options[1][0]
            or [addr for _, addr in options] != [list(ask), hold]
        ):
            return None
        if side == "M":
            first = yes
        elif yes != first:
            return None
    return dict(
        transition=transition,
        menu=list(menu),
        confirm=list(ask),
        options=[k for k, _ in options],
        exit=[done, pos],
        proceed=[done, 0],
        defer=hold,
    )


def _talk(item, proof, profiles, rows):
    if not (choice := _confirmation(proof)):
        return None
    first = proof["sections"][0]
    if len(first) != 1 or "gender" not in first[0]:
        return None
    opening = {}
    for side, family in profiles.items():
        section, pos = first[0]["gender"][side]
        if section <= 0 or pos != 0 or proof["sections"][section][0] != {"say": []}:
            return None
        role = _speaker(item, rows, side, 1, section=section)
        if not role or (role["name"], role["speaker"], role["name_key"]) != (
            family["name"],
            family["id"],
            family["key"],
        ):
            return None
        opening[side] = dict(at=[section, 1], **role)
    if opening["F"]["source_key"] == opening["M"]["source_key"]:
        return None
    return dict(media=item["id"], choice=choice, opening=opening)


def _arrival(proof, area):
    marks = proof.get("city_marks", ())
    if not marks or marks[0][:3] != [0, 0, "position"]:
        return None
    pos = marks[0][3]
    if re.fullmatch(re.escape(area) + r"_PlayerPos_B[0-9]+_InDialog_[0-9]+", pos):
        return pos
    return None


def _together(item, proof, rows, visible, origin, npcs, area, tag, step, commission):
    """The group at the destination and an explicit commission ID prove the context."""
    if tag not in npcs or not commission or len(commission) != 1:
        return None
    marks = proof["city_marks"]
    if len(marks) != 3 or any(m[:3] != [0, 0, "show"] for m in marks[1:]):
        return None
    guests = [v for _, _, _, v in marks[1:]]
    if (
        len(set(guests)) != 2
        or set(guests) & {tag, *origin.values()}
        or any(t not in visible or scene_prefix(visible[t]["position"], t) != area for t in guests)
    ):
        return None
    ids = {visible[t]["npc"]: t for t in guests}
    if len(ids) != 2 or ids.keys() != {npcs[t]["npc"] for t in origin.values()}:
        return None
    opening = proof["sections"][0]
    first = next((j for j, node in enumerate(opening) if node != {"say": []}), None)
    if not first:
        return None
    role = _speaker(item, rows, "M", first)
    npc = npcs[tag]
    if (
        not role
        or role != _speaker(item, rows, "F", first)
        or (role["name"], role["speaker"], role["name_key"])
        != (npc["name"], npc.get("avatar"), npc.get("avatar_key"))
    ):
        return None
    departure = _departure(step, proof)
    if (
        not departure
        or commission[0]["step"] != step["id"]
        or commission[0]["mission"] != departure["mission"]
        or any("gender" in node for g in proof["sections"] for node in g)
    ):
        return None
    return dict(
        action="accompanied_npc",
        value=tag,
        role=role,
        npc=npc,
        departure=departure,
        conditional=[],
        companions={s: dict(origin=t, shown=ids[npcs[t]["npc"]], npc=npcs[t]["npc"]) for s, t in origin.items()},
        nodes={s: [[0, 0], [0, first]] for s in ("M", "F")},
    )


def travel_links(index, rows, profiles, npcs, commissions, links, items, scope):
    """Return two independent projections. Do not require an exit label to match the NPC."""
    labels, visible = travel_sources(index)
    if not profiles or not rows or not (labels or visible):
        return {}, {}
    exits = defaultdict(list)
    arrivals = defaultdict(list)
    for item in items:
        if item["assets"]["M"] != item["assets"]["F"]:
            continue
        proof = item["dialogue"][item["assets"]["M"]]
        marks = proof.get("city_marks", ())
        if not marks:
            continue
        if len(marks) == 1 and marks[0][2] == "exit" and marks[0][3] in labels:
            if talk := _talk(item, proof, profiles, rows):
                hint = labels[talk["choice"]["transition"]]
                exits[exit_area(hint["label"])].append(dict(**talk, transition=hint))
        if marks[0][:3] == [0, 0, "position"]:
            area = marks[0][3].partition("_PlayerPos_")[0]
            if area.startswith("Main_" + city_chapter(item) + "_") and (pos := _arrival(proof, area)):
                arrivals[area].append((item, proof, pos))
    matches = []
    for key in index.steps:
        family = _family(index, key, npcs, profiles)
        if not family or not (after := _adjacent(index.steps, key)):
            continue
        source, roles = family
        step = index.steps[after]
        targets = step.get("city_targets", ())
        if len(targets) != 1:
            continue
        tag = targets[0]
        obj = index.legacy.get(f"object:{tag}")
        if not obj or obj["owners"] != [after]:
            continue
        area = scene_prefix(obj["position"], tag)
        if not area or area == source or source.split("_")[:2] != area.split("_")[:2]:
            continue
        for item, proof, pos in arrivals.get(area, ()):
            token = item["id"]
            if not {key, after} <= scope(city_chapter(item)):
                continue
            mark = None
            if links.get(after):
                if not any(
                    c["media"] == token
                    and any(
                        a["action"] == "hide"
                        and a["value"] == tag
                        and not a["conditional"]
                        and all([0, 0] in a["nodes"][s] for s in ("M", "F"))
                        for a in c["actions"]
                    )
                    for c in links[after]
                ):
                    continue
            else:
                mark = _together(item, proof, rows, visible, roles, npcs, area, tag, step, commissions.get(key))
                if not mark:
                    continue
                mark.update(position=obj["position"], previous=key, player=pos)
            matches.append((key, after, roles, tag, area, token, pos, mark))
    destinations = Counter(m[1] for m in matches)
    scripts = Counter(m[5] for m in matches)
    areas = Counter(m[4] for m in matches)
    paired = {}
    clues = {}
    for key, after, roles, tag, area, token, pos, mark in matches:
        if destinations[after] != 1 or scripts[token] != 1:
            continue
        if mark:
            clues[after] = [dict(media=token, actions=[mark])]
        if (
            areas[area] != 1
            or len(exits[area]) != 1
            or city_chapter(index.media[exits[area][0]["media"]]) != city_chapter(index.media[token])
        ):
            continue
        paired[key] = dict(
            **exits[area][0],
            targets=roles,
            following=after,
            target=tag,
            encounter=token,
            player=pos,
            context_only=True,
        )
    return paired, clues
