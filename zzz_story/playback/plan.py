"""Build independent task tracks and distinguish entry, completion and incidental callbacks."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field

from .archive import chapter_episodes
from .city_branches import extend_branches
from .city_navigation import opening
from .evidence import Evidence
from .legacy import step_calls
from .legacy_journey import (
    arrange_tracks,
    chapter_milestones,
    chapter_reward,
    reward_step,
)
from .relations import path_calls
from .tracks import ordered_tracks, threshold


@dataclass(frozen=True, slots=True)
class Event:
    role: str
    flow: dict
    path: dict
    number: int
    stage: int = 0
    from_previous: bool | None = None

    @property
    def calls(self) -> list[str]:
        return path_calls(self.flow, self.path)

    @property
    def conditional_calls(self) -> list[str]:
        """Side arms have no synchronous return into this path."""
        if "city_navigation" not in self.flow:
            return []
        return [t for n in self.flow["nodes"] if n["id"] in self.path["nodes"] for t in opening(n)]

    @property
    def entry(self) -> dict:
        return next(node for node in self.flow["nodes"] if node["id"] == self.path["nodes"][0])


@dataclass(frozen=True, slots=True)
class OptionalCall:
    source: str
    flow: dict
    token: str
    event: str
    member: int | None = None
    script: str | None = None


def optional_calls(
    index: Evidence,
    keys: list[int],
    chapter: str | None,
    *,
    side: str | None = None,
    tokens: set[str] | None = None,
    flows: dict[str, dict] | None = None,
) -> list[OptionalCall]:
    """Do not infer an order between independent floor, state or interaction hooks.

    Stories outside the main chapters have no chapter in the index and pass their own performances instead,
    with the scripts that play them.
    """
    sources = set()
    targets = set()
    unlinked = set()
    floors = set()
    for key in keys:
        step = index.steps[key]
        if step["floor"]:
            floors.add(step["floor"])
        if chapter is None:
            # This is for explicit step inspection only. A configured target
            # with no incoming transition never contributes chapter coverage.
            for term in step["completion"]["terms"]:
                if "suite" in term and term.get("incoming") == []:
                    unlinked.add((term["group"], term["suite"]))
        for e in events(index, key):
            sources.add(e.flow["id"])
            if e.role not in {"completion", "phase"}:
                continue
            last = next(n for n in e.flow["nodes"] if n["id"] == e.path["nodes"][-1])
            if "to_suite" in last:
                targets.add((e.flow["group"], last["to_suite"]))
    result = {}
    for fid, flow in (index.flows if flows is None else flows).items():
        if fid in sources:
            scope = "source"
        elif (flow["group"], flow["suite"]) in targets:
            scope = "destination"
        elif (flow["group"], flow["suite"]) in unlinked:
            scope = "unlinked_target"
        elif chapter and floors.intersection(flow["floors"]):
            scope = "floor"
        else:
            continue

        def relevant(token: str) -> bool:
            if tokens is not None:
                return token in tokens
            return not chapter or any(s["chapter"] == chapter for s in index.media[token]["scenes"])

        for binding in flow["member_bindings"]:
            token = binding["media"]
            if not relevant(token):
                continue
            for path in binding["paths"]:
                tag = path["event"]
                result.setdefault(
                    (fid, token, tag), OptionalCall(scope, flow, token, tag, binding["member"], binding["script"])
                )
        if scope in {"destination", "unlinked_target"}:
            for path in flow["paths"]:
                if side and path.get("route") not in (None, side):
                    continue
                event = next(n["kind"] for n in flow["nodes"] if n["id"] == path["nodes"][0])
                for token in path_calls(flow, path):
                    if relevant(token):
                        result.setdefault((fid, token, event), OptionalCall(scope, flow, token, event))
    return list(result.values())


def events(index: Evidence, key: int) -> list[Event]:
    """Do not attribute arbitrary actions of the destination state to this step."""
    step = index.steps[key]
    selected = {}
    stages = {}
    for number, transition in enumerate(step.get("upstream", ()), 1):
        for ref in transition["incoming"]:
            stages[ref["flow"]] = number
            selected[ref["flow"], ref["path"]] = "upstream"
    for term in step["completion"]["terms"]:
        for ref in term.get("incoming", ()):
            selected[ref["flow"], ref["path"]] = "completion"
    incoming = {fid for (fid, _), role in selected.items() if role == "completion"}
    for ref in step["phase_events"]:
        selected.setdefault((ref["flow"], ref["path"]), "phase")
    for ref in step["city_events"]:
        selected.setdefault((ref["flow"], ref["path"]), "city")
    result = []
    for fid in dict.fromkeys(f for f, _ in selected):
        flow = index.flows[fid]
        nodes = {n["id"]: n for n in flow["nodes"]}
        direct = None
        if fid in incoming and (prior := step.get("from_previous")):
            direct = flow["group"] == prior["group"] and flow["suite"] == prior["suite"]
        for number, path in enumerate(flow["paths"]):
            role = selected.get((fid, number))
            if role is None:
                if not any("calls" in nodes[n] for n in path["nodes"]):
                    continue
                root = nodes[path["nodes"][0]]
                role = "nearby"
                if (flow["suite"] and root["kind"] == "OnSuiteReady") or (
                    "parallel" in flow and root["kind"] == "ParallelGraphInput"
                ):
                    role = "entry"
            stage = stages.get(fid, len(step.get("upstream", ())) + 1)
            result.append(Event(role, flow, path, number, stage, direct))
    return result


def gate(step: dict) -> int | None:
    """Return the single explicit quest-state threshold for unlocking this replay."""
    return threshold(step["completion"])


@dataclass(slots=True)
class Chapter:
    tracks: list[list[int]]
    independent: list[int]
    episodes: list[int]
    handoffs: list[dict] = field(default_factory=list)
    related: list[int] = field(default_factory=list)
    milestones: list[dict] = field(default_factory=list)
    reward: dict | None = None
    branches: list[list[int]] = field(default_factory=list)
    supplements: list[list[int]] = field(default_factory=list)
    resumed: list[list[int]] = field(default_factory=list)
    junctions: list[dict] = field(default_factory=list)

    def keys(self, index: Evidence) -> list[int]:
        result = []
        base = [q for track in self.tracks for q in track] + self.independent
        for key in base + [q for group in (*self.branches, *self.resumed, *self.supplements) for q in group]:
            result.append(key)
            result.extend(s["id"] for s in index.steps[key]["subquests"])
        return result


def chapter_plan(
    index: Evidence, chapter: str, tokens: set[str] | None = None, episodes: list[int] | None = None
) -> Chapter:
    """Choose tracks by resolved story text, never a prefix of the quest ID."""
    if tokens is None:
        tokens = {
            t
            for t, m in index.media.items()
            if not m.get("registry_only") and any(s["chapter"] == chapter for s in m["scenes"])
        }

    def matches(flow: dict, path: dict) -> bool:
        return any(token in tokens for token in path_calls(flow, path))

    ready = set()
    for fid, flow in index.flows.items():
        if not flow["suite"]:
            continue
        roots = {n["id"] for n in flow["nodes"] if n["kind"] == "OnSuiteReady"}
        if any(p["nodes"][0] in roots and matches(flow, p) for p in flow["paths"]):
            ready.add(fid)
    owners = {s["id"]: k for k, step in index.steps.items() for s in step["subquests"]}
    anchors = set()
    by_chain = defaultdict(list)
    for key, step in index.steps.items():
        by_chain[step["chain"]].append(key)
        other_events = (
            *step["phase_events"],
            *step["city_events"],
            *(ref for stage in step.get("upstream", ()) for ref in stage["incoming"]),
        )
        if (
            any(f["id"] in ready or matches(f, p) for f, p in index.incoming(key))
            or any(
                matches(index.flows[ref["flow"]], index.flows[ref["flow"]]["paths"][ref["path"]])
                for ref in other_events
            )
            or (step.get("legacy") and any(t in tokens for t in step_calls(index, key, confirmed_only=True)))
        ):
            anchors.add(owners.get(key, key))
    if episodes is None:
        episodes = chapter_episodes(index, chapter, tokens)
    for eid in episodes:
        if eid in index.steps and (q := gate(index.steps[eid])) in index.steps and index.steps[q]["parent"]:
            anchors.add(q)
    markers = chapter_milestones(index, episodes, list(anchors))
    anchors.update(owners.get(p["step"], p["step"]) for p in markers)
    result = ordered_tracks(index, by_chain, anchors, set(owners), episodes)
    tracks = arrange_tracks(result.tracks, markers)
    reward = None
    # Add only the exact reward chain. Expanding its entire parent also pulls
    # unrelated singletons from the following chapter into the reading plan.
    if index.diagnostics.get("legacy", {}).get("locations", {}).get("interfaces") == 1:
        reward = chapter_reward(index, markers)
        if reward and (step := reward_step(index, reward)):
            chain = by_chain[index.steps[step]["chain"]]
            taken = set(owners) | set(result.independent) | {k for track in tracks for k in track}
            if taken.isdisjoint(chain) and all(
                index.steps[k]["parent"] == index.steps[step]["parent"] for k in chain
            ):
                tracks.append(sorted(chain, key=lambda k: index.steps[k]["offset"]))
    plan = Chapter(tracks, result.independent, episodes, result.handoffs, result.related, markers, reward)
    extend_branches(index, plan, by_chain, set(owners))
    return plan


def line_groups(index: Evidence, keys: list[int], story: list[dict]) -> dict[str, set[str]]:
    """Assign a single evidence category to each line for coverage and inspection."""
    levels = defaultdict(set)
    for key in keys:
        levels["battle"].update(step_calls(index, key, confirmed_only=True))
        for event in events(index, key):
            levels[event.role].update(event.calls)
            levels[event.role].update(event.conditional_calls)
            levels["bubble"].update(x["media"] for x in event.flow["bubble_bindings"])
    if story:
        for opt in optional_calls(index, keys, story[0]["chapter"]):
            levels[opt.source].add(opt.token)
    ids = {row["line_id"] for row in story}
    groups = {}
    seen = set()
    for role in (
        "completion",
        "upstream",
        "entry",
        "phase",
        "city",
        "battle",
        "nearby",
        "source",
        "destination",
        "floor",
        "bubble",
    ):
        if role == "battle" and not index.legacy:
            continue
        resolved = ids.intersection(line for token in levels[role] for line in index.media[token]["lines"])
        groups[role] = resolved - seen
        seen.update(resolved)
    groups["unplaced"] = ids - seen
    return groups


def gap_sources(index: Evidence, missing: set[str]) -> tuple[dict[str, list[str]], dict[str, int]]:
    """Classify by the strongest reference available without inventing a task."""
    references = defaultdict(list)
    registered = defaultdict(list)
    for token, item in index.media.items():
        target = registered if item.get("registry_only") else references
        for key in item["lines"]:
            if key in missing:
                target[key].append(token)
    lookup = {**registered, **references}
    return lookup, {
        "referenced": len(references),
        "registry_only": len(lookup) - len(references),
        "no_match": len(missing) - len(lookup),
    }


def coverage(index: Evidence, keys: list[int], story: list[dict]) -> dict:
    """Measure distinct main-text lines. A callback binding is not confirmation of playback."""
    groups = line_groups(index, keys, story)
    _, breakdown = gap_sources(index, groups["unplaced"])
    return {
        "total": sum(map(len, groups.values())),
        "steps": len(keys),
        **{role: len(lines) for role, lines in groups.items()},
        "unplaced_breakdown": breakdown,
    }
