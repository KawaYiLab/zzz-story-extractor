"""Compare historical first-season quest settings without adding playback edges."""

from __future__ import annotations

import json
import re
from pathlib import Path

from zzz_story.sources.reviewed import digest

DATA = Path(__file__).with_name("branch_data")
SOURCE = "https://github.com/malu-no996/ZenlessData"
BASELINE = "2.5"
CURRENT = "3.4.0"


def condition_ids(expression):
    if not expression:
        return []
    if not re.fullmatch(r"[0-9]+(?:[&|][0-9]+)*", expression):
        raise ValueError(f"未识别的历史条件表达式 {expression!r}")
    return list(map(int, re.split("[&|]", expression)))


def signature(keys, steps, quests):
    """The current projected columns must exactly match the last reviewed table."""
    facts = []
    for key in sorted(keys):
        q, s = quests[key], steps[key]
        path = s["city_path"]
        if any(sorted(path[d]) != sorted(q[d]) for d in ("previous", "next")):
            raise ValueError(f"任务索引与主城前后关系不一致 step={key}")
        facts.append([
            key, q["name_key"], q["kind"], q["description_key"], q["target_key"],
            path["label_key"], s["parent"], s.get("city_targets", []),
            sorted(path["previous"]), sorted(path["next"]),
            s["activation"]["expression"], s["completion"]["expression"],
            " ".join(q["target"].split()),
        ])
    return digest(facts)


def load_history():
    refs = json.loads((DATA / "versions.json").read_bytes())
    data = json.loads((DATA / "history.json").read_bytes())
    if data["sources"] != digest(refs) or list(data["quest_equivalence"]) != list(refs):
        raise ValueError("历史来源与已核验的任务对照不一致")
    snapshots, rules = {}, {}
    for key, (kind, args, value, mode) in data["conditions"].items():
        rules[int(key)] = dict(id=int(key), kind=kind, arguments=args, value=value, mode=mode)
    current = {k: {} for k in (
        "tasks", "guides", "messages", "titles", "actors", "transitions", "graphs", "modes", "scenes", "descriptions",
        "poses", "interactions", "openings", "objectives", "journey_titles", "related", "catalog",
        "periods", "threads", "visit_chats",
    )}
    for version, sections in data["changes"].items():
        for section, diff in sections.items():
            for key, value in diff.items():
                identifier = key if section == "journey_titles" else int(key)
                if value is None:
                    del current[section][identifier]
                else:
                    current[section][identifier] = value
        snapshots[version] = {k: dict(v) for k, v in current.items()}
    return refs, data, snapshots, rules


def _links(tasks, outside):
    pairs = set()
    for key in tasks.keys() & outside:
        previous, following = tasks[key][:2]
        for a, b in [*((p, key) for p in previous), *((key, n) for n in following)]:
            if b not in tasks[a][1] or a not in tasks[b][0] or a == b:
                raise ValueError(f"历史任务前后关系不一致 {a} → {b}")
            pairs.add((a, b))
    return pairs


def differences(snapshots, outside):
    """Report endpoints even for edges crossing the selected reading boundary."""
    previous, earlier, old_links = None, {}, set()
    for version, state in snapshots.items():
        rows = state["tasks"]
        links = _links(rows, outside)
        if previous:
            shared = sorted(outside.intersection(earlier, rows))
            fields = ("previous", "next", "activation", "completion", "missions", "mentioned")
            changes = {
                name: [k for k in shared if earlier[k][i] != rows[k][i]]
                for i, name in enumerate(fields)
            }
            yield {
                "from": previous, "to": version,
                "appeared": sorted((rows.keys() - earlier.keys()) & outside),
                "absent": sorted((earlier.keys() - rows.keys()) & outside),
                "added": sorted(links - old_links), "removed": sorted(old_links - links),
                "changed": changes,
                "completion_to_1": [k for k in changes["completion"] if rows[k][3] == "30070001"],
                "shared": len(shared),
            }
        previous, earlier, old_links = version, rows, links


def linear_paths(rows, keys, steps):
    """Retain 1:1 connections of one parent only. Do not enter a fork, join or cycle by guessing."""
    available = keys.intersection(rows)
    edges = {}
    for key in available:
        following = rows[key][1]
        if len(following) != 1 or (other := following[0]) not in available:
            continue
        parent = steps[key]["parent"]
        if parent and parent == steps[other]["parent"] and rows[other][0] == [key]:
            edges[key] = other
    remaining = available.copy()
    for start in sorted(available - set(edges.values())):
        path = [start]
        while path[-1] in edges:
            path.append(edges[path[-1]])
        remaining.difference_update(path)
        yield path
    if remaining:
        raise ValueError(f"历史任务链成环 {sorted(remaining)}")


def _predecessors(rows, key, steps):
    # Include a chapter-route neighbor if the same parent and the two tables
    # agree. Never read across a branch or join to explain a UI check.
    path = [key]
    while len(rows[path[-1]][0]) == 1:
        previous = rows[path[-1]][0][0]
        if (previous in path or previous not in rows or rows[previous][1] != [path[-1]]
                or not steps[key]["parent"] or steps[key]["parent"] != steps[previous]["parent"]):
            break
        path.append(previous)
    return path


def _check(key, rows, steps, rule, state, rules):
    if rule["kind"] == 3080:
        group = int(rule["arguments"].removeprefix("GroupID:"))
        gate, page = state["guides"][group]
        link = dict(source="NewbieGroup", group=group, page=page)
    elif rule["kind"] == 3061:
        match = re.fullmatch(r"LetterGroupID:(\d+)\|Status:(\d+)", rule["arguments"])
        if not match:
            raise ValueError("历史私信条件格式变化")
        group, status = map(int, match.groups())
        gate, contact, _, _ = state["messages"][group]
        link = dict(source="MessageGroupConfig", group=group, contact=contact, status=status)
    else:
        return None
    link.update(condition=rule["id"], gate=gate, trigger_verified=False)
    ids = condition_ids(gate)
    if len(ids) == 1:
        term = rules[ids[0]]
        path = _predecessors(rows, key, steps)
        for pos, start in enumerate(path[1:], 1):
            if term["kind"] == 3014 and term["arguments"] == f"ID:{start}|State:3":
                link.update(relation="reads_state_3", path=path[pos::-1])
                break
            if rows[start][3] == gate:
                link.update(relation="same_completion", path=path[pos::-1])
                break
    return link


def _variant(key, state, steps, rules):
    rows = state["tasks"]
    before, after, activation, completion, missions, mentioned = rows[key]
    result = dict(previous=before, next=after, activation=activation, completion=completion,
                  missions=missions, mentioned=mentioned)
    if key in state["titles"]:
        result["target_override"] = state["titles"][key]
    for number in condition_ids(activation):
        if number not in rules:
            raise ValueError(f"缺少开启条件 {number}")
    for number in condition_ids(completion):
        if check := _check(key, rows, steps, rules[number], state, rules):
            result.setdefault("checks", []).append(check)
    for group, (expr, contact, values, other) in state["messages"].items():
        if key in values:
            # The companion list is not a trigger expression or a state writer.
            result.setdefault("message_references", []).append(dict(
                group=group, contact=contact, gate=expr, values=values, companion=other, trigger_verified=False,
            ))
    return result


def _history(key, snapshots, steps, rules):
    changes = []
    for version, state in snapshots.items():
        if key not in state["tasks"]:
            if changes:
                raise ValueError(f"历史对照中的任务在后续版本缺失 step={key} version={version}")
            continue
        facts = _variant(key, state, steps, rules)
        if changes and changes[-1]["configuration"] == facts:
            changes[-1]["versions"].append(version)
        else:
            changes.append(dict(versions=[version], configuration=facts))
    return changes


def _summary(row, change):
    key = row["step"]
    variants = row["variants"]
    links = {side: f"season-history-{side}.md#history-{key}" for side in ("F", "M")}
    return dict(
        first_sample=variants[0]["versions"][0], anchor=f"history-{key}", links=links,
        trigger_verified=False, variants=len(variants),
        previous_removed_in_2_5=[a for a, b in change["removed"] if b == key],
        next_removed_in_2_5=[b for a, b in change["removed"] if a == key],
        completion_to_1_in_2_5=key in change["completion_to_1"],
        check_paths=sorted({tuple(check["path"]) for v in variants
                            for check in v["configuration"].get("checks", ()) if "path" in check}),
    )


def history_records(version, index, quests, branches, tasks, *, routes=None, chapters=None,
                    locations=None, messages=None, chats=None, rescue=None):
    """Reconcile the exact branch set. Unreviewed versions get no historical hints."""
    if version != CURRENT or not branches:
        return []
    refs, data, snapshots, rules = load_history()
    outside = {row["step"]: row for group in branches for row in group["tasks"]}
    boundary = set(data["boundary"])
    keys = set(snapshots[BASELINE]["tasks"])
    if keys - boundary != set(outside) or not keys.issubset(tasks):
        return []
    if signature(keys, index.steps, quests) != data["signature"]:
        raise ValueError("当前任务关系或目标与历史对照基线不符，需要重新核对")
    changes = list(differences(snapshots, set(outside)))
    latest = changes[-1]
    records = [{
        "record_type": "sources", "current": version, "aligned": BASELINE, "repository": SOURCE,
        "signature": data["signature"], "snapshots": refs, "boundary": sorted(boundary),
        "quest_equivalence": data["quest_equivalence"], "conditions": list(rules.values()),
        "counts": {v: len(set(s["tasks"]) & set(outside)) for v, s in snapshots.items()},
        "changes": changes,
    }]
    paths = {}
    for v, snapshot in snapshots.items():
        for path in linear_paths(snapshot["tasks"], set(outside), index.steps):
            if len(path) > 1:
                paths.setdefault(tuple(path), []).append(v)
    for path, versions in paths.items():
        records.append(dict(record_type="path", steps=list(path), parent=index.steps[path[0]]["parent"],
                            versions=versions, chapter=tasks[path[0]]["chapter"]))
    for key in sorted(keys):
        record = dict(
            record_type="task", step=key, chapter=tasks[key]["chapter"], parent=index.steps[key]["parent"],
            target_key=quests[key]["target_key"], target=quests[key]["target"], boundary=key in boundary,
            variants=_history(key, snapshots, index.steps, rules),
        )
        if key in outside:
            outside[key]["history"] = _summary(record, latest)
        records.append(record)
    for row in records:
        row.update(scope="historical_configuration", trigger_verified=False)
    if routes is not None:
        from scripts.branch_playback import attach_history_playback

        attach_history_playback(records, index, quests, outside, snapshots, rules, data, routes, chapters,
                                locations=locations, messages=messages, rescue=rescue)
        if chats:
            from scripts.branch_contact_history import compare_visit

            row = next(r for r in records if r.get("step") == 4025207 and r["record_type"] == "task")
            compare_visit(chats, snapshots, row["playback"]["visit"], quests)
        for read in records[0]["parent_reads"]:
            read["chapter"] = "Tape20001" if read["reader"] == 4030103 else tasks[read["reader"]]["chapter"]
    return records
