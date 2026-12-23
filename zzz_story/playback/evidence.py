"""Assemble an optional, source-bound playback projection alongside the format-1 catalog."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field

from ..sources.city_progress import connect_progress
from ..sources.gameplay import DataAssets, Suite, group_floors, group_suites
from ..sources.legacy_tables import load_legacy
from ..sources.partner_visits import connect_visits, memory_tokens
from ..sources.playback_resources import Resources
from ..sources.playback_tables import GameplayTables
from ..story.quests import QuestGraph
from ..textmap import TextMap
from .city import legacy_flows
from .city_navigation import annotate_city, opening
from .condition_sources import condition_sources
from .flow import trace_graph
from .legacy import legacy_tokens, mission_links
from .legacy_journey import journey_details, milestones
from .levels import load_levels
from .members import MemberScripts
from .parallel import parallel_writer
from .relations import Transitions, episodes, flow_id, quest_steps
from .script import ScriptError, read_graph
from .stages import direct_continuations, upstream_states
from .subgraphs import NestedGraphs
from .suite_defaults import bind_suite_defaults
from .targets import LineIndex


def _scan(data: DataAssets, tables: GameplayTables) -> tuple[list[dict], set[tuple[int, int]], dict]:
    declared = set()
    flows = []
    failures = []
    counts = Counter()
    members = MemberScripts(data)
    perform_ids = set(tables.perform)
    children = NestedGraphs(data)
    registry = data.views.get("ConfigGroupRegistry")
    floors = group_floors(registry.data) if registry else {}
    for name in sorted(data.groups):
        group = int(name.removeprefix("Group_"))
        asset = data.groups[name]
        suites = group_suites(asset.data, group)
        states = [s.index for s in suites if s.index]
        for suite in suites:
            if suite.index:
                declared.add((group, suite.index))
            if not suite.script:
                continue
            counts["bindings"] += 1
            source = data.scripts.get(suite.script)
            identity = {"group": group, "suite": suite.index, "script": suite.script}
            if not source:
                counts["missing_scripts"] += 1
                failures.append({**identity, "reason": "missing_script"})
                continue
            try:
                graph = read_graph(source.data, suite.script)
                flow = trace_graph(graph, suite, children.resolve(graph, suite))
            except ScriptError as exc:
                counts["invalid_scripts"] += 1
                failures.append({**identity, "reason": str(exc)})
                continue
            counts["read_scripts"] += 1
            counts["nodes"] += len(graph.nodes)
            counts["cycles"] += flow["cycles"]
            counts["truncated"] += flow["truncated"]
            counts["unplaced_nodes"] += len(flow["unplaced"])
            flow["member_bindings"] = members.bindings(suite, perform_ids)
            flow["floors"] = floors.get(group, [])
            if child := parallel_writer(data, suite, graph, asset, source):
                child["floors"] = flow["floors"]
                flows.append(child)
                counts["parallel_writers"] += 1
            if flow["paths"] or flow["unplaced"] or flow["bubble_bindings"] or flow["member_bindings"]:
                flow.update(
                    id=flow_id(flow),
                    group_source=asset.reference(),
                    script_source=source.reference(),
                    declared_suites=states,
                )
                bind_suite_defaults(flow, graph, suite)
                flows.append(flow)
    for city, (script, quests) in tables.city_scripts.items():
        source = data.scripts.get(script)
        if not source:
            failures.append({"city": city, "script": script, "reason": "missing_city_script"})
            continue
        try:
            graph = read_graph(source.data, script)
            scope = Suite(0, 0, script, (), ())
            flow = trace_graph(graph, scope, children.resolve(graph, scope))
            if city in tables.city_roots:
                annotate_city(flow, graph, children.graphs, tables)
        except ScriptError as exc:
            failures.append({"city": city, "script": script, "reason": str(exc)})
            continue
        counts["city_scripts"] += 1
        if flow["paths"] or flow["unplaced"]:
            flow.update(
                city={"id": city, "quests": list(quests)},
                member_bindings=[],
                floors=[],
                script_source=source.reference(),
                declared_suites=[],
            )
            flow["id"] = flow_id(flow)
            flows.append(flow)
    return (
        flows,
        declared,
        {
            "counts": dict(counts),
            "gaps": failures,
            "registry": registry.reference() if registry else None,
            "view_sources": {str(k): v for k, v in members.sources.items()},
        },
    )


def _referenced_media(flows: list[dict], archive: list[dict]) -> set[str]:
    tokens = set()
    for flow in flows:
        for node in (*flow["nodes"], *flow["unplaced"]):
            tokens.update(node.get("calls", ()))
            tokens.update(opening(node))
        tokens.update(ref["media"] for ref in flow["bubble_bindings"])
        tokens.update(ref["media"] for ref in flow["member_bindings"])
    for episode in archive:
        tokens.update(item["media"] for item in episode["entries"] if item.get("media"))
    return tokens


@dataclass(slots=True)
class Evidence:
    steps: dict[int, dict]
    flows: dict[str, dict]
    media: dict[str, dict]
    episodes: dict[int, dict]
    journey: dict[int, dict]
    diagnostics: dict
    legacy: dict[str, dict] = field(default_factory=dict)

    @classmethod
    def build(
        cls,
        assets: DataAssets,
        tables: GameplayTables,
        graph: QuestGraph,
        text: TextMap,
        story: list[dict],
        supplement: list[dict],
        extra: list[dict] = (),
        resources: Resources | None = None,
    ) -> Evidence:
        flows, declared, diagnostics = _scan(assets, tables)
        if resources and tables.city_files:
            named, diagnostics["city_graphs"] = legacy_flows(resources, tables)
            flows.extend(named)
        transitions = Transitions.build(flows, declared)
        archive = episodes(tables, text)
        steps = quest_steps(graph, tables, text, transitions)
        legacy, legacy_status = load_legacy(assets, graph)
        if legacy:
            legacy_status["listed_states"] = 1
            legacy_status["subquest_states"] = 1
        if legacy and resources:
            legacy_status["levels"] = load_levels(legacy, assets, resources)
            diagnostics["interaction_intervals"] = 1
        diagnostics["legacy"] = legacy_status
        index = LineIndex.build(story, supplement, extra)
        tokens = _referenced_media(flows, archive)
        tokens.update(legacy_tokens(legacy))
        step_index = {x["id"]: x for x in steps}
        if legacy:
            connect_visits(step_index, assets, tables, text, diagnostics)
            tokens.update(memory_tokens(steps))
        media = index.resolve_media(tokens, tables, text, story, legacy_catalog=bool(legacy and resources))
        journey = {
            key: {
                "id": key,
                "next": list(tables.journey_next.get(key, ())),
                "quests": list(tables.journey_quests.get(key, ())),
                **journey_details(tables, key),
            }
            for key in sorted(tables.journey_next.keys() | tables.journey_quests.keys())
        }
        diagnostics["data"] = {
            "revision": assets.revision,
            "manifest_sha256": assets.manifest_hash,
            "blocks": assets.blocks,
            "unavailable_blocks": assets.unavailable_blocks,
            "tables": {k: v.reference() for k, v in sorted(assets.tables.items())},
        }
        result = cls(
            step_index,
            {x["id"]: x for x in flows},
            media,
            {x["id"]: x for x in archive},
            journey,
            diagnostics,
            legacy,
        )
        diagnostics["condition_sources"] = condition_sources(result, assets)
        connect_progress(result, assets, tables)
        for key, links in mission_links(result.steps, result.episodes, legacy).items():
            result.steps[key]["legacy"] = links
        for key, marker in milestones(result, graph).items():
            result.journey[key]["milestone"] = marker
        for key, stages in upstream_states(result.steps, result.flows, transitions).items():
            result.steps[key]["upstream"] = stages
        for key, source in direct_continuations(result.steps, result.flows).items():
            result.steps[key]["from_previous"] = source
        return result

    def incoming(self, key: int):
        for term in self.steps[key]["completion"]["terms"]:
            for ref in term.get("incoming", ()):
                flow = self.flows[ref["flow"]]
                yield flow, flow["paths"][ref["path"]]

    def path_media(self, flow: dict, path: dict):
        nodes = {n["id"]: n for n in flow["nodes"]}
        for nid in path["nodes"]:
            for token in nodes[nid].get("calls", ()):
                yield self.media[token]
