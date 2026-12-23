"""Identify an OVA objective by its actual targets. Never infer a caller from staging."""

from __future__ import annotations

import re
from collections import Counter, defaultdict

from ..sources.legacy_tables import _table
from .dialogue_graph import control_graph, reverse_order
from .special_routes import project_special
from .special_scope import folder_for, tape_folders

_OPS = {"look", "hide", "show"}


def _owners(index):
    owners = defaultdict(set)
    for key, step in index.steps.items():
        for tag in step.get("city_targets", ()):
            owners[tag].add(key)
    return owners


def _position(position, folder, step, tag):
    number = re.match(r"Special[0-9]+", folder)[0]
    return bool(
        re.fullmatch(
            rf"[A-Za-z0-9_]+_NPCPos_(?:{number}_{step}_[1-9][0-9]*|Main_{number}_{tag})",
            position,
        )
    )


def _spoken(item, rows, name_key):
    result = {}
    for side, path in item["assets"].items():
        proof = item["dialogue"][path]
        nodes, links = control_graph(proof["sections"], side)
        spoken = set()
        for line in item["lines"]:
            row = rows[line]
            for o in (row.get("perform") or {}).get("occurrences", ()):
                addr = o["section"], o["node"]
                if (
                    o["asset"] == path
                    and o.get("avatar") == name_key
                    and not o.get("hide_name")
                    and o["node_type"] == "MainCityChatPlayStoryNode"
                    and o["text_field"] == "dialogueKey"
                    and not o["is_option"]
                    and not o["is_narration"]
                    and row["source_key"] in nodes.get(addr, {}).get("say", ())
                ):
                    spoken.add(addr)
        # The target must speak on both routes, including every choice.
        always = {}
        for addr in reverse_order(links):
            always[addr] = addr in spoken or bool(links[addr]) and all(always[c] for c in links[addr])
        if not always[0, 0]:
            return {}
        result[side] = [list(addr) for addr in sorted(spoken.intersection(always))]
    return result


def _staging(item, objects):
    # Use only actions on all paths. A conditional cut cannot identify the task.
    groups = defaultdict(dict)
    for side, path in item["assets"].items():
        proof = item.get("dialogue", {}).get(path, {})
        marks = proof.get("special_marks", ())
        if not marks:
            continue
        nodes, links = control_graph(proof["sections"], side)
        by_node = defaultdict(set)
        for s, n, op, value in marks:
            addr = s, n
            if op == "position":
                tags = [
                    k for k, obj in objects.items() if obj["position"].replace("_NPCPos_", "_PlayerPos_") == value
                ]
                if len(tags) != 1:
                    raise ValueError("独家视界玩家站位不符")
                tag = tags[0]
            else:
                tag = value
            if (
                not all(type(k) is int and k >= 0 for k in (s, n, tag))
                or tag not in objects
                or op not in _OPS | {"position"}
                or "say" not in nodes.get(addr, {})
                or (op == "look" and nodes[addr]["say"])
                or (op, tag) in by_node[addr]
            ):
                raise ValueError("独家视界场景动作无效")
            by_node[addr].add((op, tag))
            groups[op, tag].setdefault(side, []).append([s, n])
        common = {}
        for addr in reverse_order(links):
            branches = [common[c] for c in links[addr]]
            common[addr] = by_node.get(addr, set()) | (set.intersection(*branches) if branches else set())
        if set(by_node) - common.keys() or any(not values <= common[0, 0] for values in by_node.values()):
            raise ValueError("独家视界动作未在所有分支出现")
    if any(set(v) != {"M", "F"} for v in groups.values()):
        raise ValueError("独家视界两视角场景动作不一致")
    return groups


def _actions(item, rows, objects):
    groups = _staging(item, objects)
    touched = {tag for op, tag in groups if op in _OPS}
    stem = item["assets"]["M"].rsplit("/", 1)[-1][:-6]
    for tag, obj in objects.items():
        if tag in touched:
            continue
        key = obj["name_key"]
        if not re.fullmatch(re.escape(stem) + r"_Name_?[0-9]+", key):
            raise ValueError("独家视界对象名称键与演出不符")
        if "random_menu" in item:
            groups["menu", tag] = {"M": [[0, 1]], "F": [[0, 1]]}
        elif spoken := _spoken(item, project_special(item, rows), key):
            if ("position", tag) not in groups:
                groups["actor", tag] = spoken
        else:
            raise ValueError("独家视界交谈对象缺少发言")
    return [
        {
            "action": "special_" + op,
            "value": tag,
            "position": objects[tag]["position"],
            "name_key": objects[tag]["name_key"],
            "display_name": objects[tag]["name"],
            "nodes": nodes,
            "conditional": [],
        }
        for (op, tag), nodes in groups.items()
    ]


def _contacts(item, rows, owners, folders, index):
    evidence = item["special_contact"]
    key = evidence["step"]
    folder = folder_for(item)
    step = index.steps[key]
    if (
        item["kind"] != "Chat"
        or folder not in folders
        or folders[folder]["id"] != item["special_tape"]
        or step.get("resource_groups") != folders[folder]["resource_groups"]
        or not step.get("parent")
        or not evidence["objects"]
    ):
        raise ValueError("独家视界任务资源组不符")
    objects = {}
    for obj in evidence["objects"]:
        tag = obj["tag"]
        if (
            type(tag) is not int
            or tag <= 0
            or tag in objects
            or owners.get(tag) != {key}
            or not _position(obj["position"], folder, key, tag)
            or not obj["name_key"]
            or not obj["name"].strip()
            or ("npc" in obj and (type(obj["npc"]) is not int or obj["name_key"] != f"NPCName_{obj['npc']}"))
        ):
            raise ValueError("独家视界任务对象或站位不唯一")
        objects[tag] = obj
    return key, {"media": item["id"], "actions": _actions(item, rows, objects)}


def special_links(index, rows):
    linked = [item for item in index.media.values() if "special_contact" in item]
    if any(
        "special_contact" not in m and any("special_marks" in s for s in m.get("dialogue", {}).values())
        for m in index.media.values()
    ):
        raise ValueError("独家视界场景动作缺少任务对象")
    if not linked:
        return
    tables = index.diagnostics.get("data", {}).get("tables", {})
    for name in ("MainCityQuest", "MainCityObject", "NPCSub"):
        source = tables.get(name, {})
        if (
            not source.get("cab")
            or not source.get("block")
            or not re.fullmatch("[a-f0-9]{64}", source.get("sha256", ""))
        ):
            raise ValueError("独家视界缺少主城对象配置")
    owners, folders = _owners(index), tape_folders(index)
    for item in linked:
        yield _contacts(item, rows, owners, folders, index)


def _candidates(index, data, text, folders, owners):
    objects = _table(data, "MainCityObject")
    npcs = _table(data, "NPCSub")
    quests = _table(data, "MainCityQuest")
    names = Counter(r.text(4) for r in objects.values())
    for tag, keys in owners.items():
        if len(keys) != 1 or tag not in objects:
            continue
        key = next(iter(keys))
        step = index.steps[key]
        if not step.get("parent") or key not in quests or list(quests[key].numbers(38)) != step["city_targets"]:
            continue
        obj = objects[tag]
        pos = obj.text(2)
        if "Special" not in pos:
            continue
        for folder, tape in folders.items():
            if step.get("resource_groups") != tape["resource_groups"] or not _position(pos, folder, key, tag):
                continue
            info = {"tag": tag, "position": pos}
            name = obj.text(4)
            if not name:
                npc = obj.number(1)
                if npc not in npcs or (name := npcs[npc].text(1)) != f"NPCName_{npc}":
                    continue
                info["npc"] = npc
            if label := text.get(name).strip():
                yield key, tape["id"], {**info, "name_key": name, "name": label}, names[name] == 1


def attach_special_contacts(index, data, text, scripts, rows, folders):
    owners = _owners(index)
    pool = list(_candidates(index, data, text, folders, owners))
    for item in index.media.values():
        if not item.get("special_tape") or item["kind"] != "Chat":
            continue
        stem = item["assets"]["M"].rsplit("/", 1)[-1][:-6]
        marks = {
            p: [a for a in scripts[p].get("city_marks", ()) if a[2] in _OPS | {"position"}]
            for p in item.get("dialogue", {})
        }
        targets = {a[3] for batch in marks.values() for a in batch if a[2] in _OPS and owners.get(a[3])}
        if any(len(owners[tag]) != 1 for tag in targets):
            continue
        hits = defaultdict(list)
        selected = defaultdict(list)
        for key, tid, obj, unique in pool:
            if tid != item["special_tape"]:
                continue
            tag = obj["tag"]
            speaker = re.fullmatch(re.escape(stem) + r"_Name_?[0-9]+", obj["name_key"])
            where = obj["position"].replace("_NPCPos_", "_PlayerPos_")
            address = any(a[2:] == ["position", where] for batch in marks.values() for a in batch)
            if tag in targets or (speaker and (unique or address)):
                hits[key].append(obj)
                for p, batch in marks.items():
                    selected[p].extend(a for a in batch if a[3] == tag or speaker and a[2:] == ["position", where])
        if len(hits) != 1 or (targets and targets != {obj["tag"] for obj in next(iter(hits.values()))}):
            continue
        key, objects = next(iter(hits.items()))
        # Keep the original node and action order, even for multiple characters at one address.
        probe = {**item, "special_contact": {"step": key, "objects": objects}}
        if marks:
            probe["dialogue"] = {
                p: {
                    **proof,
                    **({"special_marks": [a for a in marks[p] if a in selected[p]]} if selected[p] else {}),
                }
                for p, proof in item["dialogue"].items()
            }
        try:
            step, link = _contacts(probe, rows, owners, folders, index)
        except ValueError:
            continue
        item.update(probe)
        index.steps[step].setdefault("city_clues", []).append(link)
