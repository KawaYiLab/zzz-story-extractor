"""Merge the task tracks of a chapter with the replay catalogue.

Both orders come from the configuration. A performance called on a step ties the two together, and an episode
unlocks no earlier than its last scene. A replay entry without a call keeps its place among the other entries.
Which of the surrounding targets it belongs to stays a range.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field

from .plan import events, gate, optional_calls

_ADVANCING = {"completion", "upstream", "entry", "phase", "city"}


@dataclass(frozen=True, slots=True)
class Entry:
    number: int
    episode: int
    position: int
    media: str | None


@dataclass(slots=True)
class Item:
    """One step or one run of uncalled replay entries."""

    step: int | None = None
    entries: list[Entry] = field(default_factory=list)
    after: int | None = None
    before: int | None = None

    @property
    def basis(self) -> str:
        if self.step is None:
            return "replay_order"
        return "script_call" if self.entries else "task_order"


@dataclass(slots=True)
class Sequence:
    items: list[Item]
    steps: list[int]
    # step -> performances it also calls, although the catalogue lists them elsewhere
    elsewhere: dict[int, list[str]]
    # a track without any replay evidence has no known place beside the others
    loose: list[list[int]]


def replay_entries(index, plan) -> list[Entry]:
    pairs = [(eid, pos, e["media"]) for eid in plan.episodes for pos, e in enumerate(index.episodes[eid]["entries"])]
    return [Entry(n, *pair) for n, pair in enumerate(pairs)]


def step_media(index, key: int) -> list[str]:
    """Performances on the paths that lead into or complete a step. Nearby interactions are left out."""
    return list(dict.fromkeys(t for e in events(index, key) if e.role in _ADVANCING for t in e.calls))


def scene_links(
    index, steps: list[int], chapter: str, tokens: set[str] | None = None, flows: dict[str, dict] | None = None
) -> dict[str, list[int]]:
    """Dialogue bound to people, objects and areas in the scenes of a step. It has a place, but no order.

    The scene a step starts in is preferred to the scene it leads to. Sharing only a floor is not a link.
    """
    scopes = {"source": defaultdict(list), "destination": defaultdict(list)}
    direct = set()
    for key in steps:
        keys = [key, *(child["id"] for child in index.steps[key]["subquests"])]
        for call in optional_calls(index, keys, chapter, tokens=tokens, flows=flows):
            if call.source in scopes:
                scopes[call.source][call.token].append(key)
        for event in (e for k in keys for e in events(index, k)):
            direct.update(event.calls)
            for token in (*event.conditional_calls, *(b["media"] for b in event.flow["bubble_bindings"])):
                scopes["source"][token].append(key)
    found = {**scopes["destination"], **scopes["source"]}
    return {token: list(dict.fromkeys(keys)) for token, keys in found.items() if token not in direct}


def _increasing(pairs: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """The longest selection in which later steps play later entries. One entry belongs to one step."""
    best = []
    for number, pair in enumerate(pairs):
        head = max((best[n] for n in range(number) if pairs[n][1] < pair[1]), key=len, default=[])
        best.append([*head, pair])
    return max(best, key=len, default=[])


def _gates(index, plan, last: dict[int, int]) -> dict[int, int]:
    result = {}
    for eid in plan.episodes:
        if eid in index.steps and (target := gate(index.steps[eid])):
            result[eid] = last.get(target, target)
    return result


def _ordered_tracks(plan, entries, calls, gates) -> tuple[list[list[int]], list[list[int]]]:
    first = {}
    for entry in entries:
        first.setdefault(entry.media, entry.number)
    ends = {}
    for entry in entries:
        if entry.episode in gates:
            ends[gates[entry.episode]] = entry.number
    placed, loose = [], []
    for track in plan.tracks:
        seen = [first[t] for k in track for t in calls[k] if t in first]
        seen.extend(ends[k] for k in track if k in ends)
        (placed if seen else loose).append((min(seen, default=0), track))
    return [t for _, t in sorted(placed, key=lambda p: p[0])], [t for _, t in loose]


def chapter_sequence(index, plan) -> Sequence:
    entries = replay_entries(index, plan)
    calls = {k: step_media(index, k) for track in plan.tracks for k in track}
    last = {index.steps[k]["parent"]: k for track in plan.tracks for k in track}
    gates = _gates(index, plan, last)
    tracks, loose = _ordered_tracks(plan, entries, calls, gates)
    steps = [k for track in tracks for k in track]
    if not steps:
        return Sequence([Item(entries=[e]) for e in entries], [], {}, loose)
    at = {k: n for n, k in enumerate(steps)}
    first = {}
    for entry in entries:
        if entry.media:
            first.setdefault(entry.media, entry.number)
    pairs = sorted({(at[k], first[t]) for k in steps for t in calls[k] if t in first})
    chosen = _increasing(pairs)
    owner = {number: step for step, number in chosen}
    elsewhere = defaultdict(list)
    for step, number in pairs:
        if (step, number) not in chosen:
            elsewhere[steps[step]].append(entries[number].media)

    # Upper bounds only matter for entries without a call of their own.
    limits = {eid: at[k] for eid, k in gates.items() if k in at}
    silent = [not any(events(index, k)) for k in steps]
    inside = defaultdict(list)
    for number, step in owner.items():
        inside[step].append(entries[number])
    runs = defaultdict(list)
    for entry in entries:
        if entry.number not in owner:
            low = max((s for n, s in owner.items() if n < entry.number), default=0)
            later = [s for n, s in owner.items() if n > entry.number]
            ceilings = [limits[e.episode] for e in entries[entry.number :] if e.episode in limits]
            high = max(low, min([*later, *ceilings], default=len(steps) - 1))
            runs[low, high].append(entry)
    waiting = defaultdict(list)
    previous = 0
    for (low, high), group in sorted(runs.items(), key=lambda pair: pair[1][0].number):
        # Steps with a readable script would show the call, so only targets without one can hold these entries.
        # Within them the middle of each share is the least wrong guess. The page always states the range.
        hosts = [n for n in range(low, high + 1) if silent[n]] or [low]
        for number, entry in enumerate(group):
            host = max(previous, hosts[(2 * number + 1) * len(hosts) // (2 * len(group))])
            previous = host
            while host + 1 < len(steps) and host < high and silent[host] and silent[host + 1]:
                if index.steps[steps[host]]["parent"] != index.steps[steps[host + 1]]["parent"]:
                    break
                host += 1
            waiting[host].append((entry, steps[low], steps[high]))
    items = []
    for number, key in enumerate(steps):
        items.append(Item(key, sorted(inside[number], key=lambda e: e.number)))
        for entry, low, high in waiting[number]:
            if items[-1].step is None and (items[-1].after, items[-1].before) == (low, high):
                items[-1].entries.append(entry)
            else:
                items.append(Item(entries=[entry], after=low, before=high))
    return Sequence(items, steps, dict(elsewhere), loose)
