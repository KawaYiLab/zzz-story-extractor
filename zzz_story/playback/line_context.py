"""Resolve an exact line to a replay position or a verified city or battle prerequisite."""

from __future__ import annotations

from dataclasses import dataclass

from ..reader import CorpusReader
from ..story.routes import select_route
from .branch_scenes import conversation_sources
from .city_navigation import opening
from .city_timeline import city_cues
from .detour_scenes import comparison_sources
from .evidence import Evidence
from .legacy_order import archive_matches, between_entries
from .level_dialogue import task_dialogue
from .script_notes import note_ids
from .voice import reading


def _mentions(item: dict, line: str) -> bool:
    return line in item["lines"] or any(
        line in tip.get("lines", {}).values()
        for proof in item.get("dialogue", {}).values()
        for tip in proof.get("loading", ())
    )


def _focused(row: dict) -> bool:
    return row.get("_focus") or any(
        isinstance(label, dict) and label.get("_focus") for _, label in row.get("_after", ())
    )


@dataclass(frozen=True, slots=True)
class Occurrence:
    episode: int
    position: int
    previous: str | None
    following: str | None
    battle: int | None = None


@dataclass(frozen=True, slots=True)
class Prerequisite:
    step: int
    mission: int
    battle: int
    previous: str


@dataclass(frozen=True, slots=True)
class CityPrerequisite:
    step: int
    graph: int
    previous: str
    node: int
    routes: tuple[str, ...]


def city_predecessors(index: Evidence, token: str) -> tuple[CityPrerequisite, ...]:
    """Keep one direct predecessor per occurrence. Never order occurrences from different tasks."""
    hits = []
    for flow in index.flows.values():
        if "city" not in flow or not any(
            token in n.get("calls", ()) or token in opening(n) for n in flow["nodes"]
        ):
            continue
        for cue in city_cues(flow).values():
            if token in cue.get("interaction", {}).get("opening", {}).get("calls", ()):
                return ()
            if token not in cue["calls"]:
                continue
            quests = flow["city"]["quests"]
            if len(quests) != 1 or quests[0] not in index.steps or cue["calls"] != [token]:
                return ()
            prior = cue.get("after", {}).get("calls", [])
            if wait := cue.get("wait"):
                prior = [t for item in wait["inputs"] for t in item.get("calls", ())]
            if len(prior) != 1 or prior[0] == token or prior[0] not in index.media:
                return ()
            allowed = {flow["paths"][i].get("route") for i in cue["paths"]}
            routes = tuple(s for s in ("F", "M") if None in allowed or s in allowed)
            hits.append(CityPrerequisite(quests[0], flow["city"]["id"], prior[0], cue["node"], routes))
    return tuple(hits)


def city_prerequisite(index: Evidence, token: str) -> CityPrerequisite | None:
    """A reused line or a separate sequence arm has no unique preceding city call."""
    hits = city_predecessors(index, token)
    return hits[0] if len(hits) == 1 else None


def prerequisite(index: Evidence, token: str) -> Prerequisite | None:
    """A forced callback within one directly required mission need not be adjacent."""
    if not token.startswith(("ongoing:", "perform:")) or not index.legacy:
        return None
    hits = [c for c in task_dialogue(index, index.steps) if c["media"] == token]
    if len(hits) != 1 or not hits[0]["after"]:
        return None
    cue = hits[0]
    previous = cue["after"][-1]["tokens"][-1]
    if previous == token or previous not in index.media:
        return None
    return Prerequisite(cue["step"], cue["mission"], cue["event"], previous)


def occurrences(index: Evidence, tokens: set[str]) -> list[Occurrence]:
    result = []
    for eid, episode in index.episodes.items():
        media = [v["media"] for v in episode["entries"]]
        for n, token in enumerate(media):
            if token in tokens:
                # Never walk over a battle, unknown entry, or chapter boundary.
                before = media[n - 1] if n else None
                after = media[n + 1] if n + 1 < len(media) else None
                result.append(Occurrence(eid, n, before, after))
    if not result and index.legacy and any(t.startswith("perform:") for t in tokens):
        # Some short transition cards occur only inside a battle. To use
        # replay neighbours, require two anchors in the very same mission.
        episodes = list(index.episodes)
        hits = archive_matches(index, episodes, list(index.steps))
        for group in between_entries(index, episodes, hits):
            eid, n = group["episode"], group["position"]
            entries = index.episodes[eid]["entries"]
            for call in group["calls"]:
                for token in call["tokens"]:
                    if token in tokens:
                        result.append(
                            Occurrence(eid, n, entries[n]["media"], entries[n + 1]["media"], group["event"])
                        )
    return result


@dataclass(slots=True)
class LineContext:
    source: dict
    tokens: list[str]
    rows: list[dict]
    occurrence: Occurrence | None
    required: Prerequisite | CityPrerequisite | None = None
    city_alternatives: tuple[CityPrerequisite, ...] = ()
    conversation: tuple[str, ...] = ()

    def project(self, index: Evidence, side: str) -> tuple[list[str], dict]:
        key = self.source["line_id"]
        selected = {row["line_id"]: row for row in select_route(self.rows, side)}
        if key not in selected:
            return [], {}
        selected[key] = {**selected[key], "_focus": True}
        # A shared file can have a gender-specific jump. Test the actual
        # projection before showing any neighbouring context.
        matches = [
            token
            for token in self.tokens
            if any(_focused(row) for row in reading(index.media[token], selected, side))
        ]
        return matches, selected


def resolve_line(reader: CorpusReader, index: Evidence, line: str, *, context: bool, evidence=False) -> LineContext:
    """A scene or a matching string must never substitute for a real line reference."""
    tokens = [t for t, m in index.media.items() if _mentions(m, line)]
    wanted = set(tokens)
    position = None
    prior = None
    alternatives = ()
    conversation = ()
    if context and len(tokens) == 1:
        positions = occurrences(index, wanted)
        if len(positions) == 1:
            position = positions[0]
            wanted.update(t for t in (position.previous, position.following) if t)
        elif not positions:
            battle = prerequisite(index, tokens[0])
            city = city_predecessors(index, tokens[0])
            if not battle and len(city) > 1:
                alternatives = city
                wanted.update(c.previous for c in alternatives)
            elif bool(battle) != bool(city):
                prior = battle or city[0]
                wanted.add(prior.previous)
            elif not battle and not city:
                conversation = conversation_sources(index, token=tokens[0])
                wanted.update(conversation)
    if (context or evidence) and len(tokens) == 1:
        wanted.update(comparison_sources(index, tokens[0]))
    need = {line}
    for token in wanted:
        need.update(index.media[token]["lines"])
        if "dialogue_gap" in index.media[token]:
            need.update(note_ids(index.media[token]))
    records = {}
    for name in ("story.jsonl", "supplement.jsonl", "extra.jsonl"):
        for row in reader.rows(name):
            key = row["line_id"]
            if key not in need:
                continue
            if key in records:
                raise ValueError(f"原文 ID 重复 {key}")
            records[key] = row
    if line not in records:
        raise ValueError(f"查无原文行 {line}")
    if need != records.keys():
        raise ValueError("演出引用的原文不完整")
    return LineContext(records[line], tokens, list(records.values()), position, prior, alternatives, conversation)
