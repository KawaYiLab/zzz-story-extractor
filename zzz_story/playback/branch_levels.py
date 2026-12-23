"""Trace level checkpoint writes independently of quest-state checks and dialogue calls."""

from __future__ import annotations

from .branch_progress import _single, _state, _terms
from .city_route import require
from .legacy import _listed_checks, direct, linked_battles
from .level_graph import LevelGraph
from .levels import _checkpoints, trace_level


def _gate(step, link):
    term = _single(step)
    mission = link["mission"]
    if not direct(link):
        return None
    if link.get("condition_kind") == 3010:
        if link.get("state") == 3 and _listed_checks(step["completion"], [mission]) == {mission: link["condition"]}:
            return term
    elif (check := _state(term)) and (
        check["kind"] == 3014 and check["step"] == mission and check["state"] == 3 and check["id"] == link["condition"]
    ):
        return term
    return None


def checkpoint_order(level, battle, legacy):
    """Follow the sole verified checkpoint path. Other scripts are not later chapters."""
    recorded = battle.trace(legacy)
    if recorded.get("gaps") or len(recorded.get("routes", ())) != 1 or len(recorded["routes"][0]) < 2:
        return None
    scripts, variables = level["scripts"], level["variables"]
    if not all("graph" in s for s in scripts):
        return None
    graphs = {s["area"]: LevelGraph(s["graph"], battle.mission) for s in scripts}
    if len(graphs) != len(scripts) or 0 not in graphs:
        return None
    current = trace_level(scripts, variables, battle.mission)
    require(current == recorded, f"关卡 {battle.level} 的检查点路径与脚本不符")
    main = graphs[0]
    if not (entry := _checkpoints(main, variables)):
        return None
    variable, points = entry
    path = current["routes"][0]
    if [0, *(p["area"] for p in path)] != [s["area"] for s in current["stages"]]:
        return None
    result = []
    previous = 0
    for point in path:
        value, area, witness = point["value"], point["area"], point["activation"]
        graph = graphs[previous]
        if graph.nodes[witness["path"][-1]]["kind"] != "LDActiveCheckPoint":
            return None
        if previous:
            write = witness["write"]
            node = graph.nodes[write]
            if (
                node["kind"] != "LDPublicVariableSetInt" or graph.value(node, "Key") != variable["name"]
                or graph.value(node, "Val") != value or write not in witness["path"][:-1]
            ):
                return None
        elif variable["initial"] != value or "write" in witness:
            return None
        result.append(dict(
            area=area, value=value, previous_area=previous, activation=witness,
            checkpoint=points[value], dispatch=dict(path=point["path"], ports=point["ports"]),
        ))
        previous = area
    return dict(
        variable=variable, path=result, separate=[s["area"] for s in current["separate"]],
        unused_checkpoints=[dict(value=v, node=n) for v, n in points.items() if v not in {p["value"] for p in path}],
    )


def _optional_gate(step, link):
    """A listed mission can be one alternative. Keep the entire disjunction."""
    rule = step.get("completion", {})
    if rule.get("logic") != "any" or not direct(link) or link.get("condition_kind", 3014) != 3014:
        return None
    matches = [term for term in _terms(rule) if term["id"] == link["condition"] and
               _state(term) == dict(kind=3014, id=link["condition"], step=link["mission"], state=3)]
    return rule if len(matches) == 1 else None


def level_routes(index, key):
    """A city list can identify a level without requiring the player to finish it here."""
    step = index.steps[key]
    city = index.legacy.get(f"city:{key}", {})
    links = step.get("legacy", ())
    if len(links) != 1 or city.get("incomplete"):
        return
    link = links[0]
    mission = link.get("mission")
    if not mission or not link.get("listed") or city.get("missions") != [mission] or link.get("other_steps"):
        return
    configured = index.legacy.get(f"mission:{mission}", {}).get("groups", ())
    if len(configured) != 1 or configured[0]["stage"] != 1:
        return
    check = _gate(step, link)
    optional = _optional_gate(step, link)
    if "condition" in link and not (check or optional):
        return
    for battle in linked_battles(index, link):
        level = index.legacy.get(f"level:{battle.level}")
        if not level or level.get("id") != f"level:{battle.level}":
            continue
        if order := checkpoint_order(level, battle, index.legacy):
            yield dict(
                mission=mission, event=battle.event, level=battle.level, group=battle.group, step=key,
                scope="level_only", city_trigger_verified=False, completion=check,
                **({"optional_completion": optional} if optional else {}), **order,
            )
