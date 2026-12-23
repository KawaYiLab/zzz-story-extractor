"""Follow typed data connections from a dialogue's Specials output to a flow branch."""

from __future__ import annotations

from .script import Action

_INPUT = {"Switch_IntNode": "Value", "IfNode": "Condition"}
_CALLS = {"StartChatNew", "StartGal"}


def _link(node: Action, name: str) -> int:
    pins = [p for p in node.inputs if p.name == name]
    return pins[0].link if len(pins) == 1 else 0


def _source(outputs: dict[int, Action], link: int, name: str) -> Action | None:
    source = outputs.get(link)
    if link and source and [p.name for p in source.outputs if p.id == link] == [name]:
        return source
    return None


def result_binding(node: Action, outputs: dict[int, Action]) -> dict | None:
    """Keep only a literal dictionary lookup, optional integer cast and direct test."""
    link = _link(node, _INPUT[node.kind])
    ops = []
    if node.kind == "IfNode":
        compare = _source(outputs, link, "Result")
        if not compare or compare.kind != "Equal_Int" or type(compare.literal("Param2")) is not int:
            return None
        value = _link(compare, "Param1")
        ops.append(
            {
                "id": compare.id,
                "kind": compare.kind,
                "input": value,
                "output": link,
                "equals": compare.literal("Param2"),
            }
        )
        link = value
    reader = _source(outputs, link, "Result")
    if reader and reader.kind == "AsInt32Node":
        value = _link(reader, "Value")
        ops.append({"id": reader.id, "kind": reader.kind, "input": value, "output": link})
        link = value
        reader = _source(outputs, link, "Result")
    if not reader or reader.kind != "GetDictionaryValueNode":
        return None
    name = reader.literal("Key")
    port = _link(reader, "Dictionary")
    call = _source(outputs, port, "Specials")
    if not call or call.kind not in _CALLS or not isinstance(name, str) or not name:
        return None
    ops.append({"id": reader.id, "kind": reader.kind, "input": port, "output": link})
    return {"source": call.id, "key": name, "operations": list(reversed(ops))}


def check_binding(node: dict, nodes: dict[int, dict]) -> None:
    proof = node["dialogue_result"]
    source = nodes.get(proof["source"])
    operations = proof["operations"]
    kinds = [op["kind"] for op in operations]
    expected = ["GetDictionaryValueNode"]
    if "AsInt32Node" in kinds:
        expected.append("AsInt32Node")
    if node["kind"] == "IfNode":
        expected.append("Equal_Int")
    pin = node["inputs"].get(_INPUT.get(node["kind"]))
    if (
        node["kind"] not in _INPUT
        or not source
        or source["kind"] not in _CALLS
        or not isinstance(proof["key"], str)
        or not proof["key"]
        or not isinstance(pin, dict)
        or kinds != expected
        or any(type(op[k]) is not int or op[k] <= 0 for op in operations for k in ("id", "input", "output"))
        or any(op["id"] in nodes for op in operations)
        or len({op["id"] for op in operations}) != len(operations)
        or not source.get("specials_pin")
        or source["specials_pin"] != operations[0]["input"]
        or any(a["output"] != b["input"] for a, b in zip(operations, operations[1:]))
        or operations[-1]["output"] != pin.get("from_pin")
        or any((op["kind"] == "Equal_Int") != (type(op.get("equals")) is int) for op in operations)
    ):
        raise ValueError("对话结果与脚本引脚不符")


def accepts(node: dict, port: str, value: int) -> bool | None:
    """Check the concrete output pin. A default case has no implied success meaning."""
    if node["kind"] == "IfNode":
        number = node["dialogue_result"]["operations"][-1]["equals"]
        return {"OnTrue": value == number, "OnFalse": value != number}.get(port)
    keys = node["inputs"].get("SwitchList")
    if not isinstance(keys, list) or any(type(k) is not int for k in keys) or len(set(keys)) != len(keys):
        return None
    if port == "Default":
        return value not in keys
    return str(value) == port if port in {str(k) for k in keys} else None
