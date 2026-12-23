"""Compare independently recorded replay sequences with static task paths."""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass

from .evidence import Evidence
from .flow import _SWITCHES
from .legacy_order import old_report
from .plan import Chapter, chapter_plan, coverage, events
from .relations import path_calls
from .script import Action, Pin
from .signals import precedes
from .targets import action_targets


@dataclass(frozen=True, slots=True)
class ReplayCall:
    step: int
    condition: int
    callback: str
    paths: int


def _replay_path(flow, path, term, counts):
    """Keep only direct, literal calls before the matching state write."""
    group = flow["group"]
    if (group != term.get("group") or path.get("opaque") or flow.get("cycles")
            or path.get("route") not in (None, "F", "M")):
        return {}
    nodes = {node["id"]: node for node in flow["nodes"]}
    last = nodes[path["nodes"][-1]]
    inputs = last.get("inputs", {})
    if term.get("kind") == 3537 and last["kind"] in _SWITCHES:
        target = last.get("to_suite")
        if not target or target != term.get("suite") or inputs.get("SuiteIndex") != target:
            return {}
        argument = f"SuiteDisk:{target}"
    elif term.get("kind") in (3415, 3416) and last["kind"] == "WriteGroupStateNode":
        target = last.get("to_variable")
        if (target != term.get("variable") or inputs.get("Key") != "Quest_DefaultVar"
                or inputs.get("Value") != target):
            return {}
        argument = f"Var:{target}"
    else:
        return {}
    if type(target) is not int or term.get("arguments") != f"GroupID:{group}|{argument}":
        return {}
    if len(path["edges"]) != len(path["nodes"]) - 1:
        return {}
    result = {}
    for nid, edge in zip(path["nodes"], path["edges"]):
        node = nodes[nid]
        if node["kind"] not in ("StartGal", "GalCutsceneComic_Play") or edge[1] not in ("OnStartFadeOut", "OnFinish"):
            continue
        pins = tuple(Pin(p, k, value=v) for p, (k, v) in enumerate(node.get("inputs", {}).items(), 1))
        calls, error = action_targets(Action(nid, node["kind"], pins))
        if not error and not node.get("unresolved") and node.get("calls") == calls:
            result.update((t, edge[1]) for t in calls if counts[t] == 1)
    return result


def replay_calls(index: Evidence) -> dict[str, ReplayCall]:
    """Match unique archive items to calls common to every indexed completion path.

    A second objective that uses the same call vetoes the match, even if its
    own path is conditional. This is a static alignment, not a play log.
    """
    seen = Counter(r.get("media") for ep in index.episodes.values() for r in ep["entries"])
    owners = defaultdict(set)
    result = {}
    for key, step in index.steps.items():
        rule = step.get("completion", {})
        terms = rule.get("terms", ())
        for term in terms:
            paths = []
            for ref in term.get("incoming", ()):
                flow = index.flows[ref["flow"]]
                path = flow["paths"][ref["path"]]
                counts = Counter(path_calls(flow, path))
                for token in counts:
                    if seen[token] == 1:
                        owners[token].add(key)
                paths.append((flow, path, counts))
            if (not paths or len(terms) != 1 or rule.get("logic") != "single"
                    or type(term.get("id")) is not int or term["id"] <= 0 or rule.get("expression") != str(term["id"])):
                continue
            routes = {path.get("route") for _, path, _ in paths}
            if None not in routes and routes != {"F", "M"}:
                continue
            common = set.intersection(*(set(_replay_path(f, p, term, c).items()) for f, p, c in paths))
            for token, callback in common:
                result[token] = ReplayCall(key, term["id"], callback, len(paths))
    return {token: item for token, item in result.items() if owners[token] == {item.step}}


@dataclass(frozen=True, slots=True)
class Position:
    track: int
    step: int
    flow: str
    path: int
    item: int
    stage: int = 0


def compare_positions(index: Evidence, first: list[Position], second: list[Position]) -> str:
    """A pair on mutually exclusive paths is not an adjacency observation."""
    if not first or not second:
        return "missing"
    directions = set()
    for left in first:
        for right in second:
            if left.track != right.track:
                continue
            route_a = index.flows[left.flow]["paths"][left.path].get("route")
            route_b = index.flows[right.flow]["paths"][right.path].get("route")
            if route_a and route_b and route_a != route_b:
                continue
            if left.step != right.step:
                directions.add(left.step < right.step)
            elif left.stage != right.stage:
                directions.add(left.stage < right.stage)
            elif (left.flow, left.path) == (right.flow, right.path) and left.item != right.item:
                directions.add(left.item < right.item)
            elif left.flow == right.flow and left.path != right.path:
                flow = index.flows[left.flow]
                if precedes(flow, left.path, left.item, right.path, index.media):
                    directions.add(True)
                if precedes(flow, right.path, right.item, left.path, index.media):
                    directions.add(False)
    if not directions:
        return "separate_events"
    if len(directions) != 1:
        return "ambiguous"
    return "agrees" if True in directions else "conflict"


def local_orders(index: Evidence) -> dict[tuple[str, str], dict]:
    """Find one witness per direction within an actual event path.

    A shared flow, different branches or even a shared trigger are insufficient.
    Retain opposite witnesses separately for repeated calls such as A, B, A.
    Only compare pairs requested by a replay. Intervening calls are allowed.
    """
    peers = defaultdict(set)
    for episode in index.episodes.values():
        entries = episode["entries"]
        for left, right in zip(entries, entries[1:]):
            a, b = left["media"], right["media"]
            if a and b and a != b:
                peers[a].add(b)
                peers[b].add(a)
    witnesses = {}
    for fid, flow in index.flows.items():
        if not any(t in peers for node in flow["nodes"] for t in node.get("calls", ())):
            continue
        for number, path in enumerate(flow["paths"]):
            seen = {}
            for offset, token in enumerate(path_calls(flow, path)):
                if token not in peers:
                    continue
                for other in peers[token]:
                    if other in seen and (other, token) not in witnesses:
                        witnesses[other, token] = {
                            "flow": fid,
                            "path": number,
                            "positions": [seen[other], offset],
                        }
                seen[token] = offset
    return witnesses


def replay_alignment(index: Evidence, plan: Chapter, local: dict[tuple[str, str], dict] | None = None) -> dict:
    if local is None:
        local = local_orders(index)
    by_token = defaultdict(list)
    continuous = defaultdict(list)
    nearby = set()
    for track_id, track in enumerate(plan.tracks):
        for offset, key in enumerate(track):
            for event in events(index, key):
                if event.role == "nearby":
                    nearby.update(event.calls)
                    continue
                for position, token in enumerate(event.calls):
                    point = Position(track_id, offset, event.flow["id"], event.number, position, event.stage)
                    by_token[token].append(point)
                    if event.from_previous is not False:
                        continuous[token].append(point)

    observed = 0
    contextual = 0
    resources = 0
    pairs = Counter()
    unresolved = []
    for eid in plan.episodes:
        entries = index.episodes[eid]["entries"]
        for entry in entries:
            if entry["media"]:
                resources += 1
                if by_token[entry["media"]]:
                    observed += 1
                elif entry["media"] in nearby:
                    contextual += 1
        for left, right in zip(entries, entries[1:]):
            a, b = left["media"], right["media"]
            if a and b:
                status = compare_positions(index, by_token[a], by_token[b])
                pairs[status] += 1
                if status == "agrees":
                    continue
                issue = {"episode": eid, "before": a, "after": b, "status": status}
                if (a, b) in local:
                    issue["local_forward"] = local[a, b]
                if (b, a) in local:
                    issue["local_reverse"] = local[b, a]
                if status == "ambiguous":
                    constrained = compare_positions(index, continuous[a], continuous[b])
                    if constrained in {"agrees", "conflict"}:
                        issue["when_continuous"] = constrained
                unresolved.append(issue)
    return {
        "resources": resources,
        "on_track": observed,
        "nearby_only": contextual,
        "adjacent_pairs": dict(pairs),
        "review": unresolved,
    }


def chapter_reports(index: Evidence, story: list[dict]) -> dict:
    chapters = defaultdict(list)
    for row in story:
        chapters[row["chapter"]].append(row)
    result = {}
    local = local_orders(index)
    for token, rows in chapters.items():
        plan = chapter_plan(index, token)
        keys = plan.keys(index)
        counts = coverage(index, keys, rows)
        positions = {key: list(index.incoming(key)) for key in keys}
        counts["target_steps"] = sum(
            any("incoming" in term for term in index.steps[k]["completion"]["terms"]) for k in keys
        )
        counts["matched_steps"] = sum(bool(paths) for paths in positions.values())
        counts["unmatched_targets"] = [
            k
            for k in keys
            if not positions[k] and any("incoming" in term for term in index.steps[k]["completion"]["terms"])
        ]
        counts["single_path_steps"] = sum(len(paths) == 1 for paths in positions.values())
        counts["steps_with_calls"] = sum(
            any(True for f, p in paths for _ in index.path_media(f, p)) for paths in positions.values()
        )
        counts["steps_with_lines"] = sum(
            any(m["lines"] for f, p in paths for m in index.path_media(f, p)) for paths in positions.values()
        )
        result[token] = {
            "tracks": plan.tracks,
            "independent": plan.independent,
            **({"resumed": plan.resumed} if plan.resumed else {}),
            **({"branches": plan.branches, "junctions": plan.junctions} if plan.junctions else {}),
            **({"city_supplements": plan.supplements} if plan.supplements else {}),
            "handoffs": plan.handoffs,
            "shared_text_chains": plan.related,
            "episodes": plan.episodes,
            "main_lines": counts,
            "replay": replay_alignment(index, plan, local),
            **old_report(index, plan, keys),
        }
    return result
