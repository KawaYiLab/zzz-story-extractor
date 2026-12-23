"""Cross-check the object looked at before speech against the exact city task target."""

from __future__ import annotations

from collections import Counter

from ..sources.city_npcs import scene_prefix
from .city_cast import _speaker
from .dialogue_graph import control_graph, reverse_order
from .older_catalog import city_chapter


def unique_looks(items):
    """A reused tag may refer to more than one interaction, even on a single task."""
    counts = Counter()
    for item in items:
        tags = {
            tag
            for p in item.get("dialogue", {}).values()
            for _, _, op, tag in p.get("city_marks", ())
            if op == "look"
        }
        counts.update(tags)
    return {tag for tag, count in counts.items() if count == 1}


def _departure(step, proof):
    """A single two-way choice records intent. It does not call the commission."""
    rule = step.get("completion", {})
    links = step.get("legacy", ())
    if rule.get("logic") != "single" or len(rule["terms"]) != 1 or len(links) != 1:
        return None
    term, link = rule["terms"][0], links[0]
    mission = link.get("mission")
    if (
        not mission
        or link.get("other_steps")
        or link.get("condition") != term["id"]
        or term.get("kind") != 3014
        or term.get("state") != 3
        or term.get("quest") != mission
        or term.get("arguments") != f"ID:{mission}|State:3"
    ):
        return None
    name = "EnterHollowQuest"
    nodes, edges = control_graph(proof["sections"], "F")
    active = reverse_order(edges)
    choices = [addr for addr in active if "options" in nodes[addr]]
    if len(choices) != 1 or len(edges[choices[0]]) != 2:
        return None
    at = choices[0]
    if at[0] != 0 or any(a[0] < 0 or not nodes[a].keys() <= {"say", "options", "set", "jump"} for a in active):
        return None
    writes = {a: nodes[a]["set"] for a in active if "set" in nodes[a]}
    if len(writes) != 2 or set(edges[at]) != writes.keys() or any(v.keys() != {name} for v in writes.values()):
        return None
    values = [writes[addr][name] for addr in edges[at]]
    if sorted(values) != [0, 1]:
        return None
    # Reject an arm that can overwrite its answer through a jump into the other arm.
    for dest in edges[at]:
        todo = list(edges[dest])
        while todo:
            addr = todo.pop()
            if addr in writes:
                return None
            todo.extend(edges[addr])
    return dict(
        mission=mission,
        condition=term["id"],
        at=list(at),
        variable=name,
        options=[dict(key=k, at=addr, value=v) for (k, addr), v in zip(nodes[at]["options"], values, strict=True)],
    )


def _single(item, proof, target, npc, rows):
    block = proof["sections"][0]
    first = next((n for n, node in enumerate(block) if node != {"say": []}), None)
    if not first or not block[first].get("say") or [0, first - 1, "look", target] not in proof["city_marks"]:
        return None
    roles = [_speaker(item, rows, side, first, allow_zero=True) for side in ("M", "F")]
    role = roles[0]
    if not role or roles[1] != role or role["name"] != npc["name"]:
        return None
    if role["speaker"]:
        if role["speaker"] != npc.get("avatar") or role["name_key"] != npc.get("avatar_key"):
            return None
    else:
        # Object-specific display name, NPCSub and the local dialogue slot must all agree.
        actor = proof.get("city_actor")
        base = f"Main_Chat_{city_chapter(item)}_{item['id'].removeprefix('perform:')}_Name_"
        if (
            not npc.get("override")
            or "avatar" in npc
            or not actor
            or actor["object"] != 0
            or actor["slot"] != 0
            or not 0 < actor["look"] < first - 1
            or actor["speech"] != first
            or not role["name_key"].startswith(base)
            or any(actor[k] != role[k] for k in ("name_key", "source_key", "speaker"))
        ):
            return None
    return dict(
        action="focused_npc",
        value=target,
        role=role,
        npc=npc,
        nodes={side: [[0, first - 1], [0, first]] for side in ("M", "F")},
    )


def _family(item, proof, targets, npcs, profiles, rows):
    """Two looks, then an explicit protagonist split. Never use target order as gender."""
    block = proof["sections"][0]
    if (
        not profiles
        or len(block) != 3
        or block[:2] != [{"say": []}, {"say": []}]
        or "gender" not in block[2]
        or block[2]["gender"]["M"] == block[2]["gender"]["F"]
        or proof["city_marks"] != [[0, n, "look", tag] for n, tag in enumerate(targets)]
    ):
        return None
    tags, roles, nodes = {}, {}, {}
    for side, profile in profiles.items():
        section, pos = block[2]["gender"][side]
        if pos != 0 or section <= 0 or proof["sections"][section][0] != {"say": []}:
            return None
        role = _speaker(item, rows, side, 1, section=section)
        if not role or (role["speaker"], role["name_key"], role["name"]) != (
            profile["id"],
            profile["key"],
            profile["name"],
        ):
            return None
        selected = [
            t
            for t in targets
            if npcs[t].get("avatar") == role["speaker"]
            and npcs[t].get("avatar_key") == role["name_key"]
            and npcs[t]["name"] == role["name"]
        ]
        if len(selected) != 1:
            return None
        tag = selected[0]
        tags[side] = tag
        roles[side] = dict(**role, npc=npcs[tag])
        nodes[side] = [[0, targets.index(tag)], [0, 2], [section, 1]]
    if tags["M"] == tags["F"] or roles["M"]["source_key"] == roles["F"]["source_key"]:
        return None
    return dict(action="focused_family", value=tags, roles=roles, nodes=nodes)


def focused_cast(index, item, npcs, unique, profiles, rows):
    if not npcs or item["assets"]["M"] != item["assets"]["F"]:
        return None
    proof = item["dialogue"][item["assets"]["M"]]
    marks = proof.get("city_marks", ())
    targets = list(dict.fromkeys(v for _, _, op, v in marks if op == "look"))
    if len(targets) not in (1, 2) or not set(targets) <= unique & npcs.keys():
        return None
    objects = [index.legacy[f"object:{v}"] for v in targets]
    key = objects[0]["owners"][0]
    step = index.steps.get(key, {})
    if (
        not step.get("parent")
        or any(o["owners"] != [key] for o in objects)
        or sorted(targets) != sorted(step.get("city_targets", ()))
        or f"objective:{key}" in index.legacy
    ):
        return None
    prefix = scene_prefix(objects[0]["position"], targets[0])
    if not prefix.startswith(f"Main_{city_chapter(item)}_") or any(
        scene_prefix(obj["position"], tag) != prefix for tag, obj in zip(targets, objects, strict=True)
    ):
        return None
    if any(
        op not in ("position", "look", "exit") or op == "position" and not v.startswith(prefix + "_PlayerPos_")
        for _, _, op, v in marks
    ):
        return None
    if len(targets) == 1:
        mark = _single(item, proof, targets[0], npcs[targets[0]], rows)
        if mark and (departure := _departure(step, proof)):
            mark["departure"] = departure
    else:
        mark = _family(item, proof, targets, npcs, profiles, rows)
    if not mark:
        return None
    position = objects[0]["position"] if len(targets) == 1 else prefix
    return key, dict(**mark, position=position, conditional=[])
