"""Compare task-linked battle cues and independently ordered archive entries."""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass

from .legacy import (
    Battle,
    cue_tokens,
    direct,
    groups,
    linked_battles,
    opening_episodes,
    recording_battles,
    variants,
)


@dataclass(frozen=True, slots=True)
class Anchor:
    battle: Battle
    when: str
    task: int | None
    mission: int | None
    scope: str


def _common(index, archive: int):
    """Multiple battle variants are alternatives. Keep only cues shared at the same boundary."""
    options = list(variants(index.legacy, archive))
    first = options[0]
    for when in ("before", "after"):
        sequences = [getattr(b, when) for b in options]
        if when == "before":
            sequences = [tuple(reversed(cues)) for cues in sequences]
        common = []
        for values in zip(*sequences):
            if len(set(values)) != 1:
                break
            common.append(values[0])
        if common:
            if when == "before":
                common.reverse()
            yield when, first, tuple(common)


def _other_sources(index, positions: dict, keys: list[int], hits: dict) -> None:
    """A chapter's previous interlude or an optional board can also explain a replay block.

    Never promote a whole chain across resource groups or insert a board
    as the next regular battle. Require an uninterrupted sequence of at
    least two unique cues, with no numbered or title-based guess.
    """
    selected = set(keys)
    chapters = {n["chapter"] for n in index.journey.values() if n.get("milestone", {}).get("step") in selected}
    nearby = {
        n["milestone"]["step"] for n in index.journey.values() if "milestone" in n and n["chapter"] in chapters
    } - selected
    for key in [*keys, *sorted(nearby)]:
        for ref in index.steps[key].get("legacy", ()):
            if not direct(ref) or not (mission := ref.get("mission")):
                continue
            outside = key in nearby
            for battle in groups(index.legacy, mission, board=not outside):
                sequences = [("before", battle.before), ("after", battle.after)]
                if outside:
                    for stage in battle.trace(index.legacy).get("stages", ()):
                        if not stage["ordered"]:
                            continue
                        run = []
                        for token in cue_tokens(stage["calls"]):
                            if len(positions.get(token, ())) != 1:
                                if run:
                                    sequences.append(("during", tuple(run)))
                                run = []
                            else:
                                run.append(token)
                        if run:
                            sequences.append(("during", tuple(run)))
                for when, calls in sequences:
                    if (
                        len(calls) < 2
                        or len(set(calls)) != len(calls)
                        or any(len(positions.get(t, ())) != 1 for t in calls)
                    ):
                        continue
                    eid, start = positions[calls[0]][0]
                    if any(positions[t][0] != (eid, start + j) for j, t in enumerate(calls)):
                        continue
                    if outside and start != 0:
                        continue
                    for j in range(len(calls)):
                        if not hits.get((eid, start + j)):
                            hits[eid, start + j].append(
                                Anchor(battle, when, key, mission, "interlude" if outside else "board")
                            )


def _matching_intro(index, battle: Battle, token: str, eid: int, pos: int) -> bool:
    for stage in battle.trace(index.legacy).get("stages", ()):
        switch = stage.get("switch")
        if not switch or token not in tuple(f"perform:{n}" for n in switch["prefix"]):
            continue
        cues = cue_tokens(stage["calls"])
        start = pos - cues.index(token)
        entries = index.episodes[eid]["entries"]
        return start >= 0 and tuple(v["media"] for v in entries[start : start + len(cues)]) == cues
    return True


def archive_matches(index, episodes: list[int], keys: list[int]) -> dict[tuple[int, int], list[Anchor]]:
    """A shared ID proves a match at one occurrence only if it is unambiguous here.

    Do not carry an archive battle across a missing episode. A mission may
    straddle two episodes so match those anchors independently by exact ID.
    """
    if not index.legacy:
        return {}
    hits = defaultdict(list)
    positions = defaultdict(list)
    opening = set(opening_episodes(index.legacy, index.episodes))
    selected = set(episodes)
    adjacent = {}
    previous = None
    for eid, episode in index.episodes.items():
        if previous in selected and eid in selected and (tape := episode.get("tape")):
            if tape == index.episodes[previous].get("tape"):
                adjacent[previous] = eid
        previous = eid
    continuations = set()
    for eid in episodes:
        episode = index.episodes[eid]
        items = [e["media"] for e in episode["entries"]]
        for pos, token in enumerate(items):
            if token:
                positions[token].append((eid, pos))
        for pos, _ in recording_battles(episode, index.legacy):
            archive = episode["entries"][pos]["archive_id"]
            for when, battle, cues in _common(index, archive):
                start = pos - len(cues) if when == "before" else pos + 1
                # A battle may close one episode while its complete suffix
                # opens the next. Require both raw, adjacent rows of one tape.
                window = [(eid, j, token) for j, token in enumerate(items)]
                if when == "after" and start + len(cues) > len(items) and eid in adjacent:
                    other = adjacent[eid]
                    window.extend((other, j, e["media"]) for j, e in enumerate(index.episodes[other]["entries"]))
                portion = window[start : start + len(cues)]
                if start < 0 or tuple(t for _, _, t in portion) != cues:
                    continue
                for target_eid, j, _ in portion:
                    if target_eid != eid:
                        continuations.add((eid, archive, target_eid, j, when))
                    hits[target_eid, j].append(
                        Anchor(battle, when, None, None, "opening" if eid in opening else "archive")
                    )
    seen = set()
    for key in keys:
        for link in index.steps[key].get("legacy", ()):
            if not direct(link) and link.get("completed_by") and not link.get("other_steps"):
                continue
            for battle in linked_battles(index, link):
                for when in ("before", "during", "after"):
                    for token in getattr(battle, when):
                        if battle.archive and any(
                            token not in getattr(option, when) for option in variants(index.legacy, battle.archive)
                        ):
                            continue
                        if len(positions[token]) != 1 or battle.tokens.count(token) != 1:
                            continue
                        eid, pos = positions[token][0]
                        if when == "during" and not _matching_intro(index, battle, token, eid, pos):
                            continue
                        if (
                            "recording" in link
                            and eid != link["recording"]
                            and (link["recording"], battle.archive, eid, pos, when) not in continuations
                        ):
                            continue
                        if "matched_episode" in link and eid != link["matched_episode"]:
                            continue
                        scope = "condition" if direct(link) else "listed"
                        target = key if not link.get("other_steps") else None
                        if "matched_group" in link:
                            scope, target = "aligned", key
                        ref = Anchor(battle, when, target, link.get("mission"), scope)
                        if (eid, pos, ref) not in seen:
                            hits[eid, pos].append(ref)
                            seen.add((eid, pos, ref))
    _other_sources(index, positions, keys, hits)
    return dict(hits)


def _position(trace: dict, token: str):
    for offset, stage in enumerate(trace["stages"]):
        for cue in stage["calls"]:
            tokens = cue_tokens([cue])
            if token in tokens:
                return offset, cue, tokens.index(token)
    raise ValueError("找不到战斗中的演出节点")


def _precedes(legacy: dict, battle: Battle, a: str, b: str) -> bool | None:
    if a == b or any(battle.tokens.count(t) != 1 for t in (a, b)):
        return None
    if a not in battle.during or b not in battle.during:
        return battle.tokens.index(a) < battle.tokens.index(b)
    trace = battle.trace(legacy)
    first, left, x = _position(trace, a)
    second, right, y = _position(trace, b)
    if first != second:
        # A main-graph callback could run while an area is active.
        return first < second if first and second else None
    if left == right:
        return x < y
    before = right["node"] in left.get("before", ()) or left["node"] in _waited_calls(right)
    after = left["node"] in right.get("before", ()) or right["node"] in _waited_calls(left)
    return before if before != after else None


def _waited_calls(cue):
    return {v["after"]["node"] for group in cue.get("waits", ()) for v in group["inputs"] if v["after"]["ids"]}


def compare_pairs(index, episodes: list[int], hits: dict) -> list[dict]:
    """Compare neighboring media using only the order from that same battle."""
    pairs = []
    for eid in episodes:
        entries = index.episodes[eid]["entries"]
        for pos, (first, second) in enumerate(zip(entries, entries[1:])):
            a, b = first["media"], second["media"]
            if not a or not b:
                continue
            left = {v.battle.event: v.battle for v in hits.get((eid, pos), ())}
            common = left.keys() & {v.battle.event for v in hits.get((eid, pos + 1), ())}
            if not common:
                continue
            directions = {_precedes(index.legacy, left[n], a, b) for n in common}
            status = "agrees" if directions == {True} else "conflict" if directions == {False} else "ambiguous"
            pairs.append({"episode": eid, "position": pos, "battles": sorted(common), "status": status})
    return pairs


def _between_interactions(index, stage, left, right, archive, existing):
    """Only add interactions proven to finish inside one pair of adjacent replay entries.

    The right callback's path supplies the order, but each link must also
    survive the cut test in the target's own after list. No asset-ID sorting.
    """
    if not stage.get("interactions") or stage.get("switch") or left == right:
        return None
    bounds = []
    for token in (left, right):
        matches = [c for c in stage["calls"] if token in cue_tokens([c])]
        if len(matches) != 1:
            return None
        bounds.append(matches[0])
    a, b = bounds
    if a["node"] not in b.get("after", ()):
        return None
    bridge = {c["node"]: c for c in existing}
    candidates = {c["node"]: c for c in stage["interactions"]}
    if len(candidates) != len(stage["interactions"]) or not bridge.keys().isdisjoint(candidates):
        return None
    known = {c["node"]: c for c in stage["calls"]}
    known.update(candidates)
    for node in b["after"]:
        cue = candidates.get(node)
        if (
            not cue
            or a["node"] not in cue.get("after", ())
            or cue.get("waits")
            or not cue["macro"]["requires_interaction"]
            or len(cue.get("ids", ())) != 1
        ):
            continue
        token = cue_tokens([cue])[0]
        if token in archive or not index.media[token].get("lines") or not index.media[token].get("dialogue"):
            continue
        bridge[node] = {
            "node": node,
            "tokens": [token],
            "macro": cue["macro"],
            "after": cue["after"],
            "before": b["node"],
            "triggers": cue.get("triggers", []),
        }
    if len(bridge) == len(existing):
        return None
    order = [k for k in b["after"] if k in bridge]
    if (
        len(order) != len(bridge)
        or len(set(order)) != len(order)
        or any(
            prev not in known[dest].get("after", ()) and dest not in known[prev].get("before", ())
            for prev, dest in zip([a["node"], *order], order)
        )
    ):
        return None
    return [bridge[k] for k in order]


def ordered_layers(stage: dict, calls: list[dict]) -> list[list[dict]]:
    """Split only at cuts where every earlier cue provably precedes every later cue.

    A common prefix can open multiple interactions. Topological depth alone
    would also order unrelated calls, so check all pairs across each cut.
    """
    if stage["ordered"] or len(calls) <= 1:
        return [[call] for call in calls]
    chosen = {item["node"] for item in calls}
    successors = {
        c["node"]: chosen.intersection(c.get("before", ())) for c in stage["calls"] if c["node"] in chosen
    }
    for cue in stage["calls"]:
        if cue["node"] in chosen:
            for source in _waited_calls(cue).intersection(successors):
                successors[source].add(cue["node"])
    if (len(chosen) != len(calls) or successors.keys() != chosen
            or any(k in successors[v] for k, targets in successors.items() for v in targets)):
        return [calls]
    # A valid cut must strictly decrease successor counts across it.
    ordered = sorted(calls, key=lambda r: -len(successors[r["node"]]))
    common = chosen.copy()
    earlier = set()
    layers = []
    start = 0
    for i, row in enumerate(ordered, 1):
        node = row["node"]
        chosen.remove(node)
        earlier.add(node)
        common.intersection_update(successors[node])
        if chosen <= common and not any(successors[v] & earlier for v in chosen):
            layers.append(ordered[start:i])
            start = i
    return layers


def ordered_subset(stage: dict, calls: list[dict]) -> list[dict] | None:
    """An unrelated timeline can make the area unordered while all visible chats form a chain."""
    layers = ordered_layers(stage, calls)
    return [layer[0] for layer in layers] if all(len(layer) == 1 for layer in layers) else None


def between_entries(index, episodes: list[int], hits: dict) -> list[dict]:
    """Place extra dialogue between two adjacent, independently confirmed anchors.

    Interpolate only inside one unambiguous commission battle. Replays
    themselves remain untouched. Keep unresolved parallel calls separate.
    """
    archive = {e["media"] for eid in episodes for e in index.episodes[eid]["entries"]}
    result = []
    for (eid, pos), left in hits.items():
        right = hits.get((eid, pos + 1), ())
        expanded = getattr(index, "diagnostics", {}).get("interaction_intervals") == 1
        pairs = {
            (a.battle, a.task, a.scope)
            for a in left
            for b in right
            if a.scope == b.scope
            and (a.scope == "condition" or expanded and a.scope == "interlude")
            and a.mission
            and a.mission == b.mission
            and a.task == b.task
            and a.battle == b.battle
        }
        if len(pairs) != 1:
            continue
        battle, task, scope = pairs.pop()
        if scope == "interlude" and not any(
            direct(link) and battle in linked_battles(index, link) for link in index.steps[task].get("legacy", ())
        ):
            continue
        entries = index.episodes[eid]["entries"]
        a, b = entries[pos]["media"], entries[pos + 1]["media"]
        if not battle.during or not _precedes(index.legacy, battle, a, b):
            continue
        for stage in battle.trace(index.legacy)["stages"]:
            calls = []
            for cue in stage["calls"]:
                between = [
                    t
                    for t in cue_tokens([cue])
                    if t not in archive
                    and index.media[t]["lines"]
                    and _precedes(index.legacy, battle, a, t)
                    and _precedes(index.legacy, battle, t, b)
                ]
                if between:
                    call = {"node": cue["node"], "tokens": between}
                    call.update({k: cue[k] for k in ("triggers", "transfer", "choice", "waits") if k in cue})
                    calls.append(call)
            combined = _between_interactions(index, stage, a, b, archive, calls) if expanded else None
            if combined:
                calls = combined
            elif scope == "interlude":
                continue
            if calls:
                ordered = combined or ordered_subset(stage, calls)
                result.append(
                    {
                        "episode": eid,
                        "position": pos,
                        "task": task,
                        "event": battle.event,
                        "area": stage["area"],
                        "ordered": ordered is not None,
                        "calls": ordered or calls,
                    }
                )
    return result


def unlock_intervals(index, plan) -> list[dict]:
    """Separate adjacent tape unlocks from evidence of when dialogue ran.

    Only use two single completion gates on the same proven track. Reject
    gaps, backtracking, incomplete tracks and ambiguous commission owners.
    """
    locations = {}
    for track, steps in enumerate(plan.tracks):
        for offset, key in enumerate(steps):
            locations.setdefault(key, []).append((track, offset))
    owners = defaultdict(list)
    for key, step in index.steps.items():
        for ref in step.get("legacy", ()):
            if (
                ref.get("mission")
                and "condition" in ref
                and ref.get("condition_kind", 3014) == 3014
                and step["completion"]["logic"] == "single"
            ):
                owners[ref["mission"]].append(key)
    selected = set(plan.episodes)
    previous = None
    results = []
    for eid, episode in index.episodes.items():
        if eid not in selected or eid not in index.steps or not episode.get("tape"):
            previous = None
            continue
        gate = index.steps[eid]["completion"]
        term = gate["terms"][0] if gate["logic"] == "single" else {}
        if term.get("kind") != 3014 or term.get("state") != 3:
            previous = None
            continue
        target = term["quest"]
        if target not in locations and len(owners[target]) == 1:
            target = owners[target][0]
        if len(locations.get(target, ())) != 1:
            previous = None
            continue
        track, offset = locations[target][0]
        if previous:
            prior, tape, previous_track, left = previous
            if tape == episode["tape"] and track == previous_track and left <= offset:
                results.append(
                    {
                        "previous": prior,
                        "episode": eid,
                        "from": plan.tracks[track][left],
                        "to": target,
                        "steps": plan.tracks[track][left + 1 : offset + 1],
                    }
                )
        previous = eid, episode["tape"], track, offset
    return results


def replay_trigger(index, records, token: str) -> dict | None:
    """Only one direct in-battle occurrence can supply a condition for a replay item."""
    direct = [a for a in records if a.scope == "condition"]
    if len(direct) != 1 or direct[0].when != "during" or not direct[0].mission:
        return None
    hit = direct[0]
    if hit.battle.tokens.count(token) != 1:
        return None
    for stage in hit.battle.trace(index.legacy).get("stages", ()):
        if "switch" in stage:
            continue
        for cue in stage["calls"]:
            if (cue.get("triggers") or cue.get("transfer")) and token in cue_tokens([cue]):
                return {
                    "task": hit.task,
                    "mission": hit.mission,
                    "event": hit.battle.event,
                    "level": hit.battle.level,
                    "area": stage["area"],
                    "node": cue["node"],
                    "triggers": cue.get("triggers", []),
                    **({"transfer": cue["transfer"]} if "transfer" in cue else {}),
                }
    return None


def old_report(index, plan, keys: list[int]) -> dict:
    if not index.legacy:
        return {}
    hits = archive_matches(index, plan.episodes, keys)
    links = {key: index.steps[key]["legacy"] for key in keys if index.steps[key].get("legacy")}
    if not links and not hits:
        return {}
    by_scope = defaultdict(int)
    witnesses = []
    pairs = compare_pairs(index, plan.episodes, hits)
    for (eid, pos), records in sorted(hits.items()):
        best = next(
            scope
            for scope in ("condition", "opening", "archive", "interlude", "aligned", "listed", "board")
            if any(a.scope == scope for a in records)
        )
        by_scope[best] += 1
        witnesses.append(
            {
                "episode": eid,
                "position": pos,
                "scope": best,
                "battles": sorted({a.battle.event for a in records}),
                "tasks": sorted({a.task for a in records if a.task}),
                "missions": sorted({a.mission for a in records if a.mission}),
                "sides": sorted({a.when for a in records}),
            }
        )
        if trigger := replay_trigger(index, records, index.episodes[eid]["entries"][pos]["media"]):
            witnesses[-1]["level_cue"] = trigger
    return {
        "legacy": {
            "steps": list(links),
            "entries": len(hits),
            "by_scope": dict(by_scope),
            "battle_pairs": dict(Counter(pair["status"] for pair in pairs)),
            "pairs": pairs,
            "between_entries": between_entries(index, plan.episodes, hits),
            "unlock_intervals": unlock_intervals(index, plan),
            "journey": plan.milestones,
            "shared_missions": sorted(
                {link["mission"] for ll in links.values() for link in ll if link.get("other_steps")}
            ),
            "witnesses": witnesses,
        }
    }
