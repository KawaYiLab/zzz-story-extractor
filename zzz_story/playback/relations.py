"""Relate a completion predicate to incoming transitions, not to the target state's contents."""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field

from ..clean import catalog_text
from ..sources.playback_tables import GameplayTables
from ..story.quests import QuestGraph
from ..textmap import TextMap

_GROUP_SUITE = re.compile(r"GroupID:(\d+)\|SuiteDisk:(\d+)")
_GROUP_VARIABLE = re.compile(r"GroupID:(\d+)\|Var:(\d+)")
_QUEST_STATE = re.compile(r"ID:(\d+)\|State:(\d+)")
_FLOOR = re.compile(r"FloorID:(\d+)")
_CITY = re.compile(r"hall_game_id:(\d+)")


def condition(expression: str, tables: GameplayTables) -> dict:
    result = {"expression": expression, "logic": "unknown", "terms": []}
    if not expression or not re.fullmatch(r"\d+(?:[&|]\d+)*", expression):
        return result
    if "&" in expression and "|" in expression:
        return result
    result["logic"] = "any" if "|" in expression else "all" if "&" in expression else "single"
    for token in re.split("[&|]", expression):
        key = int(token)
        term = {"id": key}
        result["terms"].append(term)
        if not (entry := tables.conditions.get(key)):
            continue
        args = entry.arguments
        term.update(kind=entry.kind, arguments=args)
        if entry.kind == 3537 and (match := _GROUP_SUITE.fullmatch(args)):
            term.update(group=int(match[1]), suite=int(match[2]))
        elif entry.kind in {3415, 3416} and (match := _GROUP_VARIABLE.fullmatch(args)):
            term.update(group=int(match[1]), variable=int(match[2]))
        elif entry.kind == 3014 and (match := _QUEST_STATE.fullmatch(args)):
            term.update(quest=int(match[1]), state=int(match[2]))
        elif entry.kind == 3551 and (match := _FLOOR.fullmatch(args)):
            term.update(floor=int(match[1]))
        elif entry.kind == 3311 and (match := _CITY.fullmatch(args)):
            term.update(hall=int(match[1]))
    return result


def path_calls(flow: dict, path: dict) -> list[str]:
    nodes = {item["id"]: item for item in flow["nodes"]}
    return [token for nid in path["nodes"] for token in nodes[nid].get("calls", ())]


def flow_id(flow: dict) -> str:
    # The same script may be selected by different groups or suites.
    if "city" in flow:
        return f"city:{flow['city']['id']}:{flow['script']}"
    if parent := flow.get("parallel"):
        return f"{flow['group']}:{flow['suite']}:{parent['caller']['name']}:{parent['node']}:{flow['script']}"
    return f"{flow['group']}:{flow['suite']}:{flow['script']}"


@dataclass(slots=True)
class Transitions:
    incoming: dict[tuple[int, int], list[dict]] = field(default_factory=lambda: defaultdict(list))
    writes: dict[tuple[int, int], list[dict]] = field(default_factory=lambda: defaultdict(list))
    phases: dict[int, list[dict]] = field(default_factory=lambda: defaultdict(list))
    city: dict[int, list[dict]] = field(default_factory=lambda: defaultdict(list))

    @classmethod
    def build(cls, flows: list[dict], declared: set[tuple[int, int]]) -> Transitions:
        result = cls()
        for flow in flows:
            nodes = {n["id"]: n for n in flow["nodes"]}
            group = flow["group"]
            for index, path in enumerate(flow["paths"]):
                ref = {"flow": flow_id(flow), "path": index}
                first = nodes[path["nodes"][0]]
                last = nodes[path["nodes"][-1]]
                if "city" in flow:
                    for key in flow["city"]["quests"]:
                        result.city[key].append(ref)
                    continue
                if first["kind"] == "OnQuestPhaseChange":
                    quest = first.get("inputs", {}).get("QuestID")
                    if type(quest) is int and quest > 0:
                        result.phases[quest].append(ref)
                target = last.get("to_suite") or last.get("nested", {}).get("parallel_target")
                # A later SwitchToSuite can repeat a SetSuiteIndex. Keep the
                # continuation visible, without making its calls prerequisites
                # of an earlier write to the very same state.
                if target and (group, target) in declared and not any(
                    nodes[key].get("to_suite") == target
                    and nodes[key]["kind"] == "SetSuiteIndex"
                    and edge[1] != "Fail"
                    for key, edge in zip(path["nodes"], path.get("edges", ()))
                ):
                    result.incoming[group, target].append(ref)
                if "to_variable" in last:
                    result.writes[group, last["to_variable"]].append(ref)
        return result


def quest_steps(
    graph: QuestGraph,
    tables: GameplayTables,
    text: TextMap,
    transitions: Transitions,
) -> list[dict]:
    journey = defaultdict(list)
    for node, parents in tables.journey_quests.items():
        for parent in parents:
            journey[parent].append(node)
    children = defaultdict(list)
    for key, (owner, position) in tables.subquests.items():
        children[owner].append({"id": key, "position": position})
    steps = []
    for chain in graph.chains():
        for offset, quest in enumerate(chain):
            key = quest.id
            before, end = tables.expressions.get(key, ("", ""))
            parent = tables.parents.get(key)
            phase = transitions.phases.get(key, [])
            city = transitions.city.get(key, [])
            if not (
                parent
                or before
                or end
                or phase
                or city
                or quest.previous
                or quest.following
                or key in children
                or key in tables.subquests
            ):
                continue
            activation = condition(before, tables)
            city_path = {}
            if key in tables.city_labels and quest.previous is not None and quest.following is not None:
                city_path = {
                    "city_path": {
                        "previous": list(quest.previous),
                        "next": list(quest.following),
                        "label_key": tables.city_labels[key],
                    }
                }
            completion = condition(end, tables)
            for term in completion["terms"]:
                if "suite" in term:
                    term["incoming"] = transitions.incoming.get((term["group"], term["suite"]), [])
                elif "variable" in term:
                    term["incoming"] = transitions.writes.get((term["group"], term["variable"]), [])
            steps.append(
                {
                    "id": key,
                    "chain": chain[0].id,
                    "offset": offset,
                    "parent": parent,
                    **city_path,
                    **({"city_targets": list(tables.city_targets[key])} if key in tables.city_targets else {}),
                    "resource_groups": list(tables.parent_resources.get(parent, ())),
                    "open_start": quest.previous == (),
                    "open_end": quest.following == (),
                    "subquests": sorted(children.get(key, ()), key=lambda child: child["position"]),
                    "parent_name": catalog_text(text.get(graph.nodes[parent].name_key))
                    if parent in graph.nodes
                    else "",
                    "journey_nodes": journey.get(parent, []),
                    "floor": tables.floors.get(key),
                    **({"big_scene": tables.big_scene[key]} if key in tables.big_scene else {}),
                    "activation": activation,
                    "completion": completion,
                    "phase_events": phase,
                    "city_events": city,
                }
            )
    return steps


def episodes(tables: GameplayTables, text: TextMap) -> list[dict]:
    """Replay episode arrays identify ordered entries, including non-GalGame resources."""
    result = []
    for key, item in tables.episodes.items():
        entries = []
        for archive_id in item.archive_ids:
            pid = tables.archive.get(archive_id)
            # Some entries refer to battles. Do not reinterpret them as a
            # performance just because the bare number happens to exist.
            entry = {"archive_id": archive_id, "media": f"perform:{pid}" if pid else None}
            if not pid and archive_id in tables.battles:
                entry["battle_name_key"] = tables.battles[archive_id]
            title_key = tables.archive_titles.get(archive_id) if pid else entry.get("battle_name_key")
            if title_key and (title := catalog_text(text.get(title_key))):
                entry.update(name_key=title_key, name=title)
            descriptions = tables.archive_descriptions if pid else tables.battle_descriptions
            description_key = descriptions.get(archive_id)
            if description_key and (description := catalog_text(text.get(description_key))):
                entry.update(description_key=description_key, description=description)
            entries.append(entry)
        episode = {
            "id": key,
            "name_key": item.name_key,
            "name": catalog_text(text.get(item.name_key)),
            "entries": entries,
        }
        if item.number_key:
            episode.update(number_key=item.number_key, number=catalog_text(text.get(item.number_key)))
        if item.tape_id:
            episode["tape_id"] = item.tape_id
        if tape := tables.tapes.get(item.tape_id):
            episode["tape"] = {
                "id": item.tape_id,
                "name_key": tape.name_key,
                "name": catalog_text(text.get(tape.name_key)),
                "chapter_key": tape.chapter_key,
                "chapter": catalog_text(text.get(tape.chapter_key)),
                "resource_groups": list(tape.resources),
            }
        result.append(episode)
    return result
