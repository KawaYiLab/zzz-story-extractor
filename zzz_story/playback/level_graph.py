"""Walk enabled FlowCanvas control wires. A witness describes one possible execution."""

from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass

from .level_macros import macro_cues


@dataclass(frozen=True, slots=True)
class Visit:
    node: int
    path: tuple[int, ...]
    ports: tuple[str, ...]

    def then(self, port: str, target: int) -> Visit:
        return Visit(target, (*self.path, target), (*self.ports, port))

    def witness(self) -> dict:
        return {"path": list(self.path), "ports": list(self.ports)}


class LevelGraph:
    def __init__(self, data: dict, mission: int | None = None):
        self.mission = mission
        self.macros = macro_cues(data)
        self.wires = data["edges"]
        self.nodes = {n["id"]: n for n in data["nodes"]}
        if len(self.nodes) != len(data["nodes"]):
            raise ValueError("关卡节点 ID 重复")
        self.constants = data["constants"]
        self.edges = defaultdict(list)
        for src, port, dst, socket in data["edges"]:
            if (
                src not in self.nodes
                or dst not in self.nodes
                or not isinstance(port, str)
                or not isinstance(socket, str)
            ):
                raise ValueError("关卡控制流引用无效")
            self.edges[src].append((port, dst))
        functions = defaultdict(list)
        for key, node in self.nodes.items():
            kind = node["kind"]
            if kind == "CustomFunctionEvent" and node.get("uid"):
                functions[node["uid"]].append(key)
            if kind == "SetInt" and node.get("variable") in self.constants:
                raise ValueError("关卡变量同时被标记为常量和可写变量")
        for key, node in self.nodes.items():
            if node["kind"] == "CustomFunctionCall":
                matches = functions.get(node.get("uid"), [])
                if len(matches) == 1:
                    self.edges[key].append(("call", matches[0]))
            if node["kind"] == "SwitchBool":
                choice = self._choice(node)
                if choice is not None:
                    self.edges[key] = [(p, dst) for p, dst in self.edges[key] if p == str(choice)]

    def _choice(self, node: dict) -> bool | None:
        condition = node["inputs"].get("Condition")
        if type(condition) is bool:
            return condition
        if not isinstance(condition, dict):
            return None
        equal = self.nodes.get(condition.get("equals"))
        if not equal or equal["kind"] != "IntegerEqual":
            return None
        a, b = self.value(equal, "a"), self.value(equal, "b")
        if type(a) is int and type(b) is int:
            return a == b
        return None

    def value(self, node: dict, port: str, state: dict | None = None):
        arg = node["inputs"].get(port)
        if not isinstance(arg, dict):
            return arg
        source = self.nodes.get(arg.get("get"))
        if source and source["kind"] == "GetInt":
            if var := source.get("variable"):
                return (state or {}).get(var, self.constants.get(var))
            return source.get("literal")
        query = self.nodes.get(arg.get("current_quest"))
        if query and query["kind"] == "LDQueryQuestFinalState":
            return self.mission
        return None

    def roots(self, event: str) -> list[int]:
        return [i for i, n in self.nodes.items() if n["kind"] == "CustomEvent" and n["event"] == event]

    def switched_prefix(self, calls: dict) -> dict | None:
        """Recognize [intro, scene] vs [scene] on two mutually exclusive ports.

        The longer branch must set the very same global to the shorter
        branch's value after Finish. Both branches must then rejoin.
        """
        if len(calls) != 2:
            return None
        first, second = sorted(calls.values(), key=lambda c: -len(c["ids"]))
        common = second["ids"]
        if (
            not common
            or len(first["ids"]) <= len(common)
            or first["ids"][-len(common) :] != common
            or len(first["path"]) < 2
            or first["path"][:-1] != second["path"][:-1]
        ):
            return None
        src = first["path"][-2]
        switch = self.nodes[src]
        if switch["kind"] != "SwitchInt":
            return None
        index = switch["inputs"].get("Index")
        getter = self.nodes.get(index.get("global")) if isinstance(index, dict) else None
        if not getter or getter["kind"] != "LD_GetGlobalVariable":
            return None
        variable = self.value(getter, "key")
        if not isinstance(variable, str) or not variable or len(self.edges[src]) != 2:
            return None
        left, right = first["ports"][-1], second["ports"][-1]
        if not left.isdecimal() or not right.isdecimal() or left == right:
            return None
        for target in calls:
            if len(self.edges[target]) != 1 or self.edges[target][0][0] != "Finish":
                return None
            if sum(dst == target for edges in self.edges.values() for _, dst in edges) != 1:
                return None
        update = self.edges[first["node"]][0][1]
        join = self.edges[second["node"]][0][1]
        writer = self.nodes[update]
        if (
            writer["kind"] != "LD_UpdateGlobalVariable"
            or self.value(writer, "key") != variable
            or self.value(writer, "value") != int(right)
            or self.edges[update] != [(" ", join)]
        ):
            return None
        return {
            "variable": variable,
            "switch": src,
            "read": getter["id"],
            "write": update,
            "join": join,
            "when": int(left),
            "then": int(right),
            "prefix": first["ids"][: -len(common)],
            "alternate": second,
        }

    def walk(self, roots: list[int], *, without_port: tuple[int, str] | None = None) -> dict[int, Visit]:
        """Retain a short witness per node. Never treat BFS or node order as playback order."""
        reached = {}
        queue = deque(Visit(i, (i,), ()) for i in roots)
        while queue:
            visit = queue.popleft()
            key = visit.node
            if key in reached:
                continue
            reached[key] = visit
            node = self.nodes[key]
            for port, target in self.edges[key]:
                if node["kind"] == "CustomEvent" and port != "Received":
                    continue
                if (key, port) == without_port:
                    continue
                if node["kind"] == "SwitchInt" and type(value := self.value(node, "Index")) is int:
                    if port != str(value):
                        continue
                if target not in reached:
                    queue.append(visit.then(port, target))
        return reached

    def dispatch(self, checkpoint: int, output: str) -> dict | None:
        """Propagate typed integer assignments from a checkpoint to an area activation."""
        queue = deque([(Visit(checkpoint, (checkpoint,), ()), {})])
        visited = set()
        targets = {}
        while queue:
            visit, values = queue.popleft()
            key = visit.node
            identity = (key, tuple(sorted(values.items())))
            if identity in visited:
                continue
            visited.add(identity)
            if len(visited) > 4096:
                return None
            node = self.nodes[key]
            kind = node["kind"]
            if kind == "LDActiveAreaBlockWithParam":
                area = self.value(node, "areaId", values)
                if type(area) is not int or area <= 0:
                    return None
                targets.setdefault(area, {"area": area, **visit.witness()})
                continue
            if kind == "SetInt" and (var := node.get("variable")):
                value = self.value(node, "Value", values)
                values = {**values, var: value if type(value) is int else None}
            if kind == "SwitchInt":
                choice = self.value(node, "Index", values)
                if type(choice) is not int:
                    return None
            for port, dst in self.edges[key]:
                if key == checkpoint and port != output:
                    continue
                if kind == "SwitchInt" and port != str(choice):
                    continue
                if dst not in visit.path:
                    queue.append((visit.then(port, dst), values))
        return next(iter(targets.values())) if len(targets) == 1 else None

    def next_checkpoints(self, reached: dict[int, Visit], name: str) -> dict[int, dict] | None:
        """A public write only advances the area when followed by LDActiveCheckPoint."""
        found = {}
        for key, path in reached.items():
            node = self.nodes[key]
            if node["kind"] != "LDPublicVariableSetInt" or self.value(node, "Key") != name:
                continue
            value = self.value(node, "Val")
            queue = deque([path])
            seen = set()
            while queue:
                visit = queue.popleft()
                if visit.node in seen:
                    continue
                seen.add(visit.node)
                for port, dst in self.edges[visit.node]:
                    target = self.nodes[dst]
                    if target["kind"] == "LDPublicVariableSetInt" and self.value(target, "Key") in (None, name):
                        continue
                    if target["kind"] == "LDActiveCheckPoint":
                        if type(value) is not int:
                            return None
                        found.setdefault(value, {"write": key, **visit.then(port, dst).witness()})
                    elif dst not in visit.path:
                        queue.append(visit.then(port, dst))
        return found
