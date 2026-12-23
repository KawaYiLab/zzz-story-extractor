"""Trace each use of a branch step in historical QuestConfig conditions.

The reader can survive with a different gate, an empty field or no row.
Keep those cases separate. In a mixed expression, preserve repeats and
operators without guessing which terms a player must satisfy.
"""

from __future__ import annotations

import re
from collections import defaultdict

from scripts.branch_history import condition_ids
from zzz_story.playback.city_route import require

_STATE = re.compile(r"ID:([1-9]\d*)\|State:(\d+)")
_FIELDS = ("activation", "completion")
# A versioned assignment to these state fields doesn't by itself show a
# transition. 3010 and 3540 do not inherit the semantics of 3014.
_KINDS = (3014, 3010, 3540)


def _references(expression, rules, keys):
    hits = []
    for offset, number in enumerate(condition_ids(expression)):
        if number not in rules:
            continue
        kind, arguments, value, mode = rules[number]
        if kind not in _KINDS or not (match := _STATE.fullmatch(arguments)):
            continue
        step, state = map(int, match.groups())
        if step in keys:
            require(value == 1 and mode == 2, "任务状态引用含未核实的条件参数")
            hits.append([offset, number, kind, step, state])
    return hits


def collect_readers(quests, rules, outside, *, unresolved=None):
    """Scan before restricting to MainCityQuest so independent and removed
    tasks are visible, including tasks that now read a different objective.
    """
    records = {}
    for key, q in quests.items():
        for side, expr in zip(_FIELDS, q[6:], strict=True):
            if not expr:
                continue
            if unresolved is not None:
                for number in condition_ids(expr):
                    if number not in rules:
                        unresolved.append(dict(reader=key, field=side, condition=number))
            hits = _references(expr, rules, outside)
            if not hits:
                continue
            numbers = condition_ids(expr)
            require(all(n in rules for n in numbers), f"历史条件中有缺失的组合项 {key}")
            records[key, side] = dict(expression=expr, references=hits, gates={n: rules[n] for n in numbers})
    return records


def reader_variants(samples):
    """Reduce by (quest, field), never grouping nonconsecutive releases."""
    rows = sorted(set().union(*(records.keys() for _, records, _ in samples.values())))
    result = []
    for key, side in rows:
        variants = []
        for version, (expressions, reads, rules) in samples.items():
            # Keep the exact replacement expression even when it no longer
            # reads any branch step. None means the record itself is absent.
            raw = expressions[key][_FIELDS.index(side)] if key in expressions else None
            item = reads.get((key, side))
            if item is None:
                item = dict(expression=raw, references=[], gates={n: rules[n] for n in condition_ids(raw)})
            if variants and variants[-1]["data"] == item:
                variants[-1]["versions"].append(version)
            else:
                variants.append(dict(versions=[version], data=item))
        result.append(dict(reader=key, field=side, variants=variants))
    return result


def matches_terms(rule, expression, gates):
    """The current index retains kind and arguments, not the value/mode columns."""
    if rule["expression"] != expression:
        return False
    return [(t["id"], t["kind"], t["arguments"]) for t in rule["terms"]] == [
        (n, *gates[n][:2]) for n in condition_ids(expression)
    ]


def _matches(current, raw, gates, condition, step, kind, value, offset):
    """A historical baseline may differ from the current package. Require
    the entire expression and the position of the referenced operand.
    """
    for record in current:
        if (record["source"] != "step" or record["field"] != raw["field"]
                or record["reader"] != raw["reader"] or record["id"] != condition
                or record["kind"] != kind or record["state"] != value or record["step"] != step):
            continue
        rule = record["rule"]
        if not matches_terms(rule, raw["expression"], gates) or record.get("ordinal", offset) != offset:
            continue
        term = rule["terms"][offset]
        if (term["id"] == condition and term["kind"] == kind
                and term["arguments"] == f"ID:{step}|State:{value}"):
            return True
    return False


def _replacement(subject, following):
    data = following["data"]
    expr = data["expression"]
    if expr is None:
        status = "row_absent"
    elif not expr:
        status = "field_empty"
    elif any(r[3] == subject for r in data["references"]):
        status = "retained"
    else:
        status = "replaced"
    return dict(version=following["versions"][0], expression=expr, status=status)


def attach_readers(source, tasks, outside, data):
    versions = list(source["snapshots"])
    seen = set()
    statistics = defaultdict(set)
    summary = defaultdict(int)
    source["reader_history"] = data["reader_history"]
    source["unresolved_conditions"] = data["unresolved_conditions"]
    for item in source["reader_history"]:
        reader, field = item["reader"], item["field"]
        require(field in _FIELDS and (reader, field) not in seen, "历史任务读取位置重复")
        seen.add((reader, field))
        variants = item["variants"]
        require(all(block["versions"] for block in variants)
                and [v for block in variants for v in block["versions"]] == versions, "历史任务读取版本不连续")
        for pos, block in enumerate(variants):
            cfg = block["data"]
            expr = cfg["expression"]
            gates = {int(k): v for k, v in cfg["gates"].items()}
            require(set(condition_ids(expr)) == set(gates) and _references(expr, gates, outside) == cfg["references"],
                    "无法复现历史任务读取的完整条件")
            if not cfg["references"]:
                continue
            raw = dict(reader=reader, field=field, expression=expr, mixed="&" in expr and "|" in expr)
            for offset, number, kind, key, state in cfg["references"]:
                matching = _matches(outside[key]["state_readers"], raw, gates, number, key, kind, state, offset)
                record = dict(
                    **raw, versions=block["versions"], ordinal=offset, condition=number, kind=kind,
                    state=state, same_current_read=matching, trigger_verified=False,
                )
                if pos + 1 < len(variants):
                    record["next_sample"] = _replacement(key, variants[pos + 1])
                tasks[key]["playback"].setdefault("quest_consumers", []).append(record)
                statistics["steps"].add(key)
                statistics["reader_fields"].add((reader, field))
                for v in block["versions"]:
                    statistics[v].add(key)
                    summary[v] += 1
    last = versions[-1]
    matched = set()
    for key in outside:
        for r in tasks[key]["playback"].get("quest_consumers", ()):
            if last in r["versions"] and r["same_current_read"]:
                matched.add((key, r["reader"], r["field"], r["condition"], r["ordinal"]))
    current = []
    for key in sorted(outside):
        for r in outside[key]["state_readers"]:
            if r["source"] != "step":
                continue
            offset = r.get("ordinal")
            if offset is None:
                offset, = [i for i, term in enumerate(r["rule"]["terms"]) if term["id"] == r["id"]]
            item = (key, r["reader"], r["field"], r["id"], offset)
            if item not in matched:
                current.append(dict(step=key, reader=r["reader"], field=r["field"], condition=r["id"],
                                    ordinal=offset, expression=r["rule"]["expression"]))
    source["reader_coverage"] = dict(
        steps=len(statistics["steps"]), fields=len(statistics["reader_fields"]),
        latest=last, matching_current=len(matched), current_without_match=current,
        samples={v: dict(steps=len(statistics[v]), occurrences=summary[v]) for v in versions},
    )
