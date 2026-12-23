"""Read the 3.4 GroupGraph TextAsset record stream.

It uses MessagePack primitives, but an array length counts *records*, not
primitive values. Each pin carries its own ID. Target links reference that ID,
which need not use the owning node's number as a prefix.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import msgpack

# These exact types are integers in the 2.2–2.8 city graphs. The same pins
# use ("Enum", type, int) from 3.0 instead of (type, "", int).
_CITY_ENUMS = {
    "EShowHideMainCityUIMode", "ECreateMainCityNpcType", "EPerformBlackMaskType",
    "EMainCityLookIKType", "GraphEvent", "PartnerDateBubbleState",
    "CinemaCameraPosEnum", "CinemaAvatarEntityEnum", "CinemaEffectTypeEnum", "CinemaLightState",
    "CinemaChangeFavourType", "CinemaEntityEffectTypeEnum", "CinemaFavourLevelType",
    "CinemaMoviePhase", "CinemaIKType",
}


@dataclass(frozen=True, slots=True)
class Pin:
    id: int
    name: str
    link: int = 0
    value: object = None
    dynamic: bool = False


@dataclass(frozen=True, slots=True)
class Action:
    id: int
    kind: str
    inputs: tuple[Pin, ...] = ()
    outputs: tuple[Pin, ...] = ()

    def literal(self, name: str):
        matches = [p for p in self.inputs if p.name == name]
        if len(matches) == 1 and not matches[0].link:
            return matches[0].value
        return None


@dataclass(slots=True)
class Graph:
    name: str
    nodes: dict[int, Action]
    defaults: dict[str, object] = field(default_factory=dict)
    has_extensions: bool = False
    bindings: dict[int, Binding] = field(default_factory=dict)
    editor_ints: set[str] = field(default_factory=set)


@dataclass(frozen=True, slots=True)
class Binding:
    name: str
    input_pin: int
    entry: int
    output_pin: int
    leave: int
    arguments: tuple[tuple[int, int], ...]


class ScriptError(ValueError):
    """A changed or incomplete record must not shift the interpretation of later pins."""


class _Reader:
    def __init__(self, data: bytes):
        self.data = data
        self.stream = msgpack.Unpacker(strict_map_key=False, max_buffer_size=16 * 1024 * 1024)
        self.stream.feed(data)

    def take(self, expected=None):
        value = self.stream.unpack()
        if expected is not None and type(value) is not expected:
            raise ScriptError(f"expected {expected.__name__} near byte {self.stream.tell()}")
        return value

    def array(self) -> range:
        if self.data[self.stream.tell()] == 0xC0:
            self.take()
            return range(0)
        count = self.stream.read_array_header()
        if count > len(self.data) - self.stream.tell():
            raise ScriptError("truncated record list")
        return range(count)

    def bubble(self) -> dict:
        speakers = [[self.take(), self.take()] for _ in self.array()]
        return {"speakers": speakers, "delay": self.take(), "id": self.take(int)}

    def value(self):
        kind = self.take()
        if kind is None:
            return None
        detail = self.take(str)
        if kind in {"Int32", "Enum"}:
            return self.take(int)
        if kind in _CITY_ENUMS and detail == "":
            return self.take(int)
        if kind in {"String", "FGameplayTag"}:
            value = self.take()
            if value is not None and not isinstance(value, str):
                raise ScriptError("invalid string literal")
            return value
        if kind == "Bool":
            return self.take(bool)
        if kind == "Float":
            value = self.take()
            if type(value) not in (float, int) or not math.isfinite(value):
                raise ScriptError("invalid float")
            return value
        if kind in {"Vector2", "Vector3", "List"}:
            return [self.take() for _ in self.array()]
        if kind == "Class":
            if detail == "GraphChatConfig":
                return [self.take() for _ in range(6)]
            if detail == "Spline_WayPoint":
                return [self.take(), self.take()]
            if detail == "BubbleGroupPlayGraphContent":
                return [self.bubble() for _ in self.array()]
            if detail == "BubbleGraphStruct":
                return self.bubble()
        if kind == "ListClass" and detail == "InputEnableInfo":
            return [[self.take() for _ in range(3)] for _ in self.array()]
        raise ScriptError(f"unrecognized value schema {kind}/{detail}")

    def pin(self, *, source: bool) -> Pin:
        pin_id, name = self.take(int), self.take(str)
        if self.take() is not None:
            self.take(str)  # Secondary type of a typed connector.
        link, dynamic = self.take(int), self.take(bool)
        return Pin(pin_id, name, link, self.value() if source else None, dynamic)

    def bindings(self, nodes: dict[int, Action]) -> dict[int, Binding]:
        result = {}
        incoming = {p.id: n for n in nodes.values() for p in n.inputs}
        outgoing = {p.id: n for n in nodes.values() for p in n.outputs}

        def pairs():
            return tuple((self.take(int), self.take(int)) for _ in self.array())

        for kind in ("StartParallelGraph", "SubGraphNode"):
            for _ in self.array():
                name = self.take(str)
                arguments = pairs()
                pairs()  # Returned data, not flow.
                start, entry, finish, leave = (self.take(int) for _ in range(4))
                pairs()  # Additional flow input and output ports are not inferred.
                pairs()
                node = incoming.get(start)
                if not node or node.kind != kind or outgoing.get(finish) != node or node.id in result:
                    raise ScriptError("unresolved subgraph binding")
                result[node.id] = Binding(name, start, entry, finish, leave, arguments)
        if self.data[self.stream.tell() :] != b"\xc0\x00":
            raise ScriptError("unknown extension table")
        return result

    def graph(self, expected: str) -> Graph:
        name = self.take(str)
        if name != expected:
            raise ScriptError("TextAsset and GroupGraph have different names")
        self.take(int)
        graph = Graph(name, {})
        input_ids = set()
        output_ids = set()
        for _ in self.array():
            kind, number = self.take(str), self.take(int)
            if not kind or number in graph.nodes:
                raise ScriptError("empty action or duplicate node")
            incoming = tuple(self.pin(source=True) for _ in self.array())
            outgoing = tuple(self.pin(source=False) for _ in self.array())
            for pins, used in ((incoming, input_ids), (outgoing, output_ids)):
                for pin in pins:
                    if not pin.id or pin.id in used:
                        raise ScriptError("empty or duplicate pin")
                    used.add(pin.id)
            for _ in self.array():
                self.take(int)  # data dependencies, never flow
            for _ in self.array():
                self.take()
                self.take(int)  # external pin binding
            graph.nodes[number] = Action(number, kind, incoming, outgoing)

        for _ in self.array():
            key = self.take(str)
            flags = self.take(int)
            group = self.take()
            kind = self.take(str)
            self.take(str)
            value = self.value()
            if key not in graph.defaults:
                graph.defaults[key] = value
                if flags == 1 and group == "QuestEditor" and kind == "Int32" and type(value) is int:
                    graph.editor_ints.add(key)
            else:
                graph.defaults[key] = None
                graph.editor_ints.discard(key)

        # Subgraph / parallel graph tables follow the entry graph. Their
        # argument mappings are not control edges in this graph.
        tail = self.data[self.stream.tell() :]
        if len(tail) < 4 or tail[-1] != 0:
            raise ScriptError("missing GroupGraph trailer")
        graph.has_extensions = tail != b"\xc0\xc0\xc0\x00"
        if graph.has_extensions:
            try:
                graph.bindings = self.bindings(graph.nodes)
            except (msgpack.UnpackException, ValueError, OverflowError, TypeError, IndexError):
                # The entry graph was fully parsed. Leave all child calls
                # opaque when the independent extension table is unknown.
                graph.bindings = {}
        return graph


def read_graph(payload: bytes, name: str) -> Graph:
    try:
        return _Reader(payload).graph(name)
    except ScriptError:
        raise
    except (msgpack.UnpackException, ValueError, OverflowError, TypeError, IndexError) as exc:
        raise ScriptError(f"invalid GroupGraph {name}: {type(exc).__name__}") from exc
