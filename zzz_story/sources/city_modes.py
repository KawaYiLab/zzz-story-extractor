"""Join hall completion conditions through the mode's explicit graph list."""

from __future__ import annotations

import hashlib
import json
import struct
from collections import defaultdict
from pathlib import PurePosixPath

from .legacy_tables import _table

_TABLES = {"MainCityGameplayMode", "MainCityGraphConfig", "ConditionConfig"}


def _condition(step, mode):
    rule = step.get("completion", {})
    terms = rule.get("terms", ())
    if rule.get("logic") != "single" or len(terms) != 1:
        return None
    term = terms[0]
    if term.get("kind") == 3311 and term.get("hall") == mode and term.get("arguments") == f"hall_game_id:{mode}":
        return term["id"]
    return None


def _digest(records):
    data = json.dumps(sorted(records.items()), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def _bindings(index, data):
    modes = _table(data, "MainCityGameplayMode")
    graphs = _table(data, "MainCityGraphConfig")
    conditions = _table(data, "ConditionConfig")
    owners = defaultdict(list)
    for mode, row in modes.items():
        for graph in row.numbers(9):
            owners[graph].append(mode)
    candidates = defaultdict(list)
    for graph, ids in owners.items():
        if len(ids) != 1 or graph not in graphs:
            continue
        mode = ids[0]
        source, config = modes[mode], graphs[graph]
        keys = config.numbers(3)
        if (
            source.number(1) != 2
            or source.numbers(9) != (graph,)
            or len(keys) != 1
            or not (step := index.steps.get(keys[0]))
            or not step.get("parent")
            or (config.numbers(4) and config.numbers(4) != source.numbers(7))
        ):
            continue
        script, path = config.text(6), config.text(1)
        if bool(script) == bool(path):
            continue
        if path:
            if not path.startswith("Assets/NapResources/Data/MainCityNodeGraph/") or not path.endswith(".json"):
                continue
            script = PurePosixPath(path).stem
        link = {"mode": mode, "graph": graph, "script": script}
        if path:
            link["path"] = path
        if condition := _condition(step, mode):
            check = conditions.get(condition)
            if (
                not check
                or check.number(4) != 3311
                or check.number(5) != 1
                or check.text(1) != f"hall_game_id:{mode}"
            ):
                continue
            link["condition"] = condition
        relevant = [index.flows[ref["flow"]] for ref in step.get("city_events", ())]
        found = [flow for flow in relevant if flow["city"]["id"] == graph]
        if not found and (relevant or "condition" not in link):
            continue
        if any(not _agrees(flow, keys[0], link) for flow in found):
            continue
        candidates[keys[0]].append(link)
    return {key: links[0] for key, links in candidates.items() if len(links) == 1}


def _agrees(flow, task, link):
    return (
        flow["city"]["quests"] == [task]
        and flow["script"] == link["script"]
        and flow.get("city_graph", {}).get("path") == link.get("path")
    )


def mode_counts(index):
    links = [(s, s["city_mode"]) for s in index.steps.values() if "city_mode" in s]
    reached = [
        link
        for step, link in links
        if any(index.flows[r["flow"]]["city"]["id"] == link["graph"] for r in step["city_events"])
    ]
    return {
        "steps": len(links),
        "with_condition": sum("condition" in lnk for _, lnk in links),
        "with_path": len(reached),
        "matching_path": sum("condition" in lnk for lnk in reached),
        "different_ids_matching_path": sum("condition" in lnk and lnk["graph"] != lnk["mode"] for lnk in reached),
    }


def connect_modes(index, data):
    if not _TABLES.issubset(data.tables):
        return
    try:
        records = _bindings(index, data)
    except (ValueError, KeyError, TypeError, IndexError, struct.error) as exc:
        index.diagnostics["city_modes"] = {"status": "unavailable", "reason": type(exc).__name__}
        return
    for key, link in records.items():
        index.steps[key]["city_mode"] = link
    index.diagnostics["city_modes"] = {"status": "checked", "sha256": _digest(records), **mode_counts(index)}


def check_modes(index):
    records = {k: s["city_mode"] for k, s in index.steps.items() if "city_mode" in s}
    report = index.diagnostics.get("city_modes", {})
    if not records and report.get("status") != "checked":
        return
    if (
        not _TABLES.issubset(index.diagnostics.get("data", {}).get("tables", {}))
        or report.get("status") != "checked"
        or report.get("sha256") != _digest(records)
        or any(report.get(k) != v for k, v in mode_counts(index).items())
    ):
        raise ValueError("主城玩法与图配置的来源或数量不符")
    modes, graphs = set(), set()
    for key, link in records.items():
        step = index.steps[key]
        mode, graph = link["mode"], link["graph"]
        path = link.get("path")
        bound = [
            index.flows[r["flow"]] for r in step["city_events"] if index.flows[r["flow"]]["city"]["id"] == graph
        ]
        if (
            not step.get("parent")
            or any(type(v) is not int or v < 1 for v in (mode, graph))
            or mode in modes
            or graph in graphs
            or not isinstance(link["script"], str)
            or not link["script"].strip()
            or path is not None
            and path != f"Assets/NapResources/Data/MainCityNodeGraph/{link['script']}.json"
            or _condition(step, mode) != link.get("condition")
            or "condition" in link
            and (type(link["condition"]) is not int or link["condition"] < 1)
            or not bound
            and (step["city_events"] or "condition" not in link)
            or any(not _agrees(flow, key, link) for flow in bound)
        ):
            raise ValueError(f"主城玩法、任务与脚本不一致 {key}")
        modes.add(mode)
        graphs.add(graph)
