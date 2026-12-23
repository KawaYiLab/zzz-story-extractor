"""Place conditional battle dialogue around independently identified scenes."""

from __future__ import annotations

from collections import defaultdict
from graphlib import CycleError, TopologicalSorter

from .city_route import require
from .field_order import BattleOrder
from .legacy import direct, linked_battles
from .legacy_order import ordered_layers
from .reading_sources import source_scene


def _encounters(index, row, scenes):
    groups = defaultdict(set)
    for pos, scene in enumerate(scenes):
        facts = scene["facts"]
        link = facts.get("battle_link", {})
        if link.get("scope") not in ("condition", "interlude"):
            continue
        if any(len(link.get(k, ())) != 1 for k in ("tasks", "missions", "battles")):
            continue
        step, mission, event = (link[k][0] for k in ("tasks", "missions", "battles"))
        if link["scope"] == "interlude":
            if facts.get("external_task", {}).get("step") != step or row["steps"]:
                continue
        elif step not in row["steps"]:
            continue
        groups[step, mission, event].add(pos)
    for (step, mission, event), positions in groups.items():
        choices = [
            (link["condition"], battle)
            for link in index.steps[step].get("legacy", ())
            if direct(link) and link.get("mission") == mission
            for battle in linked_battles(index, link) if battle.event == event
        ]
        if len(choices) != 1:
            continue
        condition, battle = choices[0]
        order = BattleOrder(index.legacy, battle)
        anchors = []
        for pos, scene in enumerate(scenes):
            extra = scene["facts"].get("between", {})
            if pos in positions:
                point = order.find(scene["media"])
            elif extra.get("task") == step and extra.get("event") == event:
                point = order.find(scene["media"], area=extra["area"], node=extra["node"])
            else:
                continue
            if point is None:
                break
            anchors.append((pos, point))
        else:
            if len({p for _, p in anchors}) != len(anchors) or any(
                order.precedes(right, left) for i, (_, left) in enumerate(anchors) for _, right in anchors[i+1:]
            ):
                continue
            yield order, step, condition, anchors


def _qualified(index, point, cue, record):
    item = index.media.get(point.media, {})
    if not item.get("lines") or item.get("dialogue_gap"):
        return False
    if item["kind"] == "Ongoing":
        return bool(record and record.get("positions") and record["positions"] == item.get("tip_positions"))
    if item["kind"] not in ("Chat", "GalGame") or not item.get("dialogue"):
        return False
    if "macro" in cue and not record:
        return False
    return True


def _field_cues(index, routes, order, step, condition, anchors, directory, existing):
    battle = order.battle
    placed = {p for _, p in anchors}
    for token, uses in order.points.items():
        for point in uses:
            key = (step, condition, battle.mission, battle.event, battle.level, point.area, point.node, token)
            record = directory.get(key)
            cue = order.cues.get((point.area, point.node), {})
            if point in placed:
                if record:
                    yield None, point, {"status": "existing", "source": record["file"]}, None
                continue
            if token in existing or not _qualified(index, point, cue, record):
                continue
            pos, bounds = order.bounds(point, anchors)
            fact = {
                "step": step, "condition": condition, "mission": battle.mission, "event": battle.event,
                "level": battle.level, **point.reference(), "bounds": bounds,
                "source": record["file"] if record else "battle_script",
                **{k: cue[k] for k in ("path", "ports", "triggers", "macro", "waits", "transfer", "choice") if k in cue},
            }
            if record:
                require(
                    record["path"] == cue["path"] and record["ports"] == cue["ports"]
                    and record.get("macro") == cue.get("macro") and record.get("waits") == cue.get("waits"),
                    "关卡调用和委托脚本不一致",
                )
                fact.update({k: record[k] for k in (
                    "chapter", "after", "followup", "prerequisite", "positions", "threshold_group",
                ) if k in record})
            scene = source_scene(index, token, routes, {"level": fact})
            if not all(scene["routes"].get(side) for side in ("F", "M")):
                continue
            if record:
                require(scene["routes"] == record["routes"], "关卡对白与双视角原文不一致")
            status = "partial" if pos is None else "interval" if len(bounds) == 2 else "one_sided"
            yield pos, point, {"status": status, "bounds": bounds, "source": fact["source"]}, scene


def battle_layers(order, batch):
    """Keep all necessary edges. Display peers together without claiming a total order."""
    parents = {p: {} for p in batch}
    for point in batch:
        for previous in batch:
            if edge := order.precedes(previous, point):
                parents[point][previous] = edge
    graph = TopologicalSorter(parents)
    try:
        graph.prepare()
    except CycleError:
        return []
    layers = []
    while graph.is_active():
        group = graph.get_ready()
        layers.append(group)
        graph.done(*group)
    # Do not let a deeper unrelated chain appear as a prerequisite. Show
    # the closest known predecessors, and identify independent interactions.
    ancestors = {}
    for layer in layers:
        for point in layer:
            transitive = {k for parent in parents[point] for k in ancestors[parent]}
            ancestors[point] = transitive | parents[point].keys()
            fact = batch[point]["facts"]["level"]
            fact["predecessors"] = [
                {**p.reference(), "proof": edge} for p, edge in parents[point].items()
                if p not in transitive or edge["kind"] == "wait"
            ]
    return layers


def _same_branch(order, batch, earlier, point):
    """Coalesce identical stage-local alternatives with indistinguishable ordering."""
    current = batch[point]["facts"]["level"]
    previous = batch[earlier]["facts"]["level"]
    return (
        not order.precedes(earlier, point) and not order.precedes(point, earlier)
        and batch[point]["routes"] == batch[earlier]["routes"]
        and all(current.get(k) == previous.get(k) for k in ("bounds", "predecessors", "triggers", "waits", "choice"))
        and current.get("macro", {}).get("choice") == previous.get("macro", {}).get("choice")
        and all(order.precedes(earlier, other) == order.precedes(point, other) for other in batch)
    )


def _blocks(order, batch):
    layers = battle_layers(order, batch)
    if not layers:
        return []
    first = next(iter(batch.values()))["facts"]["level"]
    bounds = first["bounds"]
    pending = []
    for layer in layers:
        for point in layer:
            for group in batch[point]["facts"]["level"].get("waits", ()):
                pending.append((point.area, {branch["after"]["node"] for branch in group["inputs"]}))
    ordered = [p for layer in layers for p in layer]
    # Keep a response next to its sole interaction if moving it does not
    # cross another prerequisite. The order of the other inputs stays open.
    for p in ordered.copy():
        fact = batch[p]["facts"]["level"]
        if not fact.get("followup") or len(fact["predecessors"]) != 1:
            continue
        source = fact["predecessors"][0]
        parent = next((q for q in ordered if q.area == source["area"] and q.node == source["node"]), None)
        if parent and batch[parent]["facts"]["level"].get("macro"):
            ordered.remove(p)
            ordered.insert(ordered.index(parent) + 1, p)
    # A repeated call at independent nodes with the same bounds is retained
    # twice in the audit, but its lines only need to appear once in the book.
    kept = {}
    scenes = []
    for p in ordered:
        scene = batch[p]
        info = scene["facts"]["level"]
        if pending and len(pending) == 1 and pending[0][0] == p.area:
            group = pending[0][1]
            if p.node in group:
                info["wait_input"] = True
            elif info.get("macro", {}).get("requires_interaction") and not any(
                other.node in group and other.area == p.area and order.precedes(p, other) for other in ordered
            ):
                info["independent"] = True
        key = p.media, p.area
        if key in kept:
            earlier = kept[key]
            if _same_branch(order, batch, earlier, p):
                batch[earlier]["facts"]["level"].setdefault("other_calls", []).append(info)
                continue
        kept[key] = p
        scenes.append(scene)
    title = "关卡内的对白" if len(bounds) == 2 else (
        "关卡对白 · 只确认在下一段之前" if "upper" in bounds else "关卡对白 · 只确认在上一段之后"
    )
    if pending:
        title = "关卡调查 · 各调查点先后可变"
    return [{
        "kind": "level", "folded": True, "title": title, "scenes": scenes,
        "ordered": all(len({(p.media, p.area) for p in layer}) == 1 for layer in layers),
    }]


def _insert(blocks, additions):
    result = []
    pos = 0
    for block in blocks:
        part = []
        for scene in block["scenes"]:
            if pos in additions:
                if part:
                    require(block["kind"] == "between", "关卡补读不能拆开并列选项")
                    result.append({**block, "scenes": part})
                    part = []
                result.extend(additions[pos])
            part.append(scene)
            pos += 1
        if part:
            result.append({**block, "scenes": part})
    result.extend(additions.get(pos, ()))
    return result


def _anchor_conditions(order, anchors, scenes):
    # A single PerformIDList can span a tape entry and a supplementary
    # dialogue. Collect only once, before its first visible scene.
    seen = set()
    independent = defaultdict(list)
    for pos, point in anchors:
        key = point.area, point.node
        cue = order.cues.get(key, {})
        facts = scenes[pos]["facts"]
        if games := [t for t in cue.get("triggers", ()) if t["kind"] == "LDShowUIHollowMiniGame"]:
            facts["game_result"] = dict(event=order.battle.event, area=point.area, node=point.node, tests=games)
        if (between := facts.get("between")) and point.area in order.areas:
            between["area_order"] = order.areas.index(point.area) + 1
            if not between["ordered"]:
                independent[point.area, between["episode"], between["position"]].append(between)
        for group in cue.get("waits", ()):
            if key in seen or not all("interact" in b for b in group["inputs"]):
                continue
            seen.add(key)
            facts["collection"] = dict(event=order.battle.event, area=point.area, node=point.node, **group)
    for (area, _, _), calls in independent.items():
        for group in ordered_layers(order.stages[area], calls):
            for call in group:
                call["peers"] = [other["node"] for other in group if other is not call]


def attach_field_reading(index, routes, windows, levels):
    """Do not change the original sequence, quest graph, or any archive position."""
    directory = {}
    for name, records in levels:
        for cue in records:
            key = tuple(cue[k] for k in ("step", "condition", "mission", "event", "level", "area", "node", "media"))
            require(key not in directory, "关卡调用位置重复")
            directory[key] = {**cue, "file": name}
    existing = {
        s["media"] for row in windows for block in row["blocks"] for s in block["scenes"]
        if "between" not in s["facts"]
    }
    for row in windows:
        scenes = [s for block in row["blocks"] for s in block["scenes"]]
        protected = existing | {s["media"] for s in scenes}
        interior = set()
        pos = 0
        for block in row["blocks"]:
            if block["kind"] != "between" or not all(s["facts"]["between"]["ordered"] for s in block["scenes"]):
                interior.update(range(pos + 1, pos + len(block["scenes"])))
            pos += len(block["scenes"])
        additions = defaultdict(list)
        for order, step, condition, anchors in _encounters(index, row, scenes):
            _anchor_conditions(order, anchors, scenes)
            batch = defaultdict(dict)
            audit = []
            for pos, point, status, scene in _field_cues(
                index, routes, order, step, condition, anchors, directory, protected
            ):
                if pos in interior:
                    pos = None
                    status["status"] = "partial"
                audit.append({**point.reference(), **status})
                if scene:
                    batch[pos][point] = scene
            if audit:
                row.setdefault("level_order", []).append({
                    "step": step, "condition": condition, "mission": order.battle.mission,
                    "event": order.battle.event, "level": order.battle.level, "areas": order.areas, "calls": audit,
                })
            for pos, cues in batch.items():
                blocks = _blocks(order, cues)
                if not blocks:
                    for record in audit:
                        if any(p.reference().items() <= record.items() for p in cues):
                            record["status"] = "cycle"
                if pos is None and blocks:
                    for block in blocks:
                        block["title"] = "同一委托中的其他对白 · 具体插入位置未定"
                        block["kind"] = "level_partial"
                    row.setdefault("level_supplements", []).extend(blocks)
                elif blocks:
                    additions[pos].extend(blocks)
        if additions:
            row["blocks"] = _insert(row["blocks"], additions)
