"""Preserve optional season references omitted by the text-only FileCfg export.

The condition table's value comes from slot 5, not from digits in its key.
Message thread, tutorial group and Inter-Knot post IDs are distinct domains.
"""

from __future__ import annotations

import hashlib
import json
import re

from ..playback.relations import condition
from .legacy_tables import _table
from .playback_tables import Condition, GameplayTables
from .season_time import TIME_TABLES, check_time_events, time_events

GATES = {"NewbieGroup": 2, "MessageGroupConfig": 3, "InterknotConfig": 2}
_TABLES = {"MainCityQuest", "ConditionConfig", *GATES}
_DEFAULTS = {"MainCityDefaultObject", "MainCityObject", "NPCSub", "InteractData"}
_OPTIONAL = {"defaults": _DEFAULTS, "time_events": TIME_TABLES}
_EXPRESSION = re.compile(r"[1-9]\d{0,9}(?:[&|][1-9]\d{0,9})*")


def _members(index):
    season = index.diagnostics.get("season_one", {})
    if season.get("status") != "checked":
        return set()
    parents = set(season["entries"])
    return {k for k, step in index.steps.items() if step.get("parent") in parents}


def _digest(data, sources):
    raw = json.dumps([data, sources], ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode()).hexdigest()


def _rule(expr, tables):
    """Never guess precedence. Keep every occurrence in a mixed expression, including repeated IDs."""
    if not isinstance(expr, str) or not _EXPRESSION.fullmatch(expr):
        return None
    rule = condition(expr, tables)
    if rule["logic"] == "unknown":
        rule["logic"] = "mixed"
        rule["terms"] = [condition(k, tables)["terms"][0] for k in re.split("[&|]", expr)]
    if any("kind" not in term for term in rule["terms"]):
        return None
    return rule


def _defaults(tables, data, members, targets, text):
    """Default object conditions read progress. They do not assign a conversation to a task."""
    objects = _table(data, "MainCityObject")
    npcs, actions = _table(data, "NPCSub"), _table(data, "InteractData")
    for tag, row in _table(data, "MainCityDefaultObject").items():
        slots = {}
        for slot in (1, 2):
            if expr := row.text(slot):
                slots.setdefault(expr, []).append(slot)
        rules = [dict(slots=ids, rule=_rule(expr, tables)) for expr, ids in slots.items()]
        if not rules or not all(r["rule"] for r in rules) or tag not in objects:
            continue
        if tag not in targets and not any(
            t.get("quest") in members for r in rules for t in r["rule"]["terms"]
        ):
            continue
        obj = objects[tag]
        npc = npcs.get(obj.number(1))
        label = obj.text(4) or (npc.text(1) if npc else "")
        options = []
        ids = row.numbers(7)
        if len(ids) != len(set(ids)) or any(k not in actions for k in ids):
            continue
        for key in ids:
            name = actions[key].text(2)
            options.append(dict(id=key, key=name, name=text.get(name).strip()))
        if any(not a["key"] or not a["name"] for a in options):
            continue
        yield dict(tag=tag, name_key=label, name=text.get(label).strip(), checks=rules, actions=options)


def _projection(tables, data, members, text):
    refs = []
    targets = set()
    for key, row in _table(data, "MainCityQuest").items():
        if key not in members:
            continue
        targets.update(row.numbers(38))
        hint = row.text(19)
        mentioned = int(hint) if hint.isdecimal() and int(hint) > 0 else None
        listed = list(row.numbers(37))
        if mentioned or listed:
            refs.append(dict(step=key, mentioned=mentioned, listed=listed))
    gates = []
    for source, slot in GATES.items():
        for key, row in _table(data, source).items():
            rule = condition(row.text(slot), tables)
            if not any(t.get("quest") in members for t in rule["terms"]):
                continue
            item = dict(source=source, slot=slot, reader=key, rule=rule)
            if source == "InterknotConfig" and (title_key := row.text(17)) and (title := text.get(title_key)):
                item.update(title_key=title_key, title=title)
            if source == "NewbieGroup" and (page := row.text(8)):
                item["page"] = page
            gates.append(item)
    raw = _table(data, "ConditionConfig")
    relevant = {term["id"] for gate in gates for term in gate["rule"]["terms"]}
    values = dict(gates=gates, references=refs)
    if _DEFAULTS <= data.tables.keys():
        values["defaults"] = list(_defaults(tables, data, members, targets, text))
        relevant.update(t["id"] for item in values["defaults"] for r in item["checks"] for t in r["rule"]["terms"])
    if TIME_TABLES <= data.tables.keys():
        events = time_events(tables, data, members, text)
        values["time_events"] = events
        relevant.update(t["id"] for e in events for c in e["checks"] for t in c["rule"]["terms"])
    relevant.update(k for k, spec in tables.conditions.items() if spec.kind == 3007)
    operands = [
        dict(id=k, kind=raw[k].number(4), arguments=raw[k].text(1), value=raw[k].number(5), mode=raw[k].number(6))
        for k in sorted(relevant)
    ]
    return dict(**values, operands=operands)


def _sources(index):
    tables = index.diagnostics["data"]["tables"]
    names = _TABLES.union(*(group for group in _OPTIONAL.values() if group <= tables.keys()))
    return {key: tables[key]["sha256"] for key in sorted(names)}


def connect_season_conditions(index, tables, data, text):
    members = _members(index)
    if not members or not _TABLES <= data.tables.keys():
        return
    sources = _sources(index)
    if any(hashlib.sha256(data.tables[k].data).hexdigest() != digest for k, digest in sources.items()):
        raise ValueError("第一季进度引用与数据来源不符")
    values = _projection(tables, data, members, text)
    index.diagnostics["season_conditions"] = {**values, "sha256": _digest(values, sources)}


def _check_values(index, values, members):
    tables = GameplayTables()
    for entry in values["operands"]:
        key, kind, value = entry["id"], entry["kind"], entry["value"]
        if (
            type(key) is not int or key <= 0 or key in tables.conditions
            or type(value) is not int or value <= 0 or entry["mode"] != 2
            or (entry["arguments"] != "" if kind == 3007 else value != 1)
        ):
            raise ValueError("第一季进度条件参数无效")
        tables.conditions[key] = Condition(kind, entry["arguments"])
    if "defaults" in values:
        _check_defaults(index, members, values["defaults"], tables)
    if "time_events" in values:
        check_time_events(index, members, values["time_events"], tables)
    seen = set()
    for gate in values["gates"]:
        source, key, rule = gate["source"], gate["reader"], gate["rule"]
        if (
            type(key) is not int or key <= 0 or (source, key) in seen
            or source not in GATES or GATES[source] != gate["slot"]
            or condition(rule["expression"], tables) != rule
            or not any(t.get("quest") in members for t in rule["terms"])
        ):
            raise ValueError("第一季界面条件与任务进度不符")
        seen.add((source, key))
    for source in (index.steps, index.journey):
        for step in source.values():
            for field in ("activation", "completion"):
                for term in step.get(field, {}).get("terms", ()):
                    spec = tables.conditions.get(term["id"])
                    if (spec or term.get("kind") == 3007) and spec != Condition(term.get("kind"), term.get("arguments")):
                        raise ValueError("第一季条件定义与任务或地图不一致")
    keys = set()
    for ref in values["references"]:
        key = ref["step"]
        if (
            key not in members or key in keys or not (ref["mentioned"] or ref["listed"])
            or any(type(v) is not int or v <= 0 for v in ref["listed"])
            or ref["mentioned"] is not None and (type(ref["mentioned"]) is not int or ref["mentioned"] <= 0)
        ):
            raise ValueError("第一季主城引用不属于已核对的任务")
        keys.add(key)


def _check_defaults(index, members, defaults, tables):
    targets = {tag for k in members for tag in index.steps[k].get("city_targets", ())}
    seen = set()
    for item in defaults:
        tag, rules, actions = item["tag"], item["checks"], item["actions"]
        slots = [s for r in rules for s in r["slots"]]
        if (type(tag) is not int or tag <= 0 or tag in seen
                or not isinstance(item["name"], str) or not isinstance(item["name_key"], str)
                or tag not in targets and not any(
                    t.get("quest") in members for r in rules for t in r["rule"]["terms"]
                )):
            raise ValueError("主城默认对象的归属不符")
        if (slots not in ([1], [2], [1, 2]) or any(type(s) is not int for s in slots)
                or any(not r["slots"] or _rule(r["rule"]["expression"], tables) != r["rule"] for r in rules)
                or len({r["rule"]["expression"] for r in rules}) != len(rules)):
            raise ValueError("主城默认对象的条件不符")
        if (len({a["id"] for a in actions}) != len(actions)
                or any(type(a["id"]) is not int or a["id"] <= 0 for a in actions)
                or any(not isinstance(a[k], str) or not a[k] for a in actions for k in ("key", "name"))):
            raise ValueError("主城默认对象的交互不符")
        seen.add(tag)
    by_tag = {item["tag"]: item for item in defaults}
    for key in members:
        for obj in index.steps[key].get("city_objective", {}).get("objects", ()):
            default = by_tag.get(obj["tag"])
            if default and default["name"] and any(obj.get(k, "") != default[k] for k in ("name", "name_key")):
                raise ValueError("主城默认对象与任务目标名称不符")


def check_season_conditions(index):
    report = index.diagnostics.get("season_conditions")
    if report is None:
        return
    members = _members(index)
    values = {k: v for k, v in report.items() if k != "sha256"}
    fields = {"operands", "references", "gates"}
    fields.update(k for k, group in _OPTIONAL.items() if group <= index.diagnostics["data"]["tables"].keys())
    if not members or set(values) != fields or (
        _digest(values, _sources(index)) != report.get("sha256")
    ):
        raise ValueError("第一季进度证据与来源摘要不符")
    _check_values(index, values, members)
