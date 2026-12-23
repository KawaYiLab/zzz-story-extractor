"""Trace unique intermediate states without crossing another task's completion boundary."""

from __future__ import annotations

from collections import defaultdict

from .relations import Transitions


def direct_continuations(steps: dict[int, dict], flows: dict[str, dict]) -> dict[int, dict]:
    """Distinguish an immediate handoff from other ways into the same target.

    A state can also be reached from a different entrance, after reloading or
    after intervening events. Keep those routes. Only mark the direct match
    when two consecutive objectives have single, witnessed state targets.
    """
    positions = {(s["chain"], s["offset"]): s for s in steps.values()}
    result = {}
    for key, step in steps.items():
        previous = positions.get((step["chain"], step["offset"] - 1))
        if not previous or any(s["completion"]["logic"] != "single" for s in (previous, step)):
            continue
        start, end = (s["completion"]["terms"][0] for s in (previous, step))
        if not start.get("suite") or not end.get("suite") or not start["incoming"]:
            continue
        if start["group"] != end["group"] or start["suite"] == end["suite"]:
            continue
        sources = {flows[ref["flow"]]["suite"] for ref in end["incoming"]}
        if len(sources) > 1 and 0 not in sources and start["suite"] in sources:
            result[key] = {"step": previous["id"], "group": start["group"], "suite": start["suite"]}
    return result


def upstream_states(steps: dict[int, dict], flows: dict[str, dict], transitions: Transitions) -> dict[int, list]:
    """Return stages before the final incoming state, in direction of play.

    Each hop must have one source state. A previous step's target may begin
    the sequence but a fork, cycle or different objective ends the search.
    Do not order arbitrary stages by their numeric index or by the file.
    """
    owners = defaultdict(set)
    for key, step in steps.items():
        for term in step["completion"]["terms"]:
            if "suite" in term:
                owners[term["group"], term["suite"]].add(key)

    def unique_source(refs: list[dict]) -> tuple[int, int] | None:
        sources = {(flows[r["flow"]]["group"], flows[r["flow"]]["suite"]) for r in refs}
        if len(sources) != 1:
            return None
        source = sources.pop()
        return source if source[1] else None

    result = {}
    for key, step in steps.items():
        if step["completion"]["logic"] != "single":
            continue
        term = step["completion"]["terms"][0]
        if "suite" not in term:
            continue
        state = unique_source(term["incoming"])
        if not state:
            continue
        visited = {(term["group"], term["suite"])}
        stages = []
        while state not in visited and state not in owners:
            visited.add(state)
            refs = transitions.incoming.get(state, [])
            prev = unique_source(refs)
            if not prev:
                break
            if prev in visited:
                stages.clear()
                break
            if key in owners.get(prev, set()):
                break
            stages.append({"group": prev[0], "suite": prev[1], "target": state[1], "incoming": refs})
            state = prev
        if not stages:
            continue
        if state in owners:
            # A preceding configured step must be the actual immediate
            # predecessor when both are within a linked task chain.
            if step["offset"] > 0 and not any(
                steps[q]["chain"] == step["chain"] and steps[q]["offset"] == step["offset"] - 1
                for q in owners[state]
            ):
                continue
        elif transitions.incoming.get(state):
            # An ambiguous start cannot establish a complete upstream chain.
            continue
        result[key] = list(reversed(stages))
    return result
