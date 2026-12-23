"""Compare a pair of city objectives with unplaced conversations.

No event, line classification or chapter order is produced here. These
comparisons are intentionally derived at read time from independent proofs.
"""

from __future__ import annotations

from collections import defaultdict

from .dialogue_graph import control_graph, reverse_order
from .legacy_city import _OBJECT_QUEST, _eligible, _opening
from .older_catalog import city_chapter
from .plan import chapter_plan


def _choice(proof, side):
    """A two-answer prompt, one terminal write per arm, exactly one exit transition."""
    nodes, edges = control_graph(proof["sections"], side)
    active = set(reverse_order(edges))
    choices = [a for a in active if "options" in nodes[a]]
    if len(choices) != 1 or len(edges[choices[0]]) != 2:
        return None
    source = choices[0]
    exits = [(s, n, v) for s, n, op, v in proof["city_marks"] if op == "exit" and (s, n) in active]
    if len(exits) != 1:
        return None
    s, n, transition = exits[0]
    if nodes[s, n] != {"say": []} or edges[s, n]:
        return None
    arms = edges[source]
    if {a for a in active if "set" in nodes[a]} != set(arms):
        return None
    if any(len(nodes[a].get("set", {})) != 1 for a in arms):
        return None
    writes = [next(iter(nodes[a]["set"].items())) for a in arms]
    if writes[0][0] != writes[1][0] or {v for _, v in writes} != {0, 1}:
        return None
    if any(len(edges[a]) > 1 for a in active if a != source):
        return None
    paths = [edges[a] for a in arms]
    if paths.count([(s, n)]) != 1:
        return None
    enabled = paths.index([(s, n)])
    # Waiting may produce a final reply without requesting a transition.
    tail = paths[1 - enabled]
    if tail and (len(tail) != 1 or not nodes[tail[0]].get("say") or edges[tail[0]]):
        return None
    return {
        "at": list(source),
        "options": [key for key, _ in nodes[source]["options"]],
        "variable": writes[0][0],
        "values": [v for _, v in writes],
        "exit_branch": enabled,
        "exit_at": [s, n],
        "transition": transition,
    }


def _pair(steps, obj, tag):
    """Both owners must be consecutive, or the position must name the direct predecessor."""
    owners = obj["owners"]
    hints = {int(n) for n in _OBJECT_QUEST.findall(obj["position"])}
    if len(owners) == 2 and len(set(owners)) == 2 and set(owners) <= steps.keys() and hints <= set(owners):
        a, b = sorted(owners, key=lambda k: steps[k]["offset"])
        if steps[a].get("city_targets") != [tag]:
            return None
        relation = "shared_target"
    elif len(owners) == len(hints) == 1:
        a, b = next(iter(hints)), owners[0]
        if a == b or a not in steps or b not in steps or tag in steps[a].get("city_targets", ()):
            return None
        relation = "previous_position"
    else:
        return None
    before, after = steps[a], steps[b]
    if (
        not before.get("parent")
        or before["parent"] != after["parent"]
        or before["chain"] != after["chain"]
        or before["offset"] + 1 != after["offset"]
        or before.get("city_path", {}).get("next") != [b]
        or after.get("city_path", {}).get("previous") != [a]
        or after.get("city_targets") != [tag]
    ):
        return None
    return a, b, relation


def _recording(index, step):
    refs = [r for r in step.get("legacy", ()) if r.get("recording")]
    rule = step["completion"]
    if len(refs) != 1 or rule["logic"] != "single" or len(rule["terms"]) != 1:
        return None
    term, link = rule["terms"][0], refs[0]
    eid = link["recording"]
    if (
        term.get("kind") == 3014
        and term.get("quest") == eid
        and term.get("state") == 3
        and term["id"] == link["condition"]
        and eid in index.episodes
    ):
        return eid
    return None


def _match(index, item):
    if not item.get("registry_only") or not _eligible(item):
        return None
    scripts = {side: item["dialogue"][item["assets"][side]] for side in ("F", "M")}
    actors = [_opening(p) for p in scripts.values()]
    if not all(actors) or len({(v["object"], v["name_key"]) for v in actors}) != 1:
        return None
    tag = actors[0]["object"]
    obj = index.legacy.get(f"object:{tag}")
    if not tag or not obj or not (pair := _pair(index.steps, obj, tag)):
        return None
    first, last, relation = pair
    proof = {"steps": [first, last], "object": tag, "position": obj["position"], "relation": relation}
    if eid := _recording(index, index.steps[last]):
        variants = {side: _choice(p, side) for side, p in scripts.items()}
        if not all(variants.values()):
            return None
        comparison = {(v["transition"], v["variable"], v["values"][v["exit_branch"]]) for v in variants.values()}
        if len(comparison) != 1:
            return None
        proof.update(recording=eid, options=variants)
    elif relation != "shared_target":
        return None
    if actors[0]["speaker"] != actors[1]["speaker"]:
        # Preserve an explicit discrepancy for review only. The actor in
        # slot zero, look target, literal opening and exit must all agree.
        if (
            not item.get("catalog_chapter")
            or relation != "previous_position"
            or "recording" not in proof
            or tag not in {a["speaker"] for a in actors}
            or actors[0]["source_key"] != actors[1]["source_key"]
            or len({tuple(v["options"]) for v in proof["options"].values()}) != 1
        ):
            return None
        proof["speaker_conflict"] = {s: a["speaker"] for s, a in zip(scripts, actors)}
    return proof


def comparisons(index, *, scope=None, focus=None, tokens=None):
    """Use only a verified chapter plan, never the actor, to decide task membership."""
    result = defaultdict(list)
    allowed = {}
    if not getattr(index, "legacy", None):
        return {}
    for token in index.media if tokens is None else tokens:
        item = index.media[token]
        if not (match := _match(index, item)):
            continue
        a, b = match["steps"]
        if focus is not None and focus not in (a, b):
            continue
        chapter = city_chapter(item)
        if scope is not None:
            keys = scope.get(chapter, set())
        else:
            if chapter not in allowed:
                allowed[chapter] = set(chapter_plan(index, chapter).keys(index))
            keys = allowed[chapter]
        if a not in keys or b not in keys:
            continue
        for key in (a, b):
            result[key].append({"media": token, **match})
    return dict(result)


def comparison_anchor(match):
    a, b = match["steps"]
    return f"compare-{a}-{b}"


def comparison_note(match, title, episodes, *, detail=False):
    a, b = match["steps"]
    left, right = title(a), title(b)
    if detail:
        left, right = f"{left} `{a}`", f"{right} `{b}`"
    if match["relation"] == "shared_target":
        note = "两个相邻步骤指向同一个交谈对象。"
    else:
        note = "后一步指向交谈对象，站位名称含前一步编号。站位可能沿用旧名。"
    if detail:
        note += f"对象 `{match['object']}`，站位 `{match['position']}`。"
    if eid := match.get("recording"):
        note += f"后一步检查回放《{episodes[eid]['name']}》的完成状态。"
    if match.get("speaker_conflict"):
        note += "首句的角色编号在两条路线中不一致，仅按共同的出场对象、站位和原文对照。"
    return f"{left} → {right}。{note}"
