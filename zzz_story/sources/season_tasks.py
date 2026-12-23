"""Cross-check the first season against the client's version roster, independently of chapters."""

from __future__ import annotations

import struct
from collections import Counter

from .legacy_tables import _table

_TABLES = {"QuestMatchVersion", "MainStorySeason", "MainCityQuest", "QuestConfig", "ConditionConfig"}


def _state(rule, state):
    terms = rule.get("terms", ())
    if rule.get("logic") != "single" or len(terms) != 1:
        return None
    term = terms[0]
    target = term.get("quest")
    if (
        term.get("kind") != 3014
        or term.get("state") != state
        or type(target) is not int
        or target <= 0
        or term.get("arguments") != f"ID:{target}|State:{state}"
        or rule.get("expression") != str(term.get("id"))
    ):
        return None
    return target, term["id"]


def _windows(steps, parents):
    """A singleton can span two adjacent steps without being either one's successor."""
    counts = Counter(s.get("parent") for s in steps.values())
    children = {item["id"] for s in steps.values() for item in s.get("subquests", ())}
    result = {}
    for key, row in steps.items():
        owner = row.get("parent")
        if (
            owner not in parents
            or counts[owner] != 1
            or not row.get("open_start")
            or not row.get("open_end")
            or row.get("resource_groups")
            or row.get("subquests")
            or key in children
            or not row.get("city_path")
            or row["city_path"]["previous"]
            or row["city_path"]["next"]
        ):
            continue
        start = _state(row["activation"], 3)
        end = _state(row["completion"], 1)
        if not start or not end:
            continue
        a, b = start[0], end[0]
        if a == b or a not in steps or b not in steps or a in children or b in children:
            continue
        before, after = steps[a], steps[b]
        if (
            before.get("parent") not in parents
            or before["parent"] != after.get("parent")
            or before.get("city_path", {}).get("next") != [b]
            or after.get("city_path", {}).get("previous") != [a]
            or before["chain"] != after["chain"]
            or before["offset"] + 1 != after["offset"]
        ):
            continue
        result[key] = {"after": a, "active": b, "activation": start[1], "completion": end[1]}
    return result


def _read(index, data):
    versions = _table(data, "QuestMatchVersion")
    first = _table(data, "MainStorySeason")[1].number(4)
    rows = {k: v.numbers(1) for k, v in versions.items() if v.number(2) == 1}
    if len(rows) != 1:
        raise ValueError("ambiguous_first_season")
    group, entries = next(iter(rows.items()))
    parents = set(entries)
    if (
        not first
        or first not in parents
        or any(not parents.isdisjoint(v.numbers(1)) for k, v in versions.items() if k != group)
    ):
        raise ValueError("season_roster_conflict")
    tasks = _table(data, "QuestConfig")
    city = _table(data, "MainCityQuest")
    wanted = {k: r.number(11) for k, r in city.items() if r.number(11) in parents}
    current = {k: s["parent"] for k, s in index.steps.items() if s.get("parent") in parents}
    if (
        current != wanted
        or any(tasks[p].number(2) != 4 for p in parents)
        or any(tasks[k].number(2) != 5 for k in wanted)
        or set(wanted.values()) != parents
    ):
        raise ValueError("invalid_season_membership")
    windows = _windows(index.steps, parents)
    conditions = _table(data, "ConditionConfig")
    for k, w in windows.items():
        for field, slot, peer, state in (("activation", 11, "after", 3), ("completion", 12, "active", 1)):
            rule = conditions[w[field]]
            if (
                tasks[k].text(slot) != str(w[field])
                or rule.number(4) != 3014
                or rule.number(5) != 1
                or rule.text(1) != f"ID:{w[peer]}|State:{state}"
            ):
                raise ValueError("window_condition_mismatch")
    report = dict(
        status="checked",
        version=group,
        first=first,
        entries=list(entries),
        parents=len(parents),
        steps=len(wanted),
        windows=len(windows),
    )
    return report, windows


def connect_season(index, data):
    if not _TABLES.issubset(data.tables):
        return
    try:
        report, windows = _read(index, data)
    except (ValueError, KeyError, TypeError, IndexError, struct.error) as exc:
        index.diagnostics["season_one"] = {"status": "unavailable", "reason": type(exc).__name__}
        return
    index.diagnostics["season_one"] = report
    for key, window in windows.items():
        index.steps[key]["city_window"] = window


def check_season(index, graph):
    report = index.diagnostics.get("season_one", {})
    windows = {k: s["city_window"] for k, s in index.steps.items() if "city_window" in s}
    if report.get("status") != "checked" and not windows:
        return
    parents = set(report.get("entries", ()))
    members = {k: s["parent"] for k, s in index.steps.items() if s.get("parent") in parents}
    if (
        report.get("status") != "checked"
        or not _TABLES.issubset(index.diagnostics.get("data", {}).get("tables", {}))
        or type(report.get("version")) is not int
        or report["version"] <= 0
        or not parents
        or report.get("first") not in parents
        or any(type(k) is not int or k <= 0 or k not in graph.nodes or graph.nodes[k].kind != 4 for k in parents)
        or any(graph.nodes[k].kind != 5 for k in members)
        or set(members.values()) != parents
        or report["parents"] != len(parents)
        or report["steps"] != len(members)
        or report.get("windows") != len(windows)
        or windows != _windows(index.steps, parents)
    ):
        raise ValueError("第一季任务清单或独立任务的进度条件不符")
