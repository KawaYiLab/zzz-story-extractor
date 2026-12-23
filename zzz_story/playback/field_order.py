"""Partial order of calls inside one commission battle, independent of the replay list."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass

from .legacy import Battle, cue_tokens
from .level_graph import LevelGraph
from .level_triggers import RequiredPorts


@dataclass(frozen=True)
class Point:
    media: str
    phase: str
    area: int | None = None
    node: int | None = None
    offset: int = 0

    def reference(self):
        return {"media": self.media, "phase": self.phase, "area": self.area, "node": self.node, "offset": self.offset}


class BattleOrder:
    """Compare occurrences, including repeated resources and area-local node IDs.

    Calls at a checkpoint are optional. An area relation orders their invocation
    only if both ran. A required output is verified across *all* enabled roots.
    """

    def __init__(self, legacy: dict, battle: Battle):
        self.battle = battle
        self.points = defaultdict(list)
        self.cues = {}
        self.guards = {}
        self.stages = {}
        self.areas = []
        trace = battle.trace(legacy)
        scripts = {s["area"]: s["graph"] for s in legacy.get(f"level:{battle.level}", {}).get("scripts", ()) if "graph" in s}
        for phase, calls in (("before", battle.before), ("after", battle.after)):
            for offset, token in enumerate(calls):
                self.points[token].append(Point(token, phase, offset=offset))
        for stage in trace.get("stages", ()):
            area = stage["area"]
            if area not in scripts or "switch" in stage:
                continue
            self.stages[area] = stage
            graph = LevelGraph(scripts[area], battle.mission)
            roots = graph.roots("BlockLoadFinished" if area else "LevelEnter")
            reached = graph.walk(roots)
            self.guards[area] = RequiredPorts(graph, roots)
            for cue in (*stage["calls"], *stage.get("ongoing", ()), *stage.get("interactions", ())):
                key = cue["node"]
                if key not in reached:
                    continue
                if reached[key].witness() != {k: cue[k] for k in ("path", "ports")} or (area, key) in self.cues:
                    raise ValueError("关卡对白的节点或入口路径不唯一")
                self.cues[area, key] = cue
                for offset, token in enumerate(cue_tokens([cue])):
                    self.points[token].append(Point(token, "during", area, key, offset))
        routes = [[point["area"] for point in route] for route in trace.get("routes", ())]
        if routes and all(len(r) == len(set(r)) for r in routes):
            common = set.intersection(*map(set, routes))
            shared = [[a for a in route if a in common] for route in routes]
            if all(r == shared[0] for r in shared) and shared[0] == [
                s["area"] for s in trace["stages"] if s["area"]
            ]:
                self.areas = shared[0]

    def find(self, token, *, area=None, node=None):
        matches = [
            p for p in self.points.get(token, ())
            if (area is None or p.area == area) and (node is None or p.node == node)
        ]
        if len(matches) != 1 or (area is None and self.battle.tokens.count(token) != 1):
            return None
        return matches[0]

    def precedes(self, start: Point, end: Point):
        """Evidence for one direction. No result means no proven order."""
        if start.phase != end.phase:
            if start.phase == "before" or end.phase == "after":
                return {"kind": "battle_phase"}
            return None
        if start.area != end.area:
            if not start.area or not end.area or not {start.area, end.area} <= set(self.areas):
                return None
            left, right = self.areas.index(start.area), self.areas.index(end.area)
            if left < right:
                return {"kind": "checkpoints", "areas": self.areas[left:right + 1]}
            return None
        if start.node == end.node:
            return {"kind": "configured_list"} if start.offset < end.offset else None
        cue = self.cues[end.area, end.node]
        for group in cue.get("waits", ()):
            for branch in group["inputs"]:
                if branch["after"]["node"] == start.node:
                    return {"kind": "wait", "merge": group["merge"], "port": branch["after"]["port"]}
        if start.node not in cue["path"][:-1] or "transfer" in self.cues[start.area, start.node]:
            return None
        port = cue["ports"][cue["path"].index(start.node)]
        guards = self.guards[start.area]
        if end.node in guards.bypass(start.node, port):
            return None
        if start.node not in guards.graph.macros and guards.graph.nodes[start.node]["kind"] not in {
            "LDPerformNode", "LD_InLevelChat", "LD_InLevelMultiChat", "LDOngoingTips",
        }:
            return None
        if guards.after_finish(start.node, end.node, port):
            proof = {"kind": "finish", "port": port}
            if start.node in guards.graph.macros:
                proof["output"] = guards.graph.macros[start.node]["macro"]["completed"][port]
            return proof
        # Out on an OngoingTips action is a dispatch. A macro's Out might
        # only register an interaction, so never equate it with a chat.
        if port == "Out" and guards.graph.nodes[start.node]["kind"] == "LDOngoingTips":
            return {"kind": "dispatch", "port": port}
        return None

    def bounds(self, point, anchors):
        """Find one slot between adjacent anchors, or a bound at either end.

        A missing relation against an intervening anchor leaves the exact
        slot unresolved. Never pick the first possible slot by file order.
        """
        lower, upper = [], []
        for pos, anchor in anchors:
            if fwd := self.precedes(anchor, point):
                lower.append((pos, anchor, fwd))
            if rev := self.precedes(point, anchor):
                upper.append((pos, anchor, rev))
        result = {}
        if lower:
            pos, start, proof = lower[-1]
            result["lower"] = {**start.reference(), "proof": proof}
        if upper:
            pos, end, proof = upper[0]
            result["upper"] = {**end.reference(), "proof": proof}
        if not anchors or len(lower) + len(upper) != len(anchors):
            return None, result
        if [p for p, _, _ in (*lower, *upper)] != [p for p, _ in anchors]:
            return None, result
        if lower and upper:
            if not self.precedes(lower[-1][1], upper[0][1]):
                return None, result
            if lower[-1][0] + 1 != upper[0][0]:
                # An explicit list supplies the exact next call even when the
                # review contains an otherwise unrelated scene in the gap.
                previous = lower[-1][1]
                if result["lower"]["proof"]["kind"] == "configured_list" and point.offset == previous.offset + 1:
                    return lower[-1][0] + 1, result
                return None, result
        return (upper[0][0] if upper else lower[-1][0] + 1), result
