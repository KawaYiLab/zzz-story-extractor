"""Bind optional NPC interactions only through the selected state and its configured view."""

from __future__ import annotations

from dataclasses import dataclass, field, replace

from ..sources.gameplay import DataAssets, Suite, view_script
from .flow import trace_graph
from .script import Graph, ScriptError, read_graph
from .targets import CALL_FIELDS


@dataclass(slots=True)
class MemberScripts:
    data: DataAssets
    cache: dict[int, Graph | None] = field(default_factory=dict)
    sources: dict[int, dict] = field(default_factory=dict)

    def graph(self, vid: int) -> Graph | None:
        if vid in self.cache:
            return self.cache[vid]
        self.cache[vid] = None
        view = self.data.views.get(f"ViewObject_{vid}")
        if not view or not (name := view_script(view.data, vid)):
            return None
        if not (script := self.data.scripts.get(name)):
            return None
        try:
            graph = read_graph(script.data, name)
        except ScriptError:
            return None
        self.cache[vid] = graph
        self.sources[vid] = {"view": view.reference(), "script": script.reference()}
        return graph

    def bindings(self, suite: Suite, perform_ids: set[int]) -> list[dict]:
        result = []
        for member in suite.members:
            if not member.view or not any(value in perform_ids for _, value in member.parameters):
                continue
            graph = self.graph(member.view)
            if not graph:
                continue
            try:
                flow = trace_graph(graph, replace(suite, parameters=member.parameters))
            except ScriptError:
                continue
            nodes = {n["id"]: n for n in flow["nodes"]}
            for node in flow["nodes"]:
                if not node.get("calls"):
                    continue
                for name in CALL_FIELDS[node["kind"]]:
                    argument = node["inputs"].get(name)
                    if not isinstance(argument, dict) or "parameter" not in argument:
                        continue
                    token = f"perform:{argument['parameter']}"
                    if node["calls"] != [token]:
                        continue
                    routes = []
                    for path in flow["paths"]:
                        if node["id"] not in path["nodes"]:
                            continue
                        end = path["nodes"].index(node["id"])
                        route = {
                            "event": nodes[path["nodes"][0]]["kind"],
                            "nodes": path["nodes"][: end + 1],
                            "edges": path["edges"][:end],
                        }
                        if route not in routes:
                            routes.append(route)
                    if routes:
                        result.append(
                            {
                                "member": member.config,
                                "view": member.view,
                                "script": graph.name,
                                "media": token,
                                "argument": name,
                                "variable": argument["variable"],
                                "call": node["kind"],
                                "node": node["id"],
                                "paths": routes,
                            }
                        )
        return result
