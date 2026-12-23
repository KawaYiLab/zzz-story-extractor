"""Reproduce old commission cues from entry events, checkpoint dispatch and explicit lists."""

from __future__ import annotations

import re
import struct
from collections import Counter, defaultdict

from ..sources.gameplay import DataAssets
from ..sources.legacy_tables import level_configs
from ..sources.level_flows import check_source, read_level_flows
from ..sources.level_macros import verify_templates
from ..sources.level_signals import check_stage
from ..sources.playback_resources import Resources
from .level_choices import attach_choices, attach_destinations
from .level_graph import LevelGraph, Visit
from .level_transfers import add_transfers
from .level_triggers import RequiredPorts, threshold_groups
from .level_waits import attach_waits


def _ids(graph: LevelGraph, node: dict) -> tuple[list[int], str | None]:
    if node["kind"] == "LDOngoingTips":
        group = graph.value(node, "GroupID")
        if type(group) is int and group > 0:
            return [group], None
        return [], "dynamic_or_invalid_input"
    if node["kind"] in ("LD_InLevelChat", "LD_InLevelMultiChat"):
        field = "overriddenChatID" if "overriddenChatID" in node["inputs"] else "ChatID"
        value = graph.value(node, field)
        if type(value) is int and value > 0:
            return [value], None
        return [], "dynamic_or_invalid_input"
    if node["kind"] == "LDPerformNode" and graph.value(node, "PerformType") != 2:
        return [], "unknown_type"
    alternatives = set()
    for field in ("PerformID", "PerformIDList"):
        if field not in node["inputs"]:
            continue
        value = graph.value(node, field)
        if field == "PerformID":
            if type(value) is not int or value < 0:
                return [], "dynamic_or_invalid_input"
            if value:
                alternatives.add((value,))
        else:
            if not isinstance(value, list) or any(type(v) is not int or v <= 0 for v in value):
                return [], "dynamic_or_invalid_input"
            if value:
                alternatives.add(tuple(value))
    if len(alternatives) != 1:
        return [], "conflicting_ids" if alternatives else "no_static_id"
    return list(alternatives.pop()), None


def _cues(graph: LevelGraph, roots: list[int], reached: dict[int, Visit], gaps: Counter) -> dict:
    calls = {}
    bubbles = []
    ongoing = {}
    interactions = []
    for key, node in graph.nodes.items():
        if key in graph.macros:
            if key in reached:
                interactions.append({"node": key, **graph.macros[key], **reached[key].witness()})
            else:
                gaps["macro_no_entry_path"] += 1
            continue
        if node["kind"] not in (
            "LDPerformNode",
            "LDBubbleNode",
            "LDOngoingTips",
            "LD_InLevelChat",
            "LD_InLevelMultiChat",
        ):
            continue
        if key not in reached:
            gaps["no_entry_path"] += 1
            continue
        ids, error = _ids(graph, node)
        if error:
            gaps[error] += 1
            continue
        path = reached[key]
        item = {"node": key, "ids": ids, **path.witness()}
        if node["kind"] == "LDOngoingTips":
            ongoing[key] = {"node": key, "group": ids[0], **path.witness()}
        elif node["kind"] == "LDBubbleNode":
            bubbles.append(item)
        else:
            calls[key] = item
    ambient = {"bubbles": bubbles}
    # GroupID belongs to OngoingTipsConfig, never to Perform. Keep these
    # interruptible cues outside the replay order, even if a dependency
    # on a particular Finish/onChatUIClosed can be shown.
    required = RequiredPorts(graph, roots)
    candidates = calls.keys() | ongoing.keys() | {v["node"] for v in interactions}
    # A macro may register an interaction and immediately continue on Out.
    # Its start never supplies a Finish dependency for a later event.
    for item in (*calls.values(), *bubbles, *ongoing.values(), *interactions):
        required.annotate(item, candidates)
    attach_choices(required, reached, calls)
    if interactions:
        ambient["interactions"] = interactions
    if ongoing:
        ambient["ongoing"] = list(ongoing.values())
        if thresholds := threshold_groups(graph, ongoing):
            ambient["thresholds"] = thresholds
    attach_waits(graph, required, reached, calls, interactions)
    if switch := graph.switched_prefix(calls):
        main = next(c for c in calls.values() if c != switch["alternate"])
        return {"calls": [main], "ordered": True, **ambient, "switch": switch}
    # Parallel outputs, optional branches and an early Out callback do not
    # prove an order. Only require precedence when Finish dominates the target.
    if len(calls) > 1:
        for key, item in calls.items():
            item["before"] = sorted(k for k in calls if k != key and required.after_finish(key, k))
    ordered = sorted(calls.values(), key=lambda item: -len(item.get("before", [])))
    linear = all(
        set(item.get("before", ())) == {v["node"] for v in ordered[i + 1 :]} for i, item in enumerate(ordered)
    )
    return {"calls": ordered if linear else list(calls.values()), "ordered": linear, **ambient}


def _checkpoints(main: LevelGraph, variables: list[dict]) -> tuple[dict, dict[int, int]] | None:
    names = set()
    points = {}
    for key, node in main.nodes.items():
        if node["kind"] != "LDCheckPoint":
            continue
        match = re.fullmatch(r"(\w+)=(-?\d+)", node["expression"])
        if not match or int(match[2]) in points:
            return None
        names.add(match[1])
        points[int(match[2])] = key
    configured = [v for v in variables if v["name"] in names]
    if len(names) != 1 or len(configured) != 1 or configured[0]["initial"] not in points:
        return None
    return configured[0], points


def _routes(
    graphs: dict[int, LevelGraph], variables: list[dict], entries: dict, gaps: Counter
) -> list[list[dict]]:
    main = graphs[0]
    config = _checkpoints(main, variables)
    start = [v for k, v in entries[0].items() if main.nodes[k]["kind"] == "LDActiveCheckPoint"]
    if not config or len(start) != 1:
        gaps["no_unique_entry"] += 1
        return []
    variable, points = config
    pending = [(variable["initial"], start[0].witness(), [])]
    completed = []
    while pending:
        if len(completed) + len(pending) > 64:
            gaps["too_many_branches"] += 1
            return []
        value, previous, result = pending.pop()
        if value not in points or any(step["value"] == value for step in result):
            gaps["missing_or_cyclic_checkpoint"] += 1
            completed.append(result)
            continue
        output = "OnAsFirstSection" if not result else "Trigger"
        target = main.dispatch(points[value], output)
        if not target or target["area"] not in graphs:
            gaps["unknown_area"] += 1
            completed.append(result)
            continue
        area = target["area"]
        if any(v["area"] == area for v in result):
            gaps["repeated_area"] += 1
            completed.append(result)
            continue
        result = [*result, {"value": value, "activation": previous, **target}]
        choices = graphs[area].next_checkpoints(entries[area], variable["name"])
        if not choices:
            if choices is None:
                gaps["dynamic_checkpoint"] += 1
            completed.append(result)
        else:
            pending.extend((n, path, result) for n, path in sorted(choices.items(), reverse=True))
    return completed


def _common_areas(routes: list[list[dict]]) -> list[int]:
    """Keep a shared suffix after a detour only if all routes agree on its position."""
    if not routes:
        return []
    orders = [[point["area"] for point in path] for path in routes]
    common = set.intersection(*map(set, orders))
    shared = [[area for area in order if area in common] for order in orders]
    if any(order != shared[0] for order in shared[1:]):
        return []
    return shared[0]


def trace_level(scripts: list[dict], variables: list[dict], mission: int | None = None) -> dict:
    """Main and area scripts are different namespaces even if node numbers coincide."""
    graphs = {s["area"]: LevelGraph(s["graph"], mission) for s in scripts if "graph" in s}
    entries = {}
    stages = {}
    gaps = Counter()
    for area, graph in graphs.items():
        roots = graph.roots("BlockLoadFinished" if area else "LevelEnter")
        entries[area] = graph.walk(roots)
        stages[area] = {"area": area, **_cues(graph, roots, entries[area], gaps)}
    routes = _routes(graphs, variables, entries, gaps) if 0 in graphs and len(scripts) > 1 else []
    ordered = [stages.pop(0)] if 0 in stages else []
    ordered.extend(stages.pop(area) for area in _common_areas(routes))
    add_transfers(ordered, routes, graphs, scripts)
    attach_destinations(ordered, routes)
    return {"routes": routes, "stages": ordered, "separate": list(stages.values()), "gaps": dict(gaps)}


def level_owners(legacy: dict) -> dict:
    owners = defaultdict(lambda: defaultdict(set))
    for key, row in legacy.items():
        if key.startswith("mission:"):
            mission = int(key.split(":")[1])
            for group in row["groups"]:
                event = group["event"]
                owners[legacy[f"battle:{event}"]["level"]][mission].add(event)
    return owners


def mission_traces(row: dict, owners: dict) -> list[dict]:
    """Bind CurQuestId only through an explicit Specific battle group."""
    if not any(
        node["kind"] == "LDQueryQuestFinalState"
        for s in row["scripts"]
        for node in s.get("graph", {}).get("nodes", ())
    ):
        return []
    results = []
    for mission, events in sorted(owners.items()):
        trace = trace_level(row["scripts"], row["variables"], mission)
        results.append({"mission": mission, "events": sorted(events), "trace": trace})
    return results if any(v["trace"] != row["trace"] for v in results) else []


def load_levels(legacy: dict, data: DataAssets, resources: Resources) -> dict:
    try:
        configs = level_configs(data, legacy)
        scripts, diagnostics = read_level_flows(
            resources, {path for cfg in configs.values() for path in cfg["assets"].values()}
        )
    except (ValueError, KeyError, TypeError, IndexError, OSError, struct.error) as exc:
        return {"status": "unavailable", "reason": type(exc).__name__}
    owners = level_owners(legacy)
    for level, cfg in configs.items():
        assets = cfg.pop("assets")
        changes = cfg.pop("stage_changes", {})
        if assets[0] not in scripts:
            continue
        cfg["scripts"] = [
            {"area": area, "asset": path, **({"graph": scripts[path]} if path in scripts else {})}
            for area, path in sorted(assets.items())
        ]
        if any("sender" in v.get("graph", {}).get("stage", {}) for v in cfg["scripts"]):
            for script in cfg["scripts"]:
                if name := changes.get(script["area"]):
                    script["stage_change"] = name
        cfg["trace"] = trace_level(cfg["scripts"], cfg["variables"])
        cfg["variants"] = mission_traces(cfg, owners[level])
        legacy[cfg["id"]] = cfg
    return diagnostics


def verify_level(row: dict, asset: str, sources: dict, owners: dict) -> None:
    scripts = row["scripts"]
    if not scripts or scripts[0]["area"] != 0 or scripts[0]["asset"] != asset or "graph" not in scripts[0]:
        raise ValueError("关卡与战斗资源不符")
    seen = set()
    for script in scripts:
        area = script["area"]
        if type(area) is not int or area < 0 or area in seen:
            raise ValueError("关卡区域 ID 无效")
        seen.add(area)
        path = script["asset"]
        if "graph" in script and (path not in sources or not check_source(path, sources[path])):
            raise ValueError("关卡脚本没有对应的资源依据")
        if "graph" in script:
            verify_templates(script["graph"], sources[path])
            check_stage(script["graph"], sources[path])
    if trace_level(scripts, row["variables"]) != row["trace"] or row["variants"] != mission_traces(row, owners):
        raise ValueError("关卡区域、触发路径或演出列表不符")


def level_counts(legacy: dict) -> dict:
    traces = [v["trace"] for k, v in legacy.items() if k.startswith("level:")]
    if not traces:
        return {}
    gaps = Counter()
    for trace in traces:
        gaps.update(trace["gaps"])
    stages = [s for t in traces for s in t["stages"]]
    unplaced = [s for t in traces for s in t["separate"]]
    ongoing = [v for s in stages for v in s.get("ongoing", ())]
    separate = sum(len(s.get("ongoing", ())) for s in unplaced)
    ambient = {}
    if ongoing or separate:
        ambient = {
            "ongoing": len(ongoing),
            "ongoing_after_finish": sum(bool(v["after"]) for v in ongoing),
            "separate_ongoing": separate,
        }
    if transfers := sum("transfer" in c for s in stages for c in s["calls"]):
        ambient["stage_transfers"] = transfers
    triggered = Counter(
        name
        for s in stages
        for name in ("calls", "ongoing", "bubbles")
        for cue in s.get(name, ())
        if cue.get("triggers")
    )
    if triggered:
        ambient["with_triggers"] = dict(triggered)
    interactions = [c for stage in stages for c in stage.get("interactions", ())]
    if interactions or any(s.get("interactions") for s in unplaced):
        ambient["interactions"] = {
            "calls": len(interactions),
            "requires_interaction": sum(c["macro"]["requires_interaction"] for c in interactions),
            "after_finish": sum(bool(c["after"]) for c in interactions),
            "separate": sum(len(s.get("interactions", ())) for s in unplaced),
        }
    return {
        "levels": {
            "mission_specific": sum(bool(v.get("variants")) for k, v in legacy.items() if k.startswith("level:")),
            "with_calls": sum(any(s["calls"] for s in t["stages"]) for t in traces),
            "with_checkpoint_route": sum(any(t["routes"]) for t in traces),
            "branching_levels": sum(len(t["routes"]) > 1 for t in traces),
            "routed_areas": sum(s["area"] != 0 for s in stages),
            "separate_areas": len(unplaced),
            "calls": sum(len(s["calls"]) for s in stages),
            "switched_intros": sum("switch" in s for s in stages),
            "parallel_or_unordered": sum(not s["ordered"] for s in stages),
            "bubbles": sum(len(s["bubbles"]) for s in stages),
            **ambient,
            "separate_calls": sum(len(s["calls"]) for s in unplaced),
            "skipped": dict(gaps),
        }
    }
