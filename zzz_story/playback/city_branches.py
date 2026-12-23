"""Recover connected branches without linearizing parallel quest prerequisites."""

from __future__ import annotations

from graphlib import TopologicalSorter

from .tracks import threshold


def _pack_segments(index, plan, by_chain, children, included):
    """Find omitted city fragments in a single legacy tape pack.

    Replay gates from another pack take precedence at a chapter boundary.
    A pack locates material, but is never a prerequisite or a timeline.
    """
    steps = index.steps
    if not any("city_path" in steps[k] for k in included) or any(list(index.incoming(k)) for k in included):
        return
    packs = {
        group for eid in plan.episodes for group in index.episodes[eid].get("tape", {}).get("resource_groups", ())
    }
    if len(packs) != 1:
        return
    reserved = set()
    for eid, episode in index.episodes.items():
        if eid not in steps:
            continue
        groups = episode.get("tape", {}).get("resource_groups", ())
        if not groups or not packs.isdisjoint(groups):
            continue
        if dest := threshold(steps[eid]["completion"]):
            reserved.add(steps.get(dest, {}).get("parent") or dest)
    for keys in by_chain.values():
        if not included.isdisjoint(keys) or not children.isdisjoint(keys):
            continue
        parent = steps[keys[0]]["parent"]
        if not parent or parent in reserved:
            continue
        if any(
            "city_path" not in steps[k]
            or steps[k]["parent"] != parent
            or set(steps[k]["resource_groups"]) != packs
            for k in keys
        ):
            continue
        plan.supplements.append(sorted(keys, key=lambda k: steps[k]["offset"]))
        included.update(keys)


def extend_branches(index, plan, by_chain, children):
    """Expand the same parent across reciprocal edges of a real fork or join.

    New tracks are kept apart from replay alignment and unlock intervals.
    A bare, unparented city target may only be a terminal arm of a fork.
    """
    base = set(plan.keys(index))
    if not index.legacy or not any(index.steps[k].get("legacy") for k in base):
        return
    steps = index.steps
    included = set(base)
    pending = sorted(base - children)
    while pending:
        key = pending.pop()
        step = steps[key]
        if not step["parent"] or not (path := step.get("city_path")):
            continue
        for field, reverse in (("previous", "next"), ("next", "previous")):
            for dest in path[field]:
                if dest in included or dest not in steps or dest in children:
                    continue
                peer = steps[dest]
                other = peer.get("city_path")
                if not other or key not in other[reverse] or len(path[field]) == len(other[reverse]) == 1:
                    continue
                ids = by_chain[peer["chain"]]
                if not included.isdisjoint(ids) or not children.isdisjoint(ids):
                    continue
                leaf = (
                    not peer["parent"]
                    and field == "next"
                    and len(path[field]) > 1
                    and len(ids) == 1
                    and not other["next"]
                    and other["previous"] == [key]
                )
                if not leaf and any(
                    not steps[q].get("city_path")
                    or steps[q]["parent"] != step["parent"]
                    or steps[q]["resource_groups"] != step["resource_groups"]
                    for q in ids
                ):
                    continue
                included.update(ids)
                pending.extend(ids)
    extra = included - base
    for key in sorted(included):
        for segment in steps[key].get("city_resume", {}).get("segments", ()):
            if included.isdisjoint(segment) and children.isdisjoint(segment):
                plan.resumed.append(segment)
                included.update(segment)
    _pack_segments(index, plan, by_chain, children, included)
    # A separate objective can check the end of one task and the activation
    # of the next. Keep the direct edge intact, including in the reading plan.
    for key, step in steps.items():
        window = step.get("city_window")
        if window and key not in included and {window["after"], window["active"]} <= included:
            plan.independent.append(key)
            included.add(key)
    # Multiple input edges do not tell us which were taken, or whether
    # every branch needs to finish. Keep the original options as a set.
    for k in sorted(included - children):
        path = steps[k].get("city_path")
        if not path:
            continue
        for field, reverse in (("previous", "next"), ("next", "previous")):
            if len(path[field]) > 1:
                peers = [
                    v for v in path[field] if v in included and k in steps[v].get("city_path", {}).get(reverse, ())
                ]
                if peers:
                    plan.junctions.append(
                        {"step": k, "field": field, "peers": peers, "outside": len(path[field]) - len(peers)}
                    )
    groups = {steps[k]["chain"] for k in extra}
    dependencies = {}
    for seq in sorted(groups):
        deps = {
            steps[k]["chain"]
            for v in by_chain[seq]
            for k in steps[v]["city_path"]["previous"]
            if k in extra and steps[k]["chain"] != seq
        }
        dependencies[seq] = sorted(deps)
    for seq in TopologicalSorter(dependencies).static_order():
        plan.branches.append(sorted(by_chain[seq], key=lambda k: steps[k]["offset"]))
