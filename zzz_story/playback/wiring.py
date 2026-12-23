"""Shared projection of local script wires, safe variable reads and pin checks."""

from __future__ import annotations

from collections import Counter, defaultdict

from .script import Action, Binding, Graph, Pin


def wiring(graph: Graph) -> dict:
    """Keep data pins and control wires needed to reproduce the route annotations."""
    nodes = []
    for n in graph.nodes.values():
        inputs = [[p.id, p.name, p.link, p.value] for p in n.inputs]
        outputs = [[p.id, p.name, p.link] for p in n.outputs]
        nodes.append([n.id, n.kind, inputs, outputs])
    bindings = [
        [n, b.name, b.input_pin, b.entry, b.output_pin, b.leave]
        for n, b in graph.bindings.items()
        if not b.arguments
    ]
    return {
        "name": graph.name,
        "nodes": nodes,
        "defaults": graph.defaults,
        "extended": graph.has_extensions,
        "bindings": bindings,
    }


def restore_graph(program: dict) -> Graph:
    """Restore the complete recorded wiring, including off-path setters and data pins."""
    nodes = {}
    for key, kind, inputs, outputs in program["nodes"]:
        if key in nodes:
            raise ValueError("脚本节点重复")
        nodes[key] = Action(key, kind, tuple(Pin(*p) for p in inputs), tuple(Pin(*p) for p in outputs))
    bindings = {key: Binding(*args, ()) for key, *args in program["bindings"]}
    graph = Graph(program["name"], nodes, program["defaults"], program["extended"], bindings)
    if wiring(graph) != program:
        raise ValueError("脚本的连接记录不完整")
    return graph


class Pins:
    def __init__(self, program: dict):
        self.program = program
        self.kinds = {}
        self.inputs = {}
        self.outputs = {}
        self.links = {}
        self.outgoing = defaultdict(list)
        self.writes = Counter()
        self.mutable = False
        for n, kind, inputs, outputs in program["nodes"]:
            if n in self.kinds:
                raise ValueError("脚本含重复节点")
            self.kinds[n] = kind
            for pin, label, wire, value in inputs:
                if pin in self.inputs:
                    raise ValueError("脚本含重复输入")
                self.inputs[pin] = (n, label, wire, value)
            for pin, label, wire in outputs:
                if pin in self.outputs:
                    raise ValueError("脚本含重复输出")
                self.outputs[pin] = (n, label, wire)
            if kind == "SetVariableNode":
                name = self.literal(n, "Name")
                if isinstance(name, str):
                    self.writes[name] += 1
                else:
                    self.mutable = True
        counts = Counter((s, label) for s, label, _ in self.outputs.values())
        for pin, (s, label, wire) in self.outputs.items():
            if wire in self.inputs:
                target, field, _, _ = self.inputs[wire]
                if field in ("FlowIn", "In") or field.startswith("In_") and field[3:].isdigit():
                    self.outgoing[s].append((pin, target))
                if field == "FlowIn" and counts[s, label] == 1:
                    self.links[s, label] = (target, [pin, label, wire, field])

    def port(self, node, field):
        pins = [(wire, value) for key, name, wire, value in self.inputs.values() if key == node and name == field]
        return pins[0] if len(pins) == 1 else (None, None)

    def literal(self, node, field):
        wire, value = self.port(node, field)
        return value if wire == 0 else None

    def wire(self, node, field):
        return self.port(node, field)[0]

    def source(self, node, field, kind, output):
        wire, _ = self.port(node, field)
        source, label, _ = self.outputs.get(wire, (None, None, None))
        return source if label == output and self.kinds.get(source) == kind else None

    def reference(self, node, field):
        reader = self.source(node, field, "GetVariableNode", "Value")
        name = self.literal(reader, "Name")
        if isinstance(name, str) and name in self.program["defaults"]:
            return name
        return None

    def read(self, node, field):
        name = self.reference(node, field)
        return name if name and not self.mutable and not self.writes[name] else None

    def value(self, node, field):
        name = self.read(node, field)
        return self.program["defaults"].get(name) if name else None

    def target(self, node, port):
        return self.links.get((node, port), (None, None))[0]

    def follows(self, path):
        if len(path["edges"]) + 1 != len(path["nodes"]):
            return False
        for s, t, edge in zip(path["nodes"], path["nodes"][1:], path["edges"]):
            pin, name, wire, field = edge
            if self.outputs.get(pin) != (s, name, wire) or self.inputs.get(wire, ())[:2] != (t, field):
                return False
        return True

    def required(self, path, position):
        """Remove a specific control pin. A second route to the same action invalidates the prerequisite."""
        blocked = path["edges"][position][0]
        start = path["nodes"][0]
        target = path["nodes"][position + 1]
        visited = set()
        todo = [start]
        while todo:
            k = todo.pop()
            if k == target:
                return False
            if k in visited:
                continue
            visited.add(k)
            for pin, dest in self.outgoing[k]:
                if pin != blocked and (k != start or pin == path["edges"][0][0]):
                    todo.append(dest)
        return True
